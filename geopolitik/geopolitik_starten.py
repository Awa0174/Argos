"""
Geopolitik (Kategorie F, Ideen 51 bis 60) in einem Durchlauf, mit Lagebericht.

Start (PowerShell, im Ordner trading_ki, .venv aktiv):
  python -m geopolitik.geopolitik_starten --demo
        Beispieldaten aus geopolitik/beispieldaten + KUENSTLICHE GDELT-, Schiffs- und Kursdaten.
  python -m geopolitik.geopolitik_starten --daten geopolitik_daten --am 2025-07-01
        Deine eigenen CSV-Dateien (gleiche Namen wie in beispieldaten/), Lage am Stichtag.
        Fehlt eine Datei, wird der Abschnitt uebersprungen.
  python -m geopolitik.geopolitik_starten --daten geopolitik_daten --gdelt 20250610*.export.CSV.zip
        GDELT-Dateien einlesen und an geopolitik_daten/gdelt_tage.csv anhaengen.
  ... --validieren      Konfliktindex-Gold-Strategie durch die Validierung (Walk-Forward usw.)
  ... --holdout         Holdout-Schalter, nur noch mit --demo als Funktionstest.
                        Mit echten Daten: python regeln_pruefen.py --holdout "Regelname"

Ergebnis steht auch in geopolitik_bericht.txt.
"""
from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

import numpy as np
import pandas as pd

from geopolitik import diplomatie, engpaesse, gesetze, handel, konflikt, medien, szenarien, wahlen
from geopolitik.grundlagen import Verknuepfungen

PAKET = Path(__file__).parent
BEISPIEL = PAKET / "beispieldaten"
ORDNER = PAKET.parent                       # trading_ki
TICKER = "GLD"

bericht: list[str] = []


def sag(text: str = ""):
    print(text)
    bericht.append(str(text))


def ueberschrift(text: str):
    sag()
    sag("=" * 78)
    sag(text)
    sag("=" * 78)


def tabelle(t: pd.DataFrame, zeilen: int = 12):
    if t is None or len(t) == 0:
        sag("  (nichts)")
        return
    text = t.head(zeilen).to_string(index=False, float_format=lambda x: f"{x:8.3f}")
    sag("\n".join("  " + z for z in text.splitlines()))
    if len(t) > zeilen:
        sag(f"  ... und {len(t) - zeilen} weitere Zeilen")


def datei(ordner: Path, name: str) -> Path | None:
    p = ordner / name
    if p.exists():
        return p
    sag(f"  {name} fehlt in {ordner} - Abschnitt uebersprungen (Vorlage: geopolitik/beispieldaten/{name})")
    return None


# ===========================================================================
def abschnitt_handel(ordner: Path, am):
    ueberschrift("51-53  Zoelle, Sanktionen, Exportkontrollen")
    p = datei(ordner, "massnahmen.csv")
    if p is None:
        return None
    register = handel.lade_massnahmen(p)
    netz = Verknuepfungen.lade(ordner / "verknuepfungen.csv") if (ordner / "verknuepfungen.csv").exists() \
        else Verknuepfungen()
    sag(f"  {len(register)} Massnahmen im Register, Stichtag {am.date()}")
    neu = handel.neue_massnahmen(register, am - pd.Timedelta(days=90), am)
    sag("\n  Neu angekuendigt in den letzten 90 Tagen (Vorlauf = Tage bis zur Wirkung):")
    tabelle(neu[["angekuendigt", "id", "art", "von", "produkt", "satz", "schaerfe", "vorlauf_tage"]])
    if (ordner / "importe.csv").exists():
        wirkung = handel.zoll_wirkung(handel.lade_importe(ordner / "importe.csv"), register, am)
        sag("\n  51 Zollwirkung (Prozentpunkte; relativer_vorteil > 0 = Gewinner):")
        tabelle(wirkung[["importeur", "produkt", "lieferland", "anteil", "aenderung", "relativer_vorteil", "rolle"]])
        sag("\n  51 Gewinner und Verlierer (Laender und Unternehmen):")
        tabelle(handel.gewinner_verlierer(wirkung, netz))
    sag("\n  52 Wer haengt an sanktionierten Laendern/Firmen (in Kraft)?")
    tabelle(handel.sanktions_betroffenheit(register, netz, am)[["typ", "name", "betroffenheit", "ausloeser"]])
    sag("\n  53 Angebotsrisiko (Weltmarkt, inkl. Angekuendigtem):")
    risiko = handel.angebotsrisiko(register, netz, am)
    tabelle(risiko)
    for kaeufer in sorted({g for gs in register["gegen"] for g in gs if g not in ("*",) and ":" not in g}
                          & {"US", "EU", "DE"}):
        r = handel.angebotsrisiko(register, netz, am, kaeufer=kaeufer)
        if len(r) and not r.equals(risiko):
            sag(f"\n  53 Angebotsrisiko aus Sicht von {kaeufer}:")
            tabelle(r)
    if len(risiko):
        sag("\n  53 Folgen fuer Branchen und Unternehmen:")
        tabelle(handel.folgen_fuer_branchen(risiko, netz)[["typ", "name", "betroffenheit"]])
    return register


