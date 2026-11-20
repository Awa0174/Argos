"""
Alle Gold-Signale (21-30) durch die Validierung schicken - in einem Durchlauf.

Start:
  python signale_validieren.py --demo        ohne Internet, kuenstliche Kurse (nur Funktionstest)
  python signale_validieren.py               echte Yahoo-Tagesdaten ab 2005
  python signale_validieren.py --lage        nur das heutige Lagebild (schnell)
  python signale_validieren.py --demo --holdout "25 Mean Reversion"
                                             Holdout-Schalter, nur noch mit --demo als Funktionstest.
                                             Mit echten Daten: python regeln_pruefen.py --holdout "Regelname"

Fuer jedes Signal:
  11 Blick-in-die-Zukunft-Check   12 Walk-Forward (4 Jahre lernen, 1 Jahr testen)
  14 doppelte Kosten              15 Vergleich mit "Gold halten" und "Gold ueber SMA 200"
  19 Zufalls-Timing-Test und Deflated Sharpe ueber ALLE Varianten ALLER Signale
     (wer 7 Signale mit je 6 Varianten testet, hat 42 Lose gezogen - die Huerde steigt)
  Filter-Vergleich: bringt der Filter (Volumen, Marktphase, Cross-Asset ...) wirklich etwas?

Ergebnis auch in signale_bericht.txt.
"""
import json
import sys
from pathlib import Path

import pandas as pd

import signale as s
import validierung as v

ORDNER = Path(__file__).parent
KOSTEN = v.KostenModell()
HOLDOUT_ANTEIL = 0.2          # dieselbe Grenze wie validierung_starten.py
VORLAUF = 260                 # so viele Tage brauchen die laengsten Durchschnitte
ZUFALL_DURCHLAEUFE = 300

bericht: list[str] = []


def sag(text: str = ""):
    print(text)
    bericht.append(text)


def ueberschrift(text: str):
    sag()
    sag("=" * 78)
    sag(text)
    sag("=" * 78)


def tabelle_text(df: pd.DataFrame, prozent=()) -> str:
    """Tabelle huebsch: Spalten in 'prozent' als %, Rest mit 2 Nachkommastellen."""
    t = df.copy().astype(object)
    for sp in df.columns:
        if pd.api.types.is_numeric_dtype(df[sp]):
            fmt = "{:7.1%}" if sp in prozent else ("{:7.0f}" if sp == "Tage" else "{:7.2f}")
            t[sp] = [fmt.format(x) if pd.notna(x) else "" for x in df[sp]]
    return t.to_string()


def zeit_investiert(gewichte: pd.DataFrame) -> float:
    return float((gewichte[s.GOLD] > 0).mean())


