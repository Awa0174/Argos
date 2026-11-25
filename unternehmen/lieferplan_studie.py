"""Offline-Pilot für Spirits 737-Lieferplan 2019. Start: python -m unternehmen.lieferplan_studie"""
import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from echtdaten import archiv
from validierung import schreibe_sicher


PLAN = (
    ("2019-04-05", 52, "https://investor.spiritaero.com/news-presentations/news-details/2019/Spirit-Announced-It-Will-Maintain-737-Deliveries-at-52-Per-Month/default.aspx"),
    ("2019-05-01", 52, "https://www.sec.gov/Archives/edgar/data/1364885/000162828019005323/spr_20190501-8kex99.htm"),
    ("2019-08-01", 52, "https://d18rn0p25nwr6d.cloudfront.net/CIK-0001364885/cff39dd6-2ef4-483d-b7d3-ee3aee2fbf09.pdf"),
)
QUARTALE = (
    ("2019-04-15", 147, "2019-07-31", "https://www.sec.gov/Archives/edgar/data/1364885/000162828019009328/spr20190731-8kex99.htm"),
    ("2019-07-15", 154, "2019-10-31", "https://www.sec.gov/Archives/edgar/data/1364885/000162828019012892/spr20191031-8kex99.htm"),
    ("2019-10-15", 153, "2020-02-28", "https://s23.q4cdn.com/405433451/files/doc_news/archive/237318df-95af-44ad-bf47-256c611a7d6c.pdf"),
)


def lagerpaar(fakten, stichtag):
    """Je Bilanzdatum die zuletzt damals veröffentlichte Fassung lesen."""
    staende = {}
    for zeile in sorted(fakten, key=lambda z: (z["filed"], z["accn"])):
        if zeile["form"] in {"10-K", "10-Q", "10-K/A", "10-Q/A"} and zeile["end"] <= zeile["filed"] < stichtag:
            staende[date.fromisoformat(zeile["end"])] = zeile
    if not staende:
        return None
    ende = max(staende)
    if (date.fromisoformat(stichtag) - ende).days > 120:
        return None
    vorjahr = [d for d in staende if abs((ende - timedelta(days=365) - d).days) <= 8]
    if len(vorjahr) != 1:
        return None
    return staende[ende], staende[vorjahr[0]]


def auswerten(fakten):
    zeilen = []
    for stichtag, ist, meldetag, quelle in QUARTALE:
        plan_am, rate, planquelle = max(p for p in PLAN if p[0] < stichtag)
        soll = 3 * rate
        paar = lagerpaar(fakten, stichtag)
        warnung = paar[0]["val"] > paar[1]["val"] if paar else None
        zeilen.append(dict(stichtag=stichtag, plan_am=plan_am, planquelle=planquelle,
                           soll=soll, ist=ist, meldetag=meldetag, quelle=quelle,
                           lager=paar, warnung=warnung, verfehlt=ist * 100 <= soll * 95))
    return zeilen


def bericht(zeilen, pruefsumme):
    text = ["Spirit AeroSystems · Lieferplan und Fertigwaren", "",
            "737-Bauteilsätze, Q2 bis Q4 2019. Die Vergleichsprognose beträgt drei Monatsraten.",
            "Warnung bei höherem konzernweitem Fertigwarenbestand als im Vorjahresquartal.",
            "Als verfehlt zählt eine Unterschreitung um mindestens 5 %.", ""]
    for z in zeilen:
        text.append(f"{z['stichtag']} · Schätzung {z['soll']}, geliefert {z['ist']}, "
                    f"Abweichung {z['ist'] / z['soll'] - 1:+.1%}")
        if z["lager"]:
            for titel, wert in zip(("Fertigwaren", "Vorjahr"), z["lager"]):
                text.append(f"  {titel} am {wert['end']}: {wert['val']/1e6:g} Mio. USD, "
                            f"gemeldet {wert['filed']}, SEC {wert['accn']}")
            text.append("  Lagerwarnung: " + ("ja" if z["warnung"] else "nein"))
        else:
            text.append("  Kein vergleichbares Bestandspaar verfügbar.")
        text.extend([f"  Lieferplan (spätestens {z['plan_am']}): {z['planquelle']}",
                     f"  Ist-Meldung ({z['meldetag']}): {z['quelle']}", ""])
    vergleich = [z for z in zeilen if z["warnung"] is not None]
    for titel, mit_lager in (("Lieferplan allein", False), ("Lieferplan mit Lagerwarnung", True)):
        treffer = fehlalarm = verpasst = richtig_ruhig = 0
        for z in vergleich:
            alarm = mit_lager and z["warnung"]
            if z["verfehlt"]:
                treffer += int(alarm)
                verpasst += int(not alarm)
            else:
                fehlalarm += int(alarm)
                richtig_ruhig += int(not alarm)
        text.append(f"{titel}: {treffer} erkannte Verfehlungen, {verpasst} verpasst, "
                    f"{fehlalarm} Fehlalarme, {richtig_ruhig} korrekte Entwarnungen.")
    text.extend(["", f"Gepaarte Auswertung: {len(vergleich)} von {len(zeilen)} Quartalen.",
                 "Die Lieferziele sind Hochrechnungen einer Rate. Der Bestand umfasst alle Programme.",
                 "Alle Fälle stammen aus derselben 737-Krise. Ein Handelsvorteil wurde nicht gemessen.",
                 f"SEC-Archiv SPR_companyfacts · SHA-256 {pruefsumme}"])
    return "\n".join(text) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ausgabe", type=Path)
    args = parser.parse_args()
    eintrag = archiv.stand_bis("sec", "SPR_companyfacts")
    if eintrag is None:
        parser.exit(1, "SEC-Archiv fehlt. Zuerst python -m unternehmen.zulieferer_studie --abrufen ausführen.\n")
    daten = json.loads(archiv.lesen(eintrag))
    fakten = daten["facts"]["us-gaap"]["InventoryFinishedGoodsNetOfReserves"]["units"]["USD"]
    text = bericht(auswerten(fakten), eintrag["sha256"])
    if args.ausgabe:
        schreibe_sicher(args.ausgabe, text)
    print(text)


if __name__ == "__main__":
    main()
