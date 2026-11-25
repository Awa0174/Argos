"""
62  Earnings Surprise Analyzer: Wie ueberraschend waren die Quartalszahlen?
=======================================================================

Eine "Ueberraschung" braucht eine Erwartung. Zwei Wege:

A) Ohne Bezahldaten: SUE ("standardized unexpected earnings", seit den 1980ern in der Forschung)
     Erwartung   = Gewinn je Aktie im selben Quartal des Vorjahres plus der uebliche Zuwachs
     SUE         = (Abweichung von dieser Erwartung) / uebliche Schwankung in den 8 Quartalen davor
   SUE = +2 heisst: die Verbesserung war doppelt so gross wie die uebliche Schwankung.
   Dasselbe fuer den Umsatz (SUE_umsatz).

B) Mit Analystenschaetzungen ("Konsens"): Die gibt es bei der SEC NICHT. Wer sie hat (z. B. vom
   Broker oder einer Finanzseite), traegt sie in unternehmen/konsens.csv ein:
       ticker;quartalsende;kennzahl;konsens
       DEMO;2025-12-31;eps;0.71
   kennzahl ist eps oder umsatz (Umsatz in USD). Achtung: Analysten schaetzen meist den
   "bereinigten" Gewinn (non-GAAP). Die SEC-Zahl ist der offizielle GAAP-Gewinn. Beide
   koennen deutlich auseinanderliegen - dann ist die Ueberraschung kuenstlich.

Wann war die Zahl bekannt?
   Die Firma meldet ihre Zahlen zuerst per Pressemitteilung (8-K, Item 2.02), Tage oder Wochen
   VOR dem Quartalsbericht (10-Q). Die XBRL-Zahlen kommen aber aus dem 10-Q.
     bekanntgabe    Tag der Pressemitteilung (fuer Ereignisstudien: da reagiert der Kurs)
     verfuegbar_ab  Tag des 10-Q (vorsichtig; fuer Backtests mit den XBRL-Zahlen)
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .fundamentaldaten import vorjahr
from .hinweise import Hinweis

KONSENS_DATEI = Path(__file__).parent / "konsens.csv"


def sue(reihe: pd.Series, fenster: int = 8, mindestens: int = 4) -> pd.Series:
    """Standardisierte Ueberraschung gegen das Vorjahresquartal ("saisonaler Zufallspfad mit Trend"):
         d    = Wert - Wert im Vorjahresquartal
         SUE  = (d - Mittel der frueheren d) / Streuung der frueheren d
    Der Trend (Mittel der frueheren d) wird abgezogen: Eine Firma, die jedes Jahr gleichmaessig
    um 5 % waechst, ueberrascht nicht, wenn sie wieder um 5 % waechst.
    Mittel und Streuung kommen nur aus FRUEHEREN Quartalen (shift(1)), kein Blick nach vorn."""
    r = reihe.sort_index()
    d = r - vorjahr(r).reindex(r.index)
    frueher = d.shift(1).rolling(fenster, min_periods=mindestens)
    streu = frueher.std()
    return (d - frueher.mean()) / streu.where(streu > 0)


def bekanntgaben(tabelle: pd.DataFrame, meldungen: pd.DataFrame, max_tage: int = 100) -> pd.Series:
    """Fuer jedes Quartal: verfuegbar_ab der ersten 8-K mit Item 2.02 nach Quartalsende und
    spaetestens am Tag des Quartalsberichts. Ohne passende 8-K: Tag des Quartalsberichts."""
    pm = meldungen[meldungen["form"].isin(["8-K", "8-K/A"]) & meldungen["items"].str.contains("2.02", regex=False)]
    pm_tage = pm["verfuegbar_ab"].sort_values()
    out = {}
    for ende, z in tabelle.iterrows():
        bericht = z.get("bekannt_ab", pd.NaT)
        grenze = bericht if pd.notna(bericht) else ende + pd.Timedelta(days=max_tage)
        kand = pm_tage[(pm_tage > ende) & (pm_tage <= grenze)]
        out[ende] = kand.iloc[0] if len(kand) else bericht
    return pd.Series(out, dtype="datetime64[ns]")


def lade_konsens(pfad: Path | str = KONSENS_DATEI, ticker: str | None = None) -> pd.DataFrame:
    """Eigene Konsensschaetzungen (siehe oben). Fehlt die Datei: leere Tabelle."""
    pfad = Path(pfad)
    if not pfad.exists():
        return pd.DataFrame(columns=["ticker", "quartalsende", "kennzahl", "konsens"])
    k = pd.read_csv(pfad, sep=";", comment="#")
    k["quartalsende"] = pd.to_datetime(k["quartalsende"])
    k["kennzahl"] = k["kennzahl"].str.strip().str.lower()
    if ticker is not None and "ticker" in k:
        k = k[k["ticker"].str.upper() == ticker.upper()]
    return k


def _konsens_fuer(konsens: pd.DataFrame, kennzahl: str, bekanntgaben: pd.Series, meldungen=None) -> pd.Series:
    k = konsens[konsens["kennzahl"] == kennzahl]
    werte = {}
    for ende, termin in bekanntgaben.items():
        nah = k[(k["quartalsende"] - ende).abs() <= pd.Timedelta(days=10)]
        if pd.notna(termin):
            if "geschaetzt_am" not in nah:
                werte[ende] = np.nan
                continue
            # termin ist der nutzbare Handelstag. Die SEC-Meldung kann vom Vorabend stammen.
            grenze = pd.Timestamp(termin).normalize() - pd.offsets.BDay(1)
            if meldungen is not None and "eingereicht" in meldungen:
                belege = meldungen.loc[(meldungen.verfuegbar_ab == termin)
                                       & meldungen.form.isin(["8-K", "8-K/A", "10-Q", "10-K"]), "eingereicht"].dropna()
                if len(belege):
                    grenze = belege.min().normalize()
            stand = pd.to_datetime(nah["geschaetzt_am"], utc=True, errors="coerce", format="mixed")
            nah = nah.assign(stand=stand).loc[stand < pd.to_datetime(grenze, utc=True)].sort_values("stand")
        werte[ende] = float(nah["konsens"].iloc[-1]) if len(nah) else np.nan
    return pd.Series(werte, dtype=float)


def ueberraschungen(tabelle: pd.DataFrame, meldungen: pd.DataFrame | None = None,
                    konsens: pd.DataFrame | None = None) -> pd.DataFrame:
    """Eine Zeile pro Quartal.

    Spalten: eps, eps_vorjahr, sue_eps, umsatz, sue_umsatz, (eps_konsens, ueberraschung_eps,
             umsatz_konsens, ueberraschung_umsatz), bekanntgabe, verfuegbar_ab
    """
    out = pd.DataFrame(index=tabelle.index)
    if "eps_verwaessert" in tabelle:
        eps = tabelle["eps_verwaessert"]
        out["eps"] = eps
        out["eps_vorjahr"] = vorjahr(eps).reindex(tabelle.index)
        out["sue_eps"] = sue(eps)
    if "umsatz" in tabelle:
        out["umsatz"] = tabelle["umsatz"]
        out["sue_umsatz"] = sue(tabelle["umsatz"])
    out["verfuegbar_ab"] = tabelle.get("bekannt_ab", pd.NaT)
    out["bekanntgabe"] = bekanntgaben(tabelle, meldungen) if meldungen is not None else out["verfuegbar_ab"]
    if konsens is not None and len(konsens):
        for name, spalte in (("eps", "eps"), ("umsatz", "umsatz")):
            if spalte in out:
                k = _konsens_fuer(konsens, name, out["bekanntgabe"], meldungen)
                out[f"{name}_konsens"] = k
                out[f"ueberraschung_{name}"] = (out[spalte] - k) / k.abs().where(k != 0)
    return out


def ueberraschung_hinweise(u: pd.DataFrame, grenze: float = 2.0) -> list[Hinweis]:
    if u.empty:
        return []
    q, z = u.index[-1], u.iloc[-1]
    out = []
    for spalte, name in (("sue_eps", "Gewinn je Aktie"), ("sue_umsatz", "Umsatz")):
        w = z.get(spalte, np.nan)
        if pd.notna(w) and abs(w) >= grenze:
            richtung = "positiv" if w > 0 else "negativ"
            out.append(Hinweis(62, "info" if w > 0 else "warnung",
                               f"{name}: starke {richtung}e Ueberraschung gegen Vorjahresquartal (SUE {w:+.1f})", q, w))
    w = z.get("ueberraschung_eps", np.nan)
    if pd.notna(w) and abs(w) >= 0.05:
        out.append(Hinweis(62, "info" if w > 0 else "warnung",
                           f"Gewinn je Aktie {w:+.0%} gegen deinen Konsens (GAAP vs. bereinigt beachten!)", q, w))
    return out


def drift_studie(u: pd.DataFrame, kurse: pd.Series, markt: pd.Series | None = None,
                 nach: int = 60, grenze: float = 1.0) -> pd.DataFrame:
    """"Post-Earnings-Announcement-Drift": Laufen Kurse nach positiven Ueberraschungen weiter
    hoch (und nach negativen weiter runter)? Ueberrendite ab dem Tag, an dem die Zahl im
    Backtest verfuegbar war (verfuegbar_ab = Quartalsbericht), 'nach' Handelstage lang.
    Gruppen: positiv (SUE >= grenze), negativ (SUE <= -grenze), neutral."""
    from .ereignisse import ereignisstudie, studie_zusammenfassen
    d = u.dropna(subset=["sue_eps", "verfuegbar_ab"])
    gruppen = {"positiv": d[d["sue_eps"] >= grenze], "negativ": d[d["sue_eps"] <= -grenze],
               "neutral": d[d["sue_eps"].abs() < grenze]}
    zeilen = {}
    for name, g in gruppen.items():
        s = ereignisstudie(g["verfuegbar_ab"], kurse, markt, nach=nach)
        z = studie_zusammenfassen(s).loc["danach"]
        zeilen[name] = z
    return pd.DataFrame(zeilen).T
