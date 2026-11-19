"""
76  Energy Demand Intelligence - Energiedaten der EIA (US-Energiebehoerde)
========================================================================

Quelle: EIA Open Data API v2 (kostenlos, Schluessel: https://www.eia.gov/opendata/register.php)
Der Schluessel kommt aus der Umgebungsvariable EIA_API_KEY.

Welche Reihen (alle woechentlich, seit 1982 bzw. 2010):
  Oel-Wochenbericht (Weekly Petroleum Status Report), Mittwoch 10:30 New York
    rohoel       WCESTUS1   Rohoel-Lager USA ohne strategische Reserve, Tsd. Barrel
    benzin       WGTSTUS1   Benzin-Lager, Tsd. Barrel
    destillat    WDISTUS1   Diesel/Heizoel-Lager, Tsd. Barrel
    nachfrage    WRPUPUS2   gelieferte Oelprodukte gesamt (= Nachfrage), Tsd. Barrel pro Tag
    raffinerie   WPULEUS3   Auslastung der Raffinerien, %
  Erdgas-Speicherbericht, Donnerstag 10:30 New York
    lager        NW2_EPG0_SWO_R48_BCF  Arbeitsgas im Speicher (USA ohne Alaska/Hawaii), Mrd. Kubikfuss

Was wir daraus machen (Hypothesen, nicht Tatsachen):
  oel_ueberraschung  Lager sinken staerker als in dieser Jahreszeit ueblich -> Oel eher fester (USO)
  oel_knappheit      Lager liegen unter dem 5-Jahres-Durchschnitt der Jahreszeit -> Terminkurve
                     eher in "Backwardation" -> fuer Futures-ETFs wie USO historisch guenstiger
                     (Gorton/Hayashi/Rouwenhorst 2013: Lagerbestaende erklaeren Rohstoff-Risikopraemien)
  erdgas_knappheit   dasselbe fuer Erdgas (UNG)
  nachfrage_trend    Lagebild: Oelnachfrage 4 Wochen gegen Vorjahr (Konjunktur-Hinweis)

Ehrlich vorweg: Der Oel-Wochenbericht ist eine der meistbeobachteten Zahlen der Welt.
Der Kurs reagiert in Sekunden. Wir handeln erst am naechsten Morgen. Ein Vorteil muesste also
aus einer LANGSAMEN Wirkung kommen (Knappheit ueber Wochen), nicht aus der Ueberraschung selbst.
Die EIA-API liefert nur den HEUTIGEN Datenstand. Wochenzahlen werden selten revidiert,
ein kleiner Rest an "heutigem Wissen" bleibt aber im Backtest.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import basis as b

EIA_URL = "https://api.eia.gov/v2/seriesid/"
OEL_UHRZEIT = "10:30"
GAS_UHRZEIT = "10:30"
OEL_TAGE_NACH_PERIODE = 5      # Woche bis Freitag -> Mittwoch
GAS_TAGE_NACH_PERIODE = 6      # Woche bis Freitag -> Donnerstag

OEL_REIHEN = {
    "rohoel": "PET.WCESTUS1.W",
    "benzin": "PET.WGTSTUS1.W",
    "destillat": "PET.WDISTUS1.W",
    "nachfrage": "PET.WRPUPUS2.W",
    "raffinerie": "PET.WPULEUS3.W",
}
GAS_REIHEN = {"lager": "NG.NW2_EPG0_SWO_R48_BCF.W"}
QUELLE_OEL = "alt:oel"
QUELLE_GAS = "alt:erdgas"


# ===========================================================================
# Laden
# ===========================================================================
def eia_antwort_lesen(antwort: dict) -> pd.Series:
    """JSON der EIA-API v2 -> Series (Index = Periode, Werte als Zahl). Werte kommen als Text."""
    zeilen = antwort.get("response", {}).get("data", [])
    if not zeilen:
        return pd.Series(dtype=float)
    t = pd.DataFrame(zeilen)
    s = pd.Series(pd.to_numeric(t["value"], errors="coerce").values, index=pd.to_datetime(t["period"]))
    return s[~s.index.duplicated(keep="last")].sort_index().dropna()


def lade_eia(serien_id: str, neu_laden: bool = False) -> pd.Series:
    """Eine Wochenreihe ueber die EIA-API v2, mit Zwischenspeicher (20 Stunden)."""
    name = "eia_" + serien_id.replace(".", "_")
    if not neu_laden and (c := b.aus_cache(name)) is not None:
        return c.iloc[:, 0]
    schluessel = b.api_schluessel("EIA_API_KEY", "https://www.eia.gov/opendata/register.php")
    teile, offset = [], 0
    while True:
        antwort = b.http_json(EIA_URL + serien_id, {"api_key": schluessel, "offset": offset, "length": 5000},
                              geheim=schluessel)
        s = eia_antwort_lesen(antwort)
        teile.append(s)
        if len(s) < 5000:
            break
        offset += 5000
    s = pd.concat(teile).sort_index()
    s = s[~s.index.duplicated(keep="last")]
    if s.empty:
        raise SystemExit(f"EIA lieferte keine Daten fuer {serien_id}.")
    b.in_cache(name, s.to_frame("wert"))
    return s


def lade_alles(neu_laden: bool = False) -> dict[str, pd.DataFrame]:
    """Rueckgabe: {'oel': DataFrame Spalten wie OEL_REIHEN, 'erdgas': DataFrame}. Index = Periode."""
    oel = pd.DataFrame({n: lade_eia(i, neu_laden) for n, i in OEL_REIHEN.items()})
    gas = pd.DataFrame({n: lade_eia(i, neu_laden) for n, i in GAS_REIHEN.items()})
    return {"oel": oel, "erdgas": gas}


def als_quellen(roh: dict[str, pd.DataFrame], handelstage: pd.DatetimeIndex) -> dict[str, pd.DataFrame]:
    """Periodenwerte -> Verfuegbarkeits-Tabellen (Index = erster nutzbarer Handelstag)."""
    oel, gas = roh["oel"], roh["erdgas"]
    return {
        QUELLE_OEL: b.verfuegbarkeits_tabelle(oel, b.wochenbericht_termine(oel.index, OEL_TAGE_NACH_PERIODE),
                                              handelstage, OEL_UHRZEIT),
        QUELLE_GAS: b.verfuegbarkeits_tabelle(gas, b.wochenbericht_termine(gas.index, GAS_TAGE_NACH_PERIODE),
                                              handelstage, GAS_UHRZEIT),
    }


# ===========================================================================
# Merkmale
# ===========================================================================
def _wochen_aenderung(tab: pd.DataFrame, spalte: pd.Series) -> pd.Series:
    """Aenderung zur Vorwoche - nur wenn die Vorwoche wirklich 7 Tage vorher war."""
    abstand = tab["periode"].diff().dt.days
    return spalte.diff().where(abstand == 7)


def oel_gesamt(tab: pd.DataFrame) -> pd.Series:
    """Rohoel + Benzin + Destillat in Tsd. Barrel (die Lager, die der Markt zusammen beobachtet)."""
    return tab[["rohoel", "benzin", "destillat"]].sum(axis=1, min_count=3)


def lager_ueberraschung(tab: pd.DataFrame, lager: pd.Series, jahre: int = 5) -> pd.DataFrame:
    """Je Woche: Aenderung, 'normale' Aenderung in dieser Kalenderwoche (Vorjahre), Ueberraschung, z."""
    aend = _wochen_aenderung(tab, lager)
    norm = b.saison_norm(tab["periode"], aend, jahre=jahre)
    ueberr = aend - norm
    return pd.DataFrame({"aenderung": aend, "norm": norm, "ueberraschung": ueberr,
                         "z": b.z_bisher(ueberr)}, index=tab.index)


def lager_abstand(tab: pd.DataFrame, lager: pd.Series, jahre: int = 5) -> pd.Series:
    """Lagerbestand gegen den Durchschnitt derselben Jahreszeit der Vorjahre, in Prozent."""
    norm = b.saison_norm(tab["periode"], lager, jahre=jahre)
    return (lager / norm - 1) * 100


# ---------------------------------------------------------------- Scores fuer Strategien
def score_oel_ueberraschung(tab: pd.DataFrame, params: dict) -> pd.Series:
    """Positiv = Lager sanken in den letzten 'wochen' Wochen staerker als normal."""
    u = lager_ueberraschung(tab, oel_gesamt(tab))
    return -u["z"].rolling(params.get("wochen", 1), min_periods=1).mean()


def score_oel_knappheit(tab: pd.DataFrame, params: dict) -> pd.Series:
    """Positiv = Lager liegen unter dem Normalwert (in %)."""
    return -lager_abstand(tab, oel_gesamt(tab))


def score_erdgas_knappheit(tab: pd.DataFrame, params: dict) -> pd.Series:
    return -lager_abstand(tab, tab["lager"])


def nachfrage_trend(tab: pd.DataFrame) -> pd.Series:
    """Oelnachfrage (4-Wochen-Schnitt) gegen dieselbe Zeit im Vorjahr, in %. Saison faellt so heraus."""
    vier = tab.set_index("periode")["nachfrage"].rolling(4).mean()
    vorjahr = b.saison_norm(vier.index, vier, jahre=1, breite_wochen=0, min_jahre=1)
    return pd.Series(((vier / vorjahr.values - 1) * 100).values, index=tab.index)


def katalog() -> dict:
    """Name -> (Strategie, Parameter-Gitter, Standard-Parameter). Wenige Varianten mit Absicht:
    jede zusaetzliche Variante hebt die Huerde im Deflated-Sharpe-Test."""
    from validierung import parameter_gitter as g
    return {
        "76a Oel-Lager-Ueberraschung (USO)": (
            b.long_flat_strategie("USO", QUELLE_OEL, score_oel_ueberraschung),
            g(wochen=[1, 4], schwelle=[0.0, 0.5]), {"wochen": 4, "schwelle": 0.0}),
        "76b Oel-Knappheit (USO)": (
            b.long_flat_strategie("USO", QUELLE_OEL, score_oel_knappheit),
            g(schwelle=[0.0, 3.0, 6.0]), {"schwelle": 0.0}),
        "76c Erdgas-Knappheit (UNG)": (
            b.long_flat_strategie("UNG", QUELLE_GAS, score_erdgas_knappheit),
            g(schwelle=[0.0, 5.0, 10.0]), {"schwelle": 0.0}),
    }


def lagebild(quellen: dict[str, pd.DataFrame]) -> dict[str, str]:
    """Letzter Stand, zum Anschauen."""
    out = {}
    if QUELLE_OEL in quellen:
        tab = quellen[QUELLE_OEL]
        u = lager_ueberraschung(tab, oel_gesamt(tab)).iloc[-1]
        abst = lager_abstand(tab, oel_gesamt(tab)).iloc[-1]
        p = tab["periode"].iloc[-1].date()
        out[f"Oel-Lager Woche bis {p}: Aenderung"] = f"{u['aenderung']:+,.0f} Tsd. Barrel (normal {u['norm']:+,.0f})"
        out["Oel-Lager gegen 5-Jahres-Schnitt der Jahreszeit"] = f"{abst:+.1f} %"
        out["Oelnachfrage 4 Wochen gegen Vorjahr"] = f"{nachfrage_trend(tab).iloc[-1]:+.1f} %"
        out["Raffinerie-Auslastung"] = f"{tab['raffinerie'].iloc[-1]:.1f} %"
    if QUELLE_GAS in quellen:
        tab = quellen[QUELLE_GAS]
        out[f"Erdgas-Speicher Woche bis {tab['periode'].iloc[-1].date()} gegen Normal"] = \
            f"{lager_abstand(tab, tab['lager']).iloc[-1]:+.1f} %"
    return out


# ===========================================================================
# Kuenstliche Daten (nur fuer --demo und Tests)
# ===========================================================================
def demo_roh(start: str = "1995-01-06", ende: str = "2026-11-13", seed: int = 7) -> dict[str, pd.DataFrame]:
    """Lager mit Jahreszeit-Muster und Zufall. Sagt NICHTS ueber echte Maerkte."""
    rng = np.random.default_rng(seed)
    perioden = pd.date_range(start, ende, freq="W-FRI")
    n = len(perioden)
    woche = perioden.isocalendar().week.values.astype(float)
    saison = np.sin(2 * np.pi * (woche - 10) / 52)

    def lager(niveau, amplitude, laerm):
        zufall = np.cumsum(rng.normal(0, laerm, n))
        zufall -= pd.Series(zufall).rolling(150, min_periods=1).mean().values * 0.5   # nicht ewig wegdriften
        return niveau + amplitude * saison + zufall

    oel = pd.DataFrame({
        "rohoel": lager(430_000, 15_000, 3_000),
        "benzin": lager(225_000, -12_000, 1_800),
        "destillat": lager(130_000, 10_000, 1_500),
        "nachfrage": 20_000 + 600 * saison + rng.normal(0, 400, n),
        "raffinerie": np.clip(88 + 4 * saison + rng.normal(0, 2, n), 60, 99),
    }, index=perioden)
    gas = pd.DataFrame({"lager": np.clip(lager(2_800, -900, 40), 500, None)}, index=perioden + pd.Timedelta(days=0))
    return {"oel": oel, "erdgas": gas}
