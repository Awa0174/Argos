"""Die vier Modelle von Argos v1 und der Vorwaertstest (feste Einstellungen, kein Feintuning).

Vorwaertstest: Fuer jedes Testjahr wird neu gelernt, mit allen Lernfaellen, deren Verkaufstag VOR dem ersten
Entscheidungstag des Testjahres liegt. So sieht kein Modell ein Ergebnis, das in sein Testjahr hineinragt.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from argos_ki import merkmale as mk
from argos_ki import universum as u

MODELLE = {
    "hauptmodell": {"art": "boosting", "merkmale": mk.ALLE, "verlust_gewicht": 1.0},
    "ridge": {"art": "ridge", "merkmale": mk.ALLE, "verlust_gewicht": 1.0},
    "ohne_markt": {"art": "boosting", "merkmale": mk.EIGENE, "verlust_gewicht": 1.0},
    "verluststrafe": {"art": "boosting", "merkmale": mk.ALLE, "verlust_gewicht": u.VERLUST_GEWICHT},
}


def neues_modell(art: str):
    if art == "boosting":
        from sklearn.ensemble import HistGradientBoostingRegressor
        return HistGradientBoostingRegressor(**u.HGB)
    if art == "ridge":
        from sklearn.linear_model import Ridge
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        return make_pipeline(StandardScaler(), Ridge(alpha=u.RIDGE_STAERKE))
    raise ValueError(art)


def lernen(art: str, x: pd.DataFrame, y: pd.Series, verlust_gewicht: float = 1.0):
    modell = neues_modell(art)
    gewicht = np.where(y.to_numpy() < 0, verlust_gewicht, 1.0)
    if art == "ridge":
        modell.fit(x, y, ridge__sample_weight=gewicht)
    else:
        modell.fit(x, y, sample_weight=gewicht)
    return modell


def vorwaerts(faelle: pd.DataFrame, name: str, letzter_tag: int, melden=None) -> tuple[pd.DataFrame, dict, tuple | None]:
    """Schaetzungen fuer alle Entscheidungen der Testjahre. Rueckgabe: (Faelle der Testjahre mit Spalte
    'schaetzung', Info je Jahr, letztes Modell mit seinen Lernfaellen). letzter_tag: letzte Tagesposition vor dem Holdout; Entscheidungen, deren
    Verkauf danach laege, fallen weg."""
    spec = MODELLE[name]
    teile, info, letztes = [], {}, None
    jahre = faelle["datum"].dt.year
    for jahr in u.TESTJAHRE:
        test = faelle[(jahre == jahr) & (faelle["verkauf"] <= letzter_tag)]
        if test.empty:
            continue
        erster = int(test["tag"].min())
        lern = faelle[(faelle["verkauf"] < erster) & faelle["ziel"].notna()]
        if len(lern) < 2 * u.HGB["min_samples_leaf"]:
            continue
        modell = lernen(spec["art"], lern[spec["merkmale"]], lern["ziel"], spec["verlust_gewicht"])
        test = test.copy()
        test["schaetzung"] = modell.predict(test[spec["merkmale"]])
        teile.append(test)
        info[jahr] = {"lernfaelle": int(len(lern)), "entscheidungen": int(test["tag"].nunique()),
                      "faelle": int(len(test))}
        letztes = (modell, lern[spec["merkmale"]], lern["ziel"])
        if melden:
            melden(f"  {name}: Testjahr {jahr} mit {len(lern)} Lernfällen")
    ergebnis = pd.concat(teile, ignore_index=True) if teile else faelle.iloc[:0].assign(schaetzung=[])
    return ergebnis, info, letztes


def entscheidungen(test: pd.DataFrame, spalte: str = "schaetzung") -> dict[int, pd.Series]:
    """Kauftag -> Schaetzung je ETF (fuer replay.platz_depot)."""
    return {int(k): g.set_index("etf")[spalte] for k, g in test.groupby("kauf")}


def wichtigkeit(letztes, wiederholungen: int = 3) -> dict[str, float]:
    """Permutations-Wichtigkeit des letzten Hauptmodells auf seinen Lernfaellen (beschreibt nur)."""
    if letztes is None:
        return {}
    from sklearn.inspection import permutation_importance
    modell, x, y = letztes
    r = permutation_importance(modell, x, y, n_repeats=wiederholungen, random_state=0)
    return {name: float(w) for name, w in sorted(zip(x.columns, r.importances_mean), key=lambda p: -p[1])}