def abschnitt_gesetze(ordner: Path, am):
    ueberschrift("54  Gesetze und Regulierung")
    p = datei(ordner, "gesetze.csv")
    if p is None:
        return
    prot = gesetze.lade_protokoll(p)
    sag("  Statuswechsel der letzten 180 Tage:")
    tabelle(gesetze.aenderungen(prot, am - pd.Timedelta(days=180), am)[["zeitpunkt", "vorhaben", "titel",
                                                                         "vorher", "stufe", "sprung"]])
    raten = gesetze.uebergangsraten(prot, bis=am)
    sag("\n  P(am Ende in Kraft | Stufe), aus deiner Historie + Annahmen:")
    sag("  " + ", ".join(f"{k} {v:.0%}" for k, v in raten.items() if k not in gesetze.ENDE))
    sag("\n  Branchenrisiko (negativ = Belastung erwartet):")
    tabelle(gesetze.branchen_risiko(prot, am, raten))


def abschnitt_diplomatie(ordner: Path, am, register):
    ueberschrift("57  Diplomatische Reaktionen")
    p = datei(ordner, "aussagen.csv")
    if p is None:
        return
    a = diplomatie.lade_aussagen(p)
    sag("  Letzte Aussagen mit Eskalationsstufe (-1 Entspannung ... 5 Massnahme beschlossen):")
    tabelle(a[a["zeitpunkt"] <= pd.Timestamp(am).tz_localize("UTC") + pd.Timedelta(days=1)]
            .tail(8)[["zeitpunkt", "akteur", "ziel", "stufe", "treffer"]])
    if register is not None:
        sag("\n  Glaubwuerdigkeit von Drohungen (nur abgeschlossene 120-Tage-Fenster):")
        tabelle(diplomatie.glaubwuerdigkeit(a, register, am=am))
        sag("\n  Vergeltung: Massnahme A->B, Antwort B->A innerhalb von 90 Tagen?")
        tabelle(diplomatie.vergeltung(register)[["id", "von", "gegen", "beantwortet", "antwort_id", "tage"]])


def abschnitt_engpaesse(ordner: Path, am, demo: bool):
    ueberschrift("58  Engpaesse der Handelsrouten")
    if demo:
        transits = engpaesse.lade_transits(engpaesse.demo_transits(), {"Suez Canal": "Suezkanal",
                                                                      "Panama Canal": "Panamakanal"})
        stichtag = pd.Timestamp("2024-02-15")
        sag("  KUENSTLICHE Durchfahrten (Suezkanal bricht am 01.01.2024 um 50 % ein), Lage am 15.02.2024:")
    else:
        p = datei(ordner, "transits.csv")
        if p is None:
            return
        transits, stichtag = engpaesse.lade_transits(p), am
    a = engpaesse.transit_anomalien(transits)
    lage = engpaesse.engpass_lage(a, am=stichtag)
    tabelle(lage)
    if len(lage):
        sag("\n  Betroffene Rohstoffe (Anteil am Welthandel/-verbrauch, grob):")
        tabelle(engpaesse.betroffene_rohstoffe(lage))


def abschnitt_medien(ordner: Path):
    ueberschrift("59  Medienvergleich: Fakten und Deutungen")
    p = datei(ordner, "artikel.csv")
    if p is None:
        return
    artikel = medien.lade_artikel(p)
    sag("  Profil je Quelle:")
    tabelle(medien.quellen_profil(artikel))
    for ereignis in artikel["ereignis"].unique():
        v = medien.vergleich(artikel, ereignis)
        sag(f"\n  Ereignis '{ereignis}': Tonfall je Lager "
            + ", ".join(f"{k} {w:+.2f}" for k, w in v["ton"].items()) + f"  (Spanne {v['spanne']:.2f})")
        tabelle(v["anker"])


