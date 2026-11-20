"""
Makrodaten mit Zeitstempel (Kategorie D, Punkt 32 und Grundlage fuer 31, 33, 34)
================================================================================

Das Problem in einem Satz:
  Die Inflationszahl fuer Januar steht bei FRED unter dem Datum 1. Januar. Veroeffentlicht
  wurde sie aber erst Mitte Februar, und spaeter wurde sie vielleicht noch geaendert (Revision).
  Wer im Backtest am 1. Januar schon mit dieser Zahl handelt, schaut in die Zukunft.

Die Loesung: ALFRED (das Archiv von FRED). Dort steht fuer jeden Wert, AB WANN er so
bekannt war ("realtime_start") und BIS WANN ("realtime_end"). Daraus bauen wir fuer jeden
Tag genau den Datenstand, den man damals wirklich hatte.

Bausteine:
  VintageReihe                 eine Zeitreihe mit allen historischen Datenstaenden ("Vintages")
    .stand_am(tag)             so sah die Reihe an diesem Tag aus
    .bis(tag)                  so sah das GANZE Archiv an diesem Tag aus (fuer den Zukunftstest)
    .erstveroeffentlichung()   erster veroeffentlichter Wert und Veroeffentlichungsdatum je Monat
  lade_vintages("PAYEMS")      holt alle Datenstaende von ALFRED (braucht FRED_API_KEY), mit Cache
  merkmal_je_vintage(...)      rechnet ein Merkmal fuer jeden Datenstand neu
  auf_handelstage(...)         32: legt Werte auf den ersten Handelstag, an dem man sie WIRKLICH hatte
  pruefe_makro_lookahead(...)  32: findet Merkmale, die Daten aus der Zukunft benutzen
  zeitreihen_vergleich(...)    zeigt, wie falsch die "naive" Rechnung mit heutigen Daten waere

Der API-Schluessel kommt NIE in den Code. Er wird aus der Umgebungsvariable FRED_API_KEY gelesen.
"""
from __future__ import annotations

import json
import os

import schluessel  # noqa: F401  liest schluessel.env (nur auf deinem Laptop)
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

FRED_URL = "https://api.stlouisfed.org/fred/"
ALLES_AB = "1776-07-04"          # so fragt man bei ALFRED "alle Datenstaende" ab
ALLES_BIS = "9999-12-31"
OFFEN = pd.Timestamp("2262-01-01")   # "gilt bis heute" (pandas kann 9999 nicht darstellen)
CACHE_ORDNER = Path(__file__).parent / "makro_cache"

# ---------------------------------------------------------------------------
# 32  Veroeffentlichungszeiten (Ortszeit New York, wie die Boersenzeiten)
# ---------------------------------------------------------------------------
# ALFRED kennt nur das DATUM der Veroeffentlichung, nicht die Uhrzeit. Fuer unsere
# Tagesdaten zaehlt nur: kam die Zahl VOR Boersenschluss (16:00 New York)?
#   ja   -> sie darf in die Entscheidung am Abend desselben Tages einfliessen
#   nein -> erst am naechsten Handelstag
# Unbekannte Reihen werden vorsichtig behandelt (naechster Handelstag).
BOERSENSCHLUSS = "16:00"
VEROEFFENTLICHUNG = {
    "PAYEMS":         ("08:30", "Arbeitsmarktbericht (BLS), meist 1. Freitag im Monat"),
    "UNRATE":         ("08:30", "Arbeitsmarktbericht (BLS)"),
    "CPIAUCSL":       ("08:30", "Verbraucherpreise CPI (BLS), Mitte des Folgemonats"),
    "CPILFESL":       ("08:30", "CPI ohne Energie und Nahrung (BLS)"),
    "CPIENGSL":       ("08:30", "CPI Energie (BLS)"),
    "CPIUFDSL":       ("08:30", "CPI Nahrung (BLS)"),
    "CUSR0000SACL1E": ("08:30", "CPI Waren ohne Nahrung und Energie (BLS)"),
    "CUSR0000SASLE":  ("08:30", "CPI Dienstleistungen ohne Energie (BLS)"),
    "CUSR0000SAH1":   ("08:30", "CPI Wohnen (BLS)"),
    "GASREGW":        ("17:00", "Benzinpreis (EIA), montags, Zeit vorsichtig nach Boersenschluss angesetzt"),
    "FED":            ("14:00", "FOMC-Statement"),
    "FED_PROTOKOLL":  ("14:00", "FOMC-Protokoll (Minutes), ca. 3 Wochen nach der Sitzung"),
    "EZB":            ("08:15", "EZB-Entscheidung 14:15 Frankfurt = 08:15 New York"),
    "EZB_PK":         ("08:45", "EZB-Pressekonferenz 14:45 Frankfurt = 08:45 New York"),
}


