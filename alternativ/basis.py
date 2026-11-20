"""
Gemeinsame Bausteine fuer alternative Daten (Kategorie H)
=========================================================

Die wichtigste Regel bei alternativen Daten: Ein Wert gehoert in den Backtest erst an dem
Tag, an dem man ihn WIRKLICH hatte. Der Lagerbestand fuer die Woche bis Freitag kommt erst
am Mittwoch danach, Wetter-Reanalysen kommen Tage spaeter, Google Trends nach Wochenende.

Deshalb speichern wir jede alternative Datenreihe als "Verfuegbarkeits-Tabelle":
    Index   = Handelstag, an dessen Schlusskurs der Wert zum ersten Mal benutzt werden darf
    periode = wofuer der Wert steht (z. B. Woche bis 2024-03-08, oder Wettertag 2024-03-08)
    weitere Spalten = die Werte
So eine Tabelle kommt zusammen mit den Kursen in das 'daten'-dict von validierung.py.
validierung.daten_bis() schneidet sie dann am Stichtag ab wie die Kurse. Damit gibt es zwei Pruefungen:
  pruefe_lookahead() (validierung.py) findet RECHENFEHLER, die spaetere Zeilen benutzen
                     (z. B. Mittelwert ueber die ganze Historie, zentrierte Durchschnitte).
  pruefe_verzug()    (hier) findet DATIERUNGSFEHLER: ein Wert steht zu frueh in der Tabelle.
                     Das kann pruefe_lookahead nicht sehen, weil der Fehler dann schon in
                     den Daten steckt und beim Abschneiden mitwandert.

Bausteine:
  api_schluessel("EIA_API_KEY")      Schluessel NUR aus Umgebungsvariablen
  http_json(url, params)             Abruf mit Wiederholung, ohne den Schluessel je auszugeben
  verfuegbarkeits_tabelle(...)       Werte + Veroeffentlichungstag -> Tabelle wie oben
  saison_norm(...)                   "normal fuer diese Kalenderwoche" aus FRUEHEREN Jahren
  z_bisher(...)                      Abstand zum Bisherigen in Standardabweichungen
  auf_kurstage(...)                  Signal je Verfuegbarkeitstag -> Wert je Kurstag
  long_flat_strategie(...)           Strategie-Funktion im Format von validierung.py
  ereignis_studie(...)               77: Reagiert eine Aktie auf eine Liste von Ereignissen?
"""
from __future__ import annotations

import json
import math
import os

import schluessel  # noqa: F401  liest schluessel.env (nur auf deinem Laptop)
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from statistics import NormalDist
from typing import Callable

import numpy as np
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar

ORDNER = Path(__file__).parent
CACHE_ORDNER = ORDNER / "cache"          # steht ueber 'cache/' in .gitignore
CACHE_STUNDEN = 20                      # aelter als das: Die Quelle wird neu geholt (also einmal am Tag)
BOERSENSCHLUSS = "16:00"                 # New York
_N = NormalDist()


# ===========================================================================
# Schluessel und Abruf
# ===========================================================================
def api_schluessel(variable: str, wo_bekommen: str = "") -> str:
    """Liest einen API-Schluessel aus einer Umgebungsvariable. Er steht NIE im Code."""
    wert = os.environ.get(variable, "").strip()
    if not wert:
        raise SystemExit(
            f"Umgebungsvariable {variable} fehlt.\n"
            f"  PowerShell (nur dieses Fenster):  $env:{variable} = \"dein-schluessel\"\n"
            f"  Dauerhaft:                        setx {variable} \"dein-schluessel\"  (neues Fenster oeffnen)\n"
            + (f"  Schluessel bekommst du hier: {wo_bekommen}" if wo_bekommen else ""))
    return wert


def _ohne_schluessel(text: str, geheim: str | None) -> str:
    return text.replace(geheim, "***") if geheim else text


