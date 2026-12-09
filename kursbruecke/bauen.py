"""Kursbruecke, Teil 2: aus den gelesenen Tagen die Entwicklungsdateien fuer Chronos und Aegis bauen.

Was hier passiert:
  1. Dividendenbereinigung selbst rechnen, nur aus Schlusskursen und Dividenden vor der Grenze
     (Yahoos 'Adj Close' wird nie benutzt, denn darin steckt jede spaetere Dividende als Faktor).
  2. Die Handelstage mit dem New Yorker Boersenkalender von Argos vergleichen (ereignisse/kalender.py, nur gelesen).
  3. Handelszeiten 9:30 bis 16:00 New York an jedem Tag. Der Schlusskurs gilt um 16:00 als bekannt
     (ausgewiesene Naeherung, Awa 9.12.2026: ja). An verkuerzten Tagen schloss die Boerse um 13:00:
     16:00 ist dort die vorsichtige Richtung, ein Kurs gilt nie frueher als bekannt, als er es war.
  4. Drei Dateien schreiben: Chronos-Manifest (JSON), Aegis-Kurstabelle und Aegis-Kalender (CSV).
  5. Beide Dateien mit den Lesefunktionen von Chronos und Aegis selbst wieder einlesen. Erst wenn beide sie
     annehmen, gilt der Lauf als gelungen.
  6. Einen Bericht ohne Kurse schreiben.

Code von Chronos, Aegis und Mnemosyne wird nur aufgerufen, nie veraendert.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from ereignisse import kalender
from kursbruecke import lesen
from kursbruecke.lesen import BrueckenFehler, Gelesen

AUSGABE = Path(__file__).resolve().parent / "ausgabe"
ZONE = ZoneInfo("America/New_York")
EROEFFNUNG = dt.time(9, 30)
SCHLUSS = dt.time(16, 0)
KALENDER_VERSION = "nyse-16uhr-v1"
CHRONOS_MINDESTENS = 1966              # so viele Handelstage verlangt die Chronos-Planung mindestens
VERGLEICHSJAHR = dt.date(2005, 1, 1)   # der Bericht nennt die Tage ab 2005 (Vergleich mit aelteren Argos-Zahlen)
ZUSTIMMUNG = "Awa 2026-12-09"


@dataclass(frozen=True)
class Ergebnis:
    dateien: dict[str, Path]           # chronos, aegis, kalender, bericht
    pruefsummen: dict[str, str]
    handelstage: int
    von: dt.date
    bis: dt.date


def preisbasis(grenze: dt.date) -> str:
    return f"selbst dividendenbereinigt bis {grenze - dt.timedelta(days=1)}"


def bereinigen(tage) -> list[tuple[float, float, float, float]]:
    """Kurse um Dividenden bereinigt (Eroeffnung, Hoch, Tief, Schluss), Bezug ist der letzte Tag vor der Grenze.
    Am Ex-Tag t mit Dividende D werden alle frueheren Tage mit (1 - D / Schluss am Vortag) multipliziert."""
    faktor = 1.0
    ergebnis = [None] * len(tage)
    for i in range(len(tage) - 1, -1, -1):
        tag = tage[i]
        ergebnis[i] = (tag.open * faktor, tag.high * faktor, tag.low * faktor, tag.close * faktor)
        if tag.dividende > 0 and i > 0:
            schritt = 1.0 - tag.dividende / tage[i - 1].close
            if not 0.0 < schritt < 1.0:
                raise BrueckenFehler(f"Die Dividende am {tag.datum} ist nicht kleiner als der Schlusskurs am Vortag.")
            faktor *= schritt
    return ergebnis


def kalender_abgleichen(tage, grenze: dt.date) -> None:
    """Die gelesenen Tage muessen genau die Handelstage der NYSE vom ersten Tag bis vor die Grenze sein."""
    gelesen = {t.datum for t in tage}
    soll = {t.date() for t in kalender.handelstage(tage[0].datum, grenze - dt.timedelta(days=1))}
    fehlen, zuviel = soll - gelesen, gelesen - soll
    if fehlen or zuviel:
        teile = []
        if fehlen:
            teile.append(f"in der Kursdatei fehlen {len(fehlen)} Handelstage: {lesen._daten_liste(fehlen)}")
        if zuviel:
            teile.append(f"die Kursdatei hat {len(zuviel)} Tage, an denen die NYSE geschlossen war: "
                         f"{lesen._daten_liste(zuviel)}")
        raise BrueckenFehler("Abgleich mit dem Boersenkalender gescheitert: " + "; ".join(teile) + ".")


def _zeit(tag: dt.date, uhr: dt.time) -> dt.datetime:
    return dt.datetime.combine(tag, uhr, ZONE).astimezone(dt.timezone.utc)


def _schreiben(pfad: Path, inhalt: bytes) -> str:
    """Erst in eine Nachbardatei, dann in einem Schritt umbenennen. Bytes, damit Windows keine Zeilenenden aendert."""
    neu = pfad.with_name(pfad.name + ".neu")
    neu.write_bytes(inhalt)
    os.replace(neu, pfad)
    return hashlib.sha256(inhalt).hexdigest()


def _quelle(gelesen: Gelesen, herkunft: str, instrument: str) -> str:
    e = gelesen.eintrag
    return f"{herkunft}:{instrument}:{e['abruf_utc']}:sha256={e['sha256']}"


def chronos_datensatz(gelesen: Gelesen, kurse, instrument: str, herkunft: str, grenze: dt.date):
    """Chronos-Datensatz (pit_development). available_at = Boersenschluss 16:00 New York."""
    from Chronos.core import Bar, Dataset, DatasetManifest, Session

    sitzungen, balken = [], []
    for tag, (o, _h, _l, c) in zip(gelesen.tage, kurse):
        tag_id = tag.datum.isoformat()
        schluss = _zeit(tag.datum, SCHLUSS)
        sitzungen.append(Session(tag_id, _zeit(tag.datum, EROEFFNUNG), schluss))
        balken.append(Bar(tag_id, o, c, schluss))
    quelle = _quelle(gelesen, herkunft, instrument)
    gemeinsam = dict(instrument_id=instrument, sessions=tuple(sitzungen), bars=tuple(balken), source_id=quelle,
                     calendar_version=KALENDER_VERSION, price_basis=preisbasis(grenze))
    normalisiert = Dataset(data_mode="fixture", **gemeinsam).normalized_fingerprint
    manifest = DatasetManifest(
        source_id=quelle, partition="development", source_fingerprint=gelesen.eintrag["sha256"],
        availability_basis=(f"naeherung: Schlusskurs gilt ab Boersenschluss 16:00 New York als bekannt "
                            f"(auch an verkuerzten Tagen); wirklich abgerufen {gelesen.eintrag['abruf_utc']}; "
                            f"Zustimmung {ZUSTIMMUNG}"),
        verified_by=(f"kursbruecke v1: gelesen bis vor {grenze}, Pruefsumme des Abrufs, Abgleich mit "
                     "ereignisse/kalender.py, eigene Dividendenbereinigung"),
        normalized_fingerprint=normalisiert)
    return Dataset(data_mode="pit_development", manifest=manifest, **gemeinsam)


def aegis_tabellen(gelesen: Gelesen, kurse, instrument: str) -> tuple[bytes, bytes]:
    """Kurstabelle (session,symbol,available_at,Open,High,Low,Close) und Kalender (session,open,close)."""
    preise = ["session,symbol,available_at,Open,High,Low,Close"]
    tage = ["session,open,close"]
    for tag, (o, h, l, c) in zip(gelesen.tage, kurse):
        bekannt = _zeit(tag.datum, SCHLUSS).isoformat()
        preise.append(f"{tag.datum},{instrument},{bekannt},{o!r},{h!r},{l!r},{c!r}")
        tage.append(f"{tag.datum},{EROEFFNUNG:%H:%M},{SCHLUSS:%H:%M}")
    return ("\n".join(preise) + "\n").encode("ascii"), ("\n".join(tage) + "\n").encode("ascii")


def mit_chronos_lesen(pfad: Path):
    from Chronos.__main__ import _read_dataset
    return _read_dataset(pfad)


def mit_aegis_lesen(preise: Path, kalender_datei: Path, instrument: str, von: dt.date, grenze: dt.date,
                    preise_sha: str, kalender_sha: str):
    """Liest die Dateien mit Aegis.data.market_data, so wie Aegis sie in einer Entwicklungspruefung lesen wuerde."""
    from Aegis.data import market_data
    protokoll = {
        "data": {"development_sha256": preise_sha, "calendar_sha256": kalender_sha},
        "market": {"timezone": "America/New_York", "open": EROEFFNUNG.strftime("%H:%M"),
                   "close": SCHLUSS.strftime("%H:%M")},
        "windows": {"development": [von.isoformat(), grenze.isoformat()]},
        "strategy": {"symbols": [instrument]},
    }
    return market_data(protokoll, "development", preise, kalender_datei)


def erstellen(gelesen: Gelesen, ausgabe: Path, instrument: str, herkunft: str,
              grenze: dt.date = lesen.GRENZE, demo: bool = False) -> Ergebnis:
    """Baut, schreibt und prueft die drei Dateien und den Bericht."""
    ausgabe = Path(ausgabe)
    if demo == (herkunft == lesen.HERKUNFT):
        raise BrueckenFehler("Die Demo arbeitet nur mit erfundenen Kursen, der echte Bau nur mit Yahoo-Abrufen.")
    if demo and (instrument == lesen.INSTRUMENT or ausgabe.resolve() == AUSGABE.resolve()):
        raise BrueckenFehler("Uebungsdateien heissen nie SPY und liegen nie in kursbruecke/ausgabe.")
    tage = gelesen.tage
    kalender_abgleichen(tage, grenze)
    kurse = bereinigen(tage)

    ausgabe.mkdir(parents=True, exist_ok=True)
    stamm = f"{instrument}_demo_entwicklung" if demo else f"{instrument}_entwicklung"
    dateien = {"chronos": ausgabe / f"{stamm}_chronos.json", "aegis": ausgabe / f"{stamm}_aegis.csv",
               "kalender": ausgabe / ("kalender_demo.csv" if demo else "kalender.csv"),
               "bericht": ausgabe / ("bericht_demo.md" if demo else "bericht.md")}
    for alt in dateien.values():                 # ein halb alter Stand soll nie stehen bleiben
        alt.unlink(missing_ok=True)

    datensatz = chronos_datensatz(gelesen, kurse, instrument, herkunft, grenze)
    text = json.dumps(datensatz.to_dict(), sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")) + "\n"
    summen = {"chronos": _schreiben(dateien["chronos"], text.encode("utf-8"))}
    preise, tage_csv = aegis_tabellen(gelesen, kurse, instrument)
    summen["aegis"] = _schreiben(dateien["aegis"], preise)
    summen["kalender"] = _schreiben(dateien["kalender"], tage_csv)

    zurueck = mit_chronos_lesen(dateien["chronos"])
    if zurueck.dataset_version != datensatz.dataset_version or len(zurueck.bars) != len(tage):
        raise BrueckenFehler("Chronos liest die geschriebene Datei anders ein, als sie gebaut wurde.")
    markt = mit_aegis_lesen(dateien["aegis"], dateien["kalender"], instrument, tage[0].datum, grenze,
                            summen["aegis"], summen["kalender"])
    if len(markt.sessions) != len(tage):
        raise BrueckenFehler("Aegis liest eine andere Zahl von Handelstagen ein, als geschrieben wurde.")

    ergebnis = Ergebnis(dateien, summen, len(tage), tage[0].datum, tage[-1].datum)
    bericht = bericht_text(gelesen, ergebnis, instrument, herkunft, grenze, datensatz.dataset_version, demo)
    _schreiben(dateien["bericht"], bericht.encode("utf-8"))
    return ergebnis


def bericht_text(gelesen: Gelesen, ergebnis: Ergebnis, instrument: str, herkunft: str, grenze: dt.date,
                 datensatz_version: str, demo: bool) -> str:
    """Bericht ohne einen einzigen Kurs: nur Zeitraum, Zahlen, Pruefsummen und Annahmen."""
    e = gelesen.eintrag
    tage = gelesen.tage
    kurz = sum(kalender.ist_kurzer_tag(t.datum) for t in tage)
    ab_2005 = sum(t.datum >= VERGLEICHSJAHR for t in tage)
    dividenden = sum(t.dividende > 0 for t in tage)
    titel = "Kursbruecke Stufe 1: UEBUNG mit erfundenen Kursen" if demo else f"Kursbruecke Stufe 1: {instrument}"
    zeilen = [
        f"# {titel}",
        "",
        "Dieser Bericht enthaelt keine Kurse. Die Dateien mit Kursen bleiben auf dem Laptop.",
        "",
        "## Ergebnis",
        "",
        "- Chronos hat die Entwicklungsdatei angenommen (Chronos.__main__._read_dataset).",
        "- Aegis hat Kurstabelle und Kalender angenommen (Aegis.data.market_data, Partition development).",
        f"- Handelstage: {ergebnis.handelstage} ({ergebnis.von} bis {ergebnis.bis}), davon ab 2005: {ab_2005}.",
        f"- Chronos verlangt mindestens {CHRONOS_MINDESTENS}: "
        f"{'erfuellt' if ergebnis.handelstage >= CHRONOS_MINDESTENS else 'NICHT erfuellt'}.",
        f"- Dividenden (Ex-Tage) im Zeitraum: {dividenden}.",
        f"- Verkuerzte Handelstage (Schluss 13:00) im Zeitraum: {kurz}. Auch dort steht 16:00 (vorsichtige Richtung).",
        f"- Zeilen vor dem Beginn {lesen.BEGINN} uebersprungen: {gelesen.vor_beginn}.",
        "- Abgleich mit dem NYSE-Kalender (ereignisse/kalender.py): kein Tag fehlt, keiner zu viel.",
        "",
        "## Abruf",
        "",
        f"- Instrument: {instrument}, Herkunft: {herkunft}",
        f"- Abgerufen: {e['abruf_utc']} (fester Stichtag {lesen.STICHTAG}: der neueste Abruf bis dahin)",
        f"- Archivdatei: {e['datei']}",
        f"- SHA-256 des Abrufs (ganze Datei nachgerechnet, ohne Zeilen ab der Grenze zu deuten): {e['sha256']}",
        "",
        "## Grenze",
        "",
        f"- Gelesen wurde nur bis vor den {grenze}. Die erste Zeile ab der Grenze wurde nur bis zum Datum gelesen,",
        "  alle spaeteren Bytes liefen nur durch die Pruefsumme.",
        "- Der Zeitraum 1.1.2022 bis 4.7.2022 war in Argos schon Entwicklungsdaten (Regel-Zentrale, Trend-Korb).",
        "  Er darf nie Teil eines Aegis-Holdouts werden.",
        "",
        "## Dateien und Pruefsummen (SHA-256)",
        "",
    ]
    for art in ("chronos", "aegis", "kalender"):
        zeilen.append(f"- {ergebnis.dateien[art].name}: {ergebnis.pruefsummen[art]}")
    zeilen += [
        f"- Chronos dataset_version: {datensatz_version}",
        "",
        "## Annahmen (ausgewiesene Naeherungen)",
        "",
        "- Ein Schlusskurs gilt ab Boersenschluss 16:00 New York als bekannt, obwohl er erst 2026 abgerufen wurde",
        f"  (Zustimmung {ZUSTIMMUNG}). Steht auch im Chronos-Manifest (availability_basis, 'naeherung').",
        f"- Handelszeiten 9:30 bis 16:00 New York an jedem Tag, Kalenderversion {KALENDER_VERSION}.",
        f"- Preisbasis: {preisbasis(grenze)} (eigene Rechnung aus Schluss und Dividenden vor der Grenze,",
        "  nicht Yahoos 'Adj Close'). Ein frueher Kurs enthaelt damit die Dividenden bis Ende 2021.",
        "- Aktiensplits: keiner im Zeitraum (sonst haette die Bruecke abgebrochen).",
        "",
        "## Probelauf (von Hand)",
        "",
        "    python -m Chronos replay --dataset kursbruecke\\ausgabe\\SPY_entwicklung_chronos.json "
        "--output kursbruecke\\ausgabe\\probelauf.json",
        "",
        "Nur `replay`, nie `study`: jeder Lauf mit `study` wird fuer immer im Register gespeichert.",
        "",
    ]
    return "\n".join(zeilen)
