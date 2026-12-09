"""Kursbruecke, Teil 1: Kurse aus dem Archiv lesen, aber nur bis zur festen Grenze.

Warum so streng? Ab Juli 2022 liegen die Holdout-Daten von Argos (die Kurse, die noch keine Studie gesehen
hat). Die Bruecke haelt ein halbes Jahr Abstand und liest die Archivdatei Zeile fuer Zeile. Bei der ersten
Zeile ab dem 1.1.2022 hoert sie auf. Von dieser Zeile wird nur das Datum gelesen (damit klar ist, dass die
Datei wirklich ueber die Grenze reicht), keine Zahl. Alle spaeteren Bytes laufen nur noch durch die
Pruefsummen-Rechnung: nicht in Zahlen umgewandelt, nicht gespeichert, nicht angezeigt.

Benutzt wird immer derselbe Abruf: der neueste, der am Stichtag 21.11.2026 im Archiv lag (wie bei der
Trend-Korb-Studie). Ein spaeterer Abruf aendert das Ergebnis also nicht.
"""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import math
from dataclasses import dataclass
from pathlib import Path

from echtdaten import archiv

WURZEL = Path(__file__).resolve().parents[1]
ARCHIV = WURZEL / "echtdaten" / "rohdaten"

GRENZE = dt.date(2022, 1, 1)          # erster Tag, der NICHT mehr gelesen wird (Awa, 9.12.2026: ja)
BEGINN = dt.date(1993, 1, 1)          # Beginn der Entwicklungsdaten (Awa, 9.12.2026: 1993)
STICHTAG = "2026-11-21"               # fester Abruf: der neueste bis zu diesem Tag
INSTRUMENT = "SPY"                    # Stufe 1: nur SPY (Awa, 9.12.2026)
HERKUNFT = "yahoo"                    # Stooq hat keine Dividenden und wird abgelehnt

PFLICHT = ("Date", "Open", "High", "Low", "Close", "Dividends")
MAX_ZEIGEN = 10                       # so viele Daten nennt eine Fehlermeldung hoechstens


class BrueckenFehler(Exception):
    """Ein Verstoss, bei dem die Bruecke abbricht. Die Meldung ist deutsch und nennt nie einen Kurs."""


@dataclass(frozen=True)
class Tag:
    datum: dt.date
    open: float
    high: float
    low: float
    close: float
    dividende: float


@dataclass(frozen=True)
class Gelesen:
    eintrag: dict                 # Zeile aus abrufe.jsonl (Abrufzeit, Datei, Pruefsumme, Herkunft)
    tage: tuple[Tag, ...]         # nur Tage von BEGINN bis vor der GRENZE
    vor_beginn: int               # so viele Zeilen lagen vor dem Beginn und wurden uebersprungen


def _daten_liste(tage) -> str:
    tage = sorted(tage)
    text = ", ".join(str(t) for t in tage[:MAX_ZEIGEN])
    return text + (f" (und {len(tage) - MAX_ZEIGEN} weitere)" if len(tage) > MAX_ZEIGEN else "")


def abruf_waehlen(instrument: str = INSTRUMENT, stichtag: str = STICHTAG, herkunft: str = HERKUNFT,
                  ordner: Path | None = None) -> dict:
    """Der Abruf, der am Stichtag der neueste war. Bricht ab, wenn es keinen gibt oder er nicht von 'herkunft' ist."""
    ordner = Path(ordner) if ordner is not None else ARCHIV
    if not (ordner / archiv.VERZEICHNIS).is_file():
        raise BrueckenFehler(
            f"Im Archiv fehlt das Verzeichnis {ordner / archiv.VERZEICHNIS}. Die Kursbruecke liest nur Kurse, die "
            "schon archiviert sind (python -m echtdaten.starten). Laeuft der Befehl im Ordner trading_ki?")
    eintrag = archiv.stand_bis("kurse", instrument, stichtag, ordner)
    if eintrag is None:
        raise BrueckenFehler(f"Im Archiv liegt kein Abruf von {instrument} bis zum {stichtag}.")
    if eintrag.get("adresse") != herkunft:
        raise BrueckenFehler(
            f"Der Abruf {eintrag.get('datei')} stammt von {eintrag.get('adresse')!r}, erlaubt ist nur {herkunft!r}. "
            "Die Ersatzquelle Stooq hat keine Dividenden, damit waere die Bereinigung falsch.")
    return eintrag


def _datum(feld: bytes, zeile: int) -> dt.date:
    """Datum am Zeilenanfang: 'JJJJ-MM-TT', auch mit angehaengter Uhrzeit 00:00:00 (aeltere pandas-Ausgabe)."""
    text = feld.decode("ascii", "replace").strip()
    if len(text) > 10 and text[10:].strip() in ("00:00:00", "T00:00:00"):
        text = text[:10]
    try:
        tag = dt.date.fromisoformat(text)
    except ValueError:
        raise BrueckenFehler(f"Zeile {zeile} der Kursdatei beginnt nicht mit einem Datum.") from None
    if tag.isoformat() != text:
        raise BrueckenFehler(f"Zeile {zeile} der Kursdatei hat kein Datum der Form JJJJ-MM-TT.")
    return tag