def http_json(url: str, params: dict | list | None = None, versuche: int = 4,
              geheim: str | None = None, timeout: int = 60) -> dict | list:
    """GET-Abruf, Antwort als JSON. Bei Netzfehlern bis zu 'versuche'-mal mit wachsender Pause.
    'geheim' (der Schluessel) wird in Fehlermeldungen durch *** ersetzt."""
    voll = url + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
    letzter = None
    for i in range(versuche):
        try:
            anfrage = urllib.request.Request(voll, headers={"User-Agent": "argos-lernprojekt"})
            with urllib.request.urlopen(anfrage, timeout=timeout) as antwort:
                return json.loads(antwort.read().decode("utf-8"))
        except urllib.error.HTTPError as fehler:
            if fehler.code in (400, 401, 403, 404):          # Wiederholen hilft hier nicht
                raise SystemExit(_ohne_schluessel(f"Abruf abgelehnt ({fehler.code}): {voll}", geheim))
            letzter = fehler
        except (urllib.error.URLError, TimeoutError, ConnectionError) as fehler:
            letzter = fehler
        time.sleep(2 ** i)
    raise SystemExit(_ohne_schluessel(f"Abruf fehlgeschlagen nach {versuche} Versuchen: {voll} ({letzter})",
                                      geheim))


def cache_pfad(name: str) -> Path:
    CACHE_ORDNER.mkdir(exist_ok=True)
    return CACHE_ORDNER / f"{name}.csv"


def aus_cache(name: str, max_alter_stunden: float = CACHE_STUNDEN) -> pd.DataFrame | None:
    """Liest eine zwischengespeicherte Tabelle, wenn sie juenger als max_alter_stunden ist."""
    p = CACHE_ORDNER / f"{name}.csv"
    if not p.exists() or (time.time() - p.stat().st_mtime) / 3600 > max_alter_stunden:
        return None
    return pd.read_csv(p, sep=";", parse_dates=[0], index_col=0)


def in_cache(name: str, tabelle: pd.DataFrame) -> None:
    tabelle.to_csv(cache_pfad(name), sep=";", date_format="%Y-%m-%d")


# ===========================================================================
# Wann war ein Wert bekannt?
# ===========================================================================
def us_feiertage(von, bis) -> pd.DatetimeIndex:
    return USFederalHolidayCalendar().holidays(pd.Timestamp(von) - pd.Timedelta(days=10),
                                               pd.Timestamp(bis) + pd.Timedelta(days=10))


def wochenbericht_termine(perioden, tage_nach_periode: int) -> pd.DatetimeIndex:
    """Veroeffentlichungstag eines Wochenberichts.
    perioden: Ende der Berichtswoche (bei der EIA ein Freitag).
    tage_nach_periode: regulaerer Abstand, z. B. 5 = Mittwoch fuer den Oel-Wochenbericht.
    Liegt zwischen Periode und Termin ein US-Feiertag (Mo bis Fr), verschiebt die EIA den Bericht
    um einen Tag. Das bilden wir nach - lieber einen Tag zu spaet als zu frueh."""
    p = pd.DatetimeIndex(pd.to_datetime(perioden)).normalize()
    if len(p) == 0:
        return p
    feiertage = set(us_feiertage(p.min(), p.max() + pd.Timedelta(days=tage_nach_periode)))
    termine = []
    for tag in p:
        termin = tag + pd.Timedelta(days=tage_nach_periode)
        zwischen = pd.date_range(tag + pd.Timedelta(days=1), termin)
        if any(t in feiertage and t.weekday() < 5 for t in zwischen):
            termin += pd.Timedelta(days=1)
        termine.append(termin)
    return pd.DatetimeIndex(termine)


def handelstag_ab(tage, handelstage: pd.DatetimeIndex, uhrzeit: str | None = None) -> pd.DatetimeIndex:
    """Ab welchem Handelstag (Entscheidung zum Schlusskurs) darf ein Wert benutzt werden?
    Vor 16:00 New York an einem Handelstag veroeffentlicht -> derselbe Tag.
    Danach, am Wochenende/Feiertag oder ohne bekannte Uhrzeit -> naechster Handelstag.
    (Gleiche Regel wie makro_daten.verfuegbar_ab.)"""
    tage = pd.DatetimeIndex(pd.to_datetime(tage)).normalize()
    gleicher_tag = uhrzeit is not None and uhrzeit < BOERSENSCHLUSS
    pos = handelstage.searchsorted(tage, side="left" if gleicher_tag else "right")
    return pd.DatetimeIndex([handelstage[i] if i < len(handelstage) else pd.NaT for i in pos])


