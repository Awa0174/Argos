"""
81  Market Regime Classifier - in welcher Marktphase sind wir?
============================================================

Viele Strategien funktionieren nur in bestimmten Phasen: Trendfolger im Trend,
Mean Reversion in ruhigen Seitwaertsmaerkten. Diese Datei teilt jeden Tag einer
Phase zu - immer nur mit dem, was an diesem Tag bekannt war.

  vola_regime()   ruhig / normal / unruhig: heutige Schwankung im Vergleich zur
                  BISHERIGEN Geschichte (Rang 0-100 %, nur Vergangenheit)
  trend_regime()  aufwaerts / abwaerts / seitwaerts (Lage zum Durchschnitt + Effizienz)
  GaussHMM        verstecktes Markov-Modell: lernt selbst 2-3 Zustaende mit eigener
                  Rendite und Schwankung und wie oft zwischen ihnen gewechselt wird.
                  Benutzt wird nur die GEFILTERTE Wahrscheinlichkeit P(Zustand heute | Daten bis heute).
                  (Die "geglaettete" Variante, die in vielen Tutorials steht, schaut in die Zukunft!)
  hmm_regime()    HMM im Walk-Forward: regelmaessig neu gelernt, nur mit Vergangenheit
  nach_regime()   Kennzahlen einer Strategie getrennt je Phase
  regime_filter() Strategie nur in erlaubten Phasen handeln lassen (Format validierung.py)
  regime_quelle() Phasen als Merkmale fuer die Prognosemodelle (merkmale.py)
"""
from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd

from modelle.merkmale import MerkmalsQuelle

TAGE_PRO_JAHR = 252


# ===========================================================================
# Einfache, regelbasierte Phasen
# ===========================================================================
def vola_rang(close: pd.Series, fenster: int = 20, min_historie: int = 252) -> pd.Series:
    """Rang der heutigen 20-Tage-Schwankung unter ALLEN bisherigen Werten (0 = ruhigster Tag
    bisher, 1 = unruhigster). Kein fester Schwellenwert, der aus der Zukunft stammt."""
    vol = np.log(close).diff().rolling(fenster).std()
    return vol.expanding(min_periods=min_historie).rank(pct=True)


def vola_regime(close: pd.Series, fenster: int = 20, grenzen: tuple[float, float] = (1 / 3, 2 / 3),
                min_historie: int = 252) -> pd.Series:
    r = vola_rang(close, fenster, min_historie)
    out = pd.Series(np.where(r <= grenzen[0], "ruhig", np.where(r >= grenzen[1], "unruhig", "normal")),
                    index=close.index, dtype=object)
    return out.where(r.notna())


