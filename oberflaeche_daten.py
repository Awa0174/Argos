"""
Datenbruecke fuer die Oberflaeche: rechnet die vorhandenen Bausteine durch und schreibt
alles, was die Oberflaeche anzeigen soll, in EINE Datei: daten.json.

Die Oberflaeche (Ordner oberflaeche/, TypeScript) rechnet selbst nichts. Sie liest nur
diese Datei und malt Diagramme daraus. So bleibt die ganze Logik in Python.

Normalerweise startest du das nicht direkt, sondern ueber oberflaeche_starten.py.
Direkt geht auch:
  python oberflaeche_daten.py --demo     kuenstliche Kurse, ohne Internet (schnell, zum Ausprobieren)
  python oberflaeche_daten.py            echte Yahoo-Tagesdaten

Jeder Abschnitt laeuft fuer sich. Geht einer schief, steht der Fehler in daten.json und
die Oberflaeche zeigt ihn an. Die anderen Abschnitte kommen trotzdem.

Sicherheit: Hier wird NICHT mit MetaTrader verbunden und nichts gehandelt. Paper Trading wird
nur aus den Dateien gelesen, die paper_trading_mt5.py ohnehin schreibt. Kontonummern und
Zugangsdaten kommen nicht in daten.json.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import subprocess
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

ORDNER = Path(__file__).parent
ZIELE = [ORDNER / "oberflaeche" / "public" / "daten.json",     # fuer "npm run dev"
         ORDNER / "oberflaeche" / "fertig" / "daten.json"]     # fuer oberflaeche_starten.py
TESTDATEIEN = ["test_risiko", "test_validierung", "test_paper_trading", "test_signale", "test_makro"]
BERICHTE = ["abendbericht.txt", "regeln_bericht.txt", "validierung_bericht.txt", "signale_bericht.txt", "makro_bericht.txt", "risiko_protokoll.txt",
            "unternehmen/lieferplan_bericht.txt"]
MAX_PUNKTE = 600            # so viele Punkte je Linie reichen fuer ein scharfes Diagramm


# ---------------------------------------------------------------------------
# Kleine Helfer: pandas -> einfache Listen, die JSON versteht
# ---------------------------------------------------------------------------
def zahl(x):
    """NaN und Unendlich gibt es in JSON nicht -> None (in TypeScript: null)."""
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else round(x, 6)


def ausduennen(df: pd.DataFrame | pd.Series) -> pd.DataFrame | pd.Series:
    """Bei 5000 Tagen nur jeden n-ten Tag behalten (der letzte Tag bleibt immer drin)."""
    if len(df) <= MAX_PUNKTE:
        return df
    schritt = math.ceil(len(df) / MAX_PUNKTE)
    auswahl = list(range(0, len(df), schritt))
    if auswahl[-1] != len(df) - 1:
        auswahl.append(len(df) - 1)
    return df.iloc[auswahl]


def kurve(spalten: dict[str, pd.Series]) -> list[dict]:
    """Mehrere Zeitreihen -> [{"datum": "2020-01-02", "A": 1.0, "B": 1.1}, ...]"""
    df = ausduennen(pd.DataFrame(spalten).dropna(how="all"))
    zeilen = []
    for datum, werte in df.iterrows():
        zeile = {"datum": str(pd.Timestamp(datum).date())}
        zeile.update({k: zahl(w) for k, w in werte.items()})
        zeilen.append(zeile)
    return zeilen


def kennzahlen(renditen: pd.Series) -> dict:
    import validierung as v
    return {k: zahl(w) for k, w in v.kennzahlen(renditen).items()}


def equity(renditen: pd.Series) -> pd.Series:
    return (1 + renditen.fillna(0.0)).cumprod()


def drawdown(werte: pd.Series) -> pd.Series:
    return werte / werte.cummax() - 1


# ---------------------------------------------------------------------------
# Abschnitte - jeder gibt ein dict zurueck
# ---------------------------------------------------------------------------
def abschnitt_tests() -> dict:
    """Fuehrt jede Testdatei einzeln aus und zaehlt bestanden / fehlgeschlagen."""
    ergebnisse = []
    for name in TESTDATEIEN:
        if not (ORDNER / f"{name}.py").exists():
            continue
        start = time.time()
        lauf = subprocess.run([sys.executable, "-m", "unittest", name], cwd=ORDNER,
                              capture_output=True, text=True, timeout=600)
        text = lauf.stderr + lauf.stdout
        anzahl = re.search(r"Ran (\d+) test", text)
        fehler = re.search(r"failures=(\d+)", text)
        fehler2 = re.search(r"errors=(\d+)", text)
        n = int(anzahl.group(1)) if anzahl else 0
        kaputt = (int(fehler.group(1)) if fehler else 0) + (int(fehler2.group(1)) if fehler2 else 0)
        ergebnisse.append({
            "datei": f"{name}.py", "anzahl": n, "fehlgeschlagen": kaputt,
            "ok": lauf.returncode == 0, "sekunden": round(time.time() - start, 1),
            "ausgabe": "" if lauf.returncode == 0 else text[-3000:],
        })
    return {"dateien": ergebnisse}


def abschnitt_status() -> dict | None:
    """Bestandsaufnahme der 90 Bausteine, falls status/bausteine.json existiert."""
    datei = ORDNER / "status" / "bausteine.json"
    if not datei.exists():
        return None
    return json.loads(datei.read_text(encoding="utf-8"))


def abschnitt_backtest(demo: bool) -> dict:
    """erster_backtest.py: SMA 200 gegen Kaufen und Halten (SPY).
    Mit echten Kursen nur auf den Entwicklungsdaten: Der Holdout (letzte 20 %) bleibt zu, denn dieselbe
    Regel steht als "SMA 200 (SPY)" in der Regel-Zentrale und hat dort eine Schlusspruefung."""
    import erster_backtest as eb
    holdout_ab = None
    if demo:
        from backtest_mit_risiko import demo_daten
        kurs = demo_daten(["SPY"], "2005-01-03", tage=5200, seed=7)["SPY"]["Close"]
    else:
        kurs, holdout_start = eb.ohne_holdout(eb.lade_kurse(eb.TICKER, eb.START))
        holdout_ab = str(holdout_start.date())
    df = eb.backtest(kurs, eb.SMA_TAGE, eb.KOSTEN)
    return {
        "ticker": eb.TICKER, "sma_tage": eb.SMA_TAGE,
        "von": str(df.index[0].date()), "bis": str(df.index[-1].date()), "holdout_ab": holdout_ab,
        "trades": int(df["position"].diff().abs().sum()),
        "kennzahlen": {f"SMA {eb.SMA_TAGE}": kennzahlen(df["strategie"]),
                       "Kaufen und Halten": kennzahlen(df["rendite"])},
        "kurve": kurve({f"SMA {eb.SMA_TAGE}": df["equity_strategie"],
                        "Kaufen und Halten": df["equity_halten"]}),
        "kurs": kurve({"Kurs": df["kurs"], "SMA": df["sma"]}),
    }


def abschnitt_risiko(demo: bool) -> dict:
    """backtest_mit_risiko.py: dieselbe Regel, aber jede Order durch risiko.py.
    Mit echten Kursen nur auf den Entwicklungsdaten, der Holdout (letzte 20 %) bleibt zu (wie oben)."""
    import backtest_mit_risiko as b
    import validierung as v
    from risiko import RisikoEinstellungen, RisikoManager, lade_termine
    werte = list(b.WERTE)
    holdout_ab = None
    if demo:
        daten = b.demo_daten(werte, "2015-01-01")
    else:
        daten, holdout_start = v.teile_holdout(b.lade_ohlc(werte, b.START), 0.2)
        holdout_ab = str(holdout_start.date())
    termine = ORDNER / "termine.csv"
    risiko = RisikoManager(RisikoEinstellungen(), termine=lade_termine(termine) if termine.exists() else [])
    df = b.backtest(daten, risiko).iloc[b.SMA_TAGE:]
    halten = pd.DataFrame({t: d["Close"] for t, d in daten.items()}).loc[df.index[0]:].pct_change().mean(axis=1)
    konto = df["konto"]
    halten_konto = b.START_KAPITAL * equity(halten)

    stichworte = ["Exposure-Budget", "Gesamtrisiko", "Klumpenrisiko", "halbe Groesse", "Event-Sperre",
                  "Tagesverlust", "neue Trades gesperrt", "Spread", "Slippage-Schutz", "Stop bei",
                  "NOTAUS", "KAUFSPERRE", "Technischer Fehler"]
    zaehler = {w: sum(w in z for z in risiko.protokoll) for w in stichworte}
    e = risiko.e
    einstellungen = {k: (zahl(w) if isinstance(w, (int, float)) and not isinstance(w, bool) else str(w))
                     for k, w in vars(e).items() if not k.startswith("_")}
    return {
        "werte": b.WERTE, "start_kapital": b.START_KAPITAL,
        "von": str(df.index[0].date()), "bis": str(df.index[-1].date()), "holdout_ab": holdout_ab,
        "trades": df.attrs.get("trades"),
        "kennzahlen": {"SMA200 mit Risiko": kennzahlen(konto.pct_change()),
                       "Gleichgewichtet halten": kennzahlen(halten)},
        "kurve": kurve({"SMA200 mit Risiko": konto, "Gleichgewichtet halten": halten_konto}),
        "drawdown": kurve({"SMA200 mit Risiko": drawdown(konto), "Gleichgewichtet halten": drawdown(halten_konto)}),
        "eingriffe": [{"art": k, "anzahl": n} for k, n in zaehler.items()],
        "protokoll_ende": risiko.protokoll[-30:],
        "einstellungen": einstellungen,
    }


def abschnitt_signale(demo: bool) -> dict:
    """Gold-Signale (21-30): Lagebild heute + Verlauf jedes Signals mit Standard-Parametern.
    Die Ergebnisse (Kurven, Tabelle) nur auf den Entwicklungsdaten - der Holdout (letzte 20 %) bleibt zu,
    wie in signale_validieren.py. Das Lagebild liest dagegen alle Daten bis heute: Es zeigt, was die Signale
    gerade melden, und nicht, wie gut sie im Holdout gewesen waeren."""
    import signale as s
    import validierung as v
    daten = s.demo_daten() if demo else s.lade_daten()
    lage = {k: (w if isinstance(w, str) else zahl(w) if not isinstance(w, bool) else str(w))
            for k, w in s.lagebild(daten).items()}
    entw, holdout_start = v.teile_holdout(daten, 0.2)
    kosten = v.KostenModell()
    gold = {s.GOLD: entw[s.GOLD]}
    halten = v.simuliere(entw, v.halten_strategie(gold), kosten).renditen
    linien = {"Gold halten": halten}
    tabelle = []
    for name, (strategie, _gitter, standard, _ohne) in s.katalog().items():
        try:
            sim = v.simuliere(entw, strategie(entw, standard), kosten)
            linien[name] = sim.renditen
            zeile = {"signal": name, "parameter": json.dumps(standard), "trades": sim.trades,
                     "investiert": zahl((sim.gewichte.abs().sum(axis=1) > 0).mean())}
            zeile.update(kennzahlen(sim.renditen.iloc[260:]))
        except ValueError as fehler:
            zeile = {"signal": name, "fehler": str(fehler)}
        tabelle.append(zeile)
    start = halten.index[260]
    return {
        "lagebild": lage,
        "holdout_ab": str(holdout_start.date()),
        "tabelle": tabelle,
        "kurve": kurve({n: equity(r.loc[start:]) for n, r in linien.items()}),
        "gold": kurve({"GLD": daten[s.GOLD]["Close"]}),
    }


def abschnitt_validierung(demo: bool) -> dict:
    """Kern von validierung_starten.py: Walk-Forward, Benchmarks, Monte-Carlo, Signifikanz."""
    import validierung as v
    import validierung_starten as vs
    daten = vs.lade(demo)
    fehler = v.pruefe_lookahead(v.sma_strategie, daten, {"sma": 200})
    entw, holdout_start = v.teile_holdout(daten, vs.HOLDOUT_ANTEIL)
    entw_index = next(iter(entw.values())).index

    def bewerte(params):
        return v.simuliere(entw, v.sma_strategie(entw, params), vs.KOSTEN).renditen

    wf = v.walk_forward(bewerte, vs.GITTER, entw_index, training_jahre=4, test_jahre=1,
                        vorlauf_tage=vs.VORLAUF)
    oos = wf.oos_renditen
    von, bis = oos.index[0], oos.index[-1]
    halten = v.simuliere(entw, v.halten_strategie(entw), vs.KOSTEN).renditen.loc[von:bis]
    sma200 = bewerte({"sma": 200}).loc[von:bis]
    stress = v.kosten_stresstest(v.sma_strategie, entw, {"sma": 200}, vs.KOSTEN)
    mc = v.monte_carlo(oos, durchlaeufe=2000, jahre=10)
    mcb = v.monte_carlo_bericht(mc, dd_grenze=0.20)
    alle_sharpes = [v.sharpe(r.loc[entw_index[vs.VORLAUF]:]) for r in wf.renditen_je_param.values()]
    psr, dsr = v.sharpe_test(oos), v.deflated_sharpe(oos, alle_sharpes)
    zufall = v.zufallstest(entw, v.sma_strategie(entw, {"sma": 200}), vs.KOSTEN, durchlaeufe=300)

    # Histogramm der Monte-Carlo-Endwerte (wie viele von 2000 Verlaeufen enden wo?)
    zaehlung, kanten = np.histogram(mc["Endwert"], bins=30)
    histogramm = [{"von": zahl(kanten[i]), "bis": zahl(kanten[i + 1]), "anzahl": int(zaehlung[i])}
                  for i in range(len(zaehlung))]
    pruefungen = [
        ("Kein Blick in die Zukunft (11)", not fehler),
        ("Walk-Forward-Effizienz >= 0,5 (12)", wf.effizienz >= 0.5),
        ("Monte-Carlo: Verlust-Wahrscheinlichkeit < 10 % (13)", mcb["Wahrscheinlichkeit Verlust"] < 0.10),
        ("Ueberlebt doppelte Kosten (Sharpe > 0) (14)", stress.loc["Kosten x2", "Sharpe"] > 0),
        ("Besser als Halten (Sharpe) (15)", v.sharpe(oos) > v.sharpe(halten)),
        ("Deflated Sharpe signifikant (19)", dsr.signifikant),
        ("Timing besser als Zufall (19)", zufall.signifikant),
    ]
    return {
        "werte": vs.WERTE,
        "entwicklung": f"{entw_index[0].date()} bis {entw_index[-1].date()}",
        "holdout_ab": str(holdout_start.date()),
        "walk_forward": [{k: (zahl(w) if isinstance(w, float) else w) for k, w in z.items()}
                         for z in wf.tabelle.to_dict("records")],
        "effizienz": zahl(wf.effizienz), "parameter_stabil": bool(wf.parameter_stabil),
        "kurve": kurve({"Walk-Forward SMA": equity(oos), "Einfache Regel SMA 200": equity(sma200),
                        "Gleichgewichtet halten": equity(halten)}),
        "kosten_stress": [{"stufe": i, **{k: zahl(stress.loc[i, k]) for k in ["CAGR", "Sharpe", "MaxDD"]}}
                          for i in stress.index],
        "monte_carlo": {k: zahl(w) for k, w in mcb.items()},
        "histogramm": histogramm,
        "signifikanz": [{"test": n, "p": zahl(x.p_wert), "signifikant": bool(x.signifikant),
                         "beschreibung": x.beschreibung}
                        for n, x in [("Sharpe > 0?", psr), ("Nach Abzug der Versuche (Deflated)", dsr),
                                     ("Timing besser als Zufall?", zufall)]],
        "pruefungen": [{"name": n, "ok": bool(ok)} for n, ok in pruefungen],
    }


def abschnitt_paper() -> dict:
    """Paper Trading: liest nur die Dateien, die paper_trading_mt5.py schreibt. Verbindet NICHT mit MT5."""
    ergebnis = {"notaus": (ORDNER / "NOTAUS.txt").exists(), "kaufsperre": (ORDNER / "KAUFSPERRE.txt").exists(),
                "konto": [], "protokoll": [], "zustand": None}
    konto = ORDNER / "paper_konto.csv"
    if konto.exists():
        from paper_trading_mt5 import konto_lesen    # feste Datumsformate, vertraegt eine in Excel gespeicherte Datei
        df = konto_lesen(konto)
        if len(df):
            ergebnis["konto"] = kurve({"Equity": df, "Drawdown": drawdown(df)})
    protokoll = ORDNER / "paper_protokoll.csv"
    if protokoll.exists():
        import regeln as rg
        kopf, zeilen, _ = rg.protokoll_zeilen(protokoll)         # halbe Zeilen (Abbruch) werden uebersprungen
        ergebnis["protokoll"] = [dict(zip(kopf, z)) for z in zeilen[-100:]]
    zustand = ORDNER / "paper_zustand.json"
    if zustand.exists():
        ergebnis["zustand"] = json.loads(zustand.read_text(encoding="utf-8"))
    return ergebnis


def abschnitt_berichte() -> list[dict]:
    """Die Text-Berichte der Startskripte, so wie sie sind (falls schon einmal erzeugt)."""
    liste = []
    studien = sorted((p for ordner in ("referenz", "ereignisse")
                      for p in (ORDNER / ordner / "ergebnisse").glob("*.md") if "demo" not in p.stem),
                     key=lambda p: p.stat().st_mtime, reverse=True)
    for name in [*BERICHTE, *(str(p.relative_to(ORDNER)) for p in studien)]:
        datei = ORDNER / name
        if datei.exists():
            liste.append({"datei": name, "geaendert": dt.datetime.fromtimestamp(datei.stat().st_mtime)
                          .strftime("%Y-%m-%d %H:%M"), "text": datei.read_text(encoding="utf-8")[-60_000:]})
    pilot = ORDNER / "unternehmen" / "zulieferer_pilot.json"
    if pilot.exists():
        daten = json.loads(pilot.read_text(encoding="utf-8"))
        text = ["Umsatzwachstum zum Vorjahr im ersten vollen Zuliefererquartal nach der Kundenmeldung.",
                "Eine Kürzung bedeutet mindestens 10 % weniger Kundeninvestitionen als im Vorjahresquartal.",
                "Explorativer Vergleich vor Juli 2022 mit einem Firmenpaar je Branche."]
        for branche, paar in daten.items():
            text.append(f"\n{branche}: {paar['kunde']} / {paar['zulieferer']}")
            for gruppe, werte in paar.get("gruppen", {}).items():
                if werte["anzahl"]:
                    bezeichnung = {"kuerzung": "Mit Kürzung", "vergleich": "Vergleichsquartale"}[gruppe]
                    median = f"{werte['median'] * 100:+.1f}".replace(".", ",")
                    text.append(f"{bezeichnung} · {werte['anzahl']} Quartale · Median {median} %")
        liste.append({"datei": "Zuliefererstudie", "geaendert": dt.datetime.fromtimestamp(pilot.stat().st_mtime)
                      .strftime("%Y-%m-%d %H:%M"), "text": "\n".join(text)})
    return liste


# ---------------------------------------------------------------------------
# Alles zusammen
# ---------------------------------------------------------------------------
def erzeugen(demo: bool, mit_tests: bool = True) -> dict:
    ergebnis = {"erzeugt": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "demo": demo, "abschnitte": {}}
    schritte = [
        ("status", abschnitt_status),
        ("backtest", lambda: abschnitt_backtest(demo)),
        ("risiko", lambda: abschnitt_risiko(demo)),
        ("signale", lambda: abschnitt_signale(demo)),
        ("validierung", lambda: abschnitt_validierung(demo)),
        ("paper", abschnitt_paper),
        ("berichte", abschnitt_berichte),
    ]
    if mit_tests:
        schritte.insert(0, ("tests", abschnitt_tests))
    for name, funktion in schritte:
        start = time.time()
        print(f"  {name:<12}", end=" ", flush=True)
        try:
            inhalt = {"ok": True, "daten": funktion()}
            print(f"ok ({time.time() - start:.1f} s)")
        except BaseException as fehler:          # auch SystemExit (z. B. "Keine Daten erhalten")
            if isinstance(fehler, KeyboardInterrupt):
                raise
            inhalt = {"ok": False, "fehler": f"{type(fehler).__name__}: {fehler}",
                      "details": traceback.format_exc()[-3000:]}
            print(f"FEHLER: {fehler}")
        inhalt["sekunden"] = round(time.time() - start, 1)
        ergebnis["abschnitte"][name] = inhalt
    return ergebnis


def schreiben(ergebnis: dict) -> list[Path]:
    text = json.dumps(ergebnis, ensure_ascii=False, allow_nan=False)
    geschrieben = []
    for ziel in ZIELE:
        if ziel.parent.exists():
            from validierung import schreibe_sicher
            schreibe_sicher(ziel, text)
            geschrieben.append(ziel)
    return geschrieben


if __name__ == "__main__":
    demo = "--demo" in sys.argv
    print(f"Rechne Daten fuer die Oberflaeche ({'KUENSTLICHE Kurse' if demo else 'echte Yahoo-Daten'}) ...")
    pfade = schreiben(erzeugen(demo, mit_tests="--ohne-tests" not in sys.argv))
    for p in pfade:
        print(f"geschrieben: {p.relative_to(ORDNER)}")