def verfuegbarkeits_tabelle(werte: pd.DataFrame | pd.Series, veroeffentlicht, handelstage: pd.DatetimeIndex,
                            uhrzeit: str | None = None) -> pd.DataFrame:
    """werte: Index = Periode (z. B. Woche bis Freitag). veroeffentlicht: Tag der Veroeffentlichung
    je Zeile. Ergebnis: Index = erster nutzbarer Handelstag, Spalte 'periode' + die Werte.
    Werte, die nach dem letzten Handelstag kommen, fallen weg (die gibt es 'noch nicht')."""
    df = werte.to_frame() if isinstance(werte, pd.Series) else werte.copy()
    df.insert(0, "periode", pd.DatetimeIndex(df.index))
    df.index = handelstag_ab(veroeffentlicht, handelstage, uhrzeit)
    df.index.name = "nutzbar_ab"
    df = df[df.index.notna()]
    return df.sort_values(["periode"]).sort_index(kind="stable")


def pruefe_verzug(tab: pd.DataFrame, min_tage: int) -> list[str]:
    """Steht ein Wert frueher in der Tabelle, als er veroeffentlicht sein kann?
    min_tage: kleinster moeglicher Abstand Periode -> nutzbar (Oel-Wochenbericht: 5).
    Rueckgabe: Liste der Verstoesse (leer = in Ordnung)."""
    abstand = (pd.DatetimeIndex(tab.index) - pd.DatetimeIndex(tab["periode"])).days
    schlecht = tab[abstand < min_tage]
    return [f"Periode {p.date()} schon ab {i.date()} benutzt (erlaubt fruehestens {min_tage} Tage danach)"
            for i, p in zip(schlecht.index[:5], schlecht["periode"][:5])]


# ===========================================================================
# Normalwerte und Abweichungen - nur aus der Vergangenheit
# ===========================================================================
def saison_norm(perioden: pd.Series | pd.DatetimeIndex, werte: pd.Series, jahre: int = 5,
                breite_wochen: int = 1, min_jahre: int = 3) -> pd.Series:
    """Fuer jede Zeile: Mittelwert der Werte aus den 'jahre' VORJAHREN in derselben Jahreszeit
    (Kalenderwoche +/- breite_wochen). So rechnet auch die EIA ihren '5-Jahres-Durchschnitt'.
    Es werden nur Zeilen benutzt, deren Periode mindestens 300 Tage zurueckliegt -> kausal.
    Weniger als min_jahre Vorjahre vorhanden -> NaN."""
    p = pd.DatetimeIndex(pd.to_datetime(perioden))
    w = np.asarray(werte, dtype=float)
    ordinal = p.values.astype("datetime64[D]").astype(np.int64)
    ergebnis = np.full(len(p), np.nan)
    fenster = 7 * breite_wochen + 3                    # Tage um denselben Kalendertag herum
    for i in range(len(p)):
        summe, anzahl = 0.0, 0
        for k in range(1, jahre + 1):
            mitte = ordinal[i] - round(365.2425 * k)
            treffer = (np.abs(ordinal - mitte) <= fenster) & ~np.isnan(w)
            if treffer.any():
                summe += w[treffer].mean()
                anzahl += 1
        if anzahl >= min_jahre:
            ergebnis[i] = summe / anzahl
    return pd.Series(ergebnis, index=werte.index if isinstance(werte, pd.Series) else None)


def tages_klimanorm(werte: pd.Series, jahre: int = 10, breite_tage: int = 7, min_jahre: int = 5) -> pd.Series:
    """Fuer Tageswerte (Wetter): Mittel derselben Kalendertage (+/- breite_tage) der 'jahre' Vorjahre.
    werte: Index = Kalendertag (jeder Tag einmal). Schaut nur zurueck (alles >= 358 Tage alt)."""
    s = werte.asfreq("D")
    stuecke, anzahl = [], []
    for k in range(1, jahre + 1):
        jahr = []
        for j in range(-breite_tage, breite_tage + 1):
            jahr.append(s.shift(round(365.2425 * k) + j))
        jahr_mittel = pd.concat(jahr, axis=1).mean(axis=1)
        stuecke.append(jahr_mittel)
    alle = pd.concat(stuecke, axis=1)
    norm = alle.mean(axis=1).where(alle.notna().sum(axis=1) >= min_jahre)
    return norm.reindex(werte.index)


