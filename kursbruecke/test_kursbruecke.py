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


# --- Teil 2: Entwicklungsdateien bauen ------------------------------------------------------------------------

from kursbruecke import bauen  # noqa: E402


def _gebaut(tmp_path, inhalt=None):
    eintrag = _abruf(tmp_path / "roh", inhalt)
    gelesen = lesen.bis_zur_grenze(eintrag, ordner=tmp_path / "roh")
    return gelesen, bauen.erstellen(gelesen, tmp_path / "aus", uebung.NAME, uebung.HERKUNFT, demo=True)


def test_bereinigung_rechnet_nur_aus_schluss_und_dividende():
    T = lesen.Tag
    tage = [T(dt.date(2020, 1, 2), 100, 101, 99, 100, 0), T(dt.date(2020, 1, 3), 98, 99, 97, 98, 2),
            T(dt.date(2020, 1, 6), 99, 100, 98, 99, 0)]
    kurse = bauen.bereinigen(tage)
    assert kurse[2] == (99, 100, 98, 99) and kurse[1] == (98, 99, 97, 98)
    assert kurse[0] == pytest.approx((98, 98.98, 97.02, 98))             # Faktor 1 - 2/100


def test_bereinigung_lehnt_zu_grosse_dividende_ab():
    T = lesen.Tag
    tage = [T(dt.date(2020, 1, 2), 1, 1, 1, 1, 0), T(dt.date(2020, 1, 3), 1, 1, 1, 1, 1.5)]
    with pytest.raises(BrueckenFehler, match="Dividende"):
        bauen.bereinigen(tage)


def test_gebaute_dateien_lesen_chronos_und_aegis(tmp_path):
    gelesen, ergebnis = _gebaut(tmp_path)
    daten = bauen.mit_chronos_lesen(ergebnis.dateien["chronos"])
    assert daten.data_mode == "pit_development" and daten.instrument_id == uebung.NAME
    assert daten.price_basis == "selbst dividendenbereinigt bis 2021-12-31"
    assert daten.calendar_version == "nyse-16uhr-v1"
    assert "naeherung" in daten.manifest.availability_basis
    assert daten.manifest.source_fingerprint == gelesen.eintrag["sha256"]
    assert all(b.available_at == s.closes_at for b, s in zip(daten.bars, daten.sessions))
    assert daten.sessions[-1].session_id == "2021-12-31"
    assert ergebnis.handelstage == len(gelesen.tage) == len(daten.bars)


def test_schluss_immer_16_uhr_new_york_auch_an_kurzen_tagen_und_bei_sommerzeit(tmp_path):
    _, ergebnis = _gebaut(tmp_path)
    sitzungen = {s.session_id: s for s in bauen.mit_chronos_lesen(ergebnis.dateien["chronos"]).sessions}
    assert sitzungen["2021-11-26"].closes_at.isoformat() == "2021-11-26T21:00:00+00:00"   # verkuerzter Tag, Winter
    assert sitzungen["2021-07-02"].closes_at.isoformat() == "2021-07-02T20:00:00+00:00"   # Sommerzeit
    assert sitzungen["2021-07-02"].opens_at.isoformat() == "2021-07-02T13:30:00+00:00"


def test_kalenderabgleich_findet_fehlenden_und_zusaetzlichen_tag(tmp_path):
    zeilen = uebung.kurstabelle().decode().splitlines(keepends=True)
    fehlt = zeilen.pop(100).split(",")[0]
    with pytest.raises(BrueckenFehler, match=f"fehlen 1 Handelstage: {fehlt}"):
        _gebaut(tmp_path / "a", "".join(zeilen).encode())
    zeilen = uebung.kurstabelle().decode().splitlines(keepends=True)
    samstag = zeilen[1].replace("2012-01-03", "2012-01-01", 1)          # Neujahr, ein Sonntag
    with pytest.raises(BrueckenFehler, match="geschlossen war: 2012-01-01"):
        _gebaut(tmp_path / "b", "".join([zeilen[0], samstag] + zeilen[1:]).encode())


def test_bericht_enthaelt_keine_kurse(tmp_path):
    gelesen, ergebnis = _gebaut(tmp_path)
    text = ergebnis.dateien["bericht"].read_text(encoding="utf-8")
    kurse = bauen.bereinigen(gelesen.tage)
    for tag, bereinigt in list(zip(gelesen.tage, kurse))[::97]:
        for wert in (tag.open, tag.close, tag.high, tag.low, *bereinigt):
            assert f"{wert:.2f}" not in text and repr(wert) not in text
    assert "keine Kurse" in text and gelesen.eintrag["sha256"] in text
    for art in ("chronos", "aegis", "kalender"):
        assert ergebnis.pruefsummen[art] in text


