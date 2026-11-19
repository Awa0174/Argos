"""
Makro-Signale (Kategorie D, Punkte 31, 33, 34)
==============================================

Alle Funktionen arbeiten mit VintageReihe aus makro_daten.py. Jeder Wert wird also nur aus
dem Datenstand berechnet, der am jeweiligen Tag wirklich veroeffentlicht war.

  34 Employment Revision Tracker   neue_werte(), revisionstabelle(), revisions_statistik(), revisions_signal()
  33 Inflation Component Nowcaster raten(), komponenten_tabelle(), inflations_impuls(), energie_nowcast()
  31 Economic Surprise Detector    cpi_erwartung(), lade_konsens(), ueberraschungen(), surprise_index()

Einheiten:
  Arbeitsmarkt (PAYEMS): Veraenderung zum Vormonat in Tausend Stellen
  Inflation (CPI):       Veraenderung zum Vormonat in Prozent
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from makro_daten import VintageReihe, auf_handelstage, merkmal_je_vintage, verfuegbar_ab


def monatsveraenderung(s: pd.Series) -> pd.Series:
    """Fuer Stellenzahlen: neue Stellen gegenueber Vormonat."""
    return s.diff()


def prozent_zum_vormonat(s: pd.Series) -> pd.Series:
    """Fuer Preisindizes: Inflation zum Vormonat in %."""
    return s.pct_change(fill_method=None) * 100


# ===========================================================================
# 34  Employment Revision Tracker
# ===========================================================================
def neue_werte(reihe: VintageReihe, umrechnen: Callable = monatsveraenderung,
               vormonate: int = 2, erwartung_monate: int = 3) -> pd.DataFrame:
    """Eine Zeile je Veroeffentlichung mit einem NEUEN Monat:
      veroeffentlicht   Tag der Veroeffentlichung
      monat             der neue Monat
      erstwert          der Wert, wie er an diesem Tag zum ersten Mal gemeldet wurde
      revision_vormonate  wie stark die letzten 'vormonate' Monate gleichzeitig geaendert wurden
                          (Summe neu minus vorher). Auch das war am Tag selbst bekannt.
      naive_erwartung   Mittel der letzten 'erwartung_monate' Werte VOR der Veroeffentlichung
                        (einfachste Modell-Erwartung fuer Punkt 31)."""
    zeilen = []
    vorher = None
    for tag in reihe.vintage_daten():
        jetzt = umrechnen(reihe.stand_am(tag)).dropna()
        # Der allererste Datenstand ist die Vorgeschichte, keine neue Meldung -> uebersprungen
        if vorher is not None and len(jetzt) and (len(vorher) == 0 or jetzt.index[-1] > vorher.index[-1]):
            neu = jetzt.index[-1]
            alte_monate = [m for m in jetzt.index[-1 - vormonate:-1] if m in vorher.index]
            rev = float(sum(jetzt[m] - vorher[m] for m in alte_monate)) if alte_monate else np.nan
            zeilen.append({"veroeffentlicht": tag, "monat": neu, "erstwert": float(jetzt[neu]),
                           "revision_vormonate": rev,
                           "naive_erwartung": float(vorher.iloc[-erwartung_monate:].mean())
                           if len(vorher) else np.nan})
        vorher = jetzt
    return pd.DataFrame(zeilen, columns=["veroeffentlicht", "monat", "erstwert",
                                         "revision_vormonate", "naive_erwartung"])


def revisionstabelle(reihe: VintageReihe, umrechnen: Callable = monatsveraenderung) -> pd.DataFrame:
    """Je Monat: 1., 2. und 3. gemeldeter Wert und der heutige Wert.
    revision = heute minus erste Meldung."""
    verlauf: dict = {}
    for tag in reihe.vintage_daten():
        for monat, wert in umrechnen(reihe.stand_am(tag)).dropna().items():
            liste = verlauf.setdefault(monat, [])
            if not liste or liste[-1] != wert:
                liste.append(wert)
    heute = umrechnen(reihe.aktuell())
    zeilen = {}
    for monat, werte in verlauf.items():
        zeilen[monat] = {"erste": werte[0],
                         "zweite": werte[1] if len(werte) > 1 else werte[0],
                         "dritte": werte[2] if len(werte) > 2 else werte[-1],
                         "heute": heute.get(monat, np.nan)}
    t = pd.DataFrame.from_dict(zeilen, orient="index").sort_index()
    t["revision"] = t["heute"] - t["erste"]
    return t


def revisions_statistik(tabelle: pd.DataFrame) -> dict:
    """Wie verlaesslich ist die erste Meldung?"""
    t = tabelle.dropna()
    if len(t) == 0:
        return {"Monate": 0}
    return {
        "Monate": len(t),
        "Mittlere Revision (Verzerrung)": float(t["revision"].mean()),
        "Mittlere absolute Revision": float(t["revision"].abs().mean()),
        "Groesste Revision": float(t["revision"].abs().max()),
        "Anteil mit Vorzeichenwechsel": float((np.sign(t["erste"]) != np.sign(t["heute"])).mean()),
        "Korrelation erste/heute": float(t["erste"].corr(t["heute"])) if len(t) > 2 else np.nan,
    }


def revisions_signal(reihe: VintageReihe, handelstage: pd.DatetimeIndex, uhrzeit: str | None,
                     umrechnen: Callable = monatsveraenderung, vormonate: int = 2) -> pd.Series:
    """Je Handelstag: die Revision der Vormonate aus der letzten Veroeffentlichung.
    Positiv = der Arbeitsmarkt war staerker als zuerst gemeldet."""
    nw = neue_werte(reihe, umrechnen, vormonate)
    return auf_handelstage(nw.set_index("veroeffentlicht")["revision_vormonate"], handelstage, uhrzeit)


# ===========================================================================
# 33  Inflation Component Nowcaster
# ===========================================================================
CPI_REIHEN = {
    "Gesamt": "CPIAUCSL",
    "Kern (ohne Energie/Nahrung)": "CPILFESL",
    "Energie": "CPIENGSL",
    "Nahrung": "CPIUFDSL",
    "Kernwaren": "CUSR0000SACL1E",
    "Kerndienstleistungen": "CUSR0000SASLE",
    "Wohnen": "CUSR0000SAH1",
}
# Grobe Anteile am Warenkorb (BLS "relative importance", gerundet). Aendern sich jedes Jahr leicht;
# die genauen Werte veroeffentlicht das BLS jeden Januar. Fuer Signale reicht die Naeherung.
CPI_GEWICHTE = {"Energie": 0.065, "Nahrung": 0.135, "Kernwaren": 0.19, "Kerndienstleistungen": 0.61}


def raten(index: pd.Series) -> dict:
    """Preisindex -> Inflationsraten in %:
    mm = letzter Monat, 3M = letzte 3 Monate aufs Jahr hochgerechnet, 12M = zum Vorjahr,
    Beschleunigung = 3M minus 12M (positiv: Inflation zieht gerade an)."""
    s = index.dropna()
    if len(s) < 2:
        return {"mm": np.nan, "3M": np.nan, "12M": np.nan, "Beschleunigung": np.nan}
    letzter = s.index[-1]

    def vor(monate):          # nach Datum suchen, nicht nach Position: fehlt ein Monat
        return s.get(letzter - pd.DateOffset(months=monate), np.nan)   # (z. B. Shutdown), gibt es NaN
    r3 = ((s.iloc[-1] / vor(3)) ** 4 - 1) * 100
    r12 = (s.iloc[-1] / vor(12) - 1) * 100
    return {"mm": (s.iloc[-1] / vor(1) - 1) * 100, "3M": r3, "12M": r12, "Beschleunigung": r3 - r12}


def komponenten_tabelle(reihen: dict[str, VintageReihe], am=None) -> pd.DataFrame:
    """Uebersicht aller CPI-Bestandteile zum Stand 'am' (Standard: heute).
    Beitrag = Anteil am Warenkorb x Jahresrate: so viele Prozentpunkte steuert der Teil bei."""
    zeilen = {}
    for name, r in reihen.items():
        stand = r.stand_am(am) if am is not None else r.aktuell()
        z = raten(stand)
        z["bis Monat"] = stand.index[-1].strftime("%Y-%m") if len(stand) else ""
        if name in CPI_GEWICHTE:
            z["Beitrag 12M (Pp)"] = CPI_GEWICHTE[name] * z["12M"]
        zeilen[name] = z
    return pd.DataFrame(zeilen).T


def inflations_impuls(reihen: dict[str, VintageReihe], handelstage: pd.DatetimeIndex,
                      uhrzeit: str | None = "08:30") -> pd.DataFrame:
    """Je Handelstag, nur mit damals bekannten Daten:
      impuls  = gewichtete Beschleunigung der vier Bestandteile (Prozentpunkte)
      breite  = Anteil der Bestandteile, die sich beschleunigen (0 bis 1)
    reihen: mindestens die Schluessel aus CPI_GEWICHTE."""
    teile = {n: r for n, r in reihen.items() if n in CPI_GEWICHTE}

    def berechnen(staende):
        b = {n: raten(s)["Beschleunigung"] for n, s in staende.items()}
        da = {n: x for n, x in b.items() if not pd.isna(x)}
        if not da:
            return {"impuls": np.nan, "breite": np.nan}
        g = sum(CPI_GEWICHTE[n] for n in da)
        return {"impuls": sum(CPI_GEWICHTE[n] * x for n, x in da.items()) / g,
                "breite": sum(x > 0 for x in da.values()) / len(da)}

    return auf_handelstage(merkmal_je_vintage(teile, berechnen), handelstage, uhrzeit)


def _monatsmittel(woechentlich: pd.Series) -> pd.Series:
    s = woechentlich.dropna()
    return s.groupby(s.index.to_period("M").to_timestamp()).mean()


def energie_nowcast(energie: VintageReihe, benzin: VintageReihe, min_monate: int = 24,
                    fenster_monate: int = 120) -> pd.DataFrame:
    """Schaetzt die Energie-Inflation eines Monats, BEVOR das BLS sie meldet.
    Idee: Benzinpreise (woechentlich, EIA) sind schon Wochen vorher bekannt, und Energie im CPI
    folgt ihnen eng. Die Beziehung (beta) wird an jedem Tag NUR aus damals bekannten Monaten geschaetzt.
    Ergebnis je Tag: zielmonat, prognose (Energie-CPI zum Vormonat in %), beta, monate (Stichprobe)."""
    def berechnen(staende):
        cpi = prozent_zum_vormonat(staende["energie"]).dropna()
        gas_m = _monatsmittel(staende["benzin"])
        heute = staende["_tag"]
        fertig = gas_m[gas_m.index + pd.DateOffset(months=1) <= heute]   # Monat ist vorbei
        gas_mm = (fertig.pct_change(fill_method=None) * 100).dropna()
        if len(cpi) == 0:
            return None
        ziel = cpi.index[-1] + pd.DateOffset(months=1)
        if ziel not in gas_mm.index:
            return None
        gemeinsam = pd.concat([gas_mm, cpi], axis=1, keys=["x", "y"]).dropna().iloc[-fenster_monate:]
        if len(gemeinsam) < min_monate:
            return None
        beta, alpha = np.polyfit(gemeinsam["x"], gemeinsam["y"], 1)
        return {"zielmonat": ziel, "prognose": alpha + beta * gas_mm[ziel], "beta": beta,
                "monate": len(gemeinsam)}

    tage = sorted(set(energie.vintage_daten()) | set(benzin.vintage_daten()))
    zeilen = {}
    for t in tage:
        e = berechnen({"energie": energie.stand_am(t), "benzin": benzin.stand_am(t), "_tag": t})
        if e:
            zeilen[t] = e
    return pd.DataFrame.from_dict(zeilen, orient="index")


def nowcast_treffsicherheit(nowcast: pd.DataFrame, energie: VintageReihe) -> pd.DataFrame:
    """Letzte Prognose VOR der Veroeffentlichung gegen die erste Meldung. Echter Out-of-Sample-Test."""
    ist = neue_werte(energie, prozent_zum_vormonat).set_index("monat")
    zeilen = []
    for monat, z in ist.iterrows():
        vorher = nowcast[(nowcast["zielmonat"] == monat) & (nowcast.index < z["veroeffentlicht"])]
        if len(vorher):
            zeilen.append({"monat": monat, "prognose": vorher["prognose"].iloc[-1],
                           "erste_meldung": z["erstwert"], "naiv": z["naive_erwartung"]})
    t = pd.DataFrame(zeilen)
    if len(t):
        t["fehler_nowcast"] = t["erste_meldung"] - t["prognose"]
        t["fehler_naiv"] = t["erste_meldung"] - t["naiv"]
    return t


# ===========================================================================
# 31  Economic Surprise Detector
# ===========================================================================
def cpi_erwartung(komponenten: dict[str, VintageReihe], gesamt: VintageReihe,
                  nowcast: pd.DataFrame | None = None, monate: int = 3) -> pd.Series:
    """Modell-Erwartung fuer den Gesamt-CPI (zum Vormonat, %) VOR jeder Veroeffentlichung:
      Energie  -> Benzin-Nowcast (falls vorhanden), sonst Mittel der letzten Monate
      Rest     -> Mittel der letzten 'monate' Monate je Bestandteil
    gewichtet mit CPI_GEWICHTE. Index = Monat, fuer den die Erwartung gilt."""
    erwartung = {}
    for _, z in neue_werte(gesamt, prozent_zum_vormonat).iterrows():
        vorabend = z["veroeffentlicht"] - pd.Timedelta(days=1)
        summe, g = 0.0, 0.0
        for name, gewicht in CPI_GEWICHTE.items():
            if name not in komponenten:
                continue
            wert = np.nan
            if name == "Energie" and nowcast is not None and len(nowcast):
                n = nowcast[(nowcast["zielmonat"] == z["monat"]) & (nowcast.index <= vorabend)]
                if len(n):
                    wert = n["prognose"].iloc[-1]
            if pd.isna(wert):
                mm = prozent_zum_vormonat(komponenten[name].stand_am(vorabend)).dropna()
                wert = mm.iloc[-monate:].mean() if len(mm) else np.nan
            if not pd.isna(wert):
                summe += gewicht * wert
                g += gewicht
        erwartung[z["monat"]] = summe / g if g > 0 else np.nan
    return pd.Series(erwartung, dtype=float)


def lade_konsens(pfad: str | Path = "konsens.csv") -> pd.DataFrame:
    """Deine eigenen Konsenswerte (z. B. aus einem Wirtschaftskalender abgeschrieben).
    Format (Semikolon):
        datum;indikator;konsens
        2025-01-10;PAYEMS;165
        2025-01-15;CPIAUCSL;0.3
    datum = Tag der VEROEFFENTLICHUNG, konsens in derselben Einheit wie erstwert
    (PAYEMS: Tausend neue Stellen, CPI: % zum Vormonat). Fehlt die Datei, gibt es eine leere Tabelle."""
    pfad = Path(pfad)
    if not pfad.exists():
        return pd.DataFrame(columns=["datum", "indikator", "konsens"])
    t = pd.read_csv(pfad, sep=";", dtype={"indikator": str})
    t["datum"] = pd.to_datetime(t["datum"])
    t["konsens"] = pd.to_numeric(t["konsens"].astype(str).str.replace(",", "."), errors="coerce")
    return t.dropna(subset=["konsens"])


def ueberraschungen(ist: pd.DataFrame, modell_erwartung: pd.Series | None = None,
                    konsens: pd.DataFrame | None = None, indikator: str = "",
                    min_historie: int = 12) -> pd.DataFrame:
    """ist: Tabelle aus neue_werte(). Erwartung je Veroeffentlichung:
         1. Konsens aus konsens.csv, falls fuer diesen Tag und Indikator eingetragen
         2. sonst die Modell-Erwartung (falls angegeben)
         3. sonst die naive Erwartung (Mittel der letzten Monate)
    z = Ueberraschung geteilt durch die typische Groesse FRUEHERER Ueberraschungen
        (nur Vergangenheit, damit kein Blick in die Zukunft entsteht)."""
    t = ist.copy().reset_index(drop=True)
    t["erwartung"] = t["naive_erwartung"]
    t["quelle"] = "naiv"
    if modell_erwartung is not None:
        m = t["monat"].map(modell_erwartung)
        t.loc[m.notna(), "erwartung"] = m[m.notna()]
        t.loc[m.notna(), "quelle"] = "modell"
    if konsens is not None and len(konsens):
        k = konsens[konsens["indikator"] == indikator].drop_duplicates("datum", keep="last")
        k = k.set_index("datum")["konsens"]
        km = t["veroeffentlicht"].dt.normalize().map(k)
        t.loc[km.notna(), "erwartung"] = km[km.notna()]
        t.loc[km.notna(), "quelle"] = "konsens"
    t["ueberraschung"] = t["erstwert"] - t["erwartung"]
    # Typische Groesse: mittlere absolute Ueberraschung der bisherigen Termine (robust gegen Ausreisser)
    typisch = t["ueberraschung"].abs().expanding(min_periods=min_historie).mean().shift(1)
    t["z"] = t["ueberraschung"] / (typisch * 1.2533)     # 1.2533: mittl. Abweichung -> Standardabweichung
    return t


def surprise_index(tabellen: list[pd.DataFrame], handelstage: pd.DatetimeIndex,
                   uhrzeiten: list[str | None], halbwertszeit_tage: float = 30,
                   vorzeichen: list[int] | None = None) -> pd.Series:
    """Wie der bekannte Citi Economic Surprise Index, nur selbst gebaut:
    jede Ueberraschung (z) zaehlt ab ihrem Veroeffentlichungstag und verblasst dann
    (nach 'halbwertszeit_tage' Kalendertagen nur noch halb so stark).
    vorzeichen: +1 oder -1 je Tabelle (z. B. -1 fuer Arbeitslosenquote: hoeher = schlechter)."""
    vorzeichen = vorzeichen or [1] * len(tabellen)
    ereignisse = []
    for tab, uhr, vz in zip(tabellen, uhrzeiten, vorzeichen):
        t = tab.dropna(subset=["z"])
        tage = verfuegbar_ab(pd.DatetimeIndex(t["veroeffentlicht"]), handelstage, uhr)
        ereignisse += [(d, vz * z) for d, z in zip(tage, t["z"]) if not pd.isna(d)]
    if not ereignisse:
        return pd.Series(np.nan, index=handelstage)
    e_tage = np.array([np.datetime64(d, "D") for d, _ in ereignisse])
    e_z = np.array([z for _, z in ereignisse])
    h_tage = handelstage.values.astype("datetime64[D]")
    alter = (h_tage[:, None] - e_tage[None, :]).astype(float)       # Tage seit dem Ereignis
    gewicht = np.where(alter >= 0, 0.5 ** (np.clip(alter, 0, None) / halbwertszeit_tage), 0.0)
    werte = gewicht @ e_z
    werte[h_tage < e_tage.min()] = np.nan
    return pd.Series(werte, index=handelstage)
