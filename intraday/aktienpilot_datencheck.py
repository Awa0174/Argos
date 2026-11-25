"""Datenprobe für die 24 größten US-Stammaktien im SPY-Bestand vom September 2021."""
import csv
import datetime as dt
from io import StringIO
from pathlib import Path
from urllib.error import HTTPError

from intraday.aktien_datencheck_alpaca import _abruf, abdeckung, alpaca_kopf
from intraday.aktienuniversum_sec import STICHTAGE, positionen
from unternehmen.edgar import ARCHIV_URL, SecClient
from validierung import schreibe_sicher


ORDNER = Path(__file__).resolve().parent / "ergebnisse"
GROESSE = 24
# CUSIP-Abgleich über OpenFIGI. Historische Sonderfälle und Anbieterformat
# werden separat behandelt. Der Schlüssel bleibt die ursprüngliche CUSIP.
KUERZEL = {
    "037833100": "AAPL", "594918104": "MSFT", "023135106": "AMZN", "30303M102": "META",
    "02079K305": "GOOGL", "02079K107": "GOOG", "88160R101": "TSLA", "67066G104": "NVDA",
    "084670702": "BRK.B", "46625H100": "JPM", "478160104": "JNJ", "92826C839": "V",
    "91324P102": "UNH", "437076102": "HD", "742718109": "PG", "060505104": "BAC",
    "254687106": "DIS", "70450Y103": "PYPL", "57636Q104": "MA", "00724F101": "ADBE",
    "64110L106": "NFLX", "79466L302": "CRM", "20030N101": "CMCSA", "30231G102": "XOM",
}
META_WECHSEL = dt.date(2022, 6, 9)
KONTROLLEN = (
    ("TWTR", "2022-02-15", True), ("TWTR", "2023-02-15", False),
    ("SIVB", "2023-02-15", True), ("SIVB", "2023-05-15", False),
    ("FRC", "2023-02-15", True), ("FRC", "2023-05-15", False),
)


def ticker(cusip, tag):
    if cusip == "30303M102" and tag < META_WECHSEL:
        return "FB"
    return KUERZEL[cusip]


def pilotliste(client):
    stichtag, bestand, bekannt, meldung = STICHTAGE[0]
    url = ARCHIV_URL.format(cik=884394, accn=meldung.replace("-", ""), dokument="primary_doc.xml")
    roh = client.hole(url, unveraenderlich=True)
    liste = positionen(roh, stichtag, bestand, bekannt, meldung, groesste=GROESSE)
    if len(liste) != GROESSE or {z["cusip"] for z in liste} != KUERZEL.keys():
        raise ValueError("Die nach Bestandswert gerankte Pilotliste passt nicht zu den geprüften CUSIPs.")
    return liste


def pruefen(abrufen, liste):
    sammlung = []
    for stichtag, *_ in STICHTAGE:
        tag = dt.date.fromisoformat(stichtag)
        for rang, z in enumerate(liste, 1):
            symbol = ticker(z["cusip"], tag)
            sammlung.append(dict(gruppe="Pilot", stichtag=stichtag, ticker=symbol, rang=rang,
                                  name=z["name"], cusip=z["cusip"], fehler="",
                                  **abdeckung(abrufen, symbol, tag)))
    for symbol, stichtag, erwartet in KONTROLLEN:
        zeile = dict(gruppe="Kontrolle", stichtag=stichtag, ticker=symbol, rang="", name="", cusip="",
                     fehler="", boersenhandel_erwartet=erwartet)
        try:
            zeile.update(abdeckung(abrufen, symbol, dt.date.fromisoformat(stichtag)))
        except HTTPError as fehler:
            if fehler.code != 404:
                raise
            zeile["fehler"] = "HTTP 404"
        sammlung.append(zeile)
    return sammlung


def main():
    liste = pilotliste(SecClient())
    kopf = alpaca_kopf()
    zeilen = pruefen(lambda *args: _abruf(kopf, *args), liste)
    puffer = StringIO(newline="")
    felder = ("gruppe", "stichtag", "ticker", "rang", "name", "cusip", "fehler", "boersenhandel_erwartet",
              "balken", "erwartet", "volumen", "einstieg", "ausstieg")
    ausgabe = csv.DictWriter(puffer, fieldnames=felder, lineterminator="\n")
    ausgabe.writeheader()
    ausgabe.writerows(zeilen)
    ORDNER.mkdir(parents=True, exist_ok=True)
    pfad = ORDNER / "aktienpilot_alpaca.csv"
    schreibe_sicher(pfad, puffer.getvalue())
    for stichtag, *_ in STICHTAGE:
        proben = [z for z in zeilen if z["gruppe"] == "Pilot" and z["stichtag"] == stichtag]
        voll = sum(z["balken"] == z["erwartet"] and z["volumen"] == 5
                   and z["einstieg"] == z["ausstieg"] == "ja" for z in proben)
        print(f"{stichtag}: {voll}/{len(proben)} vollständige Pilotfälle.")
    print(pfad)


if __name__ == "__main__":
    main()
