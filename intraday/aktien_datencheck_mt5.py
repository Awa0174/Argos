"""Prüft die Datenverfügbarkeit einer fest gewählten US-Aktien-Stichprobe."""
import datetime as dt
from pathlib import Path

import pandas as pd

from ereignisse import kalender
from intraday.datencheck_mt5 import zeitgrenzen
from intraday.studie import ticks_tabelle
from validierung import schreibe_sicher


AKTIEN = ("AAPL", "MSFT", "NVDA", "TSLA", "AMD", "PLTR",
          "TWTR", "ATVI", "SIVB", "FRC", "SAVE", "BBBY")
# Vergleichbare, reguläre Sitzungen, nur für den Datencheck.
TAGE = tuple(dt.date(jahr, 2, 15) for jahr in (2022, 2023, 2024))
ZIEL = Path(__file__).resolve().parent / "ergebnisse" / "aktien_datencheck_mt5.md"


def _quote_vorhanden(mt5, symbol, zeit):
    bis = zeit + pd.Timedelta(seconds=30)
    roh = mt5.copy_ticks_range(symbol, zeit.to_pydatetime(), bis.to_pydatetime(), mt5.COPY_TICKS_INFO)
    if roh is None:
        return "Abruffehler"
    ticks = ticks_tabelle(roh).loc[zeit:bis]
    gueltig = ticks.bid.gt(0) & ticks.ask.ge(ticks.bid)
    return "ja" if gueltig.any() else "nein"


def pruefen(mt5):
    symbole = mt5.symbols_get()
    if symbole is None:
        raise RuntimeError(f"MT5-Symbolliste nicht lesbar, Fehlercode {mt5.last_error()[0]}.")
    sichtbar = {eintrag.name for eintrag in symbole}
    text = ["# MT5-Datenprobe für US-Aktien", "",
            "Fest ausgewählte Stichprobe zur Quellenprüfung. Zeiten in New York.",
            "Positives real_volume zeigt, dass das Feld befüllt ist. Die Herkunft und Marktabdeckung "
            "des Volumens sind separat zu belegen.", "",
            "| Symbol | Datum | M1-Balken in der Sitzung | Positives real_volume in ersten 5 Minuten | "
            "Quote ab 09:35 | Quote ab 15:59 |",
            "|---|---|---:|---:|---|---|"]
    grenzen = []
    for symbol in AKTIEN:
        if symbol not in sichtbar or not mt5.symbol_select(symbol, True):
            text.append(f"| {symbol} | — | — | — | — | — |")
            grenzen.append(f"- {symbol} · Kürzel im Terminal nicht auswählbar")
            continue
        rahmen = zeitgrenzen(mt5, symbol, namen=("M1", "M5"))
        for name, werte in rahmen.items():
            stand = (f"{werte[0]} bis {werte[1]}, {werte[2]} Balken" if werte else "keine sichtbaren Balken")
            grenzen.append(f"- {symbol} {name} · {stand}")
        for tag in TAGE:
            start = kalender.eroeffnung(tag).tz_convert("UTC")
            ende = kalender.schluss(tag).tz_convert("UTC")
            roh = mt5.copy_rates_range(symbol, mt5.TIMEFRAME_M1, start.to_pydatetime(),
                                       (ende - pd.Timedelta(seconds=1)).to_pydatetime())
            balken = pd.DataFrame(roh)
            anzahl = stueckvolumen = "Abruffehler" if roh is None else "0"
            if not balken.empty:
                zeit = pd.to_datetime(balken.time, unit="s", utc=True)
                anzahl = str(zeit[zeit.ge(start) & zeit.lt(ende)].nunique())
                if "real_volume" in balken:
                    frueh = zeit.ge(start) & zeit.lt(start + pd.Timedelta(minutes=5))
                    stueckvolumen = str(zeit[frueh & balken.real_volume.gt(0)].nunique())
                else:
                    stueckvolumen = "Feld fehlt"
            kauf = _quote_vorhanden(mt5, symbol, start + pd.Timedelta(minutes=5))
            verkauf = _quote_vorhanden(mt5, symbol, ende - pd.Timedelta(minutes=1))
            text.append(f"| {symbol} | {tag} | {anzahl} | {stueckvolumen} | {kauf} | {verkauf} |")
    return "\n".join(text + ["", "## Sichtbare Zeitgrenzen", *grenzen, ""])


def main():
    import MetaTrader5 as mt5

    if not mt5.initialize():
        raise SystemExit(f"MT5-Verbindung fehlgeschlagen, Fehlercode {mt5.last_error()[0]}.")
    try:
        text = pruefen(mt5)
    finally:
        mt5.shutdown()
    ZIEL.parent.mkdir(parents=True, exist_ok=True)
    schreibe_sicher(ZIEL, text)
    print(text)
    print(ZIEL)


if __name__ == "__main__":
    main()
