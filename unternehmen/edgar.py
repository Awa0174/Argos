"""
SEC-EDGAR-Zugang (Grundlage fuer alle Bausteine der Kategorie G)
================================================================

Die amerikanische Boersenaufsicht SEC stellt alle Pflichtmeldungen boersennotierter
US-Firmen kostenlos bereit:

  submissions   Liste aller Meldungen einer Firma (10-K, 10-Q, 8-K, Form 4 ...),
                mit Einreichungszeitpunkt auf die Sekunde ("acceptanceDateTime")
  companyfacts  alle Zahlen aus den Abschluessen (XBRL), jede mit Zeitraum und
                Einreichungsdatum ("filed")
  Archives      die Originaldokumente, z. B. das XML einer Insidermeldung (Form 4)

Spielregeln der SEC (https://www.sec.gov/os/accessing-edgar-data):
  * Jede Anfrage braucht einen User-Agent mit Kontaktangabe, z. B.
        "Argos-Lernprojekt dein.name@example.com"
    Den liest dieses Modul aus der Umgebungsvariable SEC_USER_AGENT.
    Deine Mailadresse steht dadurch NIE im Code oder im Repo.
  * Hoechstens 10 Anfragen pro Sekunde. Wir bleiben mit 0,15 s Abstand darunter.

Alles Geladene landet in unternehmen/sec_cache/. Das schont die SEC und macht
Auswertungen reproduzierbar. Originaldokumente aendern sich nie und bleiben fuer
immer im Cache; Listen (submissions, companyfacts) werden nach einem Tag neu geholt.
"""
from __future__ import annotations

import gzip
import json
import os
import schluessel  # noqa: F401  liest schluessel.env (nur auf deinem Laptop)
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from typing import Callable

CACHE_ORDNER = Path(__file__).parent / "sec_cache"
UMGEBUNGSVARIABLE = "SEC_USER_AGENT"
TICKER_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/{datei}"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
ARCHIV_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accn}/{dokument}"

MIN_ABSTAND = 0.15            # Sekunden zwischen zwei Anfragen (< 10 pro Sekunde)
EIN_TAG = 24 * 3600


class SecFehler(RuntimeError):
    """Etwas mit dem SEC-Zugang ist schiefgelaufen (Text erklaert, was zu tun ist)."""


def user_agent() -> str:
    """Liest den User-Agent aus der Umgebungsvariable und prueft ihn grob."""
    wert = os.environ.get(UMGEBUNGSVARIABLE, "").strip()
    if not wert or "@" not in wert:
        raise SecFehler(
            f"Die Umgebungsvariable {UMGEBUNGSVARIABLE} fehlt oder enthaelt keine Mailadresse.\n"
            "Die SEC verlangt eine Kontaktangabe. In PowerShell (nur fuer dieses Fenster):\n"
            f'    $env:{UMGEBUNGSVARIABLE} = "Argos-Lernprojekt deine.mail@beispiel.de"\n'
            "Dauerhaft (danach neues Fenster oeffnen):\n"
            f'    setx {UMGEBUNGSVARIABLE} "Argos-Lernprojekt deine.mail@beispiel.de"')
    return wert


def cik10(cik) -> str:
    """CIK als zehnstellige Zeichenkette mit fuehrenden Nullen (so will es die API)."""
    return f"{int(cik):010d}"


def _entpacken(daten: bytes, kodierung: str | None) -> bytes:
    if kodierung == "gzip" or daten[:2] == b"\x1f\x8b":
        return gzip.decompress(daten)
    if kodierung == "deflate":
        return zlib.decompress(daten)
    return daten


def _urllib_abruf(url: str, kopf: dict) -> bytes:
    anfrage = urllib.request.Request(url, headers=kopf)
    with urllib.request.urlopen(anfrage, timeout=60) as antwort:
        return _entpacken(antwort.read(), antwort.headers.get("Content-Encoding"))