def _zahl(text: str, leer_ist_null: bool = False) -> float:
    text = text.strip()
    if text == "" and leer_ist_null:
        return 0.0
    wert = float(text)                    # ValueError faengt der Aufrufer
    if not math.isfinite(wert):
        raise ValueError("nicht endlich")
    return wert


def bis_zur_grenze(eintrag: dict, grenze: dt.date = GRENZE, beginn: dt.date = BEGINN,
                   ordner: Path | None = None) -> Gelesen:
    """Liest den Abruf bis vor die Grenze und prueft die Pruefsumme der ganzen Datei, ohne spaetere Zeilen zu deuten."""
    ordner = Path(ordner) if ordner is not None else ARCHIV
    pfad = ordner / eintrag["datei"]
    if not pfad.is_file():
        raise BrueckenFehler(f"Die Archivdatei {pfad} fehlt, obwohl sie in {archiv.VERZEICHNIS} steht.")

    summe = hashlib.sha256()
    tage: list[Tag] = []
    kaputt: list[dt.date] = []
    vor_beginn = 0
    ueber_grenze = False
    with gzip.open(pfad, "rb") as datei:
        kopf = datei.readline()
        summe.update(kopf)
        spalten = [s.strip() for s in kopf.decode("utf-8-sig", "replace").strip().split(",")]
        fehlen = [s for s in PFLICHT if s not in spalten]
        if fehlen:
            raise BrueckenFehler(f"In der Kursdatei fehlen die Spalten {', '.join(fehlen)}.")
        if len(set(spalten)) != len(spalten):
            raise BrueckenFehler("Die Kursdatei hat doppelte Spaltennamen.")
        stelle = {name: spalten.index(name) for name in spalten}
        nummer = 1
        for zeile in datei:
            summe.update(zeile)
            nummer += 1
            if not zeile.strip():
                raise BrueckenFehler(f"Zeile {nummer} der Kursdatei ist leer.")
            tag = _datum(zeile.split(b",", 1)[0], nummer)
            if tag >= grenze:
                ueber_grenze = True          # ab hier wird nichts mehr gedeutet, nur noch mitgezaehlt
                break
            if tag < beginn:
                vor_beginn += 1
                continue
            felder = zeile.decode("utf-8", "replace").rstrip("\r\n").split(",")
            if len(felder) != len(spalten):
                kaputt.append(tag)
                continue
            try:
                o, h, l, c = (_zahl(felder[stelle[s]]) for s in ("Open", "High", "Low", "Close"))
                dividende = _zahl(felder[stelle["Dividends"]], leer_ist_null=True)
                split = _zahl(felder[stelle["Stock Splits"]], leer_ist_null=True) if "Stock Splits" in stelle else 0.0
            except ValueError:
                kaputt.append(tag)
                continue
            if split not in (0.0, 1.0):
                raise BrueckenFehler(f"Am {tag} steht ein Aktiensplit. Stufe 1 rechnet keine Splits um.")
            if min(o, h, l, c) <= 0 or l > min(o, c) or h < max(o, c) or dividende < 0:
                kaputt.append(tag)
                continue
            tage.append(Tag(tag, o, h, l, c, dividende))
        for block in iter(lambda: datei.read(1 << 16), b""):   # Rest nur fuer die Pruefsumme
            summe.update(block)

    if summe.hexdigest() != eintrag.get("sha256"):
        raise BrueckenFehler(f"Die Pruefsumme der Archivdatei {eintrag['datei']} passt nicht zum Verzeichnis. "
                             "Die Datei wurde nach dem Abruf veraendert.")
    if not ueber_grenze:
        raise BrueckenFehler(f"Die Kursdatei endet vor dem {grenze}. Der Abruf ist unvollstaendig.")
    if kaputt:
        raise BrueckenFehler("Unvollstaendige, nicht positive oder in sich unstimmige Kurse (Eroeffnung, Hoch, Tief, "
                             f"Schluss) oder Dividenden an diesen Tagen: {_daten_liste(kaputt)}.")
    doppelt = [b.datum for a, b in zip(tage, tage[1:]) if b.datum <= a.datum]
    if doppelt:
        raise BrueckenFehler(f"Die Tage stehen nicht streng aufsteigend in der Datei: {_daten_liste(doppelt)}.")
    if len(tage) < 2:
        raise BrueckenFehler(f"Zwischen {beginn} und {grenze} stehen weniger als zwei Handelstage in der Datei.")
    return Gelesen(eintrag, tuple(tage), vor_beginn)
