"""Tests der Kursbruecke. Nur erfundene Kurse, kein Netz, keine echten Archivdateien."""
from __future__ import annotations

import datetime as dt
import gzip
import json

import pytest

from echtdaten import archiv
from kursbruecke import lesen, uebung
from kursbruecke.lesen import BrueckenFehler


def _abruf(tmp_path, inhalt=None, **art):
    uebung.archiv_anlegen(tmp_path, inhalt, **art)
    return lesen.abruf_waehlen(uebung.NAME, lesen.STICHTAG, uebung.HERKUNFT, tmp_path)


# --- Teil 1: Lesen bis zur Grenze ------------------------------------------------------------------------------

def test_grenze_beginn_und_stichtag_sind_festgenagelt():
    assert lesen.GRENZE == dt.date(2022, 1, 1)
    assert lesen.BEGINN == dt.date(1993, 1, 1)
    assert lesen.STICHTAG == "2026-11-21"
    assert (lesen.INSTRUMENT, lesen.HERKUNFT) == ("SPY", "yahoo")


def test_liest_genau_bis_vor_die_grenze(tmp_path):
    gelesen = lesen.bis_zur_grenze(_abruf(tmp_path), ordner=tmp_path)
    assert gelesen.tage[-1].datum == dt.date(2021, 12, 31)
    assert all(t.datum < lesen.GRENZE for t in gelesen.tage)
    assert gelesen.tage[0].datum == dt.date(2012, 1, 3)
    assert sum(t.dividende > 0 for t in gelesen.tage) > 30


def test_unsinn_nach_der_grenze_wird_nie_gedeutet(tmp_path):
    inhalt = uebung.kurstabelle(nach_grenze=lesen.GRENZE) + b"voelliger Unsinn ohne Datum\n\x00\xff\n"
    gelesen = lesen.bis_zur_grenze(_abruf(tmp_path, inhalt), ordner=tmp_path)
    assert gelesen.tage[-1].datum == dt.date(2021, 12, 31)


def test_pruefsumme_umfasst_auch_die_bytes_nach_der_grenze(tmp_path):
    eintrag = _abruf(tmp_path)
    datei = tmp_path / eintrag["datei"]
    inhalt = gzip.decompress(datei.read_bytes())
    datei.write_bytes(gzip.compress(inhalt.replace(b"2022-03-31,", b"2022-03-31,1")))   # nur nach der Grenze
    with pytest.raises(BrueckenFehler, match="Pruefsumme"):
        lesen.bis_zur_grenze(eintrag, ordner=tmp_path)


def test_datei_muss_ueber_die_grenze_reichen(tmp_path):
    eintrag = _abruf(tmp_path, uebung.kurstabelle(bis="2021-12-30"))
    with pytest.raises(BrueckenFehler, match="endet vor"):
        lesen.bis_zur_grenze(eintrag, ordner=tmp_path)


def test_fester_abruf_spaetere_abrufe_aendern_nichts(tmp_path):
    uebung.archiv_anlegen(tmp_path)
    uebung.archiv_anlegen(tmp_path, uebung.kurstabelle(seed=99), zeit=dt.datetime(2026, 11, 22, 15, 0, tzinfo=dt.timezone.utc))
    eintrag = lesen.abruf_waehlen(uebung.NAME, lesen.STICHTAG, uebung.HERKUNFT, tmp_path)
    assert eintrag["abruf_utc"] == "2026-11-21T12:00:00Z"


def test_nur_die_erlaubte_herkunft(tmp_path):
    uebung.archiv_anlegen(tmp_path, herkunft="stooq")
    with pytest.raises(BrueckenFehler, match="Stooq"):
        lesen.abruf_waehlen(uebung.NAME, lesen.STICHTAG, "yahoo", tmp_path)


def test_klare_meldung_ohne_archiv(tmp_path):
    with pytest.raises(BrueckenFehler, match="Verzeichnis"):
        lesen.abruf_waehlen(ordner=tmp_path / "gibt_es_nicht")
    uebung.archiv_anlegen(tmp_path)
    with pytest.raises(BrueckenFehler, match="kein Abruf von SPY"):
        lesen.abruf_waehlen(ordner=tmp_path)


