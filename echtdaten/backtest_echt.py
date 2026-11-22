"""
Erster Backtest mit ECHTEN Kursen: SMA 200 gegen Kaufen und Halten, nach Kosten
==============================================================================

Start (im Ordner trading_ki, .venv aktiv, vorher einmal python -m echtdaten.starten --nur kurse):
    python -m echtdaten.backtest_echt                  SPY und GLD
    python -m echtdaten.backtest_echt --ticker SPY     nur SPY
    python -m echtdaten.backtest_echt --stand 2026-11-21   mit dem Kursstand, der an dem Tag abgerufen war

Was gerechnet wird:
  - Regel: Schlusskurs ueber seinem 200-Tage-Durchschnitt -> investiert, sonst Cash (validierung.sma_strategie).
    Nur sma=200. Es wird an NICHTS gedreht: Jede weitere Variante mit echten Kursen waere ein Versuch,
    den nur regeln_pruefen.py im Versuchsbuch mitzaehlt.
  - Entschieden am Abend, gehandelt zur Eroeffnung am naechsten Tag (validierung.simuliere, "open").
  - Kosten: validierung.KostenModell() (0,12 % je Kauf oder Verkauf plus 1 Waehrungseinheit je Order bei 10.000).
    Dazu der Stresstest mit doppelten und dreifachen Kosten.
  - Benchmark: Kaufen und Halten desselben Werts, gleiche Kosten, gleicher Zeitraum.
  - Holdout: Die letzten 20 % der Zeit bleiben zu, genau die Grenze von validierung.teile_holdout(daten, 0.2)
    auf Yahoo-Kursen ab 2005, wie in der Regel-Zentrale. Auch die Grafik endet davor.

Ergebnis: echtdaten/ergebnisse/backtest_sma200_JJJJ-MM-TT.md (+ .png). Darf ins Repo.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import pandas as pd

import validierung as v

from . import archiv
from . import quellen as q

ERGEBNISSE = Path(__file__).parent / "ergebnisse"
START = "2005-01-01"             # wie alternativ.basis.lade_kurse in der Regel-Zentrale
SMA = 200
HOLDOUT_ANTEIL = 0.2


def bereinigt(tab: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """Open/High/Low/Close mit dem Faktor Adj Close / Close umrechnen (so wie yfinance auto_adjust=True).
    Der Abstand Kurs zu 200-Tage-Schnitt aendert sich dadurch nicht: Der Faktor ist bis zur naechsten
    Dividende fest und verschiebt Kurs und Schnitt fast gleich. Rueckgabe: (Tabelle, Hinweis)."""
    t = tab.copy()
    hinweis = ""
    if "Adj Close" in t.columns and t["Adj Close"].notna().any():
        faktor = t["Adj Close"] / t["Close"]
        for s in ("Open", "High", "Low", "Close"):
            t[s] = t[s] * faktor
    else:
        hinweis = "ohne 'Adj Close' (z. B. Stooq): Dividenden fehlen, Halten sieht schlechter aus als es war"
    t = t.loc[t.index >= pd.Timestamp(START), ["Open", "High", "Low", "Close"]].dropna()
    return t, hinweis


def rechnen(kurse: pd.DataFrame, ticker: str, kosten: v.KostenModell | None = None,
            stress: tuple = (0, 1, 2, 3), bootstrap: int = 2000) -> dict:
    """Rechnet alles NUR auf der Zeit vor dem Holdout. Rueckgabe: Zahlen fuer den Bericht."""
    kosten = kosten or v.KostenModell()
    entw, holdout_start = v.teile_holdout({ticker: kurse}, HOLDOUT_ANTEIL)
    assert entw[ticker].index.max() < holdout_start          # Schutz: nichts aus dem Holdout
    gewichte = v.sma_strategie(entw, {"sma": SMA})
    halten = v.halten_strategie(entw)
    # Vergleich erst ab dem Tag, an dem es den 200-Tage-Schnitt gibt (vorher kann die Regel nichts tun)
    erster = entw[ticker]["Close"].rolling(SMA).mean().first_valid_index()
    regel = v.simuliere(entw, gewichte, kosten, "open")
    bench = v.simuliere(entw, halten.loc[erster:], kosten, "open")
    r_regel, r_bench = regel.renditen.loc[erster:], bench.renditen.loc[erster:]
    tabelle = v.benchmark_tabelle({"SMA 200": r_regel, "Kaufen und Halten": r_bench})
    tabelle["Kosten/Jahr"] = [float(regel.kosten.loc[erster:].mean() * v.TAGE_PRO_JAHR),
                              float(bench.kosten.loc[erster:].mean() * v.TAGE_PRO_JAHR)]
    brutto = v.kennzahlen(regel.brutto.loc[erster:])
    stress_tab = {}
    for f in stress:
        s = v.simuliere(entw, gewichte, kosten.mal(f), "open").renditen.loc[erster:]
        stress_tab[f"Kosten x{f}"] = v.kennzahlen(s)
    vorteil = v.vorteil_gegen(r_regel, r_bench, durchlaeufe=bootstrap)
    orders = int((regel.gewichte.loc[erster:].diff().abs() > 1e-9).sum().sum())
    tage = len(r_regel)
    sh = tabelle.loc["SMA 200", "Sharpe"]
    return {
        "ticker": ticker, "von": str(r_regel.index.min().date()), "bis": str(r_regel.index.max().date()),
        "holdout_start": str(pd.Timestamp(holdout_start).date()), "tage": tage,
        "tabelle": tabelle, "brutto": brutto, "stress": pd.DataFrame(stress_tab).T,
        "vorteil": vorteil, "orders": orders,
        "im_markt": float(regel.gewichte.loc[erster:].iloc[:, 0].mean()),
        "unsicherheit": v.sharpe_unsicherheit(sh, tage),
        "kurve_regel": (1 + r_regel).cumprod(), "kurve_bench": (1 + r_bench).cumprod(),
    }


def _p(x) -> str:
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.2%}".replace(".", ",")


def _z(x, n=2) -> str:
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.{n}f}".replace(".", ",")


def urteil(e: dict) -> str:
    t = e["tabelle"]
    d_sharpe = e["vorteil"].sharpe_jahr
    p = e["vorteil"].p_wert
    cagr_r, cagr_b = t.loc["SMA 200", "CAGR"], t.loc["Kaufen und Halten", "CAGR"]
    dd_r, dd_b = t.loc["SMA 200", "MaxDD"], t.loc["Kaufen und Halten", "MaxDD"]
    saetze = []
    if p < 0.05 and d_sharpe > 0:
        saetze.append(f"Nach Kosten hat SMA 200 einen hoeheren Sharpe als Halten (+{_z(d_sharpe)}), und der "
                      f"Zufall erklaert das nur selten (p = {_z(p, 3)}).")
    elif d_sharpe > 0:
        saetze.append(f"Der Sharpe von SMA 200 liegt um {_z(d_sharpe)} hoeher, aber das kann Zufall sein "
                      f"(p = {_z(p, 3)}, Schwelle 0,05). Ein messbarer Vorteil ist das noch nicht.")
    else:
        saetze.append(f"Nach Kosten ist SMA 200 nicht besser als Halten (Sharpe-Unterschied {_z(d_sharpe)}, "
                      f"p = {_z(p, 3)}). Das ist ein ehrliches negatives Ergebnis.")
    saetze.append(f"Rendite pro Jahr: Regel {_p(cagr_r)}, Halten {_p(cagr_b)}. Groesster Verlust vom Hoch: "
                  f"Regel {_p(dd_r)}, Halten {_p(dd_b)}.")
    if dd_r > dd_b:
        saetze.append("Die Regel verliert also weniger in Krisen. Das ist ihr eigentlicher Nutzen, nicht mehr Rendite.")
    return " ".join(saetze)


def bericht(ergebnisse: list[dict], quellen_info: dict, heute: str) -> str:
    z = [f"# Erster Backtest mit echten Kursen ({heute})", "",
         "Regel: SMA 200 (ueber dem 200-Tage-Schnitt investiert, sonst Cash), entschieden am Abend, gehandelt zur "
         "Eroeffnung am naechsten Tag, nach Kosten. Benchmark: Kaufen und Halten desselben Werts. Nur sma=200, "
         "an nichts gedreht. Die letzten 20 % der Zeit (Holdout) sind nicht angesehen.", ""]
    for e in ergebnisse:
        info = quellen_info[e["ticker"]]
        t = e["tabelle"]
        z += [f"## {e['ticker']}", "",
              f"**Kurz:** {urteil(e)}", "",
              f"- Zeitraum: {e['von']} bis {e['bis']} ({e['tage']} Handelstage). Holdout ab {e['holdout_start']}: "
              "nicht angesehen.",
              f"- Daten: {info['herkunft']}, abgerufen {info['abruf_utc']}, SHA-256 `{info['sha256'][:16]}`, "
              f"Abdruck `{info.get('abdruck', '')}`." + (f" Achtung: {info['hinweis']}." if info.get("hinweis") else ""),
              f"- Orders: {e['orders']}, Zeit im Markt: {_p(e['im_markt'])}.", "",
              "| | Rendite/Jahr | Schwankung | Sharpe | groesster Verlust | Kosten/Jahr |",
              "|---|---|---|---|---|---|"]
        for name in t.index:
            z.append(f"| {name} | {_p(t.loc[name, 'CAGR'])} | {_p(t.loc[name, 'Vola'])} | {_z(t.loc[name, 'Sharpe'])} "
                     f"| {_p(t.loc[name, 'MaxDD'])} | {_p(t.loc[name, 'Kosten/Jahr'])} |")
        z += ["", f"Sharpe der Regel: {_z(t.loc['SMA 200', 'Sharpe'])} plus/minus {_z(e['unsicherheit'])} "
              "(95-%-Bereich). Ohne Kosten waere er " + _z(e["brutto"]["Sharpe"]) + ".",
              f"Sharpe-Unterschied Regel minus Halten: {_z(e['vorteil'].sharpe_jahr)}, p = {_z(e['vorteil'].p_wert, 3)} "
              "(gepaarter Block-Bootstrap, validierung.vorteil_gegen).", "",
              "Kostenstresstest der Regel:", "",
              "| Kosten | Rendite/Jahr | Sharpe | groesster Verlust |", "|---|---|---|---|"]
        for name, zeile in e["stress"].iterrows():
            z.append(f"| {name.replace('Kosten ', '')} | {_p(zeile['CAGR'])} | {_z(zeile['Sharpe'])} | {_p(zeile['MaxDD'])} |")
        z += ["", f"![Verlauf {e['ticker']}](backtest_sma200_{heute}_{e['ticker']}.png)", ""]
    z += ["## Was dieser Test nicht zeigt", "",
          "- Kein Blick in den Holdout. Ob die Regel dort traegt, entscheidet nur `regeln_pruefen.py --holdout`, einmal.",
          "- Keine Steuern, kein Zins auf Cash (Cash bringt hier 0 %). Mit Zins saehe die Regel etwas besser aus.",
          "- Paper Trading handelt CFDs (US500, XAUUSD) mit Spread und Uebernachtkosten, nicht den ETF. "
          "Die echten Kosten misst erst das Auftragsbuch.",
          "- Diese Rechnung steht nicht im Versuchsbuch der Regel-Zentrale. Sie rechnet nur die Standardfassung, "
          "die dort ohnehin geprueft wird.", ""]
    return "\n".join(z)


def grafik(e: dict, pfad: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.plot(e["kurve_bench"].index, e["kurve_bench"].values, label="Kaufen und Halten", color="#888888")
    ax.plot(e["kurve_regel"].index, e["kurve_regel"].values, label="SMA 200 nach Kosten", color="#1f6fb4")
    ax.set_yscale("log")
    ax.set_title(f"{e['ticker']}: 1 Einheit am {e['von']} (Holdout ab {e['holdout_start']} nicht gezeigt)")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(pfad, dpi=110)
    plt.close(fig)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="SMA 200 gegen Kaufen und Halten, echte Kurse, nach Kosten")
    p.add_argument("--ticker", nargs="+", default=["SPY", "GLD"])
    p.add_argument("--stand", help="Kursstand JJJJ-MM-TT aus dem Archiv (Standard: neuester Abruf)")
    args = p.parse_args(argv)
    heute = archiv.jetzt_utc().strftime("%Y-%m-%d")
    ergebnisse, info = [], {}
    for t in args.ticker:
        roh, eintrag = q.kurse_aus_archiv(t, args.stand)
        kurse, hinweis = bereinigt(roh)
        info[t] = {**eintrag, "herkunft": eintrag.get("adresse") or "yahoo",
                   "hinweis": "; ".join(x for x in (eintrag.get("hinweis"), hinweis) if x)}
        print(f"{t}: {len(kurse)} Tage aus dem Abruf {eintrag['abruf_utc']} ...")
        ergebnisse.append(rechnen(kurse, t))
    ERGEBNISSE.mkdir(exist_ok=True)
    for e in ergebnisse:
        grafik(e, ERGEBNISSE / f"backtest_sma200_{heute}_{e['ticker']}.png")
    text = bericht(ergebnisse, info, heute)
    pfad = ERGEBNISSE / f"backtest_sma200_{heute}.md"
    pfad.write_text(text, encoding="utf-8")
    print(text)
    print(f"\nBericht: {pfad}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
