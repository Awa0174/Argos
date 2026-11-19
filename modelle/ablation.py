"""
90  Feature Ablation Laboratory - bringt eine Datenquelle WIRKLICH etwas?
=====================================================================

Vorgehen fuer jede Gruppe (Preis, Kontext, Makro, Nachrichten, Satellit ...):
  1. Modell mit ALLEN Merkmalen im Walk-Forward trainieren          -> "voll"
  2. dasselbe OHNE diese Gruppe, komplett neu trainiert             -> "ohne"
  3. Tag fuer Tag vergleichen: Fehler(ohne) - Fehler(voll)
     positiv = ohne die Gruppe wird es schlechter = die Gruppe hilft
  4. Block-Bootstrap -> 95-%-Intervall dieses Unterschieds, p-Wert
  5. Holm-Korrektur: wer 8 Gruppen prueft, findet sonst leicht eine "zufaellig nuetzliche"
  6. Zusaetzlich "nur diese Gruppe" gegen die Basisrate: hat die Quelle ALLEIN Aussagekraft?

Urteile:
  nuetzlich     ohne sie wird die Prognose nachweisbar schlechter (Holm-p < 5 %)
  schadet       ohne sie wird die Prognose nachweisbar BESSER -> entfernen. Passiert auch reinem
                Rauschen: jedes nutzlose Merkmal kostet Schaetzgenauigkeit (Ueberanpassung).
  kein Nachweis Unterschied nicht von Zufall zu trennen -> keine bedeutende Rolle geben,
                egal wie beeindruckend die Technik ist (Satelliten, LLM, ...)

Warum neu trainieren statt nur Spalten zu mischen (Permutation)? Weil sich Quellen
ersetzen koennen: Faellt eine weg, uebernimmt eine aehnliche. Nur das Neu-Training
zeigt den Beitrag, den die Quelle UEBER die anderen hinaus leistet. Die schnellere
Permutations-Wichtigkeit gibt es trotzdem (permutations_wichtigkeit) - als Vorab-Blick.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from modelle import prognose as pg
from modelle.merkmale import gruppen_von


@dataclass
class AblationsErgebnis:
    tabelle: pd.DataFrame
    voll: pg.Prognose
    ohne: dict[str, pg.Prognose] = field(default_factory=dict)
    allein: dict[str, pg.Prognose] = field(default_factory=dict)
    basis: pg.Prognose | None = None
    mass: str = "log_loss"

    def text(self) -> str:
        t = self.tabelle.copy()
        spalten = ["merkmale", "beitrag", "ci_unten", "ci_oben", "p_holm", "allein_skill", "urteil"]
        t = t[[c for c in spalten if c in t.columns]]
        fmt = {"beitrag": "{:+.5f}", "ci_unten": "{:+.5f}", "ci_oben": "{:+.5f}", "p_holm": "{:.3f}",
               "allein_skill": "{:+.2%}"}
        for c, f in fmt.items():
            if c in t:
                t[c] = t[c].map(lambda v, f=f: "" if pd.isna(v) else f.format(v))
        g = pg.guete(*self.voll.bewertbar()[["p", "y"]].T.values)
        return (f"Volles Modell: {self.voll.name}, {g.get('n', 0)} bewertete Tage, {self.mass} "
                f"{g.get(self.mass, float('nan')):.5f}, Skill gegen Basisrate {g.get('logloss_skill', float('nan')):+.2%}\n"
                f"beitrag = {self.mass}(ohne Gruppe) - {self.mass}(voll); positiv = Gruppe hilft\n"
                + t.to_string())


def holm(p_werte: dict[str, float]) -> dict[str, float]:
    """Holm-Bonferroni: korrigierte p-Werte fuer mehrere gleichzeitige Tests."""
    namen = sorted(p_werte, key=lambda k: p_werte[k])
    m, laufend, aus = len(namen), 0.0, {}
    for i, k in enumerate(namen):
        laufend = max(laufend, min(1.0, (m - i) * p_werte[k]))
        aus[k] = laufend
    return aus


def _verlust(p, y, mass: str) -> np.ndarray:
    return pg.log_verlust_je_tag(p, y) if mass == "log_loss" else pg.brier_je_tag(p, y)


def _unterschied(voll: pg.Prognose, andere: pg.Prognose, mass: str, block: int, durchlaeufe: int,
                 seed: int) -> dict:
    """Fehler(andere) - Fehler(voll) auf gemeinsamen Tagen, mit Block-Bootstrap."""
    d = pd.DataFrame({"a": voll.wahrscheinlichkeit, "b": andere.wahrscheinlichkeit, "y": voll.ziel}).dropna()
    diff = _verlust(d["b"], d["y"], mass) - _verlust(d["a"], d["y"], mass)
    bs = pg.block_bootstrap_mittel(diff, block, durchlaeufe, seed)
    return {"beitrag": float(diff.mean()), "ci_unten": float(np.percentile(bs, 2.5)),
            "ci_oben": float(np.percentile(bs, 97.5)), "p_wert": float((bs <= 0).mean()),
            "p_schadet": float((bs >= 0).mean()), "tage": int(len(d)),
            "delta_auc": pg.auc(d["a"], d["y"]) - pg.auc(d["b"], d["y"])}


def ablation(X: pd.DataFrame, y: pd.Series, fabrik: pg.ModellFabrik = pg.logistisch,
             gruppen: dict[str, str] | None = None, horizont: int = 1, start: int = 756,
             neu_alle: int = 63, embargo: int | None = None, mass: str = "log_loss",
             allein: bool = True, durchlaeufe: int = 2000, alpha: float = 0.05, seed: int = 0,
             block: int | None = None, **wf) -> AblationsErgebnis:
    """Fuehrt das komplette Ablations-Experiment durch.
    gruppen: Spalte -> Gruppe (z. B. aus MerkmalsKatalog.baue). Ohne Angabe: Praefix vor ':'.
    Laufzeit: (2 x Anzahl Gruppen + 2) Walk-Forward-Laeufe."""
    g = gruppen_von(X.columns, gruppen)
    namen = sorted(set(g.values()))
    block = block or max(20, 2 * horizont)
    lauf = dict(horizont=horizont, start=start, neu_alle=neu_alle, embargo=embargo, **wf)
    t0 = time.perf_counter()
    voll = pg.walk_forward_prognose(X, y, fabrik, name="voll", **lauf)
    basis = pg.walk_forward_prognose(X, y, pg.basisrate, name="Basisrate", **lauf)
    ohne, nur, zeilen, p_nutzen = {}, {}, [], {}
    for name in namen:
        spalten = [c for c in X.columns if g[c] == name]
        rest = [c for c in X.columns if g[c] != name]
        z = {"gruppe": name, "merkmale": len(spalten)}
        if rest:
            ohne[name] = pg.walk_forward_prognose(X[rest], y, fabrik, name=f"ohne {name}", **lauf)
            z.update(_unterschied(voll, ohne[name], mass, block, durchlaeufe, seed))
        else:
            z.update({"beitrag": np.nan, "p_wert": np.nan})
        if allein and len(namen) > 1:
            nur[name] = pg.walk_forward_prognose(X[spalten], y, fabrik, name=f"nur {name}", **lauf)
            u = _unterschied(basis, nur[name], mass, block, durchlaeufe, seed)
            ll0 = _verlust(*basis.bewertbar()[["p", "y"]].T.values, mass).mean()
            z["allein_skill"] = -u["beitrag"] / ll0 if ll0 > 0 else np.nan     # >0 = besser als Basisrate
            z["allein_p"] = u["p_schadet"]                                        # klein = allein nuetzlich
        zeilen.append(z)
        if not np.isnan(z["p_wert"]):
            p_nutzen[name] = z["p_wert"]
    tab = pd.DataFrame(zeilen).set_index("gruppe")
    korr = holm(p_nutzen)
    korr_schadet = holm({k: tab.loc[k, "p_schadet"] for k in p_nutzen})
    tab["p_holm"] = pd.Series(korr)
    urteile = {}
    for name in tab.index:
        if name not in korr:
            urteile[name] = "einzige Gruppe"
        elif korr[name] < alpha:
            urteile[name] = "nuetzlich"
        elif korr_schadet[name] < alpha:
            urteile[name] = "schadet"
        else:
            urteile[name] = "kein Nachweis"
    tab["urteil"] = pd.Series(urteile)
    tab = tab.sort_values("beitrag", ascending=False)
    erg = AblationsErgebnis(tab, voll, ohne, nur, basis, mass)
    erg.tabelle.attrs["sekunden"] = time.perf_counter() - t0
    return erg


def nutzen_neuer_quelle(X_basis: pd.DataFrame, X_neu: pd.DataFrame, y: pd.Series,
                        fabrik: pg.ModellFabrik = pg.logistisch, **kw) -> dict:
    """Pforte fuer neue Module (Nachrichten, Satellit ...): Verbessert X_neu die Prognose
    UEBER das hinaus, was X_basis schon kann? Gibt die Zeile der Ablationstabelle zurueck."""
    X = pd.concat([X_basis.add_prefix("basis|"), X_neu.add_prefix("neu|")], axis=1)
    gruppen = {c: c.split("|")[0] for c in X.columns}
    erg = ablation(X, y, fabrik, gruppen=gruppen, allein=False, **kw)
    return erg.tabelle.loc["neu"].to_dict()


# ===========================================================================
# Schneller Vorab-Blick: Permutations-Wichtigkeit (ohne Neu-Training)
# ===========================================================================
def permutations_wichtigkeit(prognose: pg.Prognose, X: pd.DataFrame, gruppen: dict[str, str] | None = None,
                             wiederholungen: int = 5, mass: str = "log_loss", seed: int = 0) -> pd.DataFrame:
    """Mischt die Spalten einer Gruppe innerhalb jedes Prognose-Abschnitts und misst, wie viel
    schlechter die GESPEICHERTEN Modelle werden. Schnell, aber unterschaetzt Gruppen, die von
    aehnlichen Gruppen ersetzt werden koennen, und ueberschaetzt nichts davon zuverlaessig.
    Fuer Entscheidungen immer ablation() nehmen."""
    g = gruppen_von(prognose.merkmale, gruppen)
    rng = np.random.default_rng(seed)
    y = prognose.ziel
    zeilen = {name: [] for name in sorted(set(g.values()))}
    for _, t in prognose.trainings.iterrows():
        teil = X.loc[t["ab"]:t["bis"], prognose.merkmale]
        yt = y.loc[teil.index]
        ok = yt.notna().values
        if ok.sum() < 20:
            continue
        modell = t["modell"]
        k = list(modell.classes_).index(1)
        basis = _verlust(modell.predict_proba(teil)[:, k][ok], yt[ok], mass).mean()
        for name in zeilen:
            spalten = [c for c in teil.columns if g[c] == name]
            for _ in range(wiederholungen):
                gemischt = teil.copy()
                reihen = rng.permutation(len(teil))
                gemischt[spalten] = teil[spalten].values[reihen]
                v = _verlust(modell.predict_proba(gemischt)[:, k][ok], yt[ok], mass).mean()
                zeilen[name].append((v - basis, ok.sum()))
    aus = []
    for name, werte in zeilen.items():
        if not werte:
            continue
        d, n = np.array(werte).T
        aus.append({"gruppe": name, "anstieg": float((d * n).sum() / n.sum())})
    return pd.DataFrame(aus).set_index("gruppe").sort_values("anstieg", ascending=False)
