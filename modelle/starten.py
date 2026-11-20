"""
Kategorie I komplett in einem Durchlauf - vom Merkmal bis zur Entscheidung "heute".

Start (aus dem Hauptordner trading_ki, mit aktivierter .venv):
  python -m modelle.starten --demo            kuenstliche Kurse, ohne Internet (nur Funktionstest!)
  python -m modelle.starten                   echte Yahoo-Tagesdaten (Gold GLD + Kontext)
  python -m modelle.starten --horizont 10     Prognose ueber 10 statt 5 Handelstage
  python -m modelle.starten --schnell         ohne Ablation und Boosting-Auswahl (Minuten statt laenger)

Ablauf:
   1  Merkmale bauen (Preis, Kontext-Maerkte, Regime) + Blick-in-die-Zukunft-Pruefung
   2  Walk-Forward-Prognosen: Basisrate, logistische Regression, Gradient Boosting (83)
   3  Kalibrierung (87) und Kalibrierungs-Bericht
   4  Ensemble (86) - nur wenn die Fehler verschieden genug sind
   5  Drift (89), Strukturbrueche (82), Regime (81)
   6  Enthaltung (88): Signal nur mit Belegen, Sperren aus 5
   7  Handel mit Kosten (validierung.simuliere) gegen "Gold halten"
   8  Ablation (90): welche Merkmalsgruppe hilft nachweisbar?
   9  Heute: Signal oder bewusst keins
Ergebnis auch in modelle_bericht.txt.

Der Holdout bleibt zu: Die letzten 20 % der Zeit werden gleich nach dem Laden abgeschnitten. Die
Abschnitte 1 bis 8 rechnen nur mit den Kursen davor. Bis zum 20.11.2026 lief der Bericht ueber die
ganze Zeit und zeigte damit bei jedem Lauf, wie die Modelle im Holdout abgeschnitten haben (Fund der
zweiten Gegenpruefung). Dann waere die Schlusspruefung der Regel "81-90 Prognosemodell" kein blinder
Test mehr gewesen. Nur Abschnitt 9 nutzt alle Kurse bis heute, und er zeigt nur das Signal von heute.
"""
from __future__ import annotations

import argparse
import time

import numpy as np
import pandas as pd

from modelle import ablation as ab
from modelle import boosting as gb
from modelle import drift as dr
from modelle import enthaltung as en
from modelle import ensemble as es
from modelle import kalibrierung as kal
from modelle import merkmale as mm
from modelle import prognose as pg
from modelle import regime as rg
from modelle import strukturbruch as sb

HOLDOUT_ANTEIL = 0.2             # die letzten 20 % der Zeit bleiben zu, wie ueberall im Projekt

bericht: list[str] = []


def sag(text: str = ""):
    print(text)
    bericht.append(str(text))


def kopf(text: str):
    sag()
    sag("=" * 78)
    sag(text)
    sag("=" * 78)


def prozent(x) -> str:
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.1%}"


