"""
Trend-Korb: EINE Trendregel ueber zehn Maerkte, geprueft als EIN Portfolio.
=============================================================================

Warum das? Eine Trendregel auf EINEM Markt (z. B. SMA 200 auf Gold) hat einen kleinen und sehr
unsicheren Vorteil: Ein einzelner Markt kann jahrelang ohne brauchbaren Trend laufen. Verteilt man
dieselbe einfache Regel auf viele verschiedene Maerkte, mittelt sich das Pech einzelner Maerkte
heraus. Geprueft wird deshalb nicht jeder Markt einzeln, sondern der ganze Korb als eine Regel.

Die Regel (mit Absicht ohne Stellschraube, damit es nichts zu "optimieren" gibt):
  - Zehn Maerkte, jeder bekommt denselben festen Platz: ein Zehntel des Kontos.
  - Nachgesehen wird nur am ersten Handelstag eines Monats (weniger Orders, weniger Kosten).
  - Liegt der Schlusskurs ueber dem Durchschnitt der letzten 200 Handelstage, wird der Platz belegt,
    sonst bleibt er Cash. Bis zum naechsten Monatsersten aendert sich nichts.
  - Nur Kaufen oder Cash, kein Leerverkauf, kein Hebel.

Vergleich fuer Pruefung 3: derselbe Korb mit denselben Plaetzen, einfach gehalten (korb_halten).
So misst die Pruefung nur, was die Trendregel bringt - nicht, was die Auswahl der Maerkte bringt.

Die Idee und was sie widerlegt, steht in HYPOTHESEN.md unter "Trend-Korb".
Gehandelt wird der Korb noch nicht: Bei MT5 fehlen fuer die meisten Maerkte die Symbole. Er laeuft
im Schattenbetrieb mit (regeln_stimmen.csv).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

NAME = "Trend-Korb (10 Maerkte)"

# Yahoo-Symbol -> was es ist. Alles grosse, breit gestreute US-Fonds, die es seit spaetestens
# Februar 2006 gibt. Keine Einzelrohstoff-Fonds (die verlieren durch das staendige Erneuern
# ihrer Terminkontrakte systematisch an Wert).
MAERKTE = {
    "SPY": "Aktien USA, grosse Firmen",
    "IWM": "Aktien USA, kleine Firmen",
    "EFA": "Aktien Industrielaender ohne USA",
    "EEM": "Aktien Schwellenlaender",
    "VNQ": "Immobilien-Aktien USA",
    "IEF": "US-Staatsanleihen 7 bis 10 Jahre",
    "TLT": "US-Staatsanleihen ueber 20 Jahre",
    "LQD": "Unternehmensanleihen USA",
    "GLD": "Gold",
    "DBC": "Rohstoff-Korb",
}
PLATZ = 1 / len(MAERKTE)         # Anteil am Konto je Markt
STANDARD = {"sma": 200}
GITTER = [STANDARD]              # genau EINE Variante
START = "2006-02-06"             # DBC, der juengste Fonds im Korb, startete am 3. Februar 2006
VORLAUF = 260                    # so viele Tage, bis der 200-Tage-Durchschnitt sicher existiert


def entscheidungstage(index: pd.DatetimeIndex) -> np.ndarray:
    """True am ersten Handelstag jedes Monats.

    Das ist am Tag selbst erkennbar (der Vortag lag in einem anderen Monat). Den LETZTEN Handelstag
    eines Monats erkennt man dagegen erst im Nachhinein - das waere ein Blick in die Zukunft.
    Der allererste Tag der Daten zaehlt nicht (man weiss nicht, ob davor schon derselbe Monat lief)."""
    monat = np.asarray(index.month)
    erster = np.empty(len(index), dtype=bool)
    erster[0] = False
    erster[1:] = monat[1:] != monat[:-1]
    return erster


def strategie(daten: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    """Gewichte je Tag und Markt: PLATZ (ein Zehntel), wenn der Markt beim letzten Monatsersten
    ueber seinem Durchschnitt lag, sonst 0."""
    close = pd.DataFrame({t: daten[t]["Close"] for t in MAERKTE})
    ueber = (close > close.rolling(params["sma"]).mean()).astype(float)
    ueber[~entscheidungstage(close.index)] = np.nan       # zwischen den Stichtagen: keine neue Entscheidung
    return ueber.ffill().fillna(0.0) * PLATZ              # letzte Entscheidung gilt weiter; davor Cash


def korb_halten(daten: dict[str, pd.DataFrame], params: dict | None = None) -> pd.DataFrame:
    """Vergleich: denselben Korb mit denselben Plaetzen einfach halten (immer voll investiert)."""
    index = daten[next(iter(MAERKTE))].index
    return pd.DataFrame(PLATZ, index=index, columns=list(MAERKTE))


def angleichen(daten: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Nur Tage behalten, an denen ALLE Maerkte Kurse haben (gemeinsamer Kalender, gemeinsamer Start)."""
    gemeinsam = None
    for t in MAERKTE:
        tage = daten[t].dropna().index
        gemeinsam = tage if gemeinsam is None else gemeinsam.intersection(tage)
    return {t: daten[t].loc[gemeinsam] for t in MAERKTE}


def lade(demo: bool = False) -> dict[str, pd.DataFrame]:
    """Kurse aller zehn Maerkte. Fehlt auch nur einer, wird NICHT mit einem kleineren Korb
    weitergerechnet - das waere eine andere Regel als die aufgeschriebene."""
    if demo:
        from backtest_mit_risiko import demo_daten
        return demo_daten(list(MAERKTE), START, tage=5200, seed=21)
    from alternativ.basis import lade_kurse
    kurse = lade_kurse(list(MAERKTE), start=START)
    fehlen = [t for t in MAERKTE if t not in kurse]
    if fehlen:
        raise SystemExit(f"Trend-Korb: Kurse fehlen fuer {', '.join(fehlen)}. Der Korb wird nur vollstaendig geprueft.")
    return angleichen(kurse)


def stand(daten: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Zum Anschauen: Welche Plaetze sind heute belegt?"""
    g = strategie(daten, STANDARD).iloc[-1]
    return pd.DataFrame({"Markt": [MAERKTE[t] for t in MAERKTE],
                         "belegt": ["ja" if g[t] > 0 else "-" for t in MAERKTE]}, index=list(MAERKTE))


if __name__ == "__main__":
    import sys
    kurse = lade(demo="--demo" in sys.argv)
    print(f"Trend-Korb, Stand {next(iter(kurse.values())).index[-1].date()}"
          f"{' (KUENSTLICHE Kurse)' if '--demo' in sys.argv else ''}:")
    print(stand(kurse).to_string())
