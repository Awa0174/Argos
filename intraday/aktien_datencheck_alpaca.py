"""Lesende Probe historischer SIP-Aktiendaten für Argos."""
import datetime as dt
import json
import math
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd

from ereignisse import kalender
from intraday.aktien_datencheck_mt5 import AKTIEN, TAGE
from validierung import schreibe_sicher


ZIEL = Path(__file__).resolve().parent / "ergebnisse" / "aktien_datencheck_alpaca.md"
KONTROLLTITEL = ("TWTR", dt.date(2022, 2, 15))
ENDPUNKT = "https://data.alpaca.markets/v2/stocks"


def _rfc3339(zeit):
    return zeit.tz_convert("UTC").isoformat().replace("+00:00", "Z")


def _abruf(kopf, symbol, art, von, bis):
    parameter = dict(start=_rfc3339(von), end=_rfc3339(bis), feed="sip",
                     asof=von.tz_convert(kalender.ZONE).date().isoformat(), limit=1000)
    if art == "bars":
        parameter.update(timeframe="1Min", adjustment="raw")
    gesehen = set()
    while True:
        anfrage = Request(f"{ENDPUNKT}/{symbol}/{art}?{urlencode(parameter)}")
        for name, wert in kopf.items():
            anfrage.add_unredirected_header(name, wert)
        with urlopen(anfrage, timeout=30) as antwort:
            seite = json.load(antwort)
        if art not in seite:
            raise ValueError(f"Alpaca-Antwort für {symbol} enthält kein Feld {art}.")
        yield from seite[art] or ()
        folge = seite.get("next_page_token")
        if not folge:
            return
        if folge in gesehen:
            raise ValueError("Alpaca hat denselben Seitenschlüssel wiederholt.")
        gesehen.add(folge)
        parameter["page_token"] = folge


def _quote_vorhanden(abrufen, symbol, zeit):
    bis = zeit + pd.Timedelta(seconds=30)
    for quote in abrufen(symbol, "quotes", zeit, bis):
        bid, ask = quote.get("bp", 0), quote.get("ap", 0)
        if math.isfinite(bid) and math.isfinite(ask) and 0 < bid <= ask and zeit <= pd.Timestamp(quote["t"]) <= bis:
            return "ja"
    return "nein"


def abdeckung(abrufen, symbol, tag):
    start, ende = kalender.eroeffnung(tag), kalender.schluss(tag)
    raster = pd.date_range(start, ende, freq="min", inclusive="left")
    balken = {pd.Timestamp(bar["t"]): bar["v"]
              for bar in abrufen(symbol, "bars", start, raster[-1])}
    return {
        "balken": sum(zeit in balken for zeit in raster),
        "erwartet": len(raster),
        "volumen": sum(balken.get(zeit, 0) > 0 for zeit in raster[:5]),
        "einstieg": _quote_vorhanden(abrufen, symbol, start + pd.Timedelta(minutes=5)),
        "ausstieg": _quote_vorhanden(abrufen, symbol, ende - pd.Timedelta(minutes=1)),
    }


def pruefen(abrufen):
    text = ["# Alpaca-Datenprobe für US-Aktien", "",
            "Historischer, konsolidierter US-Feed SIP. Alle Sitzungszeiten in New York.", "",
            "| Symbol | Datum | M1-Balken | Erste 5 Minuten mit positivem Stückvolumen | Quote ab 09:35 | Quote ab 15:59 |",
            "|---|---|---:|---:|---|---|"]
    paare = [(symbol, tag) for symbol in AKTIEN[:6] for tag in TAGE] + [KONTROLLTITEL]
    for symbol, tag in paare:
        z = abdeckung(abrufen, symbol, tag)
        text.append(f"| {symbol} | {tag} | {z['balken']}/{z['erwartet']} | {z['volumen']}/5 | "
                    f"{z['einstieg']} | {z['ausstieg']} |")
    return "\n".join(text) + "\n"


def alpaca_kopf():
    import schluessel

    schluessel.laden()
    kopf = {name: os.getenv(name.replace("-", "_"), "").strip()
            for name in ("APCA-API-KEY-ID", "APCA-API-SECRET-KEY")}
    if not all(kopf.values()):
        raise SystemExit("Alpaca-Zugang fehlt. APCA_API_KEY_ID und APCA_API_SECRET_KEY lokal in schluessel.env hinterlegen.")
    return kopf


def main():
    kopf = alpaca_kopf()
    try:
        text = pruefen(lambda *args: _abruf(kopf, *args))
    except HTTPError as fehler:
        raise SystemExit(f"Alpaca-SIP-Abfrage fehlgeschlagen (HTTP {fehler.code}). "
                         "Bei 401/403 Zugang und Datenfreigabe im Alpaca-Dashboard prüfen.") from None
    except (URLError, TimeoutError):
        raise SystemExit("Alpaca-Marktdatenserver war nicht erreichbar.") from None
    ZIEL.parent.mkdir(parents=True, exist_ok=True)
    schreibe_sicher(ZIEL, text)
    print(text, ZIEL)


if __name__ == "__main__":
    main()