def uhrzeit_von(name: str) -> str | None:
    return VEROEFFENTLICHUNG.get(name, (None, ""))[0]


# ===========================================================================
# Eine Zeitreihe mit allen Datenstaenden
# ===========================================================================
class VintageReihe:
    """Tabelle mit den Spalten
         datum        Beobachtungsdatum (z. B. 2025-01-01 = Januar 2025)
         gueltig_ab   ab diesem Tag war der Wert so veroeffentlicht   (ALFRED: realtime_start)
         gueltig_bis  bis zu diesem Tag (einschliesslich)             (ALFRED: realtime_end)
         wert
    """

    def __init__(self, tabelle: pd.DataFrame, name: str = ""):
        t = tabelle[["datum", "gueltig_ab", "gueltig_bis", "wert"]].copy()
        for s in ("datum", "gueltig_ab", "gueltig_bis"):
            t[s] = pd.to_datetime(t[s])
        t["wert"] = pd.to_numeric(t["wert"], errors="coerce")
        t = t.dropna(subset=["wert"]).sort_values(["gueltig_ab", "datum"]).reset_index(drop=True)
        self.tabelle = t
        self.name = name
        self._datum = t["datum"].values
        self._ab = t["gueltig_ab"].values
        self._bis = t["gueltig_bis"].values
        self._wert = t["wert"].values

    def __repr__(self):
        return (f"VintageReihe({self.name!r}, {len(self.tabelle)} Zeilen, "
                f"{len(self.vintage_daten())} Datenstaende)")

    # -------------------------------------------------------------- lesen
    def vintage_daten(self) -> pd.DatetimeIndex:
        """Alle Tage, an denen sich etwas geaendert hat (neue Zahl oder Revision)."""
        return pd.DatetimeIndex(np.unique(self._ab))

    def stand_am(self, tag) -> pd.Series:
        """Die Reihe so, wie man sie am Abend von 'tag' bei FRED gesehen haette."""
        tag = np.datetime64(pd.Timestamp(tag))
        maske = (self._ab <= tag) & (self._bis >= tag)
        s = pd.Series(self._wert[maske], index=pd.DatetimeIndex(self._datum[maske]), name=self.name)
        s = s[~s.index.duplicated(keep="last")]
        return s.sort_index()

    def aktuell(self) -> pd.Series:
        """Der heutige Stand (das, was man bei FRED ohne ALFRED sieht)."""
        return self.stand_am(self.vintage_daten()[-1])

    def bis(self, tag) -> "VintageReihe":
        """Das Archiv so, wie es am Tag 'tag' aussah: spaetere Datenstaende gibt es noch nicht.
        Damit prueft pruefe_makro_lookahead(), ob ein Merkmal heimlich spaetere Daten nutzt."""
        tag = pd.Timestamp(tag)
        t = self.tabelle[self.tabelle["gueltig_ab"] <= tag].copy()
        t.loc[t["gueltig_bis"] >= tag, "gueltig_bis"] = OFFEN
        return VintageReihe(t, self.name)

    def erstveroeffentlichung(self) -> pd.DataFrame:
        """Je Beobachtungsdatum: erster Wert, Tag der ersten Veroeffentlichung, Verzug in Tagen."""
        t = self.tabelle.sort_values(["datum", "gueltig_ab"])
        erst = t.groupby("datum").first()
        out = pd.DataFrame({"erstwert": erst["wert"], "veroeffentlicht": erst["gueltig_ab"]})
        out["verzug_tage"] = (out["veroeffentlicht"] - out.index).dt.days
        out["aktuell"] = self.aktuell().reindex(out.index)
        return out

    # ------------------------------------------------------------ Datei
    def speichern(self, pfad: str | Path):
        """Erst in eine Nachbardatei schreiben, dann ersetzen: Bricht das Schreiben ab (Strom weg), bleibt
        die alte Datei ganz. Eine halbe Datei saehe sonst aus wie eine Reihe, die frueher endet."""
        t = self.tabelle.copy()
        t["gueltig_bis"] = t["gueltig_bis"].where(t["gueltig_bis"] < OFFEN, pd.NaT)
        pfad = Path(pfad)
        neben = pfad.with_name(pfad.name + ".neu")
        t.to_csv(neben, sep=";", index=False, date_format="%Y-%m-%d")
        os.replace(neben, pfad)

    @classmethod
    def laden(cls, pfad: str | Path, name: str = "") -> "VintageReihe":
        t = pd.read_csv(pfad, sep=";")
        t["gueltig_bis"] = pd.to_datetime(t["gueltig_bis"]).fillna(OFFEN)
        return cls(t, name or Path(pfad).stem.split("_")[0])

    @classmethod
    def aus_fred(cls, beobachtungen: list[dict], name: str = "") -> "VintageReihe":
        """Antwort der FRED-API (Liste 'observations') -> VintageReihe. '.' = kein Wert."""
        t = pd.DataFrame(beobachtungen)
        if t.empty:
            return cls(pd.DataFrame(columns=["datum", "gueltig_ab", "gueltig_bis", "wert"]), name)
        bis = t["realtime_end"].where(t["realtime_end"] != ALLES_BIS, None)
        t = pd.DataFrame({
            "datum": t["date"], "gueltig_ab": t["realtime_start"],
            "gueltig_bis": pd.to_datetime(bis).fillna(OFFEN),
            "wert": pd.to_numeric(t["value"].replace(".", np.nan), errors="coerce"),
        })
        return cls(t, name)

    @classmethod
    def aus_staenden(cls, staende: list[tuple], name: str = "") -> "VintageReihe":
        """Baut eine VintageReihe aus einer Liste (veroeffentlicht_am, Series des damaligen Stands).
        Nur Aenderungen werden gespeichert. Praktisch fuer Tests und kuenstliche Daten."""
        offen: dict = {}          # datum -> (wert, ab)
        zeilen = []
        for tag, stand in sorted(staende, key=lambda x: pd.Timestamp(x[0])):
            tag = pd.Timestamp(tag)
            gestern = tag - pd.Timedelta(days=1)
            stand = stand.dropna()
            for d in list(offen):
                if d not in stand.index:
                    w, ab = offen.pop(d)
                    zeilen.append((d, ab, gestern, w))
            for d, w in stand.items():
                if d in offen and offen[d][0] == w:
                    continue
                if d in offen:
                    alt_w, ab = offen[d]
                    zeilen.append((d, ab, gestern, alt_w))
                offen[d] = (float(w), tag)
        zeilen += [(d, ab, OFFEN, w) for d, (w, ab) in offen.items()]
        return cls(pd.DataFrame(zeilen, columns=["datum", "gueltig_ab", "gueltig_bis", "wert"]), name)


