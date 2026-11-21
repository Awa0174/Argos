"""
Komplette Validierung einer Strategie in einem Durchlauf (Kategorie B, Punkte 11-16, 19, 20).
Beispiel-Strategie: SMA-Regel fuer SPY, QQQ, GLD, TLT. Optimiert wird die SMA-Laenge.

Start:
  python validierung_starten.py --demo       ohne Internet, kuenstliche Kurse (nur zum Ausprobieren)
  python validierung_starten.py              echte Kurse von Yahoo
  python validierung_starten.py --demo --holdout
                                             Holdout-Schalter, nur noch mit --demo als Funktionstest.
                                             Mit echten Daten: python regeln_pruefen.py --holdout "Regelname"

Am Ende steht alles auch in validierung_bericht.txt.
"""
import math
import sys
from pathlib import Path

import pandas as pd

import validierung as v

ORDNER = Path(__file__).parent
WERTE = ["SPY", "QQQ", "GLD", "TLT"]
START = "2005-01-01"
GITTER = v.parameter_gitter(sma=[50, 100, 150, 200, 250])   # 5 Varianten = 5 "Versuche"
KOSTEN = v.KostenModell()                 # Standardannahmen, siehe validierung.py
HOLDOUT_ANTEIL = 0.2                      # letzte 20 % der Zeit bleiben weggeschlossen
VORLAUF = 250                             # so viele Tage, bis der laengste SMA existiert

bericht: list[str] = []


def sag(text: str = ""):
    print(text)
    bericht.append(text)


def ueberschrift(text: str):
    sag()
    sag("=" * 78)
    sag(text)
    sag("=" * 78)


def lade(demo: bool) -> dict[str, pd.DataFrame]:
    if demo:
        from backtest_mit_risiko import demo_daten
        return demo_daten(WERTE, "2005-01-03", tage=5200, seed=7)
    from backtest_mit_risiko import lade_ohlc
    return lade_ohlc(WERTE, START)


