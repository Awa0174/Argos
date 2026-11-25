"""Lesender und fortsetzbarer Alpaca-SIP-Abruf für registrierte ORB-Quote-Fenster."""
from dataclasses import dataclass
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
import json
from math import isfinite
from pathlib import Path
import sqlite3
from time import monotonic, sleep
from urllib.parse import urlencode

import pandas as pd

from echtdaten import archiv
from ereignisse import kalender
from intraday.aktien_datencheck_alpaca import alpaca_kopf
from intraday.aktienpilot_datencheck import KUERZEL, ticker


HOST = "data.alpaca.markets"
ENDPUNKT = "/v2/stocks/quotes"
STANDARDPFAD = archiv.ORDNER / "alpaca_sip" / "aktien_orb_quotes.sqlite3"
ARCHIVVERSION = 1


class QuoteAbrufFehler(RuntimeError):
    """Eine HTTP-Antwort war nicht als historisches Quote-Fenster verwendbar."""


def _utc_text(zeit):
    return zeit.isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class _Fenster:
    cusip: str
    symbol: str
    tag: str
    von: pd.Timestamp
    bis: pd.Timestamp

    @property
    def schluessel(self):
        return f"{self.cusip}/{_utc_text(self.von)}/{_utc_text(self.bis)}"

    def metadaten(self):
        return {"version": ARCHIVVERSION, "quelle": f"https://{HOST}{ENDPUNKT}", "feed": "sip",
                "cusip": self.cusip, "ticker": self.symbol, "tag": self.tag,
                "von": _utc_text(self.von), "bis": _utc_text(self.bis)}


class _AlpacaTransport:
    """Verwendet eine TLS-Verbindung wieder und begrenzt die Rate auf unter 200 Abrufe/min."""

    def __init__(self, mindestabstand_s):
        self.kopf = {**alpaca_kopf(), "Accept": "application/json"}
        self.verbindung = None
        self.naechster_abruf = 0.0
        self.mindestabstand_s = mindestabstand_s

    def close(self):
        if self.verbindung is not None:
            self.verbindung.close()
            self.verbindung = None

    def __call__(self, parameter):
        pfad = f"{ENDPUNKT}?{urlencode(parameter)}"
        for versuch in range(3):
            sleep(max(0, self.naechster_abruf - monotonic()))
            self.naechster_abruf = monotonic() + self.mindestabstand_s
            if self.verbindung is None:
                self.verbindung = HTTPSConnection(HOST, timeout=30)
            try:
                self.verbindung.request("GET", pfad, headers=self.kopf)
                antwort = self.verbindung.getresponse()
                status = antwort.status
                retry_after = (antwort.getheader("Retry-After") or "").strip()
                body = antwort.read()
            except (HTTPException, OSError) as fehler:
                self.close()
                if versuch == 2:
                    raise QuoteAbrufFehler("Alpaca-SIP-Verbindung war nach drei Versuchen nicht erreichbar.") from fehler
                self.naechster_abruf = monotonic() + 2 ** versuch
                continue
            if status == 200:
                try:
                    return json.loads(body)
                except ValueError:
                    raise QuoteAbrufFehler("Alpaca-SIP hat kein gültiges JSON geliefert.") from None
            if status not in {429, 500, 502, 503, 504} or versuch == 2:
                raise QuoteAbrufFehler(f"Alpaca-SIP-Quote-Abruf fehlgeschlagen (HTTP {status}).")
            wartezeit = int(retry_after) if retry_after.isdecimal() else (60 if status == 429 else 2 ** versuch)
            if wartezeit > 60:
                raise QuoteAbrufFehler(f"Alpaca verlangt eine Pause von {wartezeit} Sekunden (HTTP {status}).")
            self.naechster_abruf = monotonic() + wartezeit


def _quote_zeit(quote, fenster):
    try:
        zeit = pd.Timestamp(quote["t"])
    except (KeyError, TypeError, ValueError):
        raise QuoteAbrufFehler(f"Alpaca-Quote ohne gültigen Zeitstempel für {fenster.symbol}.") from None
    if pd.isna(zeit) or zeit.tzinfo is None or not fenster.von <= zeit <= fenster.bis:
        raise QuoteAbrufFehler(f"Alpaca-Quote außerhalb des angefragten Fensters für {fenster.symbol}.")
    return zeit


def _brauchbar(quote):
    bid, ask = quote.get("bp"), quote.get("ap")
    return (type(bid) in (float, int) and type(ask) in (float, int)
            and isfinite(bid) and isfinite(ask) and 0 < bid <= ask)


