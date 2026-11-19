"""
88  Uncertainty-Aware Abstention - "Ich weiss es nicht" als gueltige Antwort
=========================================================================

Ein Modell gibt IMMER eine Zahl aus, auch wenn es nichts weiss. Diese Schicht
entscheidet, ob die Zahl gut genug belegt ist, um danach zu handeln.
Kein Signal ist ausdruecklich erlaubt und oft die beste Entscheidung.

Pruefungen je Tag (die erste, die zuschlaegt, steht in 'grund'):
  1. keine Prognose        Modell noch nicht trainiert
  2. Sperre                ein anderer Waechter meldet Alarm: Drift (89), Strukturbruch (82),
                           unpassendes Regime (81), Notaus ... (beliebige True/False-Serien)
  3. Vorsprung             Wahrscheinlichkeit zu nah an 50 %
  4. Modelle uneinig       Streuung zwischen Ensemble-Mitgliedern (86) zu gross
  5. Belege                Wie oft lag das Modell FRUEHER richtig, wenn es aehnlich sicher war?
                           Gezaehlt werden nur vergangene Tage, deren Ausgang schon feststand.
                           Die UNTERE Grenze des 95-%-Intervalls dieser Trefferquote muss ueber
                           der Messlatte + kosten_aufschlag liegen. Messlatte = 50 % oder, falls
                           hoeher, die Quote von stumpfem Raten derselben Richtung im selben
                           Zeitraum (in Aufwaertsmaerkten trifft "steigt" auch ohne Koennen oft). Wenige Belege -> breites Intervall -> kein Signal.
                           Bei Horizont h zaehlen n Tage nur wie n/h unabhaengige Faelle.

Ergebnis: Tabelle mit p, richtung (+1/-1), signal (+1/-1/0), grund, beleg_quote, beleg_unten, beleg_n.
signal laesst sich mit prognose.als_gewichte() direkt in validierung.simuliere() stecken.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from modelle.kalibrierung import wilson
from modelle.prognose import Prognose, block_indizes

GRUENDE = ["signal", "keine Prognose", "Sperre", "Vorsprung zu klein", "Modelle uneinig",
           "zu wenig Belege", "Belege schwach"]


@dataclass
class EnthaltungsRegeln:
    min_vorsprung: float = 0.03       # |p - 0.5| mindestens (0.03 -> unter 53 % / ueber 47 % kein Signal)
    kosten_aufschlag: float = 0.0     # benoetigte Trefferquote ueber 50 % hinaus (Kosten, Sicherheitsmarge)
    nachbarschaft: float = 0.05       # "aehnlich sicher" = Sicherheit +- nachbarschaft
    min_belege: int = 60              # so viele EFFEKTIVE vergangene Faelle mindestens
    max_streuung: float | None = 0.08  # Standardabweichung der Ensemble-Prognosen
    z: float = 1.96                   # 95 %-Intervall; 1.64 = 90 % (lockerer)
    getrennt_nach_richtung: bool = True  # Steigt- und Faellt-Prognosen getrennt pruefen
    belege_fenster: int | None = None  # nur die letzten N Tage als Belege (None = alle); kuerzer =
    #                                    reagiert schneller, wenn ein Modell nachlaesst, braucht aber Daten


def _belege(p: np.ndarray, y: np.ndarray, horizont: int, regeln: EnthaltungsRegeln
            ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Fuer jeden Tag i: Trefferquote frueherer, aehnlich sicherer Prognosen (nur Tage j mit
    j + horizont <= i - 1, also Ausgang am Abend vor i bekannt) und die 'Raten-Quote':
    wie oft haette man im selben Zeitraum mit stumpfem Raten dieser Richtung getroffen."""
    n = len(p)
    sicher = np.abs(p - 0.5)
    seite = np.sign(p - 0.5)
    treffer = np.where(seite > 0, y == 1, y == 0).astype(float)
    bekannt = ~np.isnan(p) & ~np.isnan(y)
    quote, unten, anzahl = np.full(n, np.nan), np.full(n, np.nan), np.zeros(n)
    raten = np.full(n, np.nan)
    for i in range(n):
        if np.isnan(p[i]):
            continue
        ende = i - horizont                       # j <= i-1-horizont
        if ende <= 0:
            continue
        zeitraum = bekannt[:ende].copy()
        if regeln.belege_fenster is not None:
            zeitraum[: max(0, ende - regeln.belege_fenster)] = False
        if zeitraum.any():
            steigt = (y[:ende][zeitraum] == 1).mean()
            raten[i] = steigt if seite[i] > 0 else 1 - steigt
        m = zeitraum & (np.abs(sicher[:ende] - sicher[i]) <= regeln.nachbarschaft)
        if regeln.getrennt_nach_richtung:
            m &= seite[:ende] == seite[i]
        k = int(m.sum())
        if k == 0:
            continue
        t = treffer[:ende][m].sum()
        n_eff = k / max(1, horizont)
        quote[i] = t / k
        unten[i] = wilson(quote[i] * n_eff, n_eff, regeln.z)[0]
        anzahl[i] = n_eff
    return quote, unten, anzahl, raten