def main():
    demo = "--demo" in sys.argv
    if "--holdout" in sys.argv:
        v.holdout_tuer_pruefen(demo)                 # mit echten Daten: nur noch ueber regeln_pruefen.py
    daten = lade(demo)
    index = next(iter(daten.values())).index
    sag(f"Daten: {', '.join(daten)} von {index[0].date()} bis {index[-1].date()} "
        f"({'KUENSTLICH' if demo else 'Yahoo'})")

    # ---------------------------------------------------------------- 11
    ueberschrift("11  Replay-Check: benutzt die Strategie Daten aus der Zukunft?")
    fehler = v.pruefe_lookahead(v.sma_strategie, daten, {"sma": 200})
    sag("OK - jedes geprueft Signal haette man damals genauso berechnen koennen." if not fehler
        else "FEHLER - Blick in die Zukunft gefunden:\n  " + "\n  ".join(fehler))
    if fehler:
        sys.exit("Abbruch: Mit Look-ahead-Bias ist jede weitere Auswertung wertlos.")

    # ---------------------------------------------------------------- 16
    ueberschrift("16  Holdout wegschliessen")
    entw, holdout_start = v.teile_holdout(daten, HOLDOUT_ANTEIL)
    entw_index = next(iter(entw.values())).index
    sag(f"Entwicklung: {entw_index[0].date()} bis {entw_index[-1].date()}  (hier wird geforscht)")
    sag(f"Holdout:     ab {holdout_start.date()}  (bleibt zu; geoeffnet wird nur ueber regeln_pruefen.py --holdout)")

    def bewerte(params):
        return v.simuliere(entw, v.sma_strategie(entw, params), KOSTEN).renditen

    # ---------------------------------------------------------------- 12
    ueberschrift("12  Walk-Forward: 4 Jahre optimieren, 1 Jahr testen, weiterschieben")
    wf = v.walk_forward(bewerte, GITTER, entw_index, training_jahre=4, test_jahre=1, vorlauf_tage=VORLAUF)
    sag(wf.tabelle.to_string(float_format=lambda x: f"{x:6.2f}"))
    sag(f"\nWalk-Forward-Effizienz (Test-Sharpe / Training-Sharpe): {wf.effizienz:.2f}"
        "   (ueber 0,5 gut, nahe 0 oder negativ = Ueberanpassung)")
    sag(f"Parameter stabil (mind. die Haelfte der Fenster gleich)? {'ja' if wf.parameter_stabil else 'NEIN'}")
    oos = wf.oos_renditen

    # ---------------------------------------------------------------- 14
    ueberschrift("14  Kosten-Stresstest (SMA 200, Entwicklungsdaten)")
    sag(f"Annahme pro Kauf/Verkauf: {KOSTEN.satz():.3%} + {KOSTEN.gebuehr_fix:.2f} fest je Order")
    stress = v.kosten_stresstest(v.sma_strategie, entw, {"sma": 200}, KOSTEN)
    sag(v.zeige(stress[["CAGR", "Sharpe", "MaxDD", "Kosten/Jahr"]]))

    # ---------------------------------------------------------------- 15
    ueberschrift("15  Benchmarks (gleicher Zeitraum wie der Walk-Forward-Test)")
    von, bis = oos.index[0], oos.index[-1]
    halten = v.simuliere(entw, v.halten_strategie(entw), KOSTEN).renditen.loc[von:bis]
    sma200 = bewerte({"sma": 200}).loc[von:bis]
    kandidaten = {
        "Walk-Forward SMA": oos,
        "Einfache Regel SMA 200": sma200,
        "Gleichgewichtet halten": halten,
        "Nichts tun (Cash)": pd.Series(0.0, index=oos.index),
    }
    try:
        kandidaten["SMA 200 + Risiko-Schicht"] = mit_risiko(entw, 200).loc[von:bis]
    except Exception as fehler:          # z. B. fehlendes Paket - Rest soll trotzdem laufen
        sag(f"(Risiko-Schicht-Lauf uebersprungen: {fehler!r})")
    sag(v.zeige(v.benchmark_tabelle(kandidaten)[["CAGR", "Vola", "Sharpe", "MaxDD"]]))
    for name in ["Einfache Regel SMA 200", "Gleichgewichtet halten"]:
        s = v.vorteil_gegen(oos, kandidaten[name])
        sag(f"Walk-Forward vs. {name}: {s.beschreibung}, p = {s.p_wert:.2f} "
            f"-> {'echter Vorteil' if s.signifikant else 'kein belastbarer Vorteil'}")

    # ---------------------------------------------------------------- 13
    ueberschrift("13  Monte-Carlo: 2000 moegliche andere Verlaeufe (je 10 Jahre)")
    mc = v.monte_carlo(oos, durchlaeufe=2000, jahre=10)
    mcb = v.monte_carlo_bericht(mc, dd_grenze=0.20)
    for k, wert in mcb.items():
        sag(f"  {k:<40} {wert:8.1%}")

    # ---------------------------------------------------------------- 19
    ueberschrift("19  Statistische Signifikanz: echter Vorteil oder Zufall?")
    alle_sharpes = [v.sharpe(r.loc[entw_index[VORLAUF]:]) for r in wf.renditen_je_param.values()]
    psr = v.sharpe_test(oos)
    dsr = v.deflated_sharpe(oos, alle_sharpes)
    zufall = v.zufallstest(entw, v.sma_strategie(entw, {"sma": 200}), KOSTEN, durchlaeufe=300)
    for name, s in [("Sharpe > 0?", psr), ("Nach Abzug der Versuche (Deflated)", dsr),
                    ("Timing besser als Zufall?", zufall)]:
        sag(f"  {name:<36} p = {s.p_wert:5.3f}  {'JA ' if s.signifikant else 'nein'}  ({s.beschreibung})")
    sag("  Lesehilfe: p unter 0,05 = so ein Ergebnis waere durch reinen Zufall selten.")

    # ---------------------------------------------------------------- 20
    ueberschrift("20  Verfalls-Check (Beispiel: letzte 2 Jahre gegen die Jahre davor)")
    grenze = len(oos) - 2 * v.TAGE_PRO_JAHR
    if grenze > v.TAGE_PRO_JAHR:
        ver = v.verfall_pruefen(oos.iloc[grenze:], oos.iloc[:grenze],
                                max_dd_grenze=-mcb["MaxDD schlechteste 1 %"])
        sag(f"  {ver}")
        if not math.isnan(ver.erwartete_erkennung_tage):      # nur wenn der CUSUM gerechnet hat
            sag(f"  Hinweis: Faellt der Vorteil komplett weg, dauert es im Schnitt ca. "
                f"{ver.erwartete_erkennung_tage / v.TAGE_PRO_JAHR:.1f} Jahre, bis der CUSUM-Alarm sicher kommt.")
    else:
        sag("  Zu wenig Daten fuer diesen Check.")

    # ---------------------------------------------------------------- Urteil
    ueberschrift("Gesamturteil (nur Entwicklungsdaten)")
    punkte = {
        "Kein Blick in die Zukunft (11)": not fehler,
        "Walk-Forward-Effizienz >= 0,5 (12)": wf.effizienz >= 0.5,
        "Monte-Carlo: Verlust-Wahrscheinlichkeit < 10 % (13)": mcb["Wahrscheinlichkeit Verlust"] < 0.10,
        "Ueberlebt doppelte Kosten (Sharpe > 0) (14)": stress.loc["Kosten x2", "Sharpe"] > 0,
        "Besser als Halten (Sharpe) (15)": v.sharpe(oos) > v.sharpe(halten),
        "Deflated Sharpe signifikant (19)": dsr.signifikant,
        "Timing besser als Zufall (19)": zufall.signifikant,
    }
    for name, ok in punkte.items():
        sag(f"  [{'x' if ok else ' '}] {name}")
    sag(f"\n  {sum(punkte.values())} von {len(punkte)} Pruefungen bestanden.")
    if demo:
        sag("  ACHTUNG: Kuenstliche Kurse. Das Urteil sagt nur, dass der Code laeuft.")

    # ---------------------------------------------------------------- 16 Holdout
    if "--holdout" in sys.argv:
        ueberschrift("16  HOLDOUT - der einmalige, ehrliche Schlusstest")
        bester = wf.tabelle["bester_Param"].iloc[-1]        # zuletzt gewaehlter Parameter
        params = params_aus_text(bester)
        voll = v.simuliere(daten, v.sma_strategie(daten, params), KOSTEN).renditen
        ho = voll.loc[holdout_start:]
        hh = v.simuliere(daten, v.halten_strategie(daten), KOSTEN).renditen.loc[holdout_start:]
        sag(v.zeige(v.benchmark_tabelle({f"SMA {params['sma']} (Holdout)": ho,
                                          "Halten (Holdout)": hh})[["CAGR", "Sharpe", "MaxDD"]]))
        tresor = v.HoldoutTresor(ORDNER / "holdout_tresor_demo.json")
        for w in tresor.oeffnen("SMA", params, holdout_start, v.kennzahlen(ho)):
            sag(f"  WARNUNG: {w}")

    (ORDNER / "validierung_bericht.txt").write_text("\n".join(bericht), encoding="utf-8")
    print("\nBericht gespeichert: validierung_bericht.txt")


def params_aus_text(text: str) -> dict:
    """Walk-Forward speichert Parameter als Text, z. B. '{"sma": 200}' -> zurueck in ein dict."""
    import json
    return json.loads(text)


def mit_risiko(daten, sma_tage: int) -> pd.Series:
    """Dieselbe Regel durch die echte Risiko-Schicht (backtest_mit_risiko.py)."""
    from backtest_mit_risiko import backtest
    from risiko import RisikoEinstellungen, RisikoManager, lade_termine
    termine = ORDNER / "termine.csv"
    risiko = RisikoManager(RisikoEinstellungen(),
                           termine=lade_termine(termine) if termine.exists() else [])
    df = backtest(daten, risiko, sma_tage=sma_tage, kosten=KOSTEN.satz(), gebuehr_fix=KOSTEN.gebuehr_fix)
    return df["konto"].pct_change().fillna(0.0)


if __name__ == "__main__":
    main()