def pruefe_signal(name, strategie, gitter, standard, ohne_filter, entw, halten, sma200, alle_sharpes):
    """Ein Signal komplett pruefen. Rueckgabe: Zeile fuer die Schlusstabelle."""
    ueberschrift(f"{name}")
    entw_index = next(iter(entw.values())).index

    fehler = v.pruefe_lookahead(strategie, entw, standard)
    if fehler:
        sag("  FEHLER Blick in die Zukunft:\n    " + "\n    ".join(fehler[:3]))
        return {"Signal": name, "Urteil": "DURCHGEFALLEN (Look-ahead)"}
    sag("  11 Kein Blick in die Zukunft: OK")

    def bewerte(p):
        return v.simuliere(entw, strategie(entw, p), KOSTEN).renditen

    wf = v.walk_forward(bewerte, gitter, entw_index, training_jahre=4, test_jahre=1, vorlauf_tage=VORLAUF)
    oos = wf.oos_renditen
    alle_sharpes.extend(v.sharpe(r.loc[entw_index[VORLAUF]:]) for r in wf.renditen_je_param.values())
    von, bis = oos.index[0], oos.index[-1]
    sag(f"  12 Walk-Forward {von.date()} bis {bis.date()}: Effizienz {wf.effizienz:.2f}, "
        f"Parameter stabil: {'ja' if wf.parameter_stabil else 'NEIN'}, "
        f"zuletzt gewaehlt: {wf.tabelle['bester_Param'].iloc[-1]}")

    stress = v.kosten_stresstest(strategie, entw, standard, KOSTEN, faktoren=(1, 2))
    sag(f"  14 Sharpe bei normalen / doppelten Kosten: {stress.loc['Kosten x1', 'Sharpe']:.2f} / "
        f"{stress.loc['Kosten x2', 'Sharpe']:.2f}")

    g_std = strategie(entw, standard)
    tabelle = v.benchmark_tabelle({
        "Signal (Walk-Forward)": oos,
        "Gold halten": halten.loc[von:bis],
        "Gold ueber SMA 200": sma200.loc[von:bis],
    })
    sag("  15 Vergleich im selben Zeitraum:")
    for zeile in v.zeige(tabelle[["CAGR", "Vola", "Sharpe", "MaxDD"]]).splitlines():
        sag("     " + zeile)
    gg_halten = v.vorteil_gegen(oos, halten.loc[von:bis])
    gg_sma = v.vorteil_gegen(oos, sma200.loc[von:bis])
    sag(f"     vs. halten: {gg_halten.beschreibung}, p = {gg_halten.p_wert:.2f}   "
        f"vs. SMA 200: {gg_sma.beschreibung}, p = {gg_sma.p_wert:.2f}")

    zufall = v.zufallstest(entw, g_std, KOSTEN, durchlaeufe=ZUFALL_DURCHLAEUFE)
    sag(f"  19 Timing besser als Zufall? p = {zufall.p_wert:.3f} ({zufall.beschreibung})")
    sag(f"     In Gold investiert: {zeit_investiert(g_std):.0%} der Tage, Orders: "
        f"{v.simuliere(entw, g_std, KOSTEN).trades}")

    filter_text = "-"
    if ohne_filter is not None:
        mit = bewerte(standard).loc[von:bis]
        ohne = bewerte(ohne_filter).loc[von:bis]
        f = v.vorteil_gegen(mit, ohne)
        filter_text = f"{f.sharpe_jahr:+.2f} (p {f.p_wert:.2f})"
        sag(f"  Filter-Vergleich (Standard mit vs. ohne Filter): {f.beschreibung}, p = {f.p_wert:.2f} "
            f"-> {'Filter hilft belastbar' if f.signifikant else 'kein belastbarer Nutzen'}")

    k = v.kennzahlen(oos)
    return {"Signal": name, "Sharpe OOS": k["Sharpe"], "CAGR": k["CAGR"], "MaxDD": k["MaxDD"],
            "WF-Eff.": wf.effizienz, "Zufall p": zufall.p_wert, "vs SMA200 p": gg_sma.p_wert,
            "Filter": filter_text, "_oos": oos, "_kosten2": stress.loc["Kosten x2", "Sharpe"],
            "_halten": v.sharpe(halten.loc[von:bis])}