def ohne_revisionen(werte: pd.Series, veroeffentlicht: pd.Series, name: str = "") -> VintageReihe:
    """Fuer Reihen, die nie revidiert werden (z. B. Marktpreise): ein Wert, ein Datum."""
    t = pd.DataFrame({"datum": werte.index, "gueltig_ab": pd.to_datetime(veroeffentlicht.values),
                      "gueltig_bis": OFFEN, "wert": werte.values})
    return VintageReihe(t, name)


# ===========================================================================
# FRED / ALFRED abrufen
# ===========================================================================
def api_schluessel() -> str:
    schluessel = os.environ.get("FRED_API_KEY", "").strip()
    if not schluessel:
        raise SystemExit(
            "Kein FRED-API-Schluessel gefunden.\n"
            "1. Kostenlos anlegen: https://fred.stlouisfed.org/docs/api/api_key.html\n"
            "2. In PowerShell fuer diese Sitzung:   $env:FRED_API_KEY = \"dein_schluessel\"\n"
            "   oder dauerhaft:                      setx FRED_API_KEY \"dein_schluessel\"  (neues Fenster oeffnen)\n"
            "Den Schluessel nie in eine .py-Datei schreiben und niemandem schicken.")
    return schluessel


def _abrufen(endpunkt: str, versuche: int = 4, **params) -> dict:
    params = {**params, "api_key": api_schluessel(), "file_type": "json"}
    url = FRED_URL + endpunkt + "?" + urllib.parse.urlencode(params)
    for versuch in range(versuche):
        try:
            with urllib.request.urlopen(url, timeout=60) as antwort:
                return json.loads(antwort.read().decode("utf-8"))
        except urllib.error.HTTPError as fehler:
            text = fehler.read().decode("utf-8", "replace")
            try:
                text = json.loads(text).get("error_message", text)
            except ValueError:
                pass
            if fehler.code in (429, 500, 502, 503, 504) and versuch < versuche - 1:
                time.sleep(2 ** versuch * 2)        # zu viele Anfragen / Server busy: warten
                continue
            raise RuntimeError(f"FRED-Fehler {fehler.code} bei {endpunkt}: {text}") from None
        except urllib.error.URLError as fehler:
            if versuch < versuche - 1:
                time.sleep(2 ** versuch * 2)
                continue
            raise RuntimeError(f"Keine Verbindung zu FRED: {fehler.reason}") from None
    raise RuntimeError("unerreichbar")


