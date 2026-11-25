"""Pilotstudie: erstgemeldete Kundeninvestitionen und kuenftiger Zuliefererumsatz."""
import argparse
import json
from pathlib import Path

import pandas as pd

from echtdaten import archiv
from unternehmen import edgar, fundamentaldaten as fd

PAARE = (
    ("Halbleiter", "AAPL", "QRVO", "https://www.sec.gov/Archives/edgar/data/1604778/000160477818000023/qorvo2018033110-k.htm"),
    ("Autozulieferer", "GM", "AXL", "https://www.sec.gov/Archives/edgar/data/1062231/000106223119000013/axl201810-k.htm"),
    ("Luftfahrt", "BA", "SPR", "https://www.sec.gov/Archives/edgar/data/1364885/000162828019001118/spr-20181231x10k.htm"),
)
CIK = {"AAPL": 320193, "QRVO": 1604778, "GM": 1467858, "AXL": 1062231, "BA": 12927, "SPR": 1364885}
START = pd.Timestamp("2019-04-01")
GRENZE = pd.Timestamp("2022-07-05")


def wachstum(q):
    """Nur Vorjahresquartale gleicher Dauer, deren Erstwert bereits vorlag."""
    zeilen = []
    for ende, aktuell in q.sort_index().iterrows():
        vorher = q[(abs((q.index - (ende - pd.DateOffset(years=1))).days) <= 8)
                   & (q.verfuegbar_ab <= aktuell.verfuegbar_ab)]
        if len(vorher) != 1 or vorher.iloc[0].wert <= 0:
            continue
        zeilen.append(dict(ende=ende, start=aktuell.start, bekannt=aktuell.verfuegbar_ab,
                           wachstum=aktuell.wert / vorher.iloc[0].wert - 1, accession=aktuell.accession))
    return pd.DataFrame(zeilen, columns=["ende", "start", "bekannt", "wachstum", "accession"])


def paar_auswerten(investitionen, umsatz):
    ergebnisse = []
    umsatz = umsatz.sort_values("start")
    belegt = set()
    for k in investitionen.sort_values("bekannt").itertuples():
        if not START <= k.bekannt < GRENZE or (k.bekannt - k.ende).days > 120:
            continue
        ziel = umsatz[(umsatz.start > k.bekannt) & (umsatz.start <= k.bekannt + pd.Timedelta(days=100))
                      & (umsatz.bekannt < GRENZE)]
        if ziel.empty:
            continue
        z = ziel.iloc[0]
        if z.ende in belegt:
            continue
        belegt.add(z.ende)
        ergebnisse.append(dict(signal_am=str(k.bekannt.date()), kundenmeldung=k.accession,
                               capex_yoy=k.wachstum, kuerzung=bool(k.wachstum <= -0.10),
                               zielquartal=str(z.ende.date()), umsatz_yoy=float(z.wachstum),
                               ziel_bekannt=str(z.bekannt.date()), zulieferermeldung=z.accession))
    return ergebnisse


def lade(ticker, kennzahl, client):
    name = ticker + "_companyfacts"
    eintrag = archiv.stand_bis("sec", name)
    if eintrag is None and client is not None:
        url = edgar.FACTS_URL.format(cik=edgar.cik10(CIK[ticker]))
        roh = client.hole(url)
        if int(json.loads(roh)["cik"]) != CIK[ticker]:
            raise ValueError("Abweichende Unternehmenskennung")
        archiv.ablegen("sec", name, roh, "json", adresse=url)
        eintrag = archiv.stand_bis("sec", name)
    if eintrag is None:
        raise FileNotFoundError(f"{name} fehlt im lokalen Archiv. Abruf mit --abrufen.")
    daten = json.loads(archiv.lesen(eintrag))
    konzepte = fd.ZEITRAUM_KONZEPTE[kennzahl]
    fakten = fd.fakten_tabelle({"facts": {"us-gaap": {k: v for k, v in daten["facts"]["us-gaap"].items()
                                                      if k in konzepte}}})
    # Ein später nachgereichter direkter Quartalswert kann einen früher bereits
    # berechenbaren YTD-Differenzwert verdrängen. Jeden Meldestand einzeln lesen.
    quartale = []
    gesehen = set()
    termine = fakten.loc[fakten.verfuegbar_ab.between(START - pd.DateOffset(years=2),
                                                      GRENZE, inclusive="left"), "verfuegbar_ab"]
    for stand in sorted(termine.unique()):
        snapshot = fd.quartale(fakten, konzepte, stand=stand)
        neu = snapshot.loc[~snapshot.index.isin(gesehen)]
        if not neu.empty:
            quartale.append(neu)
            gesehen.update(neu.index)
    q = pd.concat(quartale) if quartale else fd.quartale(fakten.iloc[:0], konzepte)
    return wachstum(q), eintrag["sha256"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--abrufen", action="store_true", help="Fehlende Companyfacts von der SEC laden")
    parser.add_argument("--ausgabe", type=Path, help="Ergebnisse mit Einzelfaellen und Quellen speichern")
    args = parser.parse_args()
    client = edgar.SecClient() if args.abrufen else None
    bericht = {}
    for branche, kunde, zulieferer, quelle in PAARE:
        invest, kh = lade(kunde, "capex", client)
        umsatz, zh = lade(zulieferer, "umsatz", client)
        faelle = paar_auswerten(invest, umsatz)
        gruppe = pd.DataFrame(faelle)
        gruppen = {}
        for flag, name in ((True, "kuerzung"), (False, "vergleich")):
            reihe = gruppe.loc[gruppe.kuerzung == flag, "umsatz_yoy"] if len(gruppe) else pd.Series(dtype=float)
            gruppen[name] = dict(anzahl=len(reihe), mittel=float(reihe.mean()) if len(reihe) else None,
                                 median=float(reihe.median()) if len(reihe) else None,
                                 ohne_besten=float(reihe.sort_values().iloc[:-1].mean()) if len(reihe)>1 else None)
        bericht[branche] = dict(gruppen=gruppen, kunde=kunde, zulieferer=zulieferer, beziehungsbeleg=quelle,
                                 kunden_sha256=kh, zulieferer_sha256=zh, faelle=faelle)
        print(f"{branche} ({kunde}/{zulieferer}), {len(faelle)} auswertbare Quartale")
        if len(gruppe):
            print(gruppe.groupby("kuerzung").umsatz_yoy.agg(["count", "mean", "median"]).to_string())
    if args.ausgabe:
        from validierung import schreibe_sicher
        schreibe_sicher(args.ausgabe, json.dumps(bericht, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