def abschnitt_wahlen(ordner: Path, am):
    ueberschrift("55 + 60  Wahl-Szenarien")
    p = datei(ordner, "umfragen.csv")
    if p is None:
        return
    u = wahlen.lade_umfragen(p)
    schnitt = wahlen.umfrage_schnitt(u, am)
    if schnitt.empty:
        sag("  Keine Umfrage in den 60 Tagen vor dem Stichtag.")
        return
    p_sieg = wahlen.sieg_wahrscheinlichkeit(schnitt, schwelle=0.05)
    sag(f"  Umfrageschnitt und Siegwahrscheinlichkeit am {am.date()} "
        f"(Annahme Umfragefehler {wahlen.STANDARD_FEHLER:.1%} je Partei):")
    tabelle(schnitt.merge(p_sieg[["kandidat", "sieg", "ueber_schwelle"]], on="kandidat"))
    a = wahlen.wahl_analyse("wahl_beispiel", "Wer wird staerkste Kraft?", am + pd.Timedelta(days=21), am, p_sieg, {})
    pr = szenarien.pruefe(a)
    sag(f"\n  Als Szenario-Analyse: {len(a.szenarien)} Szenarien, Fehler: {pr['fehler'] or 'keine'}")
    sag("  Speichern mit szenarien.SzenarioBuch().speichern(analyse) - siehe ANLEITUNG_GEOPOLITIK.md")


def abschnitt_konflikt(ordner: Path, demo: bool, gdelt_dateien: list[str]):
    ueberschrift("56  Konflikt-Index")
    if demo:
        tage = konflikt.demo_tageswerte(tage=2600, krisen=(("2020-06-01", 30), ("2022-02-20", 45),
                                                            ("2024-04-10", 30)))
        sag("  KUENSTLICHE Tageswerte (Krisen ab 01.06.2020, 20.02.2022, 10.04.2024; Meldungsmenge waechst stetig)")
    else:
        ziel = ordner / "gdelt_tage.csv"
        if gdelt_dateien:
            neu = [konflikt.tageswerte(konflikt.lade_gdelt_export(d)) for d in gdelt_dateien]
            summen = pd.concat(neu).groupby(level=0)[["meldungen", "material", "verbal", "gewalt"]].sum()
            if ziel.exists():
                alt = pd.read_csv(ziel, index_col=0, parse_dates=True)
                summen = pd.concat([alt[summen.columns], summen]).groupby(level=0).sum()
            summen.to_csv(ziel)
            sag(f"  {len(gdelt_dateien)} GDELT-Dateien eingelesen -> {ziel}")
            sag("  Hinweis: Goldstein und Ton werden beim Anhaengen nicht gespeichert; der Index nutzt dann nur Anteile.")
        if not ziel.exists():
            sag(f"  {ziel.name} fehlt - erst GDELT-Dateien mit --gdelt einlesen (siehe Anleitung)")
            return None
        tage = pd.read_csv(ziel, index_col=0, parse_dates=True).asfreq("D")
        for teil in ("material", "verbal", "gewalt"):
            tage[f"anteil_{teil}"] = tage[teil] / tage["meldungen"]
    k = konflikt.konflikt_index(tage)
    check = konflikt.medien_check(tage, k["index"])
    sag(f"  Tage: {tage.index[0].date()} bis {tage.index[-1].date()}, Index zuletzt {k['index'].iloc[-1]:+.2f}")
    hoch = k["index"][k["index"] > 2].resample("ME").count()
    hoch = hoch[hoch > 0]
    sag("  Monate mit Tagen ueber 2 (deutlich mehr Konflikt als ueblich): "
        + (", ".join(f"{d:%Y-%m} ({n} T.)" for d, n in hoch.items()) or "keine"))
    sag(f"  Medien-Check: Mittel Index {check['mittel_index']:+.2f} gegen naiven Anzahl-Index "
        f"{check['mittel_naiv']:+.2f} {('- ' + check['warnung']) if check['warnung'] else '(ok)'}")
    return k["index"]