def _alle_beobachtungen(serie: str, ab: str, bis: str) -> list[dict]:
    zeilen, offset = [], 0
    while True:
        antwort = _abrufen("series/observations", series_id=serie, realtime_start=ab,
                           realtime_end=bis, limit=100000, offset=offset)
        neu = antwort.get("observations", [])
        zeilen += neu
        offset += len(neu)
        if not neu or offset >= int(antwort.get("count", 0)):
            return zeilen


def cache_datei(serie: str, cache: Path | None = None) -> Path | None:
    cache = CACHE_ORDNER if cache is None else cache
    return Path(cache) / f"{serie}_alfred.csv" if cache else None


def abruf_stand(serie: str, cache: Path | None = None) -> pd.Timestamp | None:
    """Wann wurde die Reihe zuletzt von FRED geholt? Das ist die Aenderungszeit ihrer Datei im Cache: Sie
    wird nur nach einem gelungenen Abruf geschrieben. None = es gibt keine Datei."""
    datei = cache_datei(serie, cache)
    if datei is None or not datei.exists():
        return None
    return pd.Timestamp.fromtimestamp(datei.stat().st_mtime)


def aeltester_abruf(serien, cache: Path | None = None) -> pd.Timestamp | None:
    """Der aelteste Abruf unter mehreren Reihen. None, wenn auch nur eine davon keine Datei hat: Dann
    laesst sich nicht zeigen, wie frisch die Daten sind."""
    staende = [abruf_stand(s, cache) for s in serien]
    return None if not staende or any(t is None for t in staende) else min(staende)