def _holen(fenster, transport):
    """Behält pro Titel den ersten gültigen Quote am Start und den ersten danach."""
    erstes = fenster[0]
    je_symbol = {zeile.symbol: zeile for zeile in fenster}
    if len(je_symbol) != len(fenster):
        raise ValueError("Ein Börsenkürzel ist mehreren CUSIPs im selben Quote-Fenster zugeordnet.")
    parameter = {"symbols": ",".join(sorted(je_symbol)), "start": _utc_text(erstes.von),
                 "end": _utc_text(erstes.bis), "asof": erstes.tag, "feed": "sip", "sort": "asc",
                 "limit": 100 if len(fenster) == 1 else 10000}
    treffer = {symbol: [] for symbol in je_symbol}
    letzte_zeit = {}
    fertig = set()
    tokens = set()
    while True:
        seite = transport(parameter)
        if not isinstance(seite, dict) or "quotes" not in seite:
            raise QuoteAbrufFehler("Alpaca-SIP-Antwort enthält keine Quote-Ergebnisse.")
        quotes = seite["quotes"]
        if quotes is None:
            quotes = {}
        if not isinstance(quotes, dict) or quotes.keys() - je_symbol.keys():
            raise QuoteAbrufFehler("Alpaca-SIP-Antwort enthält ein unerwartetes Börsenkürzel.")
        for symbol, zeilen in quotes.items():
            aktuelles = je_symbol[symbol]
            if not isinstance(zeilen, list):
                raise QuoteAbrufFehler(f"Alpaca-SIP-Quotes für {symbol} sind keine Liste.")
            for quote in zeilen:
                zeit = _quote_zeit(quote, aktuelles)
                if symbol in letzte_zeit and zeit < letzte_zeit[symbol]:
                    raise QuoteAbrufFehler(f"Alpaca-SIP-Quotes für {symbol} sind zeitlich unsortiert.")
                letzte_zeit[symbol] = zeit
                if symbol in fertig or not _brauchbar(quote):
                    continue
                if zeit > aktuelles.von:
                    treffer[symbol].append(quote)
                    fertig.add(symbol)
                elif not treffer[symbol]:
                    treffer[symbol].append(quote)
        token = seite.get("next_page_token")
        if len(fertig) == len(fenster) or not token:
            return {zeile: treffer[zeile.symbol] for zeile in fenster}
        if not isinstance(token, str) or token in tokens:
            raise QuoteAbrufFehler("Alpaca-SIP hat einen ungültigen oder wiederholten Seitenschlüssel geliefert.")
        tokens.add(token)
        parameter["page_token"] = token