def test_bau_ist_wiederholbar_und_byte_gleich(tmp_path):
    _, erst = _gebaut(tmp_path)
    gelesen = lesen.bis_zur_grenze(lesen.abruf_waehlen(uebung.NAME, lesen.STICHTAG, uebung.HERKUNFT,
                                                      tmp_path / "roh"), ordner=tmp_path / "roh")
    noch = bauen.erstellen(gelesen, tmp_path / "aus", uebung.NAME, uebung.HERKUNFT, demo=True)
    assert erst.pruefsummen == noch.pruefsummen


def test_uebung_heisst_nie_spy_und_landet_nie_in_der_ausgabe(tmp_path):
    eintrag = _abruf(tmp_path / "roh")
    gelesen = lesen.bis_zur_grenze(eintrag, ordner=tmp_path / "roh")
    with pytest.raises(BrueckenFehler, match="nie SPY"):
        bauen.erstellen(gelesen, tmp_path / "aus", "SPY", uebung.HERKUNFT, demo=True)
    with pytest.raises(BrueckenFehler, match="nie SPY"):
        bauen.erstellen(gelesen, bauen.AUSGABE, uebung.NAME, uebung.HERKUNFT, demo=True)
    with pytest.raises(BrueckenFehler, match="erfundenen"):
        bauen.erstellen(gelesen, tmp_path / "aus", uebung.NAME, uebung.HERKUNFT, demo=False)
    _, ergebnis = _gebaut(tmp_path / "x")
    assert all("SPY" not in p.name and "demo" in p.name for p in ergebnis.dateien.values())


def test_chronos_replay_rechnet_mit_der_gebauten_datei(tmp_path, capsys):
    from Chronos.__main__ import main
    _, ergebnis = _gebaut(tmp_path)
    ziel = tmp_path / "probelauf.json"
    assert main(["replay", "--dataset", str(ergebnis.dateien["chronos"]), "--output", str(ziel)]) == 0
    inhalt = json.loads(ziel.read_text(encoding="utf-8"))
    assert inhalt["data_mode"] == "pit_development" and inhalt["instrument_id"] == uebung.NAME


# --- Teil 3: Befehle ------------------------------------------------------------------------------------------

from kursbruecke import __main__ as befehle  # noqa: E402


def test_demo_laeuft_und_raeumt_auf(capsys):
    import tempfile
    from pathlib import Path
    vorher = set(Path(tempfile.gettempdir()).glob("argos-kursbruecke-*"))
    assert befehle.main(["demo"]) == 0
    assert "Demo gelungen" in capsys.readouterr().out
    assert set(Path(tempfile.gettempdir()).glob("argos-kursbruecke-*")) == vorher


def test_stand_liest_nur_das_verzeichnis(tmp_path):
    archiv.ablegen("kurse", "SPY", b"kein Kurs", "csv", adresse="yahoo", ordner=tmp_path,
                   zeit=dt.datetime(2026, 11, 21, 20, 48, 10, tzinfo=dt.timezone.utc))
    archiv.ablegen("kurse", "SPY", b"kein Kurs", "csv", adresse="yahoo", ordner=tmp_path,
                   zeit=dt.datetime(2026, 11, 22, 15, 4, 18, tzinfo=dt.timezone.utc))
    for datei in (tmp_path / "kurse" / "SPY").iterdir():
        datei.unlink()                            # stand oeffnet keine Kursdatei, also stoert das nicht
    zeilen = befehle.stand(tmp_path)
    assert len(zeilen) == 3 and "wird benutzt" in zeilen[1] and "wird benutzt" not in zeilen[2]
    assert "Kein Archiv" in befehle.stand(tmp_path / "leer")[0]


def test_bauen_mit_einem_yahoo_abruf(tmp_path):
    archiv.ablegen("kurse", "SPY", uebung.kurstabelle(nach_grenze=lesen.GRENZE), "csv", adresse="yahoo",
                   ordner=tmp_path / "roh", zeit=dt.datetime(2026, 11, 21, 20, 48, 10, tzinfo=dt.timezone.utc))
    ergebnis = befehle.bauen_echt(tmp_path / "roh", tmp_path / "aus")
    assert sorted(p.name for p in (tmp_path / "aus").iterdir()) == [
        "SPY_entwicklung_aegis.csv", "SPY_entwicklung_chronos.json", "bericht.md", "kalender.csv"]
    assert ergebnis.handelstage == len(bauen.mit_chronos_lesen(ergebnis.dateien["chronos"]).bars)


def test_bauen_meldet_fehler_deutsch_und_ohne_absturz(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(lesen, "ARCHIV", tmp_path / "fehlt")
    assert befehle.main(["bauen"]) == 1
    assert "Kursbruecke:" in capsys.readouterr().err


def test_ausgabe_ist_im_gitignore():
    from pathlib import Path
    text = (Path(__file__).resolve().parents[1] / ".gitignore").read_text(encoding="utf-8")
    assert "kursbruecke/ausgabe/" in text.splitlines()