def lade_vintages(serie: str, neu_laden: bool = False, cache: Path | None = CACHE_ORDNER,
                  max_alter_stunden: float | None = None, gescheitert: dict | None = None) -> VintageReihe:
    """Alle historischen Datenstaende einer FRED-Reihe aus ALFRED.
    Wird in makro_cache/<SERIE>_alfred.csv gespeichert, damit nicht jedes Mal neu geladen werden muss.
    neu_laden=True holt die neuesten Daten.

    max_alter_stunden: Ist die Datei aelter, wird sie erneuert (None = nie von selbst; so rechnen die
    aelteren Programme). Der taegliche Lauf und der Gesamt-Lauf setzen das, damit eine Regel nicht still mit
    einem monatealten Stand abstimmt. Scheitert das Erneuern (kein Internet, FRED gestoert), geht es mit
    der alten Datei weiter, und der Grund steht in gescheitert[serie]. Wie alt der Stand ist: abruf_stand()."""
    datei = cache_datei(serie, cache)
    if datei and datei.exists() and not neu_laden:
        alter_stunden = (time.time() - datei.stat().st_mtime) / 3600
        if max_alter_stunden is None or alter_stunden <= max_alter_stunden:
            return VintageReihe.laden(datei, serie)
        vorher = VintageReihe.laden(datei, serie)
        try:
            return _holen(serie, datei, vorher)
        except (RuntimeError, SystemExit, OSError, ValueError, KeyError) as fehler:
            if gescheitert is not None:
                gescheitert[serie] = (str(fehler).splitlines() or [type(fehler).__name__])[0]
            return vorher
    return _holen(serie, datei)


def _holen(serie: str, datei: Path | None, vorher: VintageReihe | None = None) -> VintageReihe:
    """Die Reihe von ALFRED holen und (wenn datei gesetzt ist) im Cache ablegen.
    vorher: der bisherige Stand aus dem Cache. Kommt von FRED weniger zurueck als das (leere Antwort,
    Reihe endet frueher), wird der Cache NICHT ueberschrieben: ValueError."""
    try:
        zeilen = _alle_beobachtungen(serie, ALLES_AB, ALLES_BIS)
    except RuntimeError as fehler:
        if "vintage" not in str(fehler).lower():
            raise
        # Sehr viele Datenstaende: in 5-Jahres-Bloecken abfragen. Die Bloecke schneiden
        # Gueltigkeitszeitraeume an den Grenzen ab; das aendert keinen Stand, nur die Zeilenzahl.
        zeilen = []
        heute = pd.Timestamp.today().year
        for jahr in range(1950, heute + 1, 5):
            bis = ALLES_BIS if jahr + 4 >= heute else f"{jahr + 4}-12-31"
            zeilen += _alle_beobachtungen(serie, f"{jahr}-01-01", bis)
    reihe = VintageReihe.aus_fred(zeilen, serie)
    if vorher is not None and len(vorher.tabelle):
        if reihe.tabelle.empty:
            raise ValueError(f"FRED lieferte fuer {serie} keine Werte")
        if pd.to_datetime(reihe.tabelle["datum"]).max() < pd.to_datetime(vorher.tabelle["datum"]).max():
            raise ValueError(f"FRED lieferte fuer {serie} weniger als beim letzten Mal")
    if datei:
        datei.parent.mkdir(exist_ok=True)
        reihe.speichern(datei)
    return reihe


def lade_veroeffentlichungstermine(release_id: int, ab: str = "2000-01-01") -> pd.DatetimeIndex:
    """Termine einer Veroeffentlichung (auch kuenftige, soweit angekuendigt), z. B.
    10 = Consumer Price Index, 50 = Employment Situation. Fuer die Event-Sperre in risiko.py."""
    antwort = _abrufen("release/dates", release_id=release_id, realtime_start=ab,
                       include_release_dates_with_no_data="true", limit=10000)
    return pd.DatetimeIndex(sorted({d["date"] for d in antwort.get("release_dates", [])}))