def z_bisher(s: pd.Series, min_n: int = 52) -> pd.Series:
    """(Wert - bisheriger Mittelwert) / bisherige Streuung. 'Bisherig' endet beim VORIGEN Wert."""
    mittel = s.expanding(min_periods=min_n).mean().shift(1)
    streu = s.expanding(min_periods=min_n).std().shift(1)
    return ((s - mittel) / streu.replace(0, np.nan)).clip(-5, 5)


def auf_kurstage(signal: pd.Series, kurstage: pd.DatetimeIndex, max_alter_tage: int | None = None) -> pd.Series:
    """Signal mit Index = Verfuegbarkeitstag (darf mehrfach vorkommen) -> ein Wert je Kurstag.
    Es gilt der letzte bekannte Wert. max_alter_tage: aelter -> NaN (Quelle ist verstummt)."""
    s = signal.dropna()
    s = s[~s.index.duplicated(keep="last")]
    wert = s.reindex(s.index.union(kurstage)).ffill().reindex(kurstage)
    if max_alter_tage is not None and len(s):
        stand = pd.Series(s.index, index=s.index).reindex(s.index.union(kurstage)).ffill().reindex(kurstage)
        zu_alt = (kurstage - pd.DatetimeIndex(stand)).days > max_alter_tage
        wert[zu_alt] = np.nan
    return wert


# ===========================================================================
# Strategien im Format von validierung.py
# ===========================================================================
def long_flat_strategie(ziel: str, quelle: str, score: Callable[[pd.DataFrame, dict], pd.Series],
                        max_alter_tage: int | None = 21) -> Callable:
    """Baut strategie(daten, params) -> Gewichte.
    score(alt_tabelle, params) rechnet aus der Verfuegbarkeits-Tabelle daten[quelle] ein Signal
    (Index = Verfuegbarkeitstag). Ueber params['schwelle'] -> 100 % in 'ziel', sonst Cash.
    Weil score() nur die Tabelle sieht, die validierung.daten_bis() abgeschnitten hat,
    findet pruefe_lookahead() Rechenfehler mit spaeteren Zeilen (Datierung: pruefe_verzug)."""
    def strategie(daten: dict, params: dict) -> pd.DataFrame:
        index = daten[ziel].index
        s = auf_kurstage(score(daten[quelle], params), index, max_alter_tage)
        w = (s > params.get("schwelle", 0.0)).astype(float)      # NaN -> False -> Cash
        return pd.DataFrame({ziel: w}, index=index)
    strategie.ziel = ziel
    strategie.quelle = quelle
    return strategie


