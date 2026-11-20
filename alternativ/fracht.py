"""
75  Freight Rate Intelligence - Frachtdaten
=========================================

Was es KOSTENLOS und sauber gibt:
  BDRY   Breakwave Dry Bulk Shipping ETF (Yahoo, seit 2018). Haelt Terminkontrakte auf
         Trockenfracht-Raten (Capesize/Panamax/Supramax). Das ist ein handelbarer Kurs:
         keine Veroeffentlichungs-Verzoegerung, keine Revisionen.
  Cass   Cass Freight Index (FRED: FRGSHPUSM649NCIS = Sendungen, FRGEXPUSM649NCIS = Ausgaben).
         Monatlich, LKW/Bahn in den USA. Kommt ueber makro_daten.lade_vintages (ALFRED),
         also mit den Datenstaenden von damals. Braucht FRED_API_KEY wie die Makro-Bausteine.

Was es NICHT kostenlos gibt: den Baltic Dry Index selbst (Lizenz der Baltic Exchange),
die taeglichen Containerraten von Drewry (WCI) und Freightos (FBX) nur als Webseite - deren
Bedingungen erlauben kein automatisches Auslesen fuer ein Handelssystem.

Hypothesen:
  75a Trockenfracht-Trend   Frachtraten laufen in langen Wellen (wenig Schiffe, viel Nachfrage
                            -> Raten steigen ueber Monate). Trendfolge auf BDRY selbst.
  75b Fracht-Rezession      Cass-Sendungen im Minus gegenueber Vorjahr -> US-Wirtschaft schwaecher
                            -> Aktien (SPY) meiden. Achtung: 2019 und 2023 gab es "Fracht-Rezessionen"
                            ohne Aktien-Baerenmarkt. Genau deshalb muss es durch die Validierung.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import basis as b

CASS_SENDUNGEN = "FRGSHPUSM649NCIS"
QUELLE_CASS = "alt:cass"
FRACHT_ETF = "BDRY"


# ===========================================================================
# Laden
# ===========================================================================
def lade_cass(neu_laden: bool = False) -> pd.DataFrame:
    """Cass-Sendungen als Tabelle je Monat: erstwert + veroeffentlicht (aus ALFRED).
    Hat ALFRED fuer die Reihe keine echten Datenstaende (nur einen), wird das Datum geschaetzt:
    Monatsende + 20 Tage (Cass erscheint etwa Mitte des Folgemonats) - vorsichtig spaet."""
    import makro_daten as md
    # Wie die anderen Quellen hier (basis.aus_cache): nach 20 Stunden neu holen. Scheitert das, gilt der
    # alte Stand weiter; wie alt er ist, zeigt makro_daten.abruf_stand(CASS_SENDUNGEN).
    reihe = md.lade_vintages(CASS_SENDUNGEN, neu_laden=neu_laden, max_alter_stunden=b.CACHE_STUNDEN)
    return erstwerte_aus_vintages(reihe)


def erstwerte_aus_vintages(reihe) -> pd.DataFrame:
    erst = reihe.erstveroeffentlichung()[["erstwert", "veroeffentlicht"]]
    if len(reihe.vintage_daten()) < 3:
        print(f"  Hinweis: {reihe.name} hat bei ALFRED keine Datenstaende - Veroeffentlichung geschaetzt.")
        erst["veroeffentlicht"] = erst.index + pd.offsets.MonthEnd(0) + pd.Timedelta(days=20)
        erst["erstwert"] = reihe.aktuell().reindex(erst.index)
    return erst


def als_quellen(cass: pd.DataFrame | None, handelstage: pd.DatetimeIndex) -> dict[str, pd.DataFrame]:
    if cass is None or cass.empty:
        return {}
    werte = cass[["erstwert"]].rename(columns={"erstwert": "sendungen"})
    return {QUELLE_CASS: b.verfuegbarkeits_tabelle(werte, cass["veroeffentlicht"], handelstage, None)}


# ===========================================================================
# Merkmale
# ===========================================================================
def cass_vorjahr(tab: pd.DataFrame) -> pd.Series:
    """Sendungen gegen denselben Monat im Vorjahr, in % (jeweils die ERSTmeldung).
    Nur Zeilen der Tabelle werden benutzt - also nur, was bis dahin veroeffentlicht war."""
    s = pd.Series(tab["sendungen"].values, index=pd.DatetimeIndex(tab["periode"]))
    vorjahr = s.reindex(s.index - pd.DateOffset(years=1)).values
    return pd.Series((s.values / vorjahr - 1) * 100, index=tab.index)


def score_cass(tab: pd.DataFrame, params: dict) -> pd.Series:
    """Hoeher = Fracht laeuft besser. Mit 'glaetten' Monaten gemittelt (Einzelmonate sind wackelig)."""
    return cass_vorjahr(tab).rolling(params.get("glaetten", 3), min_periods=1).mean()


def strategie_fracht_trend(daten: dict, params: dict) -> pd.DataFrame:
    """75a: In BDRY, solange der Schlusskurs ueber seinem Durchschnitt der letzten 'tage' liegt."""
    close = daten[FRACHT_ETF]["Close"]
    sma = close.rolling(params["tage"]).mean()
    return pd.DataFrame({FRACHT_ETF: (close > sma).astype(float)}, index=close.index)


strategie_fracht_trend.ziel = FRACHT_ETF
strategie_fracht_trend.quelle = None


def katalog() -> dict:
    from validierung import parameter_gitter as g
    return {
        "75a Trockenfracht-Trend (BDRY)": (strategie_fracht_trend, g(tage=[20, 50, 100]), {"tage": 50}),
        "75b Fracht-Rezession Cass (SPY)": (
            # Cass erscheint monatlich: bis 75 Tage alt ist normal, aelter -> Quelle verstummt -> Cash
            b.long_flat_strategie("SPY", QUELLE_CASS, score_cass, max_alter_tage=75),
            g(glaetten=[1, 3], schwelle=[-3.0, 0.0]), {"glaetten": 3, "schwelle": -3.0}),
    }


def lagebild(quellen: dict, kurse: dict) -> dict[str, str]:
    out = {}
    if FRACHT_ETF in kurse:
        c = kurse[FRACHT_ETF]["Close"]
        out["BDRY (Trockenfracht) letzte 3 Monate"] = f"{(c.iloc[-1] / c.iloc[-64] - 1) * 100:+.1f} %"
        out["BDRY ueber 50-Tage-Schnitt"] = "ja" if c.iloc[-1] > c.rolling(50).mean().iloc[-1] else "nein"
    if QUELLE_CASS in quellen:
        tab = quellen[QUELLE_CASS]
        out[f"Cass-Sendungen {tab['periode'].iloc[-1]:%Y-%m} gegen Vorjahr"] = f"{cass_vorjahr(tab).iloc[-1]:+.1f} %"
    return out


# ===========================================================================
# Kuenstliche Daten
# ===========================================================================
def demo_cass(start: str = "2000-01-01", ende: str = "2026-09-01", seed: int = 5) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    monate = pd.date_range(start, ende, freq="MS")
    n = len(monate)
    welle = np.cumsum(rng.normal(0, 0.012, n))
    saison = 0.05 * np.sin(2 * np.pi * (monate.month.values - 3) / 12)
    werte = 1.1 * np.exp(welle + saison + rng.normal(0, 0.015, n))
    veroeff = monate + pd.offsets.MonthEnd(0) + pd.to_timedelta(rng.integers(12, 20, n), unit="D")
    return pd.DataFrame({"erstwert": werte, "veroeffentlicht": veroeff}, index=monate)