def termine_csv_schreiben(termine: dict[str, pd.DatetimeIndex], pfad: str | Path,
                          ab=None, wichtigkeit: str = "hoch"):
    """Schreibt Termine im Format von termine.csv (datum;ereignis;wichtigkeit), z. B. als
    termine_makro.csv. termine.csv selbst wird NICHT angefasst. Einlesen mit risiko.lade_termine()."""
    zeilen = []
    for name, tage in termine.items():
        for t in tage:
            if ab is None or t >= pd.Timestamp(ab):
                zeilen.append((t.strftime("%Y-%m-%d"), name, wichtigkeit))
    pd.DataFrame(sorted(zeilen), columns=["datum", "ereignis", "wichtigkeit"]).to_csv(
        pfad, sep=";", index=False)


# ===========================================================================
# Merkmale zeitlich sauber berechnen
# ===========================================================================
def merkmal_je_vintage(reihen: dict[str, VintageReihe], funktion: Callable[[dict], object],
                       ab=None) -> pd.Series | pd.DataFrame:
    """Rechnet funktion(staende) fuer jeden Tag neu, an dem sich irgendeine der Reihen geaendert hat.
    staende = {name: Series, so wie am Abend dieses Tages bekannt}.
    Ergebnis: Index = Tag der Veroeffentlichung (noch NICHT auf Handelstage gelegt, das macht
    auf_handelstage). Gibt funktion ein dict zurueck, wird es ein DataFrame."""
    tage = sorted(set().union(*[set(r.vintage_daten()) for r in reihen.values()]))
    if ab is not None:
        tage = [t for t in tage if t >= pd.Timestamp(ab)]
    werte = {}
    for t in tage:
        werte[t] = funktion({n: r.stand_am(t) for n, r in reihen.items()})
    if werte and isinstance(next(iter(werte.values())), dict):
        return pd.DataFrame.from_dict(werte, orient="index")
    return pd.Series(werte, dtype=float)


def verfuegbar_ab(tage: pd.DatetimeIndex, handelstage: pd.DatetimeIndex,
                  uhrzeit: str | None = None) -> pd.DatetimeIndex:
    """32 Release Timestamp Synchronizer: ab welchem Handelstag (Entscheidung zum Schlusskurs)
    darf eine Zahl verwendet werden?
      Veroeffentlicht vor 16:00 New York an einem Handelstag -> derselbe Tag.
      Danach, am Wochenende/Feiertag oder Uhrzeit unbekannt  -> naechster Handelstag."""
    tage = pd.DatetimeIndex(tage).normalize()
    gleicher_tag = uhrzeit is not None and uhrzeit < BOERSENSCHLUSS
    pos = handelstage.searchsorted(tage, side="left" if gleicher_tag else "right")
    ergebnis = [handelstage[p] if p < len(handelstage) else pd.NaT for p in pos]
    return pd.DatetimeIndex(ergebnis)


def auf_handelstage(merkmal: pd.Series | pd.DataFrame, handelstage: pd.DatetimeIndex,
                    uhrzeit: str | None = None) -> pd.Series | pd.DataFrame:
    """Merkmal (Index = Veroeffentlichungstag) -> Wert je Handelstag, so wie er damals bekannt war.
    Vor der ersten Veroeffentlichung: NaN (nicht raten!)."""
    if len(merkmal) == 0:
        return merkmal.reindex(handelstage)
    m = merkmal.copy()
    m.index = verfuegbar_ab(m.index, handelstage, uhrzeit)
    m = m[m.index.notna()]
    m = m[~m.index.duplicated(keep="last")]         # mehrere Staende am selben Tag: der spaeteste zaehlt
    return m.reindex(handelstage, method="ffill")


def archiv_bis(quelle, tag):
    """VintageReihe -> Archiv am Tag 'tag'. Tabelle mit Spalte 'datum' (z. B. Zentralbank-Texte,
    die nie revidiert werden) -> nur Zeilen, die bis 'tag' erschienen waren."""
    if isinstance(quelle, VintageReihe):
        return quelle.bis(tag)
    if isinstance(quelle, pd.DataFrame) and "datum" in quelle.columns:
        return quelle[quelle["datum"] <= pd.Timestamp(tag)]
    return quelle