def main():
    demo = "--demo" in sys.argv
    if "--holdout" in sys.argv:
        v.holdout_tuer_pruefen(demo)                 # mit echten Daten: nur noch ueber regeln_pruefen.py
    daten = s.demo_daten() if demo else s.lade_daten()
    index = daten[s.GOLD].index
    sag(f"Daten: {', '.join(daten)} von {index[0].date()} bis {index[-1].date()} "
        f"({'KUENSTLICH' if demo else 'Yahoo'})")

    ueberschrift("Lagebild am letzten Tag (zum Anschauen, keine Handelsempfehlung)")
    for k, w in s.lagebild(daten).items():
        sag(f"  {k:<55} {w}")
    if "--lage" in sys.argv:
        return speichern()

    entw, holdout_start = v.teile_holdout(daten, HOLDOUT_ANTEIL)
    ueberschrift("Holdout")
    sag(f"  Geforscht wird nur bis {next(iter(entw.values())).index[-1].date()}. "
        f"Ab {holdout_start.date()} bleibt alles zu.")

    ueberschrift("23 Handelszeiten: Nacht (Asien+Europa) gegen US-Handelszeit, GLD")
    sag(tabelle_text(s.nacht_und_tag(entw[s.GOLD]), ("Rendite/Jahr", "Vola/Jahr", "Anteil Plus-Tage")))
    sag("  Asien und Europa getrennt geht erst mit Stundendaten (MT5): signale.sitzungs_analyse().")

    ueberschrift("26 Forschung: Folgt auf Ruhe wirklich mehr Bewegung? (10 Tage danach)")
    ka = s.kompression_auswertung(entw[s.GOLD]["Close"])
    sag(tabelle_text(ka, tuple(c for c in ka.columns if c != "Tage")))

    halten = v.simuliere(entw, v.halten_strategie({s.GOLD: entw[s.GOLD]}), KOSTEN).renditen
    sma200 = v.simuliere(entw, v.sma_strategie({s.GOLD: entw[s.GOLD]}, {"sma": 200}), KOSTEN).renditen

    zeilen, alle_sharpes = [], []
    for name, (strategie, gitter, standard, ohne) in s.katalog().items():
        try:
            zeilen.append(pruefe_signal(name, strategie, gitter, standard, ohne, entw, halten,
                                        sma200, alle_sharpes))
        except ValueError as fehler:                 # z. B. keine Volumendaten
            sag(f"  uebersprungen: {fehler}")
            zeilen.append({"Signal": name, "Urteil": f"uebersprungen: {fehler}"})

    ueberschrift(f"Gesamturteil - Huerde wegen {len(alle_sharpes)} getesteter Varianten")
    for z in zeilen:
        if "_oos" not in z:
            continue
        dsr = v.deflated_sharpe(z["_oos"], alle_sharpes)
        z["DSR p"] = dsr.p_wert
        punkte = [z["WF-Eff."] >= 0.5, z["_kosten2"] > 0, z["Sharpe OOS"] > z["_halten"],
                  z["Zufall p"] < 0.05, dsr.signifikant]
        z["Urteil"] = f"{sum(punkte)}/5" + (" -> Kandidat" if all(punkte) else "")
    tabelle = pd.DataFrame([{k: w for k, w in z.items() if not k.startswith("_")} for z in zeilen]).set_index("Signal")
    sag(tabelle_text(tabelle, ("CAGR", "MaxDD")))
    sag("\n  Urteil = bestandene Pruefungen: WF-Effizienz >= 0,5 | Sharpe > 0 bei doppelten Kosten |")
    sag("  besser als Gold halten | Timing besser als Zufall | Deflated Sharpe signifikant.")
    sag("  'Kandidat' heisst NICHT 'macht Gewinn', sondern: lohnt Paper Trading.")
    if demo:
        sag("  ACHTUNG: Kuenstliche Kurse. Das Urteil sagt nur, dass der Code laeuft.")

    if "--holdout" in sys.argv:
        holdout_pruefen(daten, holdout_start, zeilen)
    speichern()


def holdout_pruefen(daten, holdout_start, zeilen):
    pos = sys.argv.index("--holdout")
    if pos + 1 >= len(sys.argv):
        sys.exit('Bitte das Signal nennen, z. B.  --holdout "25 Mean Reversion"')
    name = sys.argv[pos + 1]
    katalog = s.katalog()
    if name not in katalog:
        sys.exit(f"Unbekanntes Signal '{name}'. Moeglich: {', '.join(katalog)}")
    strategie, gitter, standard, _ = katalog[name]
    ueberschrift(f"16 HOLDOUT fuer {name} - der einmalige, ehrliche Schlusstest")
    entw, _ = v.teile_holdout(daten, HOLDOUT_ANTEIL)
    idx = next(iter(entw.values())).index
    wf = v.walk_forward(lambda p: v.simuliere(entw, strategie(entw, p), KOSTEN).renditen,
                        gitter, idx, training_jahre=4, test_jahre=1, vorlauf_tage=VORLAUF)
    params = json.loads(wf.tabelle["bester_Param"].iloc[-1])
    voll = v.simuliere(daten, strategie(daten, params), KOSTEN).renditen.loc[holdout_start:]
    gold = {s.GOLD: daten[s.GOLD]}
    hh = v.simuliere(gold, v.halten_strategie(gold), KOSTEN).renditen.loc[holdout_start:]
    sag(v.zeige(v.benchmark_tabelle({f"{name} {params}": voll, "Gold halten": hh})[["CAGR", "Sharpe", "MaxDD"]]))
    tresor = v.HoldoutTresor(ORDNER / "holdout_tresor_demo.json")
    for w in tresor.oeffnen(name, params, holdout_start, v.kennzahlen(voll)):
        sag(f"  WARNUNG: {w}")


def speichern():
    (ORDNER / "signale_bericht.txt").write_text("\n".join(bericht), encoding="utf-8")
    print("\nBericht gespeichert: signale_bericht.txt")


if __name__ == "__main__":
    main()