def entscheide(prognose: Prognose, regeln: EnthaltungsRegeln | None = None,
               streuung: pd.Series | None = None, sperren: dict[str, pd.Series] | None = None
               ) -> pd.DataFrame:
    """Signal oder Enthaltung fuer jeden Tag. Die Prognose sollte kalibriert sein
    (kalibrierung.kalibriere_walk_forward), sonst bedeutet 'Vorsprung' wenig.
    sperren: Name -> True/False-Serie (True = an diesem Tag kein Signal)."""
    regeln = regeln or EnthaltungsRegeln()
    idx = prognose.wahrscheinlichkeit.index
    p = prognose.wahrscheinlichkeit.values.astype(float)
    y = prognose.ziel.reindex(idx).values.astype(float)
    quote, unten, anzahl, raten = _belege(p, y, prognose.horizont, regeln)

    richtung = np.where(np.isnan(p), 0, np.where(p >= 0.5, 1, -1))
    grund = np.array(["signal"] * len(p), dtype=object)
    detail = np.array([""] * len(p), dtype=object)

    def setze(maske, text, details=None):
        frei = (grund == "signal") & maske
        grund[frei] = text
        if details is not None:
            detail[frei] = np.asarray(details, dtype=object)[frei]

    setze(np.isnan(p), "keine Prognose")
    for name, serie in (sperren or {}).items():
        s = serie.reindex(idx).fillna(False).astype(bool).values
        setze(s, "Sperre", np.array([name] * len(p), dtype=object))
    setze(np.abs(p - 0.5) < regeln.min_vorsprung, "Vorsprung zu klein")
    if streuung is not None and regeln.max_streuung is not None:
        st = streuung.reindex(idx).values.astype(float)
        setze(~np.isnan(st) & (st > regeln.max_streuung), "Modelle uneinig",
              np.array([f"Streuung {v:.3f}" for v in st], dtype=object))
    setze(anzahl < regeln.min_belege, "zu wenig Belege",
          np.array([f"{a:.0f} effektive Faelle" for a in anzahl], dtype=object))
    # Messlatte: 50 % ODER stumpfes Raten derselben Richtung, je nachdem was hoeher ist.
    # Steigt Gold an 54 % aller Tage, ist "steigt" mit 54 % Treffern noch KEIN Koennen.
    schwelle = np.fmax(0.5, np.nan_to_num(raten, nan=0.5)) + regeln.kosten_aufschlag
    setze(~(unten > schwelle), "Belege schwach",
          np.array([f"Trefferquote {q:.1%}, untere Grenze {u:.1%}, Messlatte {sw:.1%}" if not np.isnan(q) else ""
                    for q, u, sw in zip(quote, unten, schwelle)], dtype=object))

    signal = np.where(grund == "signal", richtung, 0)
    return pd.DataFrame({"p": p, "richtung": richtung, "signal": signal, "grund": grund,
                         "detail": detail, "beleg_quote": quote, "beleg_unten": unten,
                         "beleg_n": anzahl, "messlatte": schwelle}, index=idx)


