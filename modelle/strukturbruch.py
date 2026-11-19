"""
82  Change Point Detection - wann hat sich die Welt veraendert?
=============================================================

Ein Modell lernt Zusammenhaenge aus der Vergangenheit. Bricht ein Zusammenhang
(neue Zinspolitik, Krise, Marktstruktur), gelten seine Annahmen nicht mehr - auch
wenn die Merkmale selbst unauffaellig aussehen (das waere Drift, Idee 89).

  bocpd()            Bayesian Online Change Point Detection (Adams & MacKay 2007).
                     Laeuft Tag fuer Tag und nutzt NUR Vergangenheit -> fuer Signale geeignet.
                     Liefert je Tag: Wahrscheinlichkeit fuer einen Bruch in den letzten k Tagen,
                     wahrscheinlichste "Laufzeit" seit dem letzten Bruch.
  alarme()           Tage, an denen ein Bruch gemeldet wird (mit Mindestabstand)
  pelt()             Rueckblick-Analyse (PELT, Killick et al. 2012): findet ALLE Bruchstellen
                     einer abgeschlossenen Reihe. Schaut in die Zukunft -> NUR fuer Berichte!
  fehler_bruch()     BOCPD auf den taeglichen Prognosefehlern eines Modells: merkt, wenn ein
                     Modell ploetzlich schlechter wird (Fehler erst nach 'horizont' Tagen bekannt)
  modell_veraltet()  Sperr-Serie fuer die Enthaltung (88): Bruch NACH dem Trainingsende
                     des gueltigen Modells -> kein Signal bis zum naechsten Training mit
                     genug Daten nach dem Bruch.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from modelle.prognose import Prognose


def _student_t_log(x, mu, var, nu):
    """Log-Dichte der Student-t-Verteilung (Vorhersage im Normal-Gamma-Modell)."""
    from scipy.special import gammaln          # kommt mit scikit-learn mit
    return (gammaln((nu + 1) / 2) - gammaln(nu / 2)
            - 0.5 * np.log(np.pi * nu * var) - (nu + 1) / 2 * np.log1p((x - mu) ** 2 / (nu * var)))


class _NormalGamma:
    """Mittelwert und Schwankung unbekannt; Vorhersage = Student-t."""

    def __init__(self, anfang: np.ndarray, kappa0: float = 1.0, alpha0: float = 2.0):
        self.prior = (float(anfang.mean()), kappa0, alpha0, (float(anfang.var()) + 1e-12) * (alpha0 - 1))
        self.p = [np.array([v]) for v in self.prior]

    def log_vorhersage(self, v):
        mu, kappa, alpha, beta = self.p
        return _student_t_log(v, mu, beta * (kappa + 1) / (alpha * kappa), 2 * alpha)

    def lernen(self, v, R):
        mu, kappa, alpha, beta = self.p
        neu = ((kappa * mu + v) / (kappa + 1), kappa + 1, alpha + 0.5,
               beta + kappa * (v - mu) ** 2 / (2 * (kappa + 1)))
        self.p = [np.concatenate([[p0], q])[:R] for p0, q in zip(self.prior, neu)]


class _BetaBernoulli:
    """Ja/Nein-Beobachtungen (z. B. 'Prognose-Richtung stimmte'); Vorhersage = a / (a + b)."""

    def __init__(self, anfang: np.ndarray, staerke: float = 4.0):
        m = float(np.clip(anfang.mean(), 0.05, 0.95))
        self.prior = (m * staerke, (1 - m) * staerke)
        self.p = [np.array([v]) for v in self.prior]

    def log_vorhersage(self, v):
        a, b = self.p
        return np.log(np.where(v > 0.5, a, b) / (a + b))

    def lernen(self, v, R):
        a, b = self.p
        neu = (a + (v > 0.5), b + (v <= 0.5))
        self.p = [np.concatenate([[p0], q])[:R] for p0, q in zip(self.prior, neu)]


def bocpd(x: pd.Series, hazard: float = 1 / 1000, max_lauf: int = 1500, anlauf: int = 60,
          k: int = 60, modell: str = "normal") -> pd.DataFrame:
    """Bayesian Online Change Point Detection.
    modell "normal":    Bruch in Mittelwert ODER Schwankung (Normal-Gamma, Vorhersage Student-t)
    modell "bernoulli": Bruch in einer Ja/Nein-Quote (z. B. Trefferquote eines Modells)

    hazard   A-priori-Wahrscheinlichkeit eines Bruchs pro Tag (1/1000 = etwa alle 4 Jahre).
             Mit 1/250 gab es auf kuenstlichen Daten ohne Bruch ~4x so viele Fehlalarme.
    anlauf   die ersten Tage legen die Groessenordnung (Prior) fest; in den ersten anlauf + k
             Tagen gibt es kein Ergebnis
    max_lauf laengere Laufzeiten werden zusammengefasst (Tempo, Speicher)
    k        Spalte p_bruch = Wahrscheinlichkeit, dass der letzte Bruch hoechstens k Tage her ist

    Spalten: p_bruch, laufzeit (wahrscheinlichste Tage seit Bruch), laufzeit_mittel."""
    werte = x.values.astype(float)
    n = len(werte)
    out = pd.DataFrame(np.nan, index=x.index, columns=["p_bruch", "laufzeit", "laufzeit_mittel"])
    ok = ~np.isnan(werte)
    erste = np.flatnonzero(ok)
    if len(erste) < anlauf + 2:
        return out
    anfang = werte[erste[:anlauf]]
    beob = _NormalGamma(anfang) if modell == "normal" else _BetaBernoulli(anfang)
    p_lauf = np.array([1.0])
    log_h, log_1mh = math.log(hazard), math.log1p(-hazard)
    gesehen, ruhe = 0, anlauf + k               # vorher ist JEDE Laufzeit kurz -> kein Ergebnis
    for t in range(erste[0], n):
        if not ok[t]:
            if gesehen >= ruhe:
                out.iloc[t] = out.iloc[t - 1]
            continue
        gesehen += 1
        v = werte[t]
        logpred = beob.log_vorhersage(v)
        log_p = np.log(np.maximum(p_lauf, 1e-300)) + logpred
        neu = np.concatenate([[np.logaddexp.reduce(log_p + log_h)], log_p + log_1mh])
        p_neu = np.exp(neu - np.logaddexp.reduce(neu))
        if len(p_neu) > max_lauf:             # aelteste Laufzeiten zusammenfassen
            p_neu[max_lauf - 1] += p_neu[max_lauf:].sum()
            p_neu = p_neu[:max_lauf]
        beob.lernen(v, max_lauf)
        p_lauf = p_neu
        if gesehen >= ruhe:
            laeufe = np.arange(len(p_lauf))
            out.iloc[t] = [float(p_lauf[:k + 1].sum()), float(laeufe[np.argmax(p_lauf)]),
                           float((laeufe * p_lauf).sum())]
    return out


def alarme(ergebnis: pd.DataFrame, schwelle: float = 0.6, min_abstand: int = 120) -> list[pd.Timestamp]:
    """Tage, an denen p_bruch die Schwelle ueberschreitet (nach einem Alarm 'min_abstand' Tage Ruhe).
    Gemeldet wird der Tag der ERKENNUNG; der geschaetzte Bruch liegt 'laufzeit' Tage davor.
    Gemessen auf kuenstlichen Daten (Standardwerte): ~1 Fehlalarm je 25 Jahre ohne Bruch,
    Erkennung nach 10 bis 35 Tagen bei Mittelwert-Sprung 0,8 Sd oder Verdopplung der Schwankung."""
    tage, letzter = [], -10 ** 9
    p = ergebnis["p_bruch"].values
    for i, w in enumerate(p):
        if not np.isnan(w) and w > schwelle and i - letzter >= min_abstand:
            tage.append(ergebnis.index[i])
            letzter = i
    return tage


# ===========================================================================
# Rueckblick: PELT (schaut in die Zukunft!)
# ===========================================================================
def pelt(x: pd.Series, strafe: float | None = None, min_abstand: int = 20) -> list[pd.Timestamp]:
    """Alle Bruchstellen (Mittelwert und Varianz) einer abgeschlossenen Reihe.
    Kosten eines Abschnitts = Laenge * log(Varianz) (negative Log-Likelihood einer Normalverteilung).
    strafe: Preis je zusaetzlichem Bruch; Standard 3 * log(n) (eher vorsichtig).
    NUR fuer Rueckblicke ('Wann waren die Brueche?'), NIE als Signal - nutzt die ganze Reihe."""
    w = x.dropna()
    v = w.values.astype(float)
    n = len(v)
    if n < 2 * min_abstand:
        return []
    strafe = 3 * math.log(n) if strafe is None else strafe
    s1 = np.r_[0, np.cumsum(v)]
    s2 = np.r_[0, np.cumsum(v * v)]
    boden = 1e-8 * (v.var() + 1e-12)

    def kosten(a, b):                     # Abschnitt v[a:b]
        m = b - a
        var = (s2[b] - s2[a]) / m - ((s1[b] - s1[a]) / m) ** 2
        return m * np.log(np.maximum(var, boden))

    F = np.full(n + 1, np.inf)
    F[0] = -strafe
    letzte = np.zeros(n + 1, dtype=int)
    kandidaten = [0]
    for t in range(min_abstand, n + 1):
        ks = np.array([c for c in kandidaten if t - c >= min_abstand])
        if len(ks) == 0:
            continue
        werte = F[ks] + kosten(ks, t) + strafe
        j = int(np.argmin(werte))
        F[t], letzte[t] = werte[j], ks[j]
        # Pruning: Kandidaten, die nie mehr gewinnen koennen, entfernen
        behalten = ks[F[ks] + kosten(ks, t) <= F[t]]
        kandidaten = list(behalten) + [c for c in kandidaten if t - c < min_abstand] + [t]
    punkte, t = [], n
    while t > 0:
        t = letzte[t]
        if t > 0:
            punkte.append(t)
    return [w.index[p] for p in sorted(punkte)]


# ===========================================================================
# Anbindung an Prognosen und Enthaltung
# ===========================================================================
def fehler_bruch(prognose: Prognose, **kw) -> pd.DataFrame:
    """BOCPD auf der Trefferquote des Modells (Richtung stimmte: ja/nein). Ob Tag t ein Treffer
    war, weiss man erst an t+horizont - die Reihe wird deshalb um 'horizont' Tage verschoben.
    (Der Log-Loss selbst ist stark schief verteilt; das Normal-Modell meldete darauf zu oft Brueche.)
    Bei Horizont h > 1 ueberlappen die Ziele: benachbarte Treffer haengen zusammen, BOCPD nimmt aber
    unabhaengige Beobachtungen an. Deshalb zaehlt nur jeder h-te Tag (auf kuenstlichen Daten mit h=5
    sonst ~26 statt ~1 Fehlalarm in 17 Jahren). k und hazard werden passend umgerechnet."""
    h = max(1, prognose.horizont)
    d = pd.DataFrame({"p": prognose.wahrscheinlichkeit, "y": prognose.ziel})
    treffer = pd.Series(np.nan, index=d.index)
    m = d.notna().all(axis=1)
    treffer[m] = ((d.loc[m, "p"] >= 0.5) == (d.loc[m, "y"] == 1)).astype(float)
    if h > 1:
        treffer[np.arange(len(treffer)) % h != 0] = np.nan
        kw.setdefault("k", max(12, 60 // h))
        kw.setdefault("hazard", min(0.5, h / 1000))
        kw.setdefault("anlauf", max(30, 60 // h))
    return bocpd(treffer.shift(h), modell="bernoulli", **kw)


def modell_veraltet(prognose: Prognose, bruch_tage: list, min_nachher: int = 126) -> pd.Series:
    """True an Tagen, an denen das gueltige Modell VOR einem bereits erkannten Bruch trainiert
    wurde oder nach dem Bruch noch keine 'min_nachher' Tage Trainingsdaten hatte.
    bruch_tage: Erkennungs-Tage aus alarme() (nicht pelt - das kennt die Zukunft)."""
    idx = prognose.wahrscheinlichkeit.index
    sperre = pd.Series(False, index=idx)
    if prognose.trainings.empty or not bruch_tage:
        return sperre
    brueche = pd.DatetimeIndex(sorted(bruch_tage))
    for _, t in prognose.trainings.iterrows():
        abschnitt = idx[(idx >= t["ab"]) & (idx <= t["bis"])]
        for tag in abschnitt:
            bekannt = brueche[brueche <= tag]
            if len(bekannt) == 0:
                continue
            letzter = bekannt[-1]
            nachher = ((idx > letzter) & (idx <= t["train_bis"])).sum()
            if nachher < min_nachher:
                sperre[tag] = True
    return sperre