# ===========================================================================
# 77 und andere: Ereignisstudie
# ===========================================================================
def ereignis_studie(kurs: pd.Series, markt: pd.Series, ereignisse, vorher: int = 5, nachher: int = 20,
                    schaetz_tage: int = 250, abstand: int = 10) -> dict:
    """Reagiert 'kurs' (Schlusskurse) auf Ereignisse - mehr als der Gesamtmarkt erklaert?

    ereignisse: Tage, an denen das Ereignis BEKANNT war (Tag 0 = erster Schlusskurs danach).
    Marktmodell je Ereignis: Rendite = a + b * Marktrendite, geschaetzt auf 'schaetz_tage' Tagen,
    die 'abstand' Tage vor dem Fenster enden. Ueberrendite = tatsaechlich - erwartet.
    Rueckgabe: je_ereignis (kumulierte Ueberrendite Tag 1..nachher), pfad (Mittel je Tag),
    t-Wert und p-Wert fuer 'im Schnitt Tag 1..nachher ungleich null'.
    Tag 1 zaehlt ab, weil man erst am Tag NACH der Bekanntgabe handeln kann."""
    r = np.log(kurs).diff()
    m = np.log(markt).diff().reindex(r.index)
    tage = r.index
    zeilen, pfade = [], []
    for e in pd.DatetimeIndex(pd.to_datetime(list(ereignisse))):
        pos = tage.searchsorted(e)                   # erster Kurstag am/nach Bekanntgabe = Tag 0
        if pos - vorher - abstand - schaetz_tage < 1 or pos + nachher >= len(tage):
            continue
        sch = slice(pos - vorher - abstand - schaetz_tage, pos - vorher - abstand)
        x, y = m.iloc[sch].values, r.iloc[sch].values
        ok = ~(np.isnan(x) | np.isnan(y))
        if ok.sum() < 60:
            continue
        b, a = np.polyfit(x[ok], y[ok], 1)
        rest_streuung = np.std(y[ok] - (a + b * x[ok]), ddof=2)
        fenster = slice(pos - vorher, pos + nachher + 1)
        ueber = r.iloc[fenster].values - (a + b * m.iloc[fenster].values)
        pfade.append(pd.Series(ueber, index=range(-vorher, nachher + 1)))
        car = float(np.nansum(ueber[vorher + 1:]))
        zeilen.append({"ereignis": e.date(), "tag0": tage[pos].date(), "beta": b,
                       "CAR_danach": car, "z": car / (rest_streuung * math.sqrt(nachher))})
    tabelle = pd.DataFrame(zeilen)
    if tabelle.empty:
        return {"je_ereignis": tabelle, "pfad": pd.Series(dtype=float), "anzahl": 0,
                "mittel_CAR": float("nan"), "t": float("nan"), "p": float("nan")}
    pfad = pd.concat(pfade, axis=1).mean(axis=1).cumsum()
    n = len(tabelle)
    # Standardisierte Ueberrenditen (Patell-artig): robust gegen unterschiedlich wilde Aktien.
    t = float(tabelle["z"].sum() / math.sqrt(n))
    return {"je_ereignis": tabelle, "pfad": pfad, "anzahl": n, "mittel_CAR": float(tabelle["CAR_danach"].mean()),
            "t": t, "p": 2 * (1 - _N.cdf(abs(t)))}


def lese_ereignisse(pfad: str | Path) -> pd.DataFrame:
    """CSV mit Ereignissen. Pflichtspalte 'datum'. Optional 'bekannt_ab' (wenn die Nachricht
    spaeter kam als das Ereignis selbst) und 'beschreibung'. Trennzeichen ; oder ,"""
    t = pd.read_csv(pfad, sep=None, engine="python")
    t.columns = [c.strip().lower() for c in t.columns]
    if "datum" not in t.columns:
        raise ValueError(f"{pfad}: Spalte 'datum' fehlt (gefunden: {list(t.columns)})")
    t["datum"] = pd.to_datetime(t["datum"])
    t["bekannt_ab"] = pd.to_datetime(t["bekannt_ab"]) if "bekannt_ab" in t.columns else t["datum"]
    t["bekannt_ab"] = t["bekannt_ab"].fillna(t["datum"])
    return t.sort_values("bekannt_ab").reset_index(drop=True)


# ===========================================================================
# Kurse
# ===========================================================================
def lade_kurse(ticker: list[str], start: str = "2005-01-01") -> dict[str, pd.DataFrame]:
    """Yahoo-Tagesdaten, JEDER Wert mit seiner eigenen Historie (BDRY gibt es erst seit 2018,
    USO seit 2006 - ein gemeinsamer Zeitraum wuerde alles auf 2018 kuerzen)."""
    import yfinance as yf
    daten = {}
    for t in ticker:
        roh = yf.download(t, start=start, auto_adjust=True, progress=False)
        if roh.empty:
            print(f"  Keine Kurse fuer {t} - Signal wird uebersprungen.")
            continue
        if isinstance(roh.columns, pd.MultiIndex):
            roh.columns = roh.columns.get_level_values(0)
        daten[t] = roh[["Open", "High", "Low", "Close"]].dropna()
    if not daten:
        raise SystemExit("Keine Kursdaten erhalten. Internet pruefen oder mit --demo starten.")
    return daten
