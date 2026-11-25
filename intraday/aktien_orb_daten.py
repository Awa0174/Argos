"""Archiviere die registrierten Entwicklungsdaten der 24 Aktien bis 11:00 New Yorker Zeit."""
import argparse
import datetime as dt
import json
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd

from echtdaten import archiv
from ereignisse import kalender
from intraday.aktien_datencheck_alpaca import alpaca_kopf
from intraday.aktienpilot_datencheck import pilotliste, ticker
from lauf_sperre import exklusiver_lauf
from unternehmen.edgar import SecClient


QUELLE = "alpaca_sip"
ENDPUNKT = "https://data.alpaca.markets/v2/stocks/bars"
NAMENSPRAEFIX = "aktien_orb_morgen_"
LETZTER_BALKEN = pd.Timedelta(minutes=89)


def _zeitfenster(tag):
    start = kalender.eroeffnung(tag).tz_convert("UTC")
    return start, start + LETZTER_BALKEN


def _anfrage(kopf):
    """Liefert einen gedrosselten JSON-Abruf. Behält Schlüssel nur am Originalziel."""
    fruehestens = 0.0

    def hole(parameter):
        nonlocal fruehestens
        anfrage = Request(f"{ENDPUNKT}?{urlencode(parameter)}")
        for name, wert in kopf.items():
            anfrage.add_unredirected_header(name, wert)
        for versuch in range(3):
            sleep(max(0, fruehestens - monotonic()))
            fruehestens = monotonic() + 0.35
            try:
                with urlopen(anfrage, timeout=30) as antwort:
                    return json.load(antwort)
            except HTTPError as fehler:
                if fehler.code not in {429, 500, 502, 503, 504} or versuch == 2:
                    raise
                warte = fehler.headers.get("Retry-After", "").strip() if fehler.headers else ""
                sekunden = min(60, int(warte)) if warte.isdecimal() else (60 if fehler.code == 429 else 2)
                fruehestens = monotonic() + sekunden

    return hole


def _tag_balken(tag, symbole, hole):
    """Behält nur exakt passende Minuten im abgefragten SIP-Fenster."""
    start, ende = _zeitfenster(tag)
    nach_ticker = {symbol: cusip for cusip, symbol in symbole.items()}
    if len(nach_ticker) != len(symbole):
        raise ValueError("Die Pilotliste enthält ein mehrfach zugeordnetes Börsenkürzel.")
    parameter = dict(symbols=",".join(sorted(nach_ticker)), timeframe="1Min", feed="sip",
                     adjustment="raw", asof=tag.isoformat(), limit=10000,
                     start=start.isoformat(), end=ende.isoformat())
    balken = {cusip: {} for cusip in symbole}
    tokens = set()
    while True:
        seite = hole(parameter)
        if "bars" not in seite or (seite["bars"] is not None and not isinstance(seite["bars"], dict)):
            raise ValueError(f"Unerwartete Alpaca-Balkenantwort für {tag}.")
        for symbol, zeilen in (seite["bars"] or {}).items():
            if symbol not in nach_ticker:
                raise ValueError(f"Alpaca hat ein unerwartetes Börsenkürzel für {tag} geliefert.")
            auswahl = balken[nach_ticker[symbol]]
            for zeile in zeilen:
                zeit = pd.Timestamp(zeile["t"])
                if zeit.tzinfo is None or not start <= zeit <= ende or zeit != zeit.floor("min"):
                    raise ValueError(f"Alpaca-Balken außerhalb des registrierten Fensters für {tag}.")
                if zeit in auswahl and auswahl[zeit] != zeile:
                    raise ValueError(f"Widersprüchliche Alpaca-Balken für {symbol} am {tag}.")
                auswahl[zeit] = zeile
        token = seite.get("next_page_token")
        if not token:
            break
        if token in tokens:
            raise ValueError(f"Alpaca hat denselben Seitenschlüssel für {tag} wiederholt.")
        tokens.add(token)
        parameter["page_token"] = token
    return dict(stichtag=tag.isoformat(), feed="sip", timeframe="1Min", adjustment="raw",
                start=start.isoformat(), end=ende.isoformat(), symbole=symbole,
                balken={cusip: [werte[zeit] for zeit in sorted(werte)]
                        for cusip, werte in balken.items()})


def lade_tag(regel, tag, *, ordner=None):
    """Lese einen archivierten Entwicklungs- oder Vorlauftag samt Prüfsummenvalidierung."""
    regel.daten_pruefen(tag, tag)
    eintrag = archiv.stand_bis(QUELLE, NAMENSPRAEFIX + tag.isoformat(), ordner=ordner)
    if eintrag is None:
        raise FileNotFoundError(f"Keine archivierten ORB-Minutenbalken für {tag}.")
    daten = json.loads(archiv.lesen(eintrag, ordner=ordner))
    if daten.get("stichtag") != tag.isoformat():
        raise ValueError(f"Der abgelegte Alpaca-Abruf gehört nicht zum erwarteten Datum {tag}.")
    return daten, eintrag


def archivieren(regel, von, bis, *, ordner=None, hole=None, liste=None):
    """Ergänze die fehlenden regulären Sitzungen. Bei Abbruch bleiben abgeschlossene Tage erhalten."""
    regel.daten_pruefen(von, bis)
    tage = [tag.date() for tag in kalender.handelstage(von, bis) if not kalender.ist_kurzer_tag(tag)]
    if not tage:
        return 0, 0
    ordner = Path(ordner) if ordner is not None else archiv.ORDNER
    ordner.mkdir(parents=True, exist_ok=True)
    with exklusiver_lauf(ordner / "alpaca_aktien_orb.lock"):
        archivnamen = {eintrag["name"] for eintrag in archiv.eintraege(ordner) if eintrag["quelle"] == QUELLE}
        neu = [tag for tag in tage if NAMENSPRAEFIX + tag.isoformat() not in archivnamen]
        if neu:
            if hole is None:
                hole = _anfrage(alpaca_kopf())
            if liste is None:
                liste = pilotliste(SecClient())
            for tag in neu:
                symbole = {aktie["cusip"]: ticker(aktie["cusip"], tag) for aktie in liste}
                daten = _tag_balken(tag, symbole, hole)
                roh = json.dumps(daten, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
                archiv.ablegen(QUELLE, NAMENSPRAEFIX + tag.isoformat(), roh, "json", adresse=ENDPUNKT,
                               hinweis="SIP, 1Min raw, 09:30–10:59 New York", ordner=ordner)
    return len(neu), len(tage) - len(neu)


def main():
    from intraday.aktien_orb_regel import lade_aktienregel

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--von", required=True, type=dt.date.fromisoformat, metavar="JJJJ-MM-TT")
    parser.add_argument("--bis", required=True, type=dt.date.fromisoformat, metavar="JJJJ-MM-TT")
    args = parser.parse_args()
    try:
        neu, vorhanden = archivieren(lade_aktienregel(), args.von, args.bis)
    except HTTPError as fehler:
        raise SystemExit(f"Alpaca-SIP-Abruf fehlgeschlagen (HTTP {fehler.code}).") from None
    except (URLError, TimeoutError):
        raise SystemExit("Alpaca-Marktdatenserver war nicht erreichbar.") from None
    except (KeyError, ValueError) as fehler:
        raise SystemExit(str(fehler)) from None
    print(f"ORB-Minutenbalken: {neu} reguläre Sitzungen archiviert, {vorhanden} bereits im Archiv.")


if __name__ == "__main__":
    main()
