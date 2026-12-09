"""Depots mit festem Kapital fuer Argos v1.

platz_depot: fuenf Plaetze, Kauf zur Eroeffnung nach dem Entscheidungstag, Verkauf zur Eroeffnung 20 Handelstage
spaeter, ein Kauf bekommt ein Fuenftel des Depotwerts zur Eroeffnung (hoechstens das Bargeld), Bargeld 0 %.
korb_depot: alle zugelassenen ETFs zu gleichen Teilen, am ersten Handelstag jedes Monats zur Eroeffnung ausgeglichen.
Beide rechnen Kosten auf jeden gehandelten Betrag und liefern den Depotwert zu jedem Schluss.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from argos_ki import universum as u
from argos_ki.daten import Tafel


@dataclass
class Depot:
    werte: pd.Series                  # Depotwert je Schluss, Start 1,0 am Schluss vor dem ersten Kauftag
    kaeufe: pd.DataFrame              # je Kauf: Tag, ETF, Betrag, Schaetzung
    investiert: pd.Series             # Anteil investiert je Schluss

    def monate(self) -> pd.Series:
        """Monatsrenditen (Periodenindex)."""
        letzte = self.werte.groupby(self.werte.index.to_period("M")).last()
        start = pd.Series([self.werte.iloc[0]], index=[letzte.index[0] - 1])
        return pd.concat([start, letzte]).pct_change().iloc[1:]

    def tage(self) -> pd.Series:
        return self.werte.pct_change().iloc[1:]


def platz_depot(t: Tafel, entscheidungen: dict[int, pd.Series], von: int, bis: int,
                kosten: float = u.KOSTEN_JE_SEITE, plaetze: int = u.PLAETZE) -> Depot:
    """entscheidungen: Kauftag (Position) -> Schaetzung je ETF (nur zugelassene). von/bis: erster Kauftag und
    letzter Tag (Positionen in t.tage). Ein Kauf, dessen Verkauf nach 'bis' laege, wird nicht gemacht."""
    o, c = t.eroeffnung, t.schluss
    bargeld, positionen, kaeufe = 1.0, {}, []                       # positionen: etf -> (stueck, verkaufstag)
    werte, investiert = {t.tage[von - 1]: 1.0}, {t.tage[von - 1]: 0.0}
    for tag in range(von, bis + 1):
        for etf in [e for e, (_, v) in positionen.items() if v == tag]:   # erst verkaufen
            stueck, _ = positionen.pop(etf)
            bargeld += stueck * o.iat[tag, o.columns.get_loc(etf)] * (1.0 - kosten)
        if tag in entscheidungen and tag + u.HALTEN <= bis:
            wert_offen = bargeld + sum(s * o.iat[tag, o.columns.get_loc(e)] for e, (s, _) in positionen.items())
            rangfolge = entscheidungen[tag].dropna().sort_values(ascending=False, kind="stable")
            for etf, schaetzung in rangfolge.items():
                if len(positionen) >= plaetze or bargeld <= 1e-12:
                    break
                if schaetzung <= 0:
                    break
                if etf in positionen:
                    continue
                betrag = min(wert_offen / plaetze, bargeld)
                kurs = o.iat[tag, o.columns.get_loc(etf)]
                positionen[etf] = (betrag * (1.0 - kosten) / kurs, tag + u.HALTEN)
                bargeld -= betrag
                kaeufe.append({"datum": t.tage[tag], "etf": etf, "betrag": betrag, "schaetzung": float(schaetzung)})
        im_markt = sum(s * c.iat[tag, c.columns.get_loc(e)] for e, (s, _) in positionen.items())
        werte[t.tage[tag]] = bargeld + im_markt
        investiert[t.tage[tag]] = im_markt / (bargeld + im_markt) if bargeld + im_markt > 0 else 0.0
    return Depot(pd.Series(werte), pd.DataFrame(kaeufe, columns=["datum", "etf", "betrag", "schaetzung"]),
                 pd.Series(investiert))


def korb_depot(t: Tafel, von: int, bis: int, kosten: float = u.KOSTEN_JE_SEITE) -> Depot:
    """Gleichgewichteter Korb aller an diesem Tag zugelassenen ETFs (mindestens VORLAUF Tage Kurse)."""
    o, c = t.eroeffnung, t.schluss
    stueck = pd.Series(0.0, index=u.ETFS)
    bargeld = 1.0
    werte, investiert, kaeufe = {t.tage[von - 1]: 1.0}, {t.tage[von - 1]: 0.0}, []
    for tag in range(von, bis + 1):
        neuer_monat = tag == von or t.tage[tag].month != t.tage[tag - 1].month
        if neuer_monat:
            dabei = [w for w in u.ETFS if tag - 1 - t.erster_tag[w] >= u.VORLAUF]
            kurs = o.iloc[tag][u.ETFS]
            jetzt = stueck * kurs
            wert = bargeld + float(jetzt.sum())
            ziel = pd.Series(0.0, index=u.ETFS)
            ziel[dabei] = wert / len(dabei)
            umsatz = float((ziel - jetzt).abs().sum())
            wert_nach = wert - kosten * umsatz
            ziel[dabei] = wert_nach / len(dabei)
            stueck = (ziel / kurs).fillna(0.0)
            bargeld = 0.0
            kaeufe.append({"datum": t.tage[tag], "etf": "Korb", "betrag": umsatz, "schaetzung": float(len(dabei))})
        im_markt = float((stueck * c.iloc[tag][u.ETFS]).sum())
        werte[t.tage[tag]] = bargeld + im_markt
        investiert[t.tage[tag]] = 1.0
    return Depot(pd.Series(werte), pd.DataFrame(kaeufe), pd.Series(investiert))


def halten(t: Tafel, wert: str, von: int, bis: int, kosten: float = u.KOSTEN_JE_SEITE) -> Depot:
    """Einen Wert zur Eroeffnung am ersten Tag kaufen und halten."""
    stueck = (1.0 - kosten) / t.eroeffnung[wert].iat[von]
    reihe = t.schluss[wert].iloc[von:bis + 1] * stueck
    werte = pd.concat([pd.Series([1.0], index=[t.tage[von - 1]]), reihe])
    return Depot(werte, pd.DataFrame(), pd.Series(1.0, index=werte.index))


def bargeld(t: Tafel, von: int, bis: int) -> Depot:
    werte = pd.Series(1.0, index=t.tage[von - 1:bis + 1])
    return Depot(werte, pd.DataFrame(), pd.Series(0.0, index=werte.index))