def abschnitt_validierung(index: pd.Series, demo: bool, holdout: bool):
    import validierung as v
    ueberschrift("56  Validierung: Gold halten, wenn der Konflikt-Index hoch ist")
    if demo:
        rng = np.random.default_rng(11)
        tage = pd.bdate_range(index.index[0], index.index[-1])
        kurs = 100 * np.exp(np.cumsum(rng.normal(0.0002, 0.01, len(tage))))
        eroeffnung = kurs * (1 + rng.normal(0, 0.002, len(tage)))
        kurse = {TICKER: pd.DataFrame({"Open": eroeffnung, "High": np.maximum(kurs, eroeffnung),
                                       "Low": np.minimum(kurs, eroeffnung), "Close": kurs, "Volume": 1e6},
                                      index=tage)}
        sag("  KUENSTLICHE Goldkurse ohne Zusammenhang zum Index: hier DARF nichts bestehen.")
    else:
        import yfinance as yf
        roh = yf.download(TICKER, start=str(index.dropna().index[0].date()), auto_adjust=True, progress=False)
        roh.columns = [c[0] if isinstance(c, tuple) else c for c in roh.columns]
        kurse = {TICKER: roh[["Open", "High", "Low", "Close", "Volume"]].dropna()}
    reihe = konflikt.index_auf_handelstage(index, kurse[TICKER].index)
    strategie = konflikt.baue_gold_strategie(reihe, TICKER)
    gitter = v.parameter_gitter(schwelle=[0.5, 1.0, 2.0])
    fehler = v.pruefe_lookahead(strategie, kurse, {"schwelle": 1.0})
    sag("  11 Replay-Check: " + ("OK" if not fehler else "FEHLER " + "; ".join(fehler)))
    entw, holdout_start = v.teile_holdout(kurse, 0.2)
    e_index = entw[TICKER].index
    kosten = v.KostenModell()

    def bewerte(params):
        return v.simuliere(entw, strategie(entw, params), kosten).renditen

    jahre = len(e_index) / 252
    tr = 2 if jahre < 5 else 4
    try:
        wf = v.walk_forward(bewerte, gitter, e_index, training_jahre=tr, test_jahre=1, vorlauf_tage=120)
    except ValueError as e:
        sag(f"  Walk-Forward nicht moeglich: {e}")
        return
    sag(f"  16 Holdout ab {holdout_start.date()} bleibt zu.  12 Walk-Forward ({tr} Jahre waehlen, 1 testen):")
    tabelle(wf.tabelle)
    oos = wf.oos_renditen
    halten = v.simuliere(entw, v.halten_strategie(entw), kosten).renditen.loc[oos.index[0]:oos.index[-1]]
    sag(v.zeige(v.benchmark_tabelle({"Konflikt-Gold (OOS)": oos, f"{TICKER} halten": halten})
                [["CAGR", "Vola", "Sharpe", "MaxDD"]]))
    gegen = v.vorteil_gegen(oos, halten)
    zufall = v.zufallstest(entw, strategie(entw, {"schwelle": 1.0}), kosten, durchlaeufe=300)
    sag(f"  vs. halten: p = {gegen.p_wert:.3f} ({gegen.beschreibung})")
    sag(f"  Timing vs. Zufall: p = {zufall.p_wert:.3f} ({zufall.beschreibung})")
    if holdout:
        params = json.loads(wf.tabelle["bester_Param"].iloc[-1])
        ho = v.simuliere(kurse, strategie(kurse, params), kosten).renditen.loc[holdout_start:]
        tresor = v.HoldoutTresor(ORDNER / "holdout_tresor_demo.json")
        sag(f"  HOLDOUT: {v.kennzahlen(ho)}")
        for w in tresor.oeffnen("Konflikt-Gold", params, holdout_start, v.kennzahlen(ho)):
            sag(f"  WARNUNG: {w}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Geopolitik-Lagebericht (Ideen 51-60)")
    ap.add_argument("--demo", action="store_true", help="Beispieldaten und kuenstliche Daten")
    ap.add_argument("--daten", default="geopolitik_daten", help="Ordner mit deinen CSV-Dateien")
    ap.add_argument("--am", default=None, help="Stichtag JJJJ-MM-TT (Standard: heute; Demo: 2025-07-01)")
    ap.add_argument("--gdelt", nargs="*", default=[], help="GDELT-2.0-Ereignisdateien zum Einlesen")
    ap.add_argument("--validieren", action="store_true")
    ap.add_argument("--holdout", action="store_true")
    ap.add_argument("--bericht", default=str(ORDNER / "geopolitik_bericht.txt"), help="wohin der Bericht geht")
    args = ap.parse_args(argv)
    if args.holdout:
        import validierung as v
        v.holdout_tuer_pruefen(args.demo)            # mit echten Daten: nur noch ueber regeln_pruefen.py
    bericht.clear()

    ordner = BEISPIEL if args.demo else (ORDNER / args.daten if not Path(args.daten).is_absolute() else Path(args.daten))
    am = pd.Timestamp(args.am or ("2025-09-06" if args.demo else pd.Timestamp.today().date())).normalize()
    if not args.demo and not ordner.exists():
        raise SystemExit(f"Ordner {ordner} gibt es nicht. Lege ihn an und kopiere Vorlagen aus "
                         f"geopolitik/beispieldaten hinein - oder starte mit --demo.")
    sag(f"Geopolitik-Lagebericht, Stichtag {am.date()}, Daten: {'BEISPIEL/KUENSTLICH' if args.demo else ordner}")
    dateien = [d for muster in args.gdelt for d in sorted(glob.glob(muster))]

    register = abschnitt_handel(ordner, am)
    abschnitt_gesetze(ordner, am)
    abschnitt_diplomatie(ordner, am, register)
    abschnitt_engpaesse(ordner, am, args.demo)
    abschnitt_medien(ordner)
    abschnitt_wahlen(ordner, am)
    index = abschnitt_konflikt(ordner, args.demo, dateien)
    if args.validieren and index is not None:
        abschnitt_validierung(index, args.demo, args.holdout)

    Path(args.bericht).write_text("\n".join(bericht), encoding="utf-8")
    print(f"\nBericht gespeichert: {args.bericht}")


if __name__ == "__main__":
    main()