def heute_ohne_belege(entscheidungen: pd.DataFrame) -> str:
    """Ein Satz zur letzten Zeile, aber OHNE die Treffer frueherer Prognosen. Diese Treffer stammen zum
    Teil aus dem Holdout. Wer sie druckt, zeigt ein Stueck Holdout-Ergebnis."""
    z, tag = entscheidungen.iloc[-1], entscheidungen.index[-1].date()
    p = "-" if np.isnan(z["p"]) else f"{z['p']:.1%}"
    if z["signal"] != 0:
        return f"{tag}: Signal {'STEIGT' if z['signal'] > 0 else 'FAELLT'} (p={p})"
    return f"{tag}: KEIN Signal - {z['grund']}; p={p}"


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--demo", action="store_true")
    a.add_argument("--horizont", type=int, default=5)
    a.add_argument("--schnell", action="store_true")
    a.add_argument("--bericht", default="modelle_bericht.txt")
    args = a.parse_args(argv)
    t0 = time.perf_counter()
    bericht.clear()

    import signale as s
    import validierung as v
    from modelle import regel
    ticker = s.GOLD
    alles = s.demo_daten() if args.demo else s.lade_daten()
    # Der Holdout bleibt zu: Ab hier rechnet alles bis Abschnitt 8 nur mit den Entwicklungsdaten.
    # 'alles' wird erst in Abschnitt 9 wieder angefasst, fuer das Signal von heute.
    daten, holdout_start = v.teile_holdout(alles, HOLDOUT_ANTEIL)
    h = args.horizont
    tage = daten[ticker].index
    kopf(f"Argos - Prognosemodelle (Kategorie I) | {'KUENSTLICHE DEMO-DATEN' if args.demo else 'Yahoo'} | "
         f"{tage[0].date()} bis {tage[-1].date()} | Horizont {h} Tage")
    sag(f"Der Holdout (alles ab {holdout_start.date()}) bleibt zu. Die Abschnitte 1 bis 8 rechnen nur mit den "
        "Kursen davor.")
    if args.demo:
        sag("ACHTUNG: Demo-Kurse sind Zufall. Erwartetes Ergebnis: KEIN Vorteil, fast nur Enthaltung.")

    # 1 Merkmale ---------------------------------------------------------------
    kopf("1  Merkmale")
    katalog = mm.standard_katalog(ticker).dazu(rg.regime_quelle(ticker))
    for q in katalog.quellen:
        fehler = mm.pruefe_merkmal_lookahead(q, daten, tage, stichproben=3)
        sag(f"  {q.name:8s} ({q.gruppe}): {'ok, kein Blick in die Zukunft' if not fehler else 'FEHLER: ' + fehler[0]}")
    X, gruppen = katalog.baue(tage, daten)
    y = mm.ziel_richtung(daten[ticker]["Close"], h)
    sag(f"  {X.shape[1]} Merkmale, {len(X)} Tage, Anteil 'steigt': {y.mean():.1%}")

    # 2 Prognosen ---------------------------------------------------------------
    kopf("2  Walk-Forward-Prognosen (3 Jahre Anlauf, Neu-Training jedes Quartal)")
    lauf = dict(horizont=h, start=756, neu_alle=63)
    roh = {"Basisrate": pg.walk_forward_prognose(X, y, pg.basisrate, "Basisrate", **lauf),
           "Logistisch": pg.walk_forward_prognose(X, y, pg.logistisch, "Logistisch", **lauf),
           "Boosting": pg.walk_forward_prognose(
               X, y, gb.gradient_boosting if args.schnell else gb.mit_auswahl(h), "Boosting", **lauf)}

    # 3 Kalibrierung ------------------------------------------------------------
    kopf("3  Kalibrierung (87)")
    kalibriert = {n: kal.kalibriere_walk_forward(p, "platt") for n, p in roh.items() if n != "Basisrate"}
    zeilen = {}
    for n, p in {**roh, **{f"{k} kalibriert": v_ for k, v_ in kalibriert.items()}}.items():
        d = p.bewertbar()
        zeilen[n] = pg.guete(d["p"], d["y"])
    tab = pd.DataFrame(zeilen).T[["n", "log_loss", "brier_skill", "logloss_skill", "auc", "trefferquote"]]
    sag(tab.round(4).to_string())
    for n, p in kalibriert.items():
        vgl = pg.vergleiche(p, roh["Basisrate"])
        sag(f"  {n} kalibriert gegen Basisrate: Vorteil {vgl['vorteil']:+.5f} "
            f"(95 %: {vgl['ci_unten']:+.5f} bis {vgl['ci_oben']:+.5f})")
    sag()
    sag("Kalibrierungs-Bericht Boosting (kalibriert):")
    sag(kal.bericht_prognose(kalibriert["Boosting"]).text())

    # 4 Ensemble ----------------------------------------------------------------
    kopf("4  Ensemble (86)")
    div = es.diversitaet(kalibriert)
    sag(f"  Fehlerkorrelation {div['mittlere_korrelation']:.2f}, Uneinigkeit {div['uneinigkeit']:.3f}: {div['urteil']}")
    ens = es.kombiniere(kalibriert, "stacking")
    lohnt = es.lohnt_sich(ens, kalibriert)
    sag(lohnt[["vorteil", "ci_unten", "ci_oben"]].round(5).to_string())
    endgueltig = ens if lohnt.loc["bestes bisher", "ci_unten"] > 0 else kalibriert["Boosting"]
    sag(f"  Weiter mit: {endgueltig.name}")

    # 5 Waechter ----------------------------------------------------------------
    kopf("5  Waechter: Drift (89), Strukturbruch (82), Regime (81)")
    ueberw = dr.drift_ueberwachung(roh["Boosting"], X)
    sag("  " + dr.zusammenfassung(ueberw))
    bruch = sb.fehler_bruch(endgueltig)
    alarm = sb.alarme(bruch)
    sag(f"  Brueche in der Trefferquote erkannt: {len(alarm)} "
        f"{[str(t.date()) for t in alarm[-5:]]}")
    veraltet = sb.modell_veraltet(roh["Boosting"], alarm)
    rueck = sb.pelt(np.log(daten[ticker]["Close"]).diff())
    sag(f"  Rueckblick (PELT, nur zur Info): {len(rueck)} Brueche in der Gold-Schwankung, "
        f"letzte: {[str(t.date()) for t in rueck[-3:]]}")
    vola = rg.vola_regime(daten[ticker]["Close"])
    sag("  Gold halten je Vola-Phase:")
    r_gold = daten[ticker]["Close"].pct_change().fillna(0)
    sag(v.zeige(rg.nach_regime(r_gold, vola)[["CAGR", "Vola", "Sharpe", "MaxDD"]]))

    # 6 Enthaltung --------------------------------------------------------------
    kopf("6  Enthaltung (88)")
    entsch = en.entscheide(endgueltig, en.EnthaltungsRegeln(), streuung=ens.extra["streuung"],
                           sperren={"Drift": ueberw["sperre"], "Strukturbruch": veraltet})
    b = en.bewerte(entsch, endgueltig.ziel, h)
    sag(f"  Abdeckung (Tage mit Signal): {prozent(b.get('abdeckung'))}")
    sag(f"  Trefferquote alle Tage: {prozent(b.get('trefferquote_alle'))}   "
        f"nur Signal-Tage: {prozent(b.get('trefferquote_signal'))}")
    sag(f"  Gruende: {b.get('gruende')}")
    sag("  Abdeckungs-Kurve (je hoeher die verlangte Sicherheit, desto treffsicherer?):")
    d = endgueltig.bewertbar()
    sag(en.abdeckungs_kurve(d["p"], d["y"], horizont=h).round(3).to_string(index=False))

    # 7 Handel ------------------------------------------------------------------
    kopf("7  Handel mit Kosten (long / Cash), gehandelt am naechsten Morgen")
    w = pg.als_gewichte(entsch["signal"], ticker)
    sim = v.simuliere(daten, w, v.KostenModell())
    halten = v.simuliere(daten, v.halten_strategie({ticker: daten[ticker]}), v.KostenModell())
    ab_tag = endgueltig.wahrscheinlichkeit.first_valid_index()
    tab = v.benchmark_tabelle({"Modell + Enthaltung": sim.renditen.loc[ab_tag:],
                               "Gold halten": halten.renditen.loc[ab_tag:]})
    sag(v.zeige(tab))

    # 8 Ablation ----------------------------------------------------------------
    kopf("8  Ablation (90): bringt jede Merkmalsgruppe etwas? (logistisch, schneller)")
    if args.schnell:
        sag("  uebersprungen (--schnell)")
    else:
        abl = ab.ablation(X, y, pg.logistisch, gruppen=gruppen, durchlaeufe=1000, **lauf)
        sag(abl.text())

    # 9 Heute -------------------------------------------------------------------
    kopf("9  Heute")
    sag("  " + heute_ohne_belege(regel.entscheidungen(alles, h, ticker)))
    sag(f"  Das ist die feste Kette der Regel '{regel.NAME}' mit allen Kursen bis heute. Genau so stimmt die")
    sag("  Regel abends ab. Wie gut sie im Holdout war, zeigt dieses Programm mit Absicht nicht. Dafuer gibt")
    sag("  es nur eine Tuer: python regeln_pruefen.py --holdout (einmal, und erst nach einer Freigabe).")
    sag(f"\nLaufzeit: {time.perf_counter() - t0:.0f} s")
    with open(args.bericht, "w", encoding="utf-8") as f:
        f.write("\n".join(bericht))
    print(f"Bericht gespeichert: {args.bericht}")


if __name__ == "__main__":
    main()