class SecClient:
    """Holt Daten von der SEC mit Cache, Tempolimit und Wiederholungen.

    abruf: Funktion (url, kopfzeilen) -> bytes. Nur fuer Tests austauschen.
    """

    def __init__(self, cache_ordner: Path | str | None = CACHE_ORDNER,
                 abruf: Callable[[str, dict], bytes] | None = None,
                 max_alter: float = EIN_TAG, versuche: int = 4, pause: float = 1.0):
        self.cache = Path(cache_ordner) if cache_ordner else None
        self.abruf = abruf or _urllib_abruf
        self.max_alter = max_alter
        self.versuche = versuche
        self.pause = pause
        self._letzte_anfrage = 0.0
        self.anfragen = 0                       # zaehlt echte Abrufe (fuer Tests und Neugier)

    # ------------------------------------------------------------------ intern
    def _cache_pfad(self, url: str) -> Path | None:
        if not self.cache:
            return None
        teil = url.split("://", 1)[1].replace("/", "_").replace("?", "_")
        return self.cache / teil

    def _warten(self):
        frei_ab = self._letzte_anfrage + MIN_ABSTAND
        jetzt = time.monotonic()
        if jetzt < frei_ab:
            time.sleep(frei_ab - jetzt)
        self._letzte_anfrage = time.monotonic()

    def hole(self, url: str, unveraenderlich: bool = False, neu_laden: bool = False) -> bytes:
        """Rohdaten einer URL. unveraenderlich=True: Cache gilt fuer immer (Archivdokumente)."""
        pfad = self._cache_pfad(url)
        if pfad and pfad.exists() and not neu_laden:
            alter = time.time() - pfad.stat().st_mtime
            if unveraenderlich or alter < self.max_alter:
                return pfad.read_bytes()
        kopf = {"User-Agent": user_agent(), "Accept-Encoding": "gzip, deflate"}
        letzter_fehler = None
        for versuch in range(self.versuche):
            self._warten()
            try:
                self.anfragen += 1
                daten = self.abruf(url, kopf)
                break
            except urllib.error.HTTPError as fehler:
                letzter_fehler = fehler
                if fehler.code == 404:
                    raise SecFehler(f"Nicht gefunden (404): {url}") from fehler
                if fehler.code == 403:
                    raise SecFehler(
                        "Die SEC lehnt ab (403). Meist fehlt ein gueltiger User-Agent "
                        f"({UMGEBUNGSVARIABLE}) oder es kamen zu viele Anfragen. "
                        "Ein paar Minuten warten und erneut versuchen.") from fehler
                if fehler.code not in (429, 500, 502, 503, 504):
                    raise
            except urllib.error.URLError as fehler:
                letzter_fehler = fehler
            time.sleep(self.pause * 2 ** versuch)      # 1 s, 2 s, 4 s ... warten
        else:
            raise SecFehler(f"SEC nicht erreichbar nach {self.versuche} Versuchen: {url} "
                            f"({letzter_fehler})")
        if pfad:
            pfad.parent.mkdir(parents=True, exist_ok=True)
            pfad.write_bytes(daten)
        return daten

    def hole_json(self, url: str, **kw) -> dict:
        return json.loads(self.hole(url, **kw).decode("utf-8"))

    # --------------------------------------------------------------- oeffentlich
    def ticker_tabelle(self) -> dict[str, dict]:
        """{"AAPL": {"cik": 320193, "name": "Apple Inc."}, ...}"""
        roh = self.hole_json(TICKER_URL)
        return {e["ticker"].upper(): {"cik": int(e["cik_str"]), "name": e["title"]}
                for e in roh.values()}

    def cik_von(self, ticker_oder_cik) -> int:
        """Ticker ('AAPL') oder CIK (320193) -> CIK als Zahl."""
        if isinstance(ticker_oder_cik, int) or str(ticker_oder_cik).isdigit():
            return int(ticker_oder_cik)
        tabelle = self.ticker_tabelle()
        t = str(ticker_oder_cik).upper().replace(".", "-")
        if t not in tabelle:
            raise SecFehler(f"Ticker {ticker_oder_cik!r} ist bei der SEC unbekannt "
                            "(nur US-gelistete Firmen, die bei der SEC melden).")
        return tabelle[t]["cik"]

    def submissions(self, cik, alle_seiten: bool = True) -> dict:
        """Meldungsliste. Die SEC liefert die neuesten ca. 1000 Meldungen direkt, aeltere
        in Zusatzdateien. alle_seiten=True haengt diese an (Spalten bleiben gleich)."""
        haupt = self.hole_json(SUBMISSIONS_URL.format(datei=f"CIK{cik10(cik)}.json"))
        if alle_seiten:
            neu = haupt["filings"]["recent"]
            for datei in haupt["filings"].get("files", []):
                alt = self.hole_json(SUBMISSIONS_URL.format(datei=datei["name"]))
                for spalte, werte in neu.items():
                    werte.extend(alt.get(spalte, [None] * len(alt.get("form", []))))
        return haupt

    def companyfacts(self, cik) -> dict:
        """Alle XBRL-Zahlen einer Firma."""
        return self.hole_json(FACTS_URL.format(cik=cik10(cik)))

    def dokument(self, cik, accession: str, dokument: str) -> bytes:
        """Originaldokument aus dem Archiv. accession mit oder ohne Bindestriche."""
        url = ARCHIV_URL.format(cik=int(cik), accn=accession.replace("-", ""), dokument=dokument)
        return self.hole(url, unveraenderlich=True)
