"""
Erster Backtest: Trendfolge mit gleitendem Durchschnitt (SMA 200)
Regel: Liegt der Schlusskurs ueber seinem 200-Tage-Durchschnitt, sind wir investiert,
sonst halten wir Cash. Vergleich mit einfachem Kaufen und Halten.

Installation:  pip install yfinance pandas matplotlib
Start:         python erster_backtest.py

Die letzten 20 % der Zeit zeigt dieses Programm nicht (siehe ohne_holdout).
"""
import numpy as np
import pandas as pd
import yfinance as yf
import matplotlib.pyplot as plt

# ---- Einstellungen ----
TICKER = "SPY"           # S&P-500-ETF; probiere auch "URTH" (MSCI World) oder "BTC-USD"
START = "2005-01-01"
SMA_TAGE = 200
KOSTEN = 0.001           # 0,1 % Kosten pro Kauf oder Verkauf (Gebuehr + Spread)
HOLDOUT_ANTEIL = 0.2     # die letzten 20 % der Zeit bleiben zu, wie ueberall im Projekt


def lade_kurse(ticker: str, start: str) -> pd.Series:
    """Laedt bereinigte Tages-Schlusskurse (Dividenden und Splits eingerechnet)."""
    daten = yf.download(ticker, start=start, auto_adjust=True, progress=False)
    if daten.empty:
        raise SystemExit(f"Keine Daten fuer {ticker} erhalten. Internet oder Ticker pruefen.")
    return daten["Close"].squeeze().dropna()


def ohne_holdout(kurs: pd.Series, anteil: float = HOLDOUT_ANTEIL) -> tuple[pd.Series, pd.Timestamp]:
    """Die letzten 'anteil' der Zeit abschneiden. Rueckgabe: (Kurse davor, erster Tag des Holdouts).

    Warum: Die Regel "SMA 200 (SPY)" steht auch in der Regel-Zentrale (regeln_pruefen.py). Dort bleibt der
    letzte Teil der Zeit verschlossen (Holdout) und wird nur EINMAL fuer die Schlusspruefung geoeffnet.
    Zeigt dieses Programm die Kurve bis heute, kennst du das Ergebnis schon vorher, und die Schlusspruefung
    ist nicht mehr blind. Die Grenze ist dieselbe wie in validierung.teile_holdout()."""
    start = kurs.index[int(len(kurs) * (1 - anteil))]
    return kurs.loc[kurs.index < start], start


def backtest(kurs: pd.Series, sma_tage: int, kosten: float) -> pd.DataFrame:
    df = pd.DataFrame({"kurs": kurs})
    df["rendite"] = df["kurs"].pct_change()
    df["sma"] = df["kurs"].rolling(sma_tage).mean()

    # Signal am Tagesende: 1 = investiert, 0 = Cash
    df["signal"] = (df["kurs"] > df["sma"]).astype(int)

    # WICHTIG: Wir handeln erst am naechsten Tag -> shift(1).
    # Ohne shift wuerden wir heute schon den heutigen Schlusskurs kennen (Look-ahead-Bias).
    df["position"] = df["signal"].shift(1).fillna(0)

    # Kosten fallen an, wenn sich die Position aendert
    wechsel = df["position"].diff().abs().fillna(0)
    df["strategie"] = df["position"] * df["rendite"] - wechsel * kosten

    df = df.dropna(subset=["sma"])  # Zeit vor dem ersten SMA-Wert weglassen
    df["equity_strategie"] = (1 + df["strategie"]).cumprod()
    df["equity_halten"] = (1 + df["rendite"]).cumprod()
    return df


def kennzahlen(renditen: pd.Series) -> dict:
    equity = (1 + renditen).cumprod()
    jahre = len(renditen) / 252
    cagr = equity.iloc[-1] ** (1 / jahre) - 1
    vola = renditen.std() * np.sqrt(252)
    sharpe = renditen.mean() / renditen.std() * np.sqrt(252)  # ohne risikofreien Zins
    max_dd = (equity / equity.cummax() - 1).min()
    return {
        "CAGR": f"{cagr:6.2%}",
        "Volatilitaet": f"{vola:6.2%}",
        "Sharpe": f"{sharpe:6.2f}",
        "Max Drawdown": f"{max_dd:6.2%}",
    }


if __name__ == "__main__":
    kurs, holdout_start = ohne_holdout(lade_kurse(TICKER, START))
    df = backtest(kurs, SMA_TAGE, KOSTEN)

    print(f"\n{TICKER} von {df.index[0].date()} bis {df.index[-1].date()}")
    print(f"Die Zeit ab {holdout_start.date()} bleibt zu (Holdout, die letzten {HOLDOUT_ANTEIL * 100:.0f} %). "
          f"Sie gehoert der Schlusspruefung")
    print("in regeln_pruefen.py. Wer sie hier schon ansieht, kennt das Ergebnis vorher.")
    print("Trades:", int(df["position"].diff().abs().sum()))
    tabelle = pd.DataFrame({
        f"SMA {SMA_TAGE}": kennzahlen(df["strategie"]),
        "Kaufen und Halten": kennzahlen(df["rendite"]),
    })
    print(tabelle)

    df[["equity_strategie", "equity_halten"]].plot(
        logy=True, title=f"{TICKER}: SMA {SMA_TAGE} vs. Kaufen und Halten")
    plt.ylabel("Wert von 1 Euro (log)")
    plt.tight_layout()
    plt.show()