class QuoteArchiv:
    """Liefert UTC-Quotes unter (CUSIP, von, bis), mit einem geprüften Cache je Fenster.

    Die Strategie braucht genau den ersten gültigen Quote am Start (inklusiver
    Ausstieg) oder danach (strikter Einstieg). Das Archiv hält höchstens beide
    Rohquotes fest. Ein erfolgreich leerer Abruf ist von einem API-Fehler getrennt.
    """

    def __init__(self, regel, *, pfad=None, transport=None, nur_archiv=False, mindestabstand_s=0.35):
        self.regel = regel
        self.pfad = Path(pfad) if pfad is not None else STANDARDPFAD
        self.transport = transport
        self.nur_archiv = nur_archiv
        self.mindestabstand_s = max(0.35, mindestabstand_s)
        self.abdruecke = {}
        self._datenbank = None
        self._eigener_transport = None

    def __enter__(self):
        return self

    def __exit__(self, *ausnahme):
        self.close()

    def close(self):
        if self._datenbank is not None:
            self._datenbank.close()
            self._datenbank = None
        if self._eigener_transport is not None:
            self._eigener_transport.close()
            self._eigener_transport = None

    def _fenster(self, cusip, von, bis):
        von, bis = pd.Timestamp(von), pd.Timestamp(bis)
        if pd.isna(von) or pd.isna(bis) or von.tzinfo is None or bis.tzinfo is None:
            raise ValueError("Quote-Fenster brauchen zwei Zeitstempel mit Zeitzone.")
        tag = von.tz_convert(kalender.ZONE).date()
        letzter = bis.tz_convert(kalender.ZONE).date()
        self.regel.replay_pruefen(tag, letzter)
        if tag != letzter or not pd.Timedelta(0) <= bis - von <= pd.Timedelta(seconds=30):
            raise ValueError("Ein Quote-Fenster muss in einer Sitzung liegen und darf höchstens 30 Sekunden umfassen.")
        if not kalender.ist_handelstag(tag) or kalender.ist_kurzer_tag(tag):
            raise ValueError("Quote-Fenster sind nur in regulären Handelssitzungen erlaubt.")
        if not kalender.eroeffnung(tag) <= von <= bis < kalender.schluss(tag):
            raise ValueError("Quote-Fenster muss innerhalb der registrierten Handelssitzung liegen.")
        if cusip not in KUERZEL:
            raise ValueError(f"CUSIP gehört nicht zur registrierten Pilotgruppe: {cusip}.")
        return _Fenster(cusip, ticker(cusip, tag), tag.isoformat(), von.tz_convert("UTC"), bis.tz_convert("UTC"))

    def _db(self):
        if self._datenbank is None:
            if self.nur_archiv:
                if not self.pfad.is_file():
                    raise FileNotFoundError("Kein lokales Aktien-Quote-Archiv verfügbar.")
                self._datenbank = sqlite3.connect(self.pfad.resolve().as_uri() + "?mode=ro", uri=True)
            else:
                self.pfad.parent.mkdir(parents=True, exist_ok=True)
                self._datenbank = sqlite3.connect(self.pfad, timeout=30)
                with self._datenbank:
                    self._datenbank.execute("CREATE TABLE IF NOT EXISTS fenster "
                                            "(schluessel TEXT PRIMARY KEY, roh BLOB NOT NULL, sha256 TEXT NOT NULL)")
        return self._datenbank

    def _lesen(self, fenster):
        zeile = self._db().execute("SELECT roh, sha256 FROM fenster WHERE schluessel = ?",
                                   (fenster.schluessel,)).fetchone()
        if zeile is None:
            return None
        roh, abdruck = zeile
        if sha256(roh).hexdigest() != abdruck:
            raise ValueError(f"Quote-Archiv-Prüfsumme weicht ab für {fenster.schluessel}.")
        daten = json.loads(roh)
        if daten["fenster"] != fenster.metadaten():
            raise ValueError(f"Quote-Archiv-Metadaten weichen ab für {fenster.schluessel}.")
        for quote in daten["quotes"]:
            _quote_zeit(quote, fenster)
            if not _brauchbar(quote):
                raise ValueError(f"Quote-Archiv enthält unbrauchbare Daten für {fenster.schluessel}.")
        self.abdruecke[fenster.schluessel] = abdruck
        return daten["quotes"]

    def _fehlt(self, fensterliste):
        if self.nur_archiv:
            raise FileNotFoundError(f"Quote-Fenster fehlt im Archiv: {fensterliste[0].schluessel}.")
        transport = self.transport
        if transport is None:
            if self._eigener_transport is None:
                self._eigener_transport = _AlpacaTransport(self.mindestabstand_s)
            transport = self._eigener_transport
        rohdaten = _holen(fensterliste, transport)
        mit_abdruck = []
        for fenster, quotes in rohdaten.items():
            roh = json.dumps({"fenster": fenster.metadaten(), "quotes": quotes}, sort_keys=True,
                             ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
            mit_abdruck.append((fenster.schluessel, roh, sha256(roh).hexdigest()))
        db = self._db()
        with db:
            db.executemany("INSERT OR IGNORE INTO fenster(schluessel, roh, sha256) VALUES (?, ?, ?)", mit_abdruck)

    def vorbereiten(self, anfragen):
        """Neue Fenster einmal laden; gleiche Zeiten (etwa Ausstiege) in einem Abruf bündeln."""
        fensterliste = list(dict.fromkeys(self._fenster(*anfrage) for anfrage in anfragen))
        gruppen = {}
        for fenster in fensterliste:
            if self._lesen(fenster) is None:
                gruppen.setdefault((fenster.von, fenster.bis), []).append(fenster)
        for gruppe in gruppen.values():
            self._fehlt(gruppe)

    def __call__(self, cusip, von, bis):
        fenster = self._fenster(cusip, von, bis)
        quotes = self._lesen(fenster)
        if quotes is None:
            self._fehlt([fenster])
            quotes = self._lesen(fenster)
        zeit = pd.DatetimeIndex(pd.to_datetime([z["t"] for z in quotes], utc=True, format="mixed"), name="zeit_utc")
        return pd.DataFrame({"bid": [float(z["bp"]) for z in quotes], "ask": [float(z["ap"]) for z in quotes]},
                            index=zeit).sort_index(kind="stable")