# ===========================================================================
# Auswertung: Hilft die Enthaltung wirklich?
# ===========================================================================
def bewerte(entscheidungen: pd.DataFrame, ziel: pd.Series, horizont: int = 1,
            durchlaeufe: int = 2000, seed: int = 0) -> dict:
    """Vergleicht 'immer handeln' mit 'nur bei Signal handeln' auf denselben Tagen.
    Trefferquote = Richtung stimmt. Vorteil-Intervall per Block-Bootstrap."""
    d = entscheidungen.join(ziel.rename("y")).dropna(subset=["p", "y"])
    if d.empty:
        return {"tage": 0}
    stimmt = np.where(d["richtung"] > 0, d["y"] == 1, d["y"] == 0).astype(float)
    mit = (d["signal"] != 0).values
    n_eff = max(1, horizont)
    alle_q = stimmt.mean()
    erg = {"tage": int(len(d)), "abdeckung": float(mit.mean()), "trefferquote_alle": float(alle_q),
           "ci_alle": wilson(stimmt.sum() / n_eff, len(d) / n_eff),
           "gruende": d["grund"].value_counts().to_dict()}
    if mit.sum() > 0:
        q = stimmt[mit].mean()
        erg["trefferquote_signal"] = float(q)
        erg["ci_signal"] = wilson(stimmt[mit].sum() / n_eff, mit.sum() / n_eff)
        # Block-Bootstrap: Unterschied der Trefferquoten (Signal-Tage minus alle Tage)
        idx = block_indizes(len(d), max(20, 2 * horizont), durchlaeufe, seed)
        s_mit = stimmt[idx] * mit[idx]
        bs = s_mit.sum(axis=1) / np.maximum(mit[idx].sum(axis=1), 1) - stimmt[idx].mean(axis=1)
        erg["vorteil"] = float(q - alle_q)
        erg["vorteil_ci"] = (float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5)))
    return erg


def abdeckungs_kurve(p, y, stufen=(0.0, 0.02, 0.04, 0.06, 0.08, 0.10, 0.15, 0.20), horizont: int = 1
                     ) -> pd.DataFrame:
    """Selektive Vorhersage: Wenn ich nur bei |p - 0.5| >= Stufe handle - wie oft handle ich
    noch und wie oft stimmt die Richtung? Eine gute Prognose wird mit hoeherer Stufe treffsicherer.
    Bleibt die Trefferquote flach, ist die 'Sicherheit' des Modells bedeutungslos."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    m = ~(np.isnan(p) | np.isnan(y))
    p, y = p[m], y[m]
    stimmt = np.where(p >= 0.5, y == 1, y == 0).astype(float)
    zeilen = []
    for s in stufen:
        a = np.abs(p - 0.5) >= s
        k = int(a.sum())
        if k == 0:
            zeilen.append({"stufe": s, "abdeckung": 0.0, "n": 0, "trefferquote": np.nan,
                           "ci_unten": np.nan, "ci_oben": np.nan})
            continue
        q = stimmt[a].mean()
        lo, hi = wilson(q * k / horizont, k / horizont)
        zeilen.append({"stufe": s, "abdeckung": k / len(p), "n": k, "trefferquote": q,
                       "ci_unten": lo, "ci_oben": hi})
    return pd.DataFrame(zeilen)


def heute(entscheidungen: pd.DataFrame) -> str:
    """Ein Satz zur letzten Zeile - fuer Lagebild und Paper Trading."""
    z = entscheidungen.iloc[-1]
    tag = entscheidungen.index[-1].date()
    if z["signal"] != 0:
        wort = "STEIGT" if z["signal"] > 0 else "FAELLT"
        return (f"{tag}: Signal {wort} (p={z['p']:.1%}; frueher bei aehnlicher Sicherheit "
                f"{z['beleg_quote']:.1%} Treffer, untere Grenze {z['beleg_unten']:.1%}, "
                f"{z['beleg_n']:.0f} effektive Faelle)")
    zusatz = f" ({z['detail']})" if z["detail"] else ""
    p = "-" if np.isnan(z["p"]) else f"{z['p']:.1%}"
    return f"{tag}: KEIN Signal - {z['grund']}{zusatz}; p={p}"
