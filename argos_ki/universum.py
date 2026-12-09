"""Feste Festlegungen der Studie "Argos v1 Marktmodell" (HYPOTHESEN.md). Hier nichts nachtraeglich aendern:
jede Aenderung ist ein neuer Versuch und braucht einen neuen Eintrag."""
from __future__ import annotations

import datetime as dt

STUDIE = "Studie: Argos v1 Marktmodell"                     # Ueberschrift in HYPOTHESEN.md

# 28 ETFs, je mit ihrer Art (Merkmal "Art")
GRUPPEN = {
    "aktie": ["SPY", "QQQ", "IWM", "MDY",
              "XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY",
              "EFA", "EEM", "EWJ", "EWG", "EWU"],
    "anleihe": ["SHY", "IEF", "TLT", "LQD", "TIP", "HYG"],
    "sachwert": ["GLD", "SLV", "DBC", "VNQ"],
}
ETFS = [t for gruppe in GRUPPEN.values() for t in gruppe]
ART = {t: art for art, liste in GRUPPEN.items() for t in liste}
MARKT = ["SPY", "^VIX", "^TNX", "DX-Y.NYB"]                  # Marktumfeld
ALLE_WERTE = list(dict.fromkeys(ETFS + MARKT))

HOLDOUT_AB = dt.date(2022, 7, 5)                            # alles ab hier wird vor dem Rechnen abgeschnitten
KURSE_FRUEHESTENS = dt.date(2006, 1, 2)                     # Luecken werden erst ab hier gezaehlt
ENTSCHEIDUNG_AB = dt.date(2007, 7, 2)                       # erster moeglicher Entscheidungstag
TESTJAHRE = list(range(2012, 2023))
LUECKEN_HOECHSTENS = 20                                     # fehlende NYSE-Handelstage je ETF

VORLAUF = 252                                               # Handelstage Kurse, bevor ein ETF mitzaehlt
HALTEN = 20                                                 # Handelstage zwischen Kauf und Verkauf
PLAETZE = 5
KOSTEN_JE_SEITE = 0.001
KOSTEN_STRESS = 0.002
MONATE_MINDESTENS = 120

HGB = dict(max_depth=3, learning_rate=0.02, max_iter=200, min_samples_leaf=150, l2_regularization=1.0,
           random_state=0)
RIDGE_STAERKE = 10.0
VERLUST_GEWICHT = 2.0

BOOTSTRAP = dict(durchlaeufe=5000, block=12, seed=0)        # wie in den bisherigen Studien
ALPHA = 0.05
