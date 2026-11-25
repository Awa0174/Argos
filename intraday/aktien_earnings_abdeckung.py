"""Prüft Zeitbelege und Marktdatenabdeckung für bekannte Quartalsmeldungen."""
from collections import Counter
import csv
import datetime as dt
from io import StringIO
import json
from pathlib import Path

import pandas as pd

from ereignisse import kalender
from intraday.aktien_earnings import NY, ZIEL as SEC_REGISTER
from intraday.aktien_orb import eroeffnung
from intraday.aktien_orb_daten import lade_tag
from intraday.aktien_orb_quotes import QuoteArchiv
from intraday.aktien_orb_regel import lade_aktienregel
from intraday.aktien_orb_starten import _balken
from validierung import schreibe_sicher


PRESSE = Path(__file__).with_name("earnings_pressebelege.csv")
ZIEL = SEC_REGISTER.with_name("aktien_earnings_abdeckung.csv")
FELDER = ("tag", "ticker", "cusip", "sec_annahme_ny", "sec_index", "dokument", "pressestempel_ny",
          "pressequelle", "morgenbalken", "vortag_quote", "quote_0935", "quote_1559", "marktprobe")


def _lese(pfad):
    with pfad.open(encoding="utf-8", newline="") as datei:
        return list(csv.DictReader(datei))


def kandidaten(sec, presse):
    belege = {}
    for z in presse:
        zeit = dt.datetime.fromisoformat(z["zeit_ny"]).astimezone(NY)
        if zeit.time() >= dt.time(9, 30):
            raise ValueError("Direkter Pressebeleg liegt nicht vor Börseneröffnung.")
        belege[(z["ticker"], zeit.date().isoformat())] = z
    aus = {}
    for zeile in sec:
        key = (zeile["ticker"], zeile["tag_ny"])
        if key not in belege and not (
            zeile["index_geprueft"] == "ja" and zeile["inhalt_indiz"] == "quartalsergebnis_indiz"
            and zeile["berichtsdatum"] == zeile["tag_ny"]
        ):
            continue
        p = belege.get(key, {})
        if key not in aus or zeile["sec_annahme_ny"] < aus[key]["sec_annahme_ny"]:
            aus[key] = dict(tag=key[1], ticker=key[0], cusip=zeile["cusip"],
                            sec_annahme_ny=zeile["sec_annahme_ny"], sec_index=zeile["sec_index"],
                            dokument=zeile["dokument"], pressestempel_ny=p.get("zeit_ny", ""),
                            pressequelle=p.get("quelle", ""))
    if belege.keys() - aus.keys():
        raise ValueError("Mindestens ein Pressebeleg hat keine passende Meldung im SEC-Kandidatenregister.")
    return sorted(aus.values(), key=lambda z: (z["tag"], z["ticker"]))


def pruefe_marktdaten(zeilen, quotes, regel):
    for zeile in zeilen:
        tag = dt.date.fromisoformat(zeile["tag"])
        regel.replay_pruefen(tag, tag)
        if not kalender.ist_handelstag(tag) or kalender.ist_kurzer_tag(tag):
            zeile["marktprobe"] = "keine_regulaere_sitzung"
            continue
        daten, _ = lade_tag(regel, tag)
        cusip = zeile["cusip"]
        roh = daten["balken"][cusip]
        zeile["morgenbalken"] = eroeffnung(_balken(roh), tag) is not None
        oeffnung, schluss = kalender.eroeffnung(tag), kalender.schluss(tag)
        vor = kalender.handelstage(tag - dt.timedelta(days=14), tag)[-2].date()
        fenster = {"quote_0935": (oeffnung + pd.Timedelta(minutes=5), oeffnung + pd.Timedelta(minutes=5, seconds=30)),
                   "quote_1559": (schluss - pd.Timedelta(minutes=1), schluss - pd.Timedelta(seconds=30))}
        if vor >= regel.entwicklung_ab and not kalender.ist_kurzer_tag(vor):
            vor_schluss = kalender.schluss(vor)
            fenster["vortag_quote"] = (vor_schluss - pd.Timedelta(seconds=30), vor_schluss - pd.Timedelta(nanoseconds=1))
        quotes.vorbereiten((cusip, von, bis) for von, bis in fenster.values())
        for name, (von, bis) in fenster.items():
            zeile[name] = not quotes(cusip, von, bis).empty
        zeile["marktprobe"] = ("ja" if all(zeile.get(name) for name in
                                        ("morgenbalken", "quote_0935", "quote_1559", "vortag_quote")) else "luecke")


def main():
    zeilen = kandidaten(_lese(SEC_REGISTER), _lese(PRESSE))
    regel = lade_aktienregel()
    with QuoteArchiv(regel) as quotes:
        pruefe_marktdaten(zeilen, quotes, regel)
    puffer = StringIO(newline="")
    csv_datei = csv.DictWriter(puffer, fieldnames=FELDER, lineterminator="\n")
    csv_datei.writeheader()
    csv_datei.writerows(zeilen)
    schreibe_sicher(ZIEL, puffer.getvalue())
    ergebnis = {}
    for name, teil in (("sec_und_presse", zeilen), ("direkte_pressebelege", [z for z in zeilen if z["pressestempel_ny"]])):
        ergebnis[name] = dict(faelle=len(teil), tage=len({z["tag"] for z in teil}),
                              marktprobe=dict(Counter(z["marktprobe"] for z in teil)),
                              tage_mit_kursabdeckung=len({z["tag"] for z in teil if z["marktprobe"] == "ja"}))
    print(json.dumps(ergebnis, ensure_ascii=False, indent=2))
    print(ZIEL)


if __name__ == "__main__":
    main()
