"""Erzeugt die Kandidatenlisten der historischen SPY-Bestandsprobe."""
import csv
from decimal import Decimal
from hashlib import sha256
from io import StringIO
from pathlib import Path
import xml.etree.ElementTree as ET

from unternehmen.edgar import ARCHIV_URL, SecClient
from validierung import schreibe_sicher


# Jeweils die jüngste der damals schon öffentlichen regulären N-PORT-Meldungen.
STICHTAGE = (
    ("2022-02-15", "2021-09-30", "2021-11-26", "0001752724-21-258706"),
    ("2023-02-15", "2022-09-30", "2022-11-28", "0001752724-22-271183"),
    ("2024-02-15", "2023-09-30", "2023-11-28", "0001752724-23-267659"),
)
ZIEL = Path(__file__).resolve().parent / "ergebnisse" / "aktienuniversum_sec.csv"
FELDER = ("stichtag", "bestand_vom", "veroeffentlicht", "name", "wertpapier", "cusip", "isin",
          "ticker_gemeldet", "meldung", "quell_sha256")


def positionen(roh, stichtag, bestand, veroeffentlicht, meldung, *, groesste=None):
    if not bestand <= veroeffentlicht < stichtag:
        raise ValueError("Bestandsmeldung muss vor dem Stichtag veröffentlicht worden sein.")
    root = ET.fromstring(roh)
    if root.findtext(".//{*}repPdDate") != bestand:
        raise ValueError(f"Abweichender Berichtsstand in {meldung}.")
    abdruck = sha256(roh).hexdigest()
    positionen_us = [pos for pos in root.findall(".//{*}invstOrSec")
                     if pos.findtext("{*}assetCat") == "EC" and pos.findtext("{*}invCountry") == "US"]
    if groesste is not None:
        positionen_us = sorted(positionen_us, key=lambda pos: (-Decimal(pos.findtext("{*}valUSD")),
                                                               pos.findtext("{*}cusip")))[:groesste]
    zeilen = []
    for pos in positionen_us:
        isin = pos.find("{*}identifiers/{*}isin")
        ticker = pos.find("{*}identifiers/{*}ticker")
        zeilen.append(dict(stichtag=stichtag, bestand_vom=bestand, veroeffentlicht=veroeffentlicht,
                           name=pos.findtext("{*}name"), wertpapier=pos.findtext("{*}title"),
                           cusip=pos.findtext("{*}cusip"), isin=isin.get("value") if isin is not None else "",
                           ticker_gemeldet=ticker.get("value") if ticker is not None else "",
                           meldung=meldung, quell_sha256=abdruck))
    if not zeilen or any(not z["cusip"] or z["cusip"] == "000000000" for z in zeilen):
        raise ValueError(f"Leere Kandidatenliste oder fehlende CUSIP in {meldung}.")
    return zeilen


def main():
    client = SecClient()
    puffer = StringIO(newline="")
    csv_datei = csv.DictWriter(puffer, fieldnames=FELDER, lineterminator="\n")
    csv_datei.writeheader()
    for stichtag, bestand, veroeffentlicht, meldung in STICHTAGE:
        url = ARCHIV_URL.format(cik=884394, accn=meldung.replace("-", ""), dokument="primary_doc.xml")
        roh = client.hole(url, unveraenderlich=True)
        zeilen = positionen(roh, stichtag, bestand, veroeffentlicht, meldung)
        csv_datei.writerows(zeilen)
        print(f"{stichtag}: {len(zeilen)} Positionen, {len({z['cusip'] for z in zeilen})} verschiedene CUSIPs, "
              f"{sum(bool(z['ticker_gemeldet']) for z in zeilen)} gemeldete Kürzel")
    ZIEL.parent.mkdir(parents=True, exist_ok=True)
    schreibe_sicher(ZIEL, puffer.getvalue())
    print(ZIEL)


if __name__ == "__main__":
    main()
