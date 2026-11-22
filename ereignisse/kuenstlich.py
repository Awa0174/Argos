"""
Kuenstliche Kurse fuer Tests und den Probelauf (--demo). NIE fuer Ergebnisse: Was hier herauskommt, steht vorher fest.

Jeder Tag hat zwei Teile: die Nacht (Schluss gestern bis Eroeffnung heute) und den Tag (Eroeffnung bis Schluss).
So laesst sich eine Reaktion gezielt in die Luecke legen oder in die Tage nach dem Einstieg.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ereignisse import kalender


def _zufall(rng, groesse, fat_tails: bool):
    if fat_tails:
        return rng.standard_t(5, size=groesse) / np.sqrt(5 / 3)
    return rng.standard_normal(groesse)


def _kurse(nacht, tag, start, tage) -> pd.DataFrame:
    schluss = start * np.exp(np.cumsum(nacht + tag))
    eroeffnung = schluss / np.exp(tag)
    return pd.DataFrame({"Open": eroeffnung, "Close": schluss}, index=tage)


def mehrere(von: str, bis: str, fonds: dict, ereignisse=(), saat: int = 0, vola_markt: float = 0.01,
            fat_tails: bool = True) -> dict[str, pd.DataFrame]:
    """Kurse eines Markts ('MARKT') und mehrerer Fonds an den Handelstagen der NYSE.

    fonds: Name -> {beta, vola, ab (erster Tag, optional), luecke, nachlauf, nachlauf_tage, schwankung_danach,
           schwankung_tage}. luecke und nachlauf sind Zahlen oder dicts Familie -> Zahl.
    ereignisse: Tabelle mit familie, einstieg_tag und einstieg_art (aus register.zeitpunkte). Je Ereignis springt
    der Fonds marktbereinigt um 'luecke' zwischen Bezugskurs und Einstieg (nicht handelbar) und bewegt sich danach
    um 'nachlauf', verteilt auf die ersten 'nachlauf_tage' Schlusskurse."""
    tage = kalender.handelstage(von, bis)
    n = len(tage)
    rng = np.random.default_rng(saat)
    m_nacht = 0.0001 + 0.5 * vola_markt * _zufall(rng, n, fat_tails)
    m_tag = 0.0002 + 0.85 * vola_markt * _zufall(rng, n, fat_tails)
    pos = {t: i for i, t in enumerate(tage)}
    zeilen = list(ereignisse.itertuples(index=False)) if hasattr(ereignisse, "itertuples") else list(ereignisse)
    ergebnis = {"MARKT": _kurse(m_nacht, m_tag, 300.0, tage)}
    for name, p in fonds.items():
        faktor = np.ones(n)
        nacht_extra, tag_extra = np.zeros(n), np.zeros(n)
        for e in zeilen:
            i = pos.get(pd.Timestamp(e.einstieg_tag))
            if i is None:
                continue
            fam = getattr(e, "familie", None)
            luecke = p.get("luecke", 0.0)
            luecke = luecke.get(fam, 0.0) if isinstance(luecke, dict) else luecke
            nachlauf = p.get("nachlauf", 0.0)
            nachlauf = nachlauf.get(fam, 0.0) if isinstance(nachlauf, dict) else nachlauf
            if e.einstieg_art == "eroeffnung":
                nacht_extra[i] += luecke             # Sprung vor der Eroeffnung des Einstiegstags
                erster = i                           # erster Schlusskurs danach: derselbe Tag
            else:
                tag_extra[i] += luecke               # Sprung im Lauf des Tages, vor dem Schlusskurs
                erster = i + 1
            tage_nach = p.get("nachlauf_tage", 5)
            for k in range(tage_nach):
                if erster + k < n:
                    tag_extra[erster + k] += nachlauf / tage_nach
            faktor[erster:erster + p.get("schwankung_tage", 20)] = p.get("schwankung_danach", 1.0)
        vola, beta = p.get("vola", 0.012), p.get("beta", 1.0)
        # Ohne Ausgleich braechte die eigene Schwankung allein schon einen Gewinn (der Mittelwert einfacher Renditen
        # waechst mit der Schwankung). Abgezogen wird deshalb die halbe Varianz: So ist die marktbereinigte Rendite im
        # Mittel null, wenn kein Effekt eingebaut ist.
        ausgleich = 0.5 * (0.5 ** 2 + 0.85 ** 2) * (vola * faktor) ** 2
        nacht = beta * m_nacht + 0.5 * vola * faktor * _zufall(rng, n, fat_tails) + nacht_extra
        tag = beta * m_tag + 0.85 * vola * faktor * _zufall(rng, n, fat_tails) + tag_extra - ausgleich
        tab = _kurse(nacht, tag, 60.0, tage)
        if p.get("ab"):
            tab = tab.loc[tab.index >= pd.Timestamp(p["ab"])]
        ergebnis[name] = tab
    return ergebnis


def markt_und_wert(von: str, bis: str, beta: float = 1.0, saat: int = 0, vola_eigen: float = 0.012, ereignisse=(),
                   luecke: float = 0.0, nachlauf: float = 0.0, nachlauf_tage: int = 5, schwankung_danach: float = 1.0,
                   schwankung_tage: int = 20, fat_tails: bool = True) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Kurzform fuer einen Fonds: (markt, wert)."""
    k = mehrere(von, bis, {"WERT": {"beta": beta, "vola": vola_eigen, "luecke": luecke, "nachlauf": nachlauf,
                                    "nachlauf_tage": nachlauf_tage, "schwankung_danach": schwankung_danach,
                                    "schwankung_tage": schwankung_tage}},
                ereignisse=ereignisse, saat=saat, fat_tails=fat_tails)
    return k["MARKT"], k["WERT"]