def test_fehlende_archivdatei(tmp_path):
    eintrag = _abruf(tmp_path)
    (tmp_path / eintrag["datei"]).unlink()
    with pytest.raises(BrueckenFehler, match="fehlt"):
        lesen.bis_zur_grenze(eintrag, ordner=tmp_path)


def test_tage_muessen_aufsteigen(tmp_path):
    zeilen = uebung.kurstabelle().decode().splitlines(keepends=True)
    zeilen[5], zeilen[6] = zeilen[6], zeilen[5]
    eintrag = _abruf(tmp_path, "".join(zeilen).encode())
    with pytest.raises(BrueckenFehler, match="aufsteigend"):
        lesen.bis_zur_grenze(eintrag, ordner=tmp_path)


@pytest.mark.parametrize("ersatz", [",,", ",-5.0,", ",nan,", ",abc,"])
def test_kaputte_kurse_vor_der_grenze_brechen_ab_und_nennen_nur_das_datum(tmp_path, ersatz):
    zeilen = uebung.kurstabelle().decode().splitlines(keepends=True)
    teile = zeilen[10].split(",")
    teile[1] = ersatz.strip(",")
    zeilen[10] = ",".join(teile)
    eintrag = _abruf(tmp_path, "".join(zeilen).encode())
    with pytest.raises(BrueckenFehler, match=teile[0]) as fehler:
        lesen.bis_zur_grenze(eintrag, ordner=tmp_path)
    assert teile[2] not in str(fehler.value)        # kein Kurs in der Meldung


def test_hoch_unter_schluss_ist_unstimmig(tmp_path):
    zeilen = uebung.kurstabelle().decode().splitlines(keepends=True)
    teile = zeilen[20].split(",")
    teile[2] = repr(float(teile[4]) * 0.9)          # Hoch unter Schluss
    zeilen[20] = ",".join(teile)
    eintrag = _abruf(tmp_path, "".join(zeilen).encode())
    with pytest.raises(BrueckenFehler, match="unstimmig"):
        lesen.bis_zur_grenze(eintrag, ordner=tmp_path)


def test_split_vor_der_grenze_bricht_ab(tmp_path):
    zeilen = uebung.kurstabelle().decode().splitlines(keepends=True)
    zeilen[30] = zeilen[30].rstrip("\n").rsplit(",", 1)[0] + ",2.0\n"
    eintrag = _abruf(tmp_path, "".join(zeilen).encode())
    with pytest.raises(BrueckenFehler, match="Aktiensplit"):
        lesen.bis_zur_grenze(eintrag, ordner=tmp_path)


def test_fehlende_spalte(tmp_path):
    inhalt = uebung.kurstabelle().replace(b"Dividends", b"Ausschuettung", 1)
    with pytest.raises(BrueckenFehler, match="Dividends"):
        lesen.bis_zur_grenze(_abruf(tmp_path, inhalt), ordner=tmp_path)


def test_datum_mit_uhrzeit_wird_angenommen(tmp_path):
    zeilen = uebung.kurstabelle().decode().splitlines(keepends=True)
    zeilen = [zeilen[0]] + [z.replace(",", " 00:00:00,", 1) for z in zeilen[1:]]
    gelesen = lesen.bis_zur_grenze(_abruf(tmp_path, "".join(zeilen).encode()), ordner=tmp_path)
    assert gelesen.tage[0].datum == dt.date(2012, 1, 3)


def test_zeilen_vor_dem_beginn_werden_uebersprungen(tmp_path):
    gelesen = lesen.bis_zur_grenze(_abruf(tmp_path), beginn=dt.date(2015, 1, 1), ordner=tmp_path)
    assert gelesen.tage[0].datum == dt.date(2015, 1, 2)
    assert gelesen.vor_beginn > 700


def test_verzeichnis_bleibt_unveraendert(tmp_path):
    _abruf(tmp_path)
    vorher = (tmp_path / archiv.VERZEICHNIS).read_bytes()
    lesen.bis_zur_grenze(json.loads(vorher.splitlines()[0]), ordner=tmp_path)
    assert (tmp_path / archiv.VERZEICHNIS).read_bytes() == vorher