def trend_regime(close: pd.Series, n: int = 100, effizienz_min: float = 0.25) -> pd.Series:
    """aufwaerts: ueber dem n-Tage-Schnitt UND Kurs bewegt sich zielstrebig (Effizienz),
    abwaerts: entsprechend darunter, sonst seitwaerts."""
    sma = close.rolling(n).mean()
    netto = (close - close.shift(n // 2)).abs()
    weg = close.diff().abs().rolling(n // 2).sum()
    eff = netto / weg.replace(0, np.nan)
    auf = (close > sma) & (eff >= effizienz_min)
    ab = (close < sma) & (eff >= effizienz_min)
    out = pd.Series(np.where(auf, "aufwaerts", np.where(ab, "abwaerts", "seitwaerts")),
                    index=close.index, dtype=object)
    return out.where(sma.notna() & eff.notna())


# ===========================================================================
# Verstecktes Markov-Modell (Gauss, diagonal) - reines numpy, laeuft auf der CPU
# ===========================================================================
class GaussHMM:
    """K versteckte Zustaende, je Zustand eine Normalverteilung (je Merkmal eigene Varianz).
    Gelernt mit Baum-Welch (EM). Zustaende werden nach Schwankung sortiert: 0 = ruhigster."""

    def __init__(self, zustaende: int = 2, iterationen: int = 200, toleranz: float = 1e-6, seed: int = 0,
                 verweil_prior: float = 0.0):
        self.k = zustaende
        self.iterationen = iterationen
        self.toleranz = toleranz
        self.seed = seed
        self.verweil_prior = verweil_prior      # zusaetzliche "Pseudo-Tage" im selben Zustand -> traegere Wechsel

    @staticmethod
    def _2d(x):
        x = np.asarray(x, float)
        return x[:, None] if x.ndim == 1 else x

    def _dichte(self, x):
        z = (x[:, None, :] - self.mittel[None]) ** 2 / self.varianz[None]
        log = -0.5 * (z + np.log(2 * np.pi * self.varianz[None])).sum(axis=2)
        return log

    def _vorwaerts(self, logb):
        n = len(logb)
        alpha = np.zeros((n, self.k))
        skal = np.zeros(n)
        m = logb.max(axis=1, keepdims=True)
        b = np.exp(logb - m)
        a = self.start * b[0]
        skal[0] = a.sum()
        alpha[0] = a / skal[0]
        for t in range(1, n):
            a = (alpha[t - 1] @ self.uebergang) * b[t]
            skal[t] = a.sum()
            alpha[t] = a / skal[t]
        return alpha, skal, b, m

    def fit(self, x) -> "GaussHMM":
        x = self._2d(x)
        x = x[~np.isnan(x).any(axis=1)]
        n, d = x.shape
        rng = np.random.default_rng(self.seed)
        # Start: Zustaende nach Groesse der Abweichung (Quantile) - stabil und reproduzierbar
        staerke = np.abs(x - x.mean(axis=0)).sum(axis=1)
        grenzen = np.quantile(staerke, np.linspace(0, 1, self.k + 1))
        zuord = np.clip(np.searchsorted(grenzen, staerke, side="right") - 1, 0, self.k - 1)
        gesamt_var = x.var(axis=0) + 1e-12
        self.mittel = np.array([x[zuord == j].mean(axis=0) if (zuord == j).any() else x.mean(axis=0)
                                for j in range(self.k)])
        self.varianz = np.array([x[zuord == j].var(axis=0) + 1e-6 * gesamt_var if (zuord == j).sum() > 1
                                 else gesamt_var for j in range(self.k)])
        self.mittel += rng.normal(0, 1e-6, self.mittel.shape)
        self.uebergang = np.full((self.k, self.k), 0.05 / max(1, self.k - 1))
        np.fill_diagonal(self.uebergang, 0.95)
        self.start = np.full(self.k, 1.0 / self.k)
        alt = -np.inf
        for _ in range(self.iterationen):
            logb = self._dichte(x)
            alpha, skal, b, m = self._vorwaerts(logb)
            ll = float(np.log(skal).sum() + m.sum())
            beta = np.ones((n, self.k))
            for t in range(n - 2, -1, -1):
                beta[t] = (self.uebergang @ (b[t + 1] * beta[t + 1])) / skal[t + 1]
            gamma = alpha * beta
            gamma /= gamma.sum(axis=1, keepdims=True)
            xi = (alpha[:-1, :, None] * self.uebergang[None] * (b[1:] * beta[1:])[:, None, :]
                  / skal[1:, None, None]).sum(axis=0)
            xi += np.eye(self.k) * self.verweil_prior
            self.uebergang = xi / xi.sum(axis=1, keepdims=True)
            self.start = gamma[0]
            gew = gamma.sum(axis=0) + 1e-12
            self.mittel = (gamma.T @ x) / gew[:, None]
            self.varianz = (gamma.T @ x ** 2) / gew[:, None] - self.mittel ** 2
            self.varianz = np.maximum(self.varianz, 1e-4 * gesamt_var)
            if ll - alt < self.toleranz * abs(ll):
                break
            alt = ll
        self.log_likelihood = ll
        reihenfolge = np.argsort(self.varianz.sum(axis=1))
        self.mittel, self.varianz = self.mittel[reihenfolge], self.varianz[reihenfolge]
        self.uebergang = self.uebergang[np.ix_(reihenfolge, reihenfolge)]
        self.start = self.start[reihenfolge]
        return self

    def filtern(self, x) -> np.ndarray:
        """P(Zustand heute | Beobachtungen bis heute). Zeilen mit NaN: Vorhersage aus gestern."""
        x = self._2d(x)
        n = len(x)
        out = np.full((n, self.k), np.nan)
        vorher = self.start
        for t in range(n):
            prior = vorher if t == 0 else vorher @ self.uebergang
            if np.isnan(x[t]).any():
                out[t] = prior
            else:
                logb = self._dichte(x[t:t + 1])[0]
                w = prior * np.exp(logb - logb.max())
                out[t] = w / w.sum()
            vorher = out[t]
        return out

    def mittlere_dauer(self) -> np.ndarray:
        """Erwartete Tage je Aufenthalt in jedem Zustand = 1 / (1 - Verbleib-Wahrscheinlichkeit)."""
        return 1 / np.maximum(1 - np.diag(self.uebergang), 1e-9)


def hmm_regime(renditen: pd.Series, zustaende: int = 2, start: int = 756, neu_alle: int = 252,
               zusatz: pd.DataFrame | None = None, **hmm) -> pd.DataFrame:
    """Walk-Forward-HMM. An jedem Stichtag i wird nur mit Daten VOR i gelernt; danach werden
    die Tage i bis zum naechsten Stichtag gefiltert (der Filter laeuft von Beginn an, nutzt
    also ebenfalls nur Vergangenheit). Spalten: p_0 ... p_{K-1} (0 = ruhigster), zustand.

    Achtung: Die Zustaende sind RELATIV zur bisher gesehenen Geschichte. Kannte das Training
    noch keine echte Krise, heisst "Zustand 1" nur "etwas unruhiger als sonst"."""
    x = renditen.to_frame("r") if zusatz is None else pd.concat([renditen.rename("r"), zusatz], axis=1)
    werte = x.values
    out = pd.DataFrame(np.nan, index=x.index, columns=[f"p_{j}" for j in range(zustaende)])
    for i in range(start, len(x), neu_alle):
        lern = werte[:i]
        lern = lern[~np.isnan(lern).any(axis=1)]
        if len(lern) < 250:
            continue
        m = GaussHMM(zustaende, **hmm).fit(lern)
        bis = min(len(x), i + neu_alle)
        gefiltert = m.filtern(werte[:bis])
        out.iloc[i:bis] = gefiltert[i:bis]
    out["zustand"] = out.values.argmax(axis=1).astype(float)
    out.loc[out.iloc[:, 0].isna(), "zustand"] = np.nan
    return out


# ===========================================================================
# Auswertung und Filter
# ===========================================================================
def nach_regime(renditen: pd.Series, regime: pd.Series) -> pd.DataFrame:
    """Kennzahlen einer Strategie je Phase. regime[t] ist am Abend von t bekannt; die Rendite,
    die man damit erzielen kann, ist die von t+1 -> deshalb wird regime um einen Tag verschoben."""
    from validierung import kennzahlen
    phase = regime.shift(1).reindex(renditen.index)
    zeilen = {}
    for name in [p for p in pd.unique(phase.dropna())]:
        r = renditen[phase == name]
        zeilen[name] = {**kennzahlen(r), "Anteil": len(r) / phase.notna().sum()}
    return pd.DataFrame(zeilen).T.sort_index()


def wechsel_statistik(regime: pd.Series) -> dict:
    """Wie oft wechselt die Phase? Sehr haeufige Wechsel = Etikett ist eher Rauschen."""
    r = regime.dropna()
    if r.empty:
        return {"wechsel_pro_jahr": np.nan, "mittlere_dauer_tage": np.nan}
    wechsel = int((r != r.shift()).sum() - 1)
    return {"wechsel_pro_jahr": wechsel / (len(r) / TAGE_PRO_JAHR),
            "mittlere_dauer_tage": len(r) / max(1, wechsel + 1)}


def regime_filter(strategie: Callable, regime: pd.Series, erlaubt: set | list) -> Callable:
    """Neue Strategie-Funktion: Gewichte der alten, aber 0 an Tagen ausserhalb der erlaubten Phasen.
    Gleicher Zeitpunkt wie die Gewichte (Abend t), gehandelt wird wie immer erst am Morgen t+1."""
    erlaubt = set(erlaubt)

    def gefiltert(daten, params):
        w = strategie(daten, params)
        ok = regime.reindex(w.index).isin(erlaubt)
        return w.mul(ok.astype(float), axis=0)
    return gefiltert


def regime_quelle(ticker: str, mit_hmm: bool = True) -> MerkmalsQuelle:
    """Phasen als Zahlen fuer die Prognosemodelle (Gruppe 'Regime' fuer die Ablation)."""
    def bauen(handelstage, daten):
        c = daten[ticker]["Close"].reindex(handelstage)
        m = pd.DataFrame(index=handelstage)
        m["vola_rang"] = vola_rang(c)
        t = trend_regime(c)
        m["trend"] = t.map({"aufwaerts": 1.0, "abwaerts": -1.0, "seitwaerts": 0.0})
        if mit_hmm:
            h = hmm_regime(np.log(c).diff(), 2)
            m["hmm_unruhig"] = h["p_1"]
        return m
    return MerkmalsQuelle("regime", bauen, gruppe="Regime", beschreibung="Vola-Rang, Trendphase, HMM")