def pruefe_makro_lookahead(merkmal_bauen: Callable[[dict], pd.Series], reihen: dict[str, VintageReihe],
                           handelstage: pd.DatetimeIndex, stichproben: int = 12, seed: int = 0,
                           toleranz: float = 1e-9) -> list[str]:
    """32: Wie pruefe_lookahead() in validierung.py, aber fuer Makrodaten.
    Das Merkmal wird einmal mit dem ganzen Archiv gebaut und einmal mit dem Archiv, wie es
    am Tag t aussah (reihe.bis(t)). Am Tag t muessen beide gleich sein.
    merkmal_bauen(reihen) -> Series oder DataFrame je Handelstag. In 'reihen' duerfen auch Tabellen
    mit einer Spalte 'datum' stehen (z. B. Zentralbank-Texte). Rueckgabe: Liste der Abweichungen."""
    voll = merkmal_bauen(reihen)
    gueltig = voll.dropna(how="all").index if isinstance(voll, pd.DataFrame) else voll.dropna().index
    if len(gueltig) < 4:
        return ["Merkmal hat fast keine Werte - nichts zu pruefen"]
    rng = np.random.default_rng(seed)
    kandidaten = sorted(rng.choice(np.arange(len(gueltig) // 4, len(gueltig)),
                                   size=min(stichproben, len(gueltig) // 2), replace=False))
    fehler = []
    for i in kandidaten:
        t = gueltig[i]
        teil = merkmal_bauen({n: archiv_bis(r, t) for n, r in reihen.items()})
        a = np.atleast_1d(np.asarray(voll.loc[t], dtype=float))
        b = (np.atleast_1d(np.asarray(teil.loc[t], dtype=float)) if t in teil.index
             else np.full_like(a, np.nan))
        gleich = np.array_equal(np.isnan(a), np.isnan(b)) and np.allclose(
            np.nan_to_num(a), np.nan_to_num(b), atol=toleranz)
        if not gleich:
            fehler.append(f"{t.date()}: mit ganzem Archiv {np.round(a, 4)}, "
                          f"mit damaligem Archiv {np.round(b, 4)}")
    return fehler


def zeitreihen_vergleich(reihe: VintageReihe, umrechnen: Callable[[pd.Series], pd.Series],
                         handelstage: pd.DatetimeIndex, uhrzeit: str | None = None) -> dict:
    """Wie gross ist der Fehler, wenn man es FALSCH macht?
    naiv:   heutige FRED-Reihe, Wert ab dem Beobachtungsdatum benutzt (zwei Fehler: Wert gab es
            da noch gar nicht, und er ist inzwischen revidiert)
    ehrlich: Datenstand von damals, ab dem Tag der Veroeffentlichung."""
    naiv = umrechnen(reihe.aktuell()).dropna()
    naiv_t = naiv.reindex(handelstage, method="ffill")
    ehrlich = merkmal_je_vintage({"x": reihe}, lambda s: umrechnen(s["x"]).dropna().iloc[-1]
                                 if len(umrechnen(s["x"]).dropna()) else np.nan)
    ehrlich_t = auf_handelstage(ehrlich, handelstage, uhrzeit)
    beide = pd.concat([naiv_t, ehrlich_t], axis=1, keys=["naiv", "ehrlich"]).dropna()
    erst = reihe.erstveroeffentlichung()
    return {
        "Tage verglichen": len(beide),
        "Korrelation naiv/ehrlich": float(beide["naiv"].corr(beide["ehrlich"])) if len(beide) > 2 else np.nan,
        "Anteil Tage mit anderem Vorzeichen": float((np.sign(beide["naiv"]) != np.sign(beide["ehrlich"])).mean())
        if len(beide) else np.nan,
        "Mittlere Abweichung": float((beide["naiv"] - beide["ehrlich"]).abs().mean()) if len(beide) else np.nan,
        "Mittlerer Veroeffentlichungsverzug (Tage)": float(erst["verzug_tage"].median()),
    }
