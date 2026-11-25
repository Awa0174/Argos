"""
Regel-Zentrale: sammelt ALLE Handelsregeln von Argos an einem Ort.
====================================================================

Vorher hatte jeder Bereich (Gold-Signale, Makro, Geopolitik, alternative Daten) sein eigenes
Startprogramm und seine eigene Pruefung. Hier werden alle Regeln in EINE Liste gebracht, damit
  1. regeln_pruefen.py alle mit denselben Massstaeben pruefen kann und
  2. paper_trading_mt5.py nur mit den Regeln handelt, die diese Pruefung bestanden haben.

Eine Regel ist immer gleich gebaut (wie in validierung.py):
    strategie(daten, params) -> Gewichte   (1.0 = ganz investiert, 0.0 = Cash)
Entschieden wird mit dem Schlusskurs, gehandelt am naechsten Morgen.

Woher die Regeln kommen (Nummern wie in deiner Liste):
  Grundregel     SMA 200 fuer Gold (GLD) und US-Aktien (SPY)       nur Yahoo
  Trend-Korb     dieselbe Trend-Idee ueber zehn Maerkte als EIN     nur Yahoo
                 Portfolio (trendkorb.py)
  21-30          Gold-Signale aus signale.py                       nur Yahoo
  Kombination    die sieben Gold-Signale als EIN Paket              nur Yahoo
                 (kombination.py)
  31-35          Makro-Score fuer Gold aus makro_strategie.py      braucht FRED_API_KEY
  56             Konflikt-Index fuer Gold (geopolitik)             braucht geopolitik_daten/gdelt_tage.csv
  75-79          Alternative Daten (alternativ/)                   je nach Quelle EIA_API_KEY, FRED_API_KEY
Fehlt ein Schluessel oder eine Datei, wird die Regel NICHT stillschweigend weggelassen,
sondern als "wartet" gemeldet - so siehst du immer, was noch fehlt.

Jede Regel braucht einen Eintrag in HYPOTHESEN.md (Idee VOR dem Test aufschreiben), sonst
prueft regeln_pruefen.py sie nicht: siehe hypothesen_laden() und hypothese_fuer().

  81-90          Prognosemodelle als EINE Regel fuer Gold           nur Yahoo
                 (modelle/regel.py)

Noch NICHT angeschlossen (bewusst, siehe ANLEITUNG_REGELN.md):
  41-50 Nachrichten, 51-55/57-60 Geopolitik-Monitore, 61-68 Firmenanalyse: das sind Werkzeuge
  und Lageberichte, keine Kauf/Verkauf-Regeln.

Welches Yahoo-Symbol bei MT5 wie heisst, steht in MT5_SYMBOL. Regeln fuer Werte ohne
MT5-Symbol (z. B. Erdgas UNG) werden geprueft, koennen aber noch nicht gehandelt werden.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pandas as pd

import validierung as v

ORDNER = Path(__file__).parent
FREIGABE_DATEI = ORDNER / "regeln_freigabe.json"
FREIGABE_DEMO = ORDNER / "regeln_freigabe_demo.json"   # Demo-Laeufe geben NIE echte Freigaben
TRESOR = "holdout_tresor.json"       # merkt sich jeden Blick in den Holdout (liegt neben der Freigabe-Liste)
TRESOR_DEMO = "holdout_tresor_demo.json"
TUER = "regeln_pruefen"              # so sind im Tresor die Blicke markiert, die ueber die eine Tuer gingen
HYPOTHESEN_DATEI = ORDNER / "HYPOTHESEN.md"            # ohne Eintrag dort wird eine Regel nicht geprueft

# Yahoo-Symbol (womit geprueft wird) -> MT5-Symbol (womit gehandelt wird)
MT5_SYMBOL = {
    "GLD": "XAUUSD",     # Gold-ETF  -> Gold
    "SPY": "US500",      # S&P-500-ETF -> S&P-500-CFD
}


MIN_ANTEIL_HANDELBAR = 0.8       # so viele Maerkte einer Korb-Regel brauchen ein MT5-Symbol
MAX_DATEN_ALTER_TAGE = 5         # sind die Daten aelter, wird heute nicht neu entschieden
CACHE_STUNDEN = 20               # FRED-Daten im Cache: aelter als das -> neu holen (also einmal am Tag)
MAX_ALTER_TEXTE_TAGE = 70        # Fed-Sitzungen liegen hoechstens rund 8 Wochen auseinander
VERALTET = "Zusatzdaten veraltet"    # so beginnt der Fehlertext einer Stimme, deren Zusatzdaten zu alt sind


@dataclass
class DatenStand:
    """Wie frisch ist eine ZUSATZQUELLE einer Regel (Makro-Zahlen, Konflikt-Index, Suchdaten)?

    Kurse prueft stimmen_heute() selbst am letzten Kurstag. Zusatzdaten liegen aber in eigenen Dateien.
    Werden die nicht erneuert, rechnet die Regel mit dem letzten bekannten Wert einfach weiter, und am
    Ergebnis faellt das nicht auf. Deshalb bringt jede solche Quelle ihren Stand mit."""
    quelle: str                          # z. B. "Makro-Zahlen von FRED"
    stand: pd.Timestamp | None           # Tag des letzten Abrufs bzw. letzter Tag in der Datei; None = unbekannt
    max_alter_tage: int                  # aelter als das: Die Regel stimmt heute nicht mit
    erneuern: str = ""                   # wie man die Quelle erneuert (ein Befehl oder ein Satz)

    def alter_tage(self, heute=None) -> int | None:
        if self.stand is None or pd.isna(self.stand):
            return None
        heute = pd.Timestamp(heute if heute is not None else pd.Timestamp.today()).normalize()
        return int((heute - pd.Timestamp(self.stand).normalize()).days)

    def veraltet(self, heute=None) -> bool:
        alter = self.alter_tage(heute)
        return alter is None or alter > self.max_alter_tage

    def text(self) -> str:
        if self.stand is None or pd.isna(self.stand):
            return f"{self.quelle}: Stand unbekannt"
        return f"{self.quelle}: Stand {pd.Timestamp(self.stand):%d.%m.%Y}"


@dataclass
class Regel:
    name: str                    # z. B. "25 Mean Reversion"
    bereich: str                 # z. B. "Gold-Signale"
    ziel: str                    # Yahoo-Symbol, in das die Regel investiert
    strategie: Callable          # strategie(daten, params) -> Gewichte
    gitter: list[dict]           # Parameter-Varianten fuer den Walk-Forward
    standard: dict               # Standard-Parameter
    daten: dict = field(repr=False, default_factory=dict)   # Ziel-Kurse ZUERST, dann Zusatzdaten
    vorlauf: int = 260           # so viele Tage braucht die Regel, bevor sie rechnen kann
    # --- nur fuer Regeln, die MEHRERE Maerkte als ein Portfolio handeln (Korb-Regeln) ---
    ziele: tuple = ()            # alle gehandelten Yahoo-Symbole; leer = nur 'ziel'
    voll: float = 1.0            # dieses Gewicht je Markt heisst "ganz investiert" (Korb: 1/Anzahl)
    vergleich: Callable | None = None   # Vergleich fuer Pruefung 3; None = 'ziel' einfach halten
    vergleich_name: str = ""     # z. B. "Korb halten" (fuer den Bericht)
    # So viele Tage vergleicht der Blick-in-die-Zukunft-Check JE Variante des Gitters. Wenige Stichproben
    # uebersehen Fehler, die nur an manchen Tagen wirken. Teure Regeln (Modelle) duerfen weniger nehmen.
    lookahead_stichproben: int = 200
    # Nur fuer Regeln, deren Merkmal VOR der Pruefung aus Rohdaten gebaut wird (Makro-Score, Konflikt-
    # Index) und fertig in der Strategie-Funktion steckt. Der normale Blick-in-die-Zukunft-Check kuerzt
    # nur die Kurse und saehe einen Fehler beim Bauen nicht. bau_check() baut das Merkmal aus den
    # Rohdaten von damals nach und gibt die Abweichungen zurueck (leere Liste = in Ordnung).
    bau_check: Callable[[], list[str]] | None = field(default=None, repr=False)
    # Stand der Zusatzquellen (siehe DatenStand). Leer = die Regel braucht nur Kurse.
    staende: list = field(default_factory=list, repr=False)

    @property
    def mt5_symbol(self) -> str | None:
        return MT5_SYMBOL.get(self.ziel)

    @property
    def maerkte(self) -> list[str]:
        """Alle Maerkte, die die Regel handelt (bei einer normalen Regel genau einer)."""
        return list(self.ziele) or [self.ziel]

    @property
    def handelbar(self) -> bool:
        """Kann das Paper Trading die Regel so handeln, wie sie geprueft wurde? Ein Korb ist nur
        als Ganzes geprueft: Er gilt als handelbar, wenn mindestens 80 % seiner Maerkte ein
        MT5-Symbol haben. Zwei von zehn Maerkten zu handeln waere eine andere, ungepruefte Regel."""
        mit_symbol = sum(m in MT5_SYMBOL for m in self.maerkte)
        return mit_symbol / len(self.maerkte) >= MIN_ANTEIL_HANDELBAR


@dataclass
class Hinweis:
    """Eine Regel(gruppe), die (noch) nicht mitmachen kann - und warum."""
    bereich: str
    regeln: str
    grund: str
    was_tun: str
    # Konnte etwas nur DIESMAL nicht geladen werden (kein Internet, Schluessel oder Datei fehlt)?
    #   "bereich" = alle Regeln dieses Bereichs, "regel" = nur die Regel, die in 'regeln' steht, "" = nein.
    # regeln_pruefen.py braucht das: Ein Ausfall darf eine bestehende Freigabe nicht still entziehen.
    ausfall: str = ""


# ---------------------------------------------------------------------------
# Die einzelnen Quellen. Jede gibt (Regeln, Hinweise) zurueck.
# ---------------------------------------------------------------------------
def _grundregel(demo: bool) -> tuple[list[Regel], list[Hinweis]]:
    """SMA 200: die Regel, mit der das Paper Trading bisher gehandelt hat."""
    if demo:
        from backtest_mit_risiko import demo_daten
        kurse = demo_daten(["SPY", "GLD"], "2005-01-03", tage=5000, seed=7)
    else:
        from alternativ.basis import lade_kurse
        kurse = lade_kurse(["SPY", "GLD"])
    gitter = v.parameter_gitter(sma=[150, 200, 250])
    regeln, hinweise = [], []
    for t in ("GLD", "SPY"):
        name = f"SMA 200 ({t})"
        if t in kurse:
            regeln.append(Regel(name, "Grundregel", t, v.sma_strategie, gitter, {"sma": 200}, {t: kurse[t]}))
        else:                                        # Yahoo hat nur fuer DIESEN Wert nichts geliefert
            hinweise.append(Hinweis("Grundregel", name, f"keine Kurse fuer {t} erhalten",
                                    "Internet pruefen und den Lauf wiederholen", ausfall="regel"))
    return regeln, hinweise


_GOLD_DATEN: dict = {}           # einmal laden, dann teilen sich Gold-Signale, Paket und Modell die Kurse


def _gold_daten(demo: bool) -> dict:
    """Gold und seine Nachbarmaerkte (Dollar, Zinsen, Aktien, VIX). Ziel (GLD) zuerst:
    teile_holdout() richtet sich nach der ersten Tabelle."""
    if demo not in _GOLD_DATEN:
        import signale as s
        daten = s.demo_daten() if demo else s.lade_daten()
        _GOLD_DATEN[demo] = {s.GOLD: daten[s.GOLD], **{k: d for k, d in daten.items() if k != s.GOLD}}
    return _GOLD_DATEN[demo]


def _gold_signale(demo: bool) -> tuple[list[Regel], list[Hinweis]]:
    import signale as s
    daten = _gold_daten(demo)
    regeln = [Regel(name, "Gold-Signale", s.GOLD, strat, gitter, standard, daten)
              for name, (strat, gitter, standard, _ohne) in s.katalog().items()]
    return regeln, [Hinweis("Gold-Signale", "28, 29", "nicht gebaut",
                            "braucht kostenpflichtige Tickdaten bzw. Spot-Gold (siehe ANLEITUNG_SIGNALE.md)")]


def _kombination(demo: bool) -> tuple[list[Regel], list[Hinweis]]:
    """Die sieben Gold-Signale als EIN Paket (siehe kombination.py)."""
    import kombination as ko
    import signale as s
    return [Regel(ko.NAME, "Kombination", s.GOLD, ko.strategie, ko.GITTER, ko.STANDARD, _gold_daten(demo),
                  vorlauf=ko.VORLAUF)], []


def _makro(demo: bool) -> tuple[list[Regel], list[Hinweis]]:
    if not demo and not os.environ.get("FRED_API_KEY", "").strip():
        return [], [Hinweis("Makro", "31-35", "FRED_API_KEY fehlt",
                            'kostenlos auf fred.stlouisfed.org, dann  setx FRED_API_KEY "..."', ausfall="bereich")]
    import makro_signale as ms
    import makro_starten as mst_start
    import makro_strategie as mst
    # Die FRED-Reihen liegen im Cache. Aelter als CACHE_STUNDEN: neu holen. Frueher wurden sie hier nie
    # erneuert, und die Regel stimmte still mit einem beliebig alten Stand ab.
    gescheitert: dict[str, str] = {}
    quellen, kurse = mst_start.lade(demo, neu_laden=False, max_alter_stunden=CACHE_STUNDEN,
                                    gescheitert=gescheitert)
    tage = kurse[mst_start.TICKER].index
    konsens = ms.lade_konsens(ORDNER / "konsens.csv")
    merkmale = mst.baue_merkmale(quellen, tage, konsens)
    scores = mst.gold_scores(merkmale)               # genau damit rechnet die Strategie

    kurse = {**kurse, "Makro-Scores": scores}
    def strategie(daten, params):
        ticker = mst_start.TICKER
        reihe = daten["Makro-Scores"][params.get("signal", "alle")].reindex(daten[ticker].index)
        return (reihe > params.get("schwelle", 0.0)).astype(float).to_frame(ticker)

    def bau_check() -> list[str]:
        """Die Scores noch einmal bauen, aber nur aus dem Archiv, wie es an dem Tag aussah."""
        import makro_daten as md

        def bauen(t):
            if t is None:
                return scores
            damals = {n: md.archiv_bis(q, t) for n, q in quellen.items()}
            return mst.gold_scores(mst.baue_merkmale(damals, tage, md.archiv_bis(konsens, t)))
        return v.pruefe_bau(bauen, stichproben=4)    # jede Stichprobe baut alle Merkmale neu

    staende, hinweise = [], []
    if not demo:
        import makro_daten as md
        staende.append(DatenStand("Makro-Zahlen von FRED", md.aeltester_abruf(mst.FRED_ID.values()),
                                  MAX_DATEN_ALTER_TAGE, "python makro_starten.py --neu-laden"))
        texte = quellen.get("texte")
        if texte is not None and len(texte) and (texte["bank"] == "FED").any():
            staende.append(DatenStand("Fed-Texte", texte.loc[texte["bank"] == "FED", "datum"].max(),
                                      MAX_ALTER_TEXTE_TAGE, "python makro_starten.py --texte-laden"))
        if gescheitert:
            reihe, grund = next(iter(gescheitert.items()))
            hinweise.append(Hinweis("Makro", "31-35", f"FRED-Daten nicht erneuert ({reihe}: {grund}), es gilt "
                                    f"der alte Stand ({staende[0].text()})", "Internet pruefen"))
    return [Regel("31-35 Makro-Score", "Makro", mst_start.TICKER, strategie, mst_start.GITTER,
                  {"signal": "alle", "schwelle": 0.0}, kurse, vorlauf=252, bau_check=bau_check,
                  staende=staende)], hinweise


def _konflikt(demo: bool) -> tuple[list[Regel], list[Hinweis]]:
    from geopolitik import konflikt
    if demo:
        tage = konflikt.demo_tageswerte(tage=2600, krisen=(("2020-06-01", 30), ("2022-02-20", 45),
                                                            ("2024-04-10", 30)))
    else:
        datei = ORDNER / "geopolitik_daten" / "gdelt_tage.csv"
        if not datei.exists():
            return [], [Hinweis("Geopolitik", "56", "gdelt_tage.csv fehlt",
                                "GDELT-Dateien einlesen: python -m geopolitik.geopolitik_starten --gdelt ... "
                                "(siehe ANLEITUNG_GEOPOLITIK.md)", ausfall="bereich")]
        tage = pd.read_csv(datei, index_col=0, parse_dates=True).asfreq("D")
        for teil in ("material", "verbal", "gewalt"):
            tage[f"anteil_{teil}"] = tage[teil] / tage["meldungen"]
    index = konflikt.konflikt_index(tage)["index"]
    if demo:
        from backtest_mit_risiko import demo_daten
        kurse = demo_daten(["GLD"], str(index.index[0].date()), tage=len(pd.bdate_range(
            index.index[0], index.index[-1])), seed=11)
    else:
        from alternativ.basis import lade_kurse
        kurse = lade_kurse(["GLD"], start=str(index.dropna().index[0].date()))
    handelstage = kurse["GLD"].index
    reihe = konflikt.index_auf_handelstage(index, handelstage)
    kurse = {**kurse, "Konflikt-Index": reihe.to_frame("index")}

    def strategie(daten, params):
        s = daten["Konflikt-Index"]["index"].reindex(daten["GLD"].index)
        return (s > params.get("schwelle", 1.0)).astype(float).to_frame("GLD")

    def bau_check() -> list[str]:
        """Den Index noch einmal bauen, aber nur aus den Tageswerten, die es an dem Abend schon gab.
        Ein UTC-Tag ist bei GDELT erst nach New Yorker Boersenschluss komplett: Am Abend von
        Handelstag t kennt man also die Tageswerte bis zum Vortag."""
        def bauen(t):
            if t is None:
                return reihe                         # genau die Reihe, mit der die Strategie rechnet
            bekannt = tage.loc[:t - pd.Timedelta(days=1)]
            return konflikt.index_auf_handelstage(konflikt.konflikt_index(bekannt)["index"], handelstage)
        return v.pruefe_bau(bauen)

    # gdelt_tage.csv wird von Hand erneuert. Der Index gilt nach dem letzten Tag der Datei einfach weiter:
    # Ohne diesen Stand saehe eine Stimme mit monatealten Meldungen aus wie eine von heute.
    staende = [] if demo else [DatenStand(
        "GDELT-Tageswerte (gdelt_tage.csv)", tage.dropna(how="all").index.max(), MAX_DATEN_ALTER_TAGE,
        "neue GDELT-Dateien einlesen: python -m geopolitik.geopolitik_starten --gdelt ...")]
    return [Regel("56 Konflikt-Index", "Geopolitik", "GLD", strategie,
                  v.parameter_gitter(schwelle=[0.5, 1.0, 2.0]), {"schwelle": 1.0}, kurse, vorlauf=120,
                  bau_check=bau_check, staende=staende)], []


def _alternativ_staende(quelle: str | None, quellen: dict) -> list[DatenStand]:
    """Stand der Zusatzquelle einer Regel aus den alternativen Daten. Energie (EIA) und Wetter brauchen
    keinen: Sie holen sich bei jedem Lauf selbst frische Daten oder fallen ganz aus (dann fehlt die Regel).
    Der Cass-Index kommt ueber den FRED-Cache, Suchdaten sind von Hand heruntergeladene Dateien."""
    from alternativ import fracht, suchinteresse
    if quelle == fracht.QUELLE_CASS:
        import makro_daten as md
        return [DatenStand("Cass-Frachtindex von FRED", md.abruf_stand(fracht.CASS_SENDUNGEN),
                           MAX_DATEN_ALTER_TAGE, "python -m alternativ.starten --neu-laden")]
    if quelle and quelle.startswith("alt:trends:") and quelle in quellen:
        stand, max_alter = suchinteresse.stand(quellen[quelle])
        return [DatenStand(f"Suchdaten {quelle.split(':', 2)[2]}.csv", stand, max_alter,
                           "die Datei bei Google Trends neu herunterladen (siehe ANLEITUNG_ALTERNATIV.md)")]
    return []


def _alternativ(demo: bool) -> tuple[list[Regel], list[Hinweis]]:
    from alternativ import starten as alt
    kurse, quellen, _portwatch, meldungen = alt.lade(demo, neu_laden=False)
    regeln, hinweise = [], []
    for name, (strategie, gitter, standard) in alt.gesamt_katalog(quellen).items():
        daten = alt.daten_fuer(strategie, kurse, quellen)
        if daten is None:
            hinweise.append(Hinweis("Alternative Daten", name, "Daten fehlen",
                                    "Schluessel oder Datei fehlt, siehe ANLEITUNG_ALTERNATIV.md", ausfall="regel"))
            continue
        # 80 statt 200 Stichproben je Variante: Diese Regeln rechnen etwa 20-mal so lange wie eine SMA-Regel
        regeln.append(Regel(name, "Alternative Daten", strategie.ziel, strategie, gitter, standard,
                            daten, vorlauf=120, lookahead_stichproben=80,
                            staende=[] if demo else _alternativ_staende(strategie.quelle, quellen)))
    for text in meldungen:
        hinweise.append(Hinweis("Alternative Daten", "-", text, ""))
    return regeln, hinweise


def _trendkorb(demo: bool) -> tuple[list[Regel], list[Hinweis]]:
    """Eine Trendregel ueber zehn Maerkte, geprueft als EIN Portfolio (siehe trendkorb.py)."""
    import trendkorb as tk
    daten = tk.lade(demo)
    leit = next(iter(tk.MAERKTE))                    # erster Markt gibt den Kalender vor
    regel = Regel(tk.NAME, "Trend-Korb", leit, tk.strategie, tk.GITTER, tk.STANDARD, daten,
                  vorlauf=tk.VORLAUF, ziele=tuple(tk.MAERKTE), voll=tk.PLATZ,
                  vergleich=tk.korb_halten, vergleich_name="Korb halten")
    return [regel], []


def _prognosemodell(demo: bool) -> tuple[list[Regel], list[Hinweis]]:
    """Die Modellkette 81-90 als EINE Regel fuer Gold (siehe modelle/regel.py)."""
    from modelle import regel as mr
    return [Regel(mr.NAME, "Prognosemodelle", mr.TICKER, mr.baue_strategie(), mr.GITTER, mr.STANDARD,
                  _gold_daten(demo), vorlauf=mr.VORLAUF, lookahead_stichproben=mr.LOOKAHEAD_STICHPROBEN)], []


QUELLEN = {
    "Grundregel": _grundregel,
    "Trend-Korb": _trendkorb,
    "Gold-Signale": _gold_signale,
    "Kombination": _kombination,
    "Makro": _makro,
    "Geopolitik": _konflikt,
    "Alternative Daten": _alternativ,
    "Prognosemodelle": _prognosemodell,
}

NICHT_ANGESCHLOSSEN = [
    Hinweis("Nachrichten", "41-50", "Werkzeug, keine Kauf/Verkauf-Regel",
            "liefert Meldungen und Stimmung; kann spaeter Filter fuer andere Regeln werden"),
    Hinweis("Geopolitik", "51-55, 57-60", "Lagebericht, keine Kauf/Verkauf-Regel",
            "braucht eigene CSV-Daten; Ausgabe ist ein Bericht, kein Signal"),
    Hinweis("Firmenanalyse", "61-68", "Einzelaktien, bei MT5-Demo nicht handelbar",
            "laeuft weiter als Bericht (python -m unternehmen.analyse TICKER)"),
]


def sammeln(demo: bool = False, nur: list[str] | None = None) -> tuple[list[Regel], list[Hinweis]]:
    """Alle Regeln laden. Faellt eine Quelle aus (kein Netz, Fehler), laufen die anderen weiter.
    Haben zwei Regeln denselben Namen, bricht das Laden mit einem ValueError ab."""
    regeln, hinweise = [], []
    for bereich, quelle in QUELLEN.items():
        if nur and bereich not in nur:
            continue
        try:
            r, h = quelle(demo)
        except SystemExit as e:                      # z. B. "Keine Daten erhalten"
            r, h = [], [Hinweis(bereich, "alle", f"konnte nicht laden: {e}", "Internet pruefen", ausfall="bereich")]
        except Exception as e:                       # noqa: BLE001 - ein Bereich darf die anderen nicht stoppen
            r, h = [], [Hinweis(bereich, "alle", f"Fehler: {type(e).__name__}: {e}", "", ausfall="bereich")]
        regeln += r
        hinweise += h
    # Ergebnis, Versuchsbuch und Freigabe haengen am Namen: Zwei Regeln mit demselben Namen wuerden sich
    # eine Freigabe teilen. Das darf nie still passieren, auch nicht abends beim Handeln.
    namen = [r.name for r in regeln]
    doppelt = sorted({n for n in namen if namen.count(n) > 1})
    if doppelt:
        raise ValueError("Zwei Regeln haben denselben Namen: " + ", ".join(doppelt) + ". Jede Regel braucht "
                         "einen eigenen Namen (z. B. zwei Suchbegriffe mit gleichem Namen in den Suchdaten).")
    return regeln, hinweise + NICHT_ANGESCHLOSSEN


# ---------------------------------------------------------------------------
# Hypothesen-Buch: erst die Idee aufschreiben, dann testen
# ---------------------------------------------------------------------------
# So MUSS eine Zeile des Eintrags anfangen, damit sie als Pflichtfeld zaehlt (nach '- **')
PFLICHT_IM_EINTRAG = ("idee", "was die idee widerlegt", "vor dem ersten test")
FELD_ANFANG = ("- **", "* **")                   # nur solche Zeilen sind Felder, Fliesstext zaehlt nicht
MIN_ZEICHEN = 15                                 # so lang muessen Idee und Widerlegung mindestens sein
# Passt auf "ja" und "nein (nachtraeglich ...)", aber nicht auf "ja oder nein" und nicht auf
# "ja - eigentlich nein": Nach dem Wort ist nur EIN Zusatz in Klammern erlaubt.
_JA_ODER_NEIN = re.compile(r"(ja|nein)(\s*\(.*\))?\s*\.?", re.S)
_KLAMMER_ZUSATZ = re.compile(r" \([^()]*\)")      # genau ein Zusatz in Klammern, z. B. " (GLD)"


def _feld(zeile: str) -> tuple[str, str]:
    """'- **Idee:** Trend' -> ('idee', 'Trend'). Zeile ohne Doppelpunkt -> ('', '')."""
    kopf, trenner, wert = zeile.partition(":")
    return (kopf.strip(" -*").lower(), wert.strip(" *")) if trenner else ("", "")


def hypothesen_laden(datei: Path | None = None) -> dict[str, dict]:
    """Liest HYPOTHESEN.md. Jede Ueberschrift '## Name' beginnt einen Eintrag.

    Rueckgabe: Name -> {"vorab": True/False, "vollstaendig": True/False, "familie": True/False}
      vorab        steht in der Zeile 'Vor dem ersten Test ... festgelegt:' ein klares 'ja'?
      vollstaendig sind Idee, Widerlegung und die Vorab-Zeile (klar 'ja' oder 'nein') ausgefuellt?
      familie      endet die Ueberschrift mit ' *', gilt der Eintrag fuer alle Regeln, deren Name mit ihr
                   beginnt (z. B. eine Regel je Suchbegriff). Der Stern gehoert nicht zum Namen.
    Zeilen in Code-Bloecken (zwischen ```) zaehlen nicht: Dort steht nur das Muster. Wer den Text aus
    dem Muster unveraendert stehen laesst, hat das Feld nicht ausgefuellt.

    Streng gelesen wird seit der zweiten Gegenpruefung (20.11.2026), im Zweifel gilt ein Eintrag als
    unvollstaendig:
      - Ein Eintrag endet an JEDER Ueberschrift (jede Zeile, die mit '#' beginnt), nicht nur an '## '.
        Sonst liefen die Zeilen eines fremden Abschnitts in den Eintrag davor.
      - Ein Feld ist eine Zeile, die mit '- **' beginnt. Fliesstext mit Doppelpunkt zaehlt nicht.
      - Jedes Pflichtfeld steht genau einmal da. Steht es zweimal mit verschiedenem Inhalt, ist der
        Eintrag unvollstaendig (welche Zeile soll gelten?).
      - Idee und Widerlegung brauchen mindestens MIN_ZEICHEN Zeichen. Ein '-' oder '?' ist keine Idee.
      - In der Vorab-Zeile zaehlt nur 'ja' oder 'nein', danach hoechstens ein Zusatz in Klammern."""
    datei = datei or HYPOTHESEN_DATEI
    if not datei.exists():
        return {}
    zeilen = datei.read_text(encoding="utf-8").splitlines()
    muster, im_code = set(), False                   # 1. Durchgang: die Texte aus dem Muster sammeln
    for zeile in zeilen:
        if zeile.strip().startswith("```"):
            im_code = not im_code
        elif im_code:
            muster.add(_feld(zeile)[1])
    eintraege, name, im_code = {}, None, False       # 2. Durchgang: die Eintraege lesen
    for zeile in zeilen:
        if zeile.strip().startswith("```"):
            im_code = not im_code
        elif im_code:
            continue
        elif zeile.startswith("## "):
            titel = zeile[3:].strip()
            name = titel.rstrip("*").strip()
            eintraege[name] = {"vorab": False, "gefunden": set(), "familie": titel.endswith("*"),
                               "werte": {}, "doppelt": False}
        elif zeile.lstrip().startswith("#"):         # jede andere Ueberschrift beendet den Eintrag davor
            name = None
        elif name and zeile.lstrip().startswith(FELD_ANFANG):
            kopf, wert = _feld(zeile)
            pflicht = next((x for x in PFLICHT_IM_EINTRAG if kopf.startswith(x)), None)
            if pflicht is None:
                continue
            e = eintraege[name]
            if pflicht in e["werte"]:                # das Feld gab es schon: Die erste Zeile zaehlt
                e["doppelt"] = e["doppelt"] or wert != e["werte"][pflicht]
                continue
            e["werte"][pflicht] = wert
            if not wert or wert in muster:
                continue
            if pflicht == "vor dem ersten test":     # hier zaehlt nur ein klares ja oder nein
                antwort = _JA_ODER_NEIN.fullmatch(wert.lower())
                if antwort is None:
                    continue
                e["vorab"] = antwort.group(1) == "ja"
            elif len(wert) < MIN_ZEICHEN:
                continue
            e["gefunden"].add(pflicht)
    return {n: {"vorab": e["vorab"] and not e["doppelt"],
                "vollstaendig": len(e["gefunden"]) == len(PFLICHT_IM_EINTRAG) and not e["doppelt"],
                "familie": e["familie"]} for n, e in eintraege.items()}


def hypothese_fuer(regelname: str, hypothesen: dict[str, dict]) -> str | None:
    """Der Eintrag, der zu einem Regelnamen gehoert. None = kein Eintrag.

    Der Name muss gleich der Ueberschrift sein, oder danach kommt genau EIN Zusatz in Klammern:
    'SMA 200 (GLD)' gehoert zu 'SMA 200', aber 'SMA 2000 (GLD)', 'SMA 200 mit Hebel (SPY)',
    'SMA 200 (SPY) mit Hebel 3' und 'SMA 200 (SPY) (neu)' nicht.
    So kann eine neue Regel nicht still den Eintrag einer anderen erben. Nur bei einem Familien-Eintrag
    (Ueberschrift mit ' *') darf nach einem Leerzeichen beliebiger Text folgen. Bei mehreren Treffern
    gilt der laengste."""
    def passt(n: str) -> bool:
        if not regelname.startswith(n):
            return False
        rest = regelname[len(n):]
        return (rest == "" or _KLAMMER_ZUSATZ.fullmatch(rest) is not None
                or (bool(hypothesen[n].get("familie")) and rest.startswith(" ")))
    passend = [n for n in hypothesen if passt(n)]
    return max(passend, key=len) if passend else None


# ---------------------------------------------------------------------------
# Freigabe-Liste lesen und die heutige Entscheidung bilden
# ---------------------------------------------------------------------------
def freigabe_laden(datei: Path | None = None) -> dict:
    """Freigabe-Liste lesen. Fehlt die Datei: leeres dict. Ist sie beschaedigt (z. B. weil ein Lauf
    beim Schreiben abgebrochen wurde): ValueError mit einer Meldung, die sagt, was zu tun ist.
    Ohne Angabe gilt FREIGABE_DATEI, nachgesehen erst beim Aufruf und nicht beim Import: Wer den Ordner
    umstellt (zum Beispiel ein Test), laese sonst weiter die echte Liste."""
    import json
    datei = Path(datei) if datei is not None else FREIGABE_DATEI
    if not datei.exists():
        return {}
    try:
        inhalt = json.loads(datei.read_text(encoding="utf-8"))
        if not isinstance(inhalt, dict) or not isinstance(inhalt.get("regeln", {}), dict):
            raise ValueError("falsche Form")
    except ValueError as e:
        raise ValueError(f"{datei.name} ist beschaedigt ({type(e).__name__}). Bitte den Gesamt-Lauf neu "
                         f"starten, er schreibt die Datei neu:  python regeln_pruefen.py") from e
    return inhalt


@dataclass
class Entscheidung:
    """Was die freigegebenen Regeln heute fuer EIN MT5-Symbol sagen."""
    symbol: str
    investiert: bool | None      # True = kaufen/halten, False = raus/kein Einstieg, None = unklar (Fehler)
    text: str                    # Begruendung fuer die Statuszeile
    regeln: list[str] = field(default_factory=list)   # die freigegebenen Regeln, die mitgestimmt haben


# UEBUNGSREGELN handeln mit Spielgeld, OBWOHL sie die Pruefung nicht bestanden haben.
# Awa hat das am 19.11.2026 so gewaehlt: Kein Trade = nichts ueber Ausfuehrung, Spreads und
# Risiko-Schicht lernen. Das ist KEINE Gewinnerwartung. Leere Menge = wieder ganz streng.
UEBUNGSREGELN = {"SMA 200 (SPY)"}

MAX_TAGE_OHNE_PRUEFUNG = 45      # so lange bleibt eine Freigabe stehen, wenn die Regel nicht neu pruefbar war
WARN_ALTER_FREIGABE_TAGE = 35    # ist die Freigabe-Liste aelter, erinnert der Abendlauf an eine neue Pruefung


def tage_seit(datum, heute: dt.date | None = None) -> int | None:
    """Tage von einem Datum aus der Freigabe-Liste (Text wie '2026-11-20' oder '2026-11-20T10:00') bis
    heute. None, wenn das Datum fehlt oder nicht lesbar ist."""
    try:
        return ((heute or dt.date.today()) - dt.date.fromisoformat(str(datum)[:10])).days
    except ValueError:
        return None


def verfallene_freigaben(freigabe: dict, heute: dt.date | None = None) -> list[str]:
    """Pruefdatum je Regel und gegebenenfalls den Beginn des Pruefausfalls auswerten.
    Bei alten Listen ohne beide Angaben gilt das gemeinsame Pruefdatum."""
    namen = []
    for name, e in freigabe.get("regeln", {}).items():
        daten = [d for d in (e.get("geprueft_am"), e.get("nicht_neu_geprueft_seit")) if d]
        if not daten and freigabe.get("geprueft_am"):
            daten.append(freigabe["geprueft_am"])
        alter = (tage_seit(d, heute) for d in daten)
        if e.get("freigegeben") and any(t is None or t > MAX_TAGE_OHNE_PRUEFUNG for t in alter):
            namen.append(name)
    return namen


def freigabe_heute(freigabe: dict, heute: dt.date | None = None) -> tuple[dict, list[str]]:
    """Die Freigabe-Liste so, wie sie HEUTE gilt: Verfallene Freigaben (siehe verfallene_freigaben) zaehlen
    nicht mehr. Der Abendlauf braucht das, weil sonst nur ein Gesamt-Lauf eine Freigabe verfallen lassen
    koennte: Laeuft der nie wieder, wuerde die Regel ewig handeln. Die Datei selbst bleibt unveraendert.
    Rueckgabe: (Liste, Namen der verfallenen Regeln)."""
    verfallen = verfallene_freigaben(freigabe, heute)
    if not verfallen:
        return freigabe, []
    regeln = {n: ({**e, "freigegeben": False} if n in verfallen else e) for n, e in freigabe["regeln"].items()}
    return {**freigabe, "regeln": regeln}, verfallen


def _erste_blicke(tresor: Path) -> dict[str, dict]:
    """Regelname -> ihr ERSTER Eintrag im Tresor, der ueber die eine Tuer ging (ganzer Eintrag)."""
    erste = {}
    for eintrag in v.HoldoutTresor(tresor).bisherige_blicke():
        if eintrag.get("ergebnis", {}).get("tuer") == TUER and eintrag["strategie"] not in erste:
            erste[eintrag["strategie"]] = eintrag
    return erste


def holdout_blicke(tresor: Path) -> dict[str, dict]:
    """Regelname -> Ergebnis ihrer Schlusspruefung, gelesen aus dem Tresor.
    Es zaehlt immer der ERSTE Blick: Nur der ist ein ehrlicher Test. Ein Blick, der nur begonnen wurde
    (noch kein Ergebnis gespeichert), zaehlt hier nicht mit: siehe holdout_begonnen()."""
    return {name: {k: w for k, w in eintrag["ergebnis"].items() if k != "tuer"}
            for name, eintrag in _erste_blicke(tresor).items() if "bestanden" in eintrag["ergebnis"]}


def holdout_begonnen(tresor: Path) -> dict[str, dict]:
    """Regelname -> Tresor-Eintrag eines Blicks, der bestaetigt und vermerkt wurde, dessen Ergebnis aber
    nie gespeichert (und nie angezeigt) wurde: Das Programm ist beim Rechnen abgebrochen."""
    return {name: eintrag for name, eintrag in _erste_blicke(tresor).items()
            if "bestanden" not in eintrag["ergebnis"]}


def _spuren_liste(spuren) -> list[dict]:
    """Eine einzelne Spur, ein Verzeichnis {Parameter: Spur} oder eine Liste von Spuren -> Liste von Spuren."""
    if not spuren:
        return []
    if isinstance(spuren, dict):
        return [spuren] if "wochen" in spuren else [s for s in spuren.values() if s]
    return [s for s in spuren if s]


def spuren_im_eintrag(eintrag: dict) -> list[dict]:
    """Alle Spuren, die der Tresor zu einem Blick kennt: eine je Variante der Regel ('spuren'). Eintraege aus
    den ersten Stunden des 20.11.2026 haben genau eine ('spur'), noch aeltere gar keine."""
    return _spuren_liste(eintrag.get("spuren")) or _spuren_liste(eintrag.get("spur"))


def _bewegt_sich(spur: dict) -> bool:
    """Tut diese Variante ueberhaupt etwas? Eine Spur aus lauter Nullen (nie investiert) ist keine Wette."""
    return any(x.strip().lstrip("-") not in ("", "0") for x in str(spur.get("wochen", "")).split(","))


def _spur_der_variante(spuren, params) -> dict | None:
    """Die Spur EINER Variante aus {Parameter als Text: Spur}. Eine einzelne Spur ist ihre eigene Variante.
    None = unbekannt (kein Verzeichnis, keine Parameter, oder diese Variante steht nicht darin)."""
    if isinstance(spuren, dict) and "wochen" in spuren:
        return spuren
    if isinstance(spuren, dict) and params is not None:
        return spuren.get(json.dumps(params, sort_keys=True))
    return None


def _hoechster(eigene: list[dict], andere: list[dict]) -> float | None:
    """Der hoechste Gleichlauf ueber alle Paare von Spuren. None = kein einziges Paar war vergleichbar."""
    werte = [g for a in eigene for b in andere if (g := v.gleichlauf(a, b)) is not None]
    return max(werte) if werte else None


def wette_vergleichen(spuren, params, eintrag: dict, schwelle: float) -> tuple[str, float | None]:
    """Ist eine Regel dieselbe Wette wie die, fuer die der Holdout schon einmal geoeffnet wurde?

    spuren, params: alle Varianten der Regel von heute ({Parameter als Text: Spur}) und die gewaehlte.
    eintrag:        der Tresor-Eintrag des frueheren Blicks (er kennt alle Varianten von damals und die,
                    die im Holdout GEPRUEFT wurde).
    Rueckgabe (urteil, gleichlauf):
      "gleich"  Dieselbe Wette, in einem von zwei Faellen:
                1. Die gewaehlte Variante laeuft wie die damals gepruefte (Gleichlauf ab 'schwelle').
                2. Es ist dieselbe Familie von Varianten, und die gewaehlte laeuft wie eine davon. Dieselbe
                   Familie heisst: JEDE Variante der einen Regel hat in der anderen eine, die fast gleich
                   laeuft (dieselbe Regel unter neuem Namen, ein Ausschnitt aus ihr, oder dieselbe Regel mit
                   zusaetzlichen Varianten). Das faengt den Fall, dass der Walk-Forward spaeter eine andere
                   Variante waehlt: Unter ihrem alten Namen bliebe die Regel ja auch gesperrt.
      "anders"  Vergleichbar, aber eine andere Wette. Dazu zaehlt auch eine Regel, in deren Gitter nur
                EINZELNE Varianten einer schon geprueften Regel aehneln (zum Beispiel eine Einstellung, bei
                der ein Filter nie greift), solange sie selbst eine andere Variante gewaehlt hat.
      "unklar"  Es laesst sich nicht entscheiden, weil Paare von Spuren zu wenig gemeinsame Wochen haben
                (validierung.gleichlauf gibt None). Drei Faelle:
                a) Gar kein Paar ist vergleichbar.
                b) Die gewaehlte Variante laesst sich nicht mit der damals geprueften vergleichen. Das ist
                   der Vergleich, auf den es am meisten ankommt.
                c) Es waere dieselbe Familie (Fall 2), sobald die nicht vergleichbaren Paare gleich liefen,
                   UND mindestens ein vergleichbares Paar laeuft schon fast gleich. Ohne diesen Anhaltspunkt
                   zaehlt c) nicht: Sonst machte eine einzige Variante mit kurzer Spur in einem alten Blick
                   jede andere Regel "unklar".
                Wozu b) und c): Fangen die Kurse einer Regel spaeter an, haben nur ihre schnellen Varianten
                schon genug Wochen. Die langsamen zaehlten frueher als "haben keinen Partner", und aus
                derselben Regel unter neuem Namen wurde "anders" (Fund der kleinen Gegenpruefung, 20.11.2026).
    Ist die gewaehlte oder die gepruefte Variante nicht bekannt (alter Eintrag), zaehlt jede Variante dieser
    Seite, als waere sie es: lieber einmal zu oft 'gleich'. Varianten, die nie etwas tun, zaehlen nicht mit."""
    eigene = [s for s in _spuren_liste(spuren) if _bewegt_sich(s)]
    andere = [s for s in spuren_im_eintrag(eintrag) if _bewegt_sich(s)]
    bester = _hoechster(eigene, andere)
    if bester is None:
        return "unklar", None
    gewaehlt = _spur_der_variante(spuren, params)
    geprueft = None if eintrag.get("variante_unsicher") else _spur_der_variante(
        eintrag.get("spuren") or eintrag.get("spur"), eintrag.get("params"))
    meine = [gewaehlt] if gewaehlt is not None else eigene
    damals = [geprueft] if geprueft is not None else andere
    paare: dict[tuple[int, int], float | None] = {}  # jedes Paar nur einmal rechnen

    def gleichlauf(a: dict, b: dict) -> float | None:
        if (id(a), id(b)) not in paare:
            paare[(id(a), id(b))] = v.gleichlauf(a, b)
        return paare[(id(a), id(b))]

    def dieselbe_wette(offen: float, fall_2: bool = True) -> float | None:
        """Der Gleichlauf, mit dem es dieselbe Wette ist, sonst None. 'offen': wie ein Paar zaehlt, das sich
        nicht vergleichen laesst (0.0 = als liefe es anders, 1.0 = als liefe es gleich)."""
        def hoechster(a: list[dict], b: list[dict]) -> float:
            return max([offen if (g := gleichlauf(x, y)) is None else g for x in a for y in b], default=0.0)

        def alle_haben_partner(von: list[dict], in_: list[dict]) -> bool:
            return bool(von) and all(hoechster([x], in_) >= schwelle for x in von)
        g = hoechster(meine, damals)
        if g >= schwelle:                            # Fall 1: wie die damals gepruefte Variante
            return g
        g = hoechster(meine, andere)
        if fall_2 and g >= schwelle and (alle_haben_partner(eigene, andere) or alle_haben_partner(andere, eigene)):
            return g                                 # Fall 2: dieselbe Familie, und eine ihrer Varianten gewaehlt
        return None

    g = dieselbe_wette(0.0)
    if g is not None:
        return "gleich", g
    if dieselbe_wette(1.0, fall_2=False) is not None:    # b) gewaehlt gegen geprueft: nicht vergleichbar
        return "unklar", None
    if bester >= schwelle and dieselbe_wette(1.0) is not None:   # c) dieselbe Familie waere moeglich
        return "unklar", None
    g = _hoechster(meine, andere)
    return "anders", g if g is not None else bester


def aehnlicher_blick(tresor: Path, name: str, spuren, schwelle: float, params: dict | None = None,
                     durchgefallen: bool = False) -> tuple[dict, float] | None:
    """Wurde der Holdout schon fuer eine ANDERE Regel geoeffnet, die dieselbe Wette ist?

    Die Sperre "nur einmal" hing frueher nur am Namen: Dieselbe Regel mit leicht anderem Namen bekam einen
    zweiten Blick. Jetzt merkt sich der Tresor zu jedem Blick, was die Regel auf den Entwicklungsdaten getan
    hat (validierung.wochen_spur), fuer JEDE Variante ihres Gitters, und welche davon geprueft wurde.
    Was als dieselbe Wette gilt, steht in wette_vergleichen(). 'spuren': alle Varianten der Regel von heute
    (eine Spur, ein Verzeichnis oder eine Liste), 'params': die gewaehlte Variante.
    Rueckgabe: (Tresor-Eintrag, Gleichlauf) des aehnlichsten Blicks oder None.
    durchgefallen=True: nur Blicke, die im Holdout DURCHGEFALLEN sind. So fragt der Gesamt-Lauf, ob eine Regel
    eine Sperre erbt. Ist eine Regel dieselbe Wette wie zwei fruehere Blicke, von denen einer bestanden hat
    und einer durchgefallen ist, darf der bestandene den durchgefallenen nicht verdecken, nur weil er um
    ein Haar aehnlicher laeuft (Fund der kleinen Gegenpruefung am 20.11.2026).
    Blicke, die sich nicht vergleichen lassen, zaehlen hier nicht: siehe nicht_vergleichbarer_blick()."""
    bester = None
    for anderer, eintrag in _erste_blicke(tresor).items():
        if anderer == name or (durchgefallen and eintrag.get("ergebnis", {}).get("bestanden") is not False):
            continue
        urteil, g = wette_vergleichen(spuren, params, eintrag, schwelle)
        if urteil == "gleich" and (bester is None or g > bester[1]):
            bester = (eintrag, g)
    return bester


def nicht_vergleichbarer_blick(tresor: Path, name: str, spuren, maerkte: list[str], holdout_start,
                               params: dict | None, schwelle: float) -> dict | None:
    """Gibt es einen frueheren Blick einer ANDEREN Regel, von dem sich NICHT sagen laesst, ob er dieselbe
    Wette war - und der denselben Markt und einen ueberlappenden Holdout betrifft? Dann bleibt die Tuer zu.

    Nicht vergleichbar heisst: wette_vergleichen() sagt "unklar". Paare von Spuren, auf die es ankommt, haben
    nicht genug gemeinsame Wochen (validierung.gleichlauf gibt None). Das passiert, wenn die Kurse der neuen
    Regel erst kurz vor dem damaligen Holdout anfangen - dann oft nur fuer ihre langsamen Varianten - oder
    wenn der alte Eintrag keine Spur hat. Vorher ging die Tuer in diesem Fall auf: Dieselbe Regel bekam einen
    zweiten Blick, wenn man ihr nur die fruehen Kurse wegnahm.
    params, schwelle: die gewaehlte Variante und die Grenze fuer "dieselbe Wette", wie bei aehnlicher_blick().
    Beide muessen angegeben werden: Ohne sie fiele die Frage nach der Familie (Fall 2) anders aus als an der Tuer.
    Es zaehlen nur Blicke, deren Holdout sich mit dem der neuen Regel ueberschneidet (beginnt ihr Holdout erst
    nach dem Ende des damaligen, sind es neue Tage) und die einen Markt mit ihr teilen. Kennt der alte Eintrag
    seine Maerkte oder sein Ende nicht, gilt er als ueberschneidend."""
    for anderer, eintrag in _erste_blicke(tresor).items():
        if anderer == name or wette_vergleichen(spuren, params, eintrag, schwelle)[0] != "unklar":
            continue
        damals, bis = eintrag.get("maerkte"), eintrag.get("ergebnis", {}).get("bis")
        gleicher_markt = damals is None or bool(set(damals) & set(maerkte))
        try:
            ueberschneidet = bis is None or pd.Timestamp(holdout_start) <= pd.Timestamp(bis)
        except (TypeError, ValueError):
            ueberschneidet = True
        if gleicher_markt and ueberschneidet:
            return eintrag
    return None


def geerbte_sperre_haelt(tresor: Path, quelle: str, spuren, params: dict | None, schwelle: float) -> bool:
    """Gilt eine Sperre weiter, die eine Regel von einer anderen GEERBT hat (dieselbe Wette, im Holdout
    durchgefallen)? Sie haelt, solange sich nicht zeigen laesst, dass die Regel inzwischen etwas anderes tut:
    Der Blick der Quelle steht noch im Tresor, beide sind vergleichbar, und es ist nicht mehr dieselbe Wette.
    Fehlen die Spuren der Regel (diesmal nicht geprueft) oder der Blick der Quelle: Sie haelt."""
    eintrag = _erste_blicke(tresor).get(quelle)
    if eintrag is None or not _spuren_liste(spuren):
        return True
    return wette_vergleichen(spuren, params, eintrag, schwelle)[0] != "anders"


def gepruefte_fassung(tresor: Path, name: str, spuren, params: dict | None, schwelle: float) -> dict:
    """Laeuft die heute gewaehlte Variante einer Regel so wie die, die in IHRER Schlusspruefung geprueft wurde?

    Fund der Bestandsaufnahme vom 21.11.2026: 'Holdout bestanden' hing am Namen der Regel. Waehlte der
    Walk-Forward spaeter eine andere Variante, oder wurde die Regel umgebaut, stand das Urteil weiter da,
    obwohl diese Fassung den Holdout nie gesehen hat. Verglichen wird wie an der Tuer: die Spur der gewaehlten
    Variante auf den Entwicklungsdaten mit der Spur der damals geprueften (validierung.gleichlauf).
    Die SPERRE nach einem Durchfallen bleibt dagegen am Namen: Sonst genuegte eine andere Variante fuer einen
    zweiten Versuch.

    Rueckgabe {"urteil": ..., "gleichlauf": ...}:
      "gleich"  die gewaehlte Variante laeuft wie die gepruefte (Gleichlauf ab 'schwelle')
      "anders"  vergleichbar, laeuft aber anders: Fuer die heutige Fassung gibt es keinen Beleg aus dem Holdout
      "unklar"  nicht entscheidbar: kein Eintrag im Tresor, die gepruefte Variante ist nicht bekannt (alter
                Eintrag), eine der beiden Spuren fehlt, oder es gibt zu wenig gemeinsame Wochen
    Ein NACHGEBAUTER Eintrag (Tresor verloren, siehe validierung.HoldoutTresor.nachbauen) sagt nie "gleich":
    Seine Spuren stammen aus dem Code vom Tag des Nachbaus, nicht aus dem geprueften. Der Vergleich saehe sonst
    nur den heutigen Code mit sich selbst (Fund der Gegenpruefung vom 21.11.2026). "anders" bleibt moeglich."""
    eintrag = _erste_blicke(tresor).get(name)
    unklar = {"urteil": "unklar", "gleichlauf": None}
    if eintrag is None or eintrag.get("variante_unsicher"):
        return unklar
    gewaehlt = _spur_der_variante(spuren, params)
    geprueft = _spur_der_variante(eintrag.get("spuren") or eintrag.get("spur"), eintrag.get("params"))
    if gewaehlt is None or geprueft is None:
        return unklar
    g = v.gleichlauf(gewaehlt, geprueft)
    if g is None or (g >= schwelle and eintrag.get("nachgebaut")):
        return unklar
    if g >= schwelle:
        return {"urteil": "gleich", "gleichlauf": round(float(g), 3)}
    # abgerundet: Gerundet stuende bei 0,9496 die Grenze 0,950 da, obwohl die Spur darunter liegt. Hoechstens
    # eine Stelle unter der Grenze, auch wenn g nur um einen Rechenfehler darunter liegt
    gezeigt = min(math.floor(round(float(g) * 1000, 6)), math.ceil(round(schwelle * 1000, 6)) - 1)
    return {"urteil": "anders", "gleichlauf": gezeigt / 1000}


def blicke_ohne_tresor(freigabe: dict, tresor: Path) -> list[str]:
    """Namen der Regeln, fuer die die Freigabe-Liste eine Schlusspruefung belegt, die der Tresor aber nicht
    (mehr) kennt: Die Tresor-Datei fehlt oder ist unvollstaendig, zum Beispiel nach einem Umzug, bei dem nur
    die Liste mitkam. Die Sperre ueber den NAMEN traegt die Liste weiter. Die Spuren stehen aber nur im
    Tresor: Ohne sie laesst sich dieselbe Regel unter einem anderen Namen nicht erkennen.
    Geerbte Sperren (Eintrag 'wie') zaehlen nicht mit: Fuer sie gab es nie einen eigenen Blick."""
    bekannt = _erste_blicke(tresor)
    return [n for n, e in freigabe.get("regeln", {}).items()
            if isinstance(e.get("holdout"), dict) and not e["holdout"].get("wie") and n not in bekannt]


def holdout_sperren(freigabe: dict, tresor: Path | None = None, melde=print) -> tuple[dict, list[str]]:
    """Die Freigabe-Liste so, wie sie nach dem TRESOR gilt: Wer in der Schlusspruefung durchgefallen ist,
    zaehlt nicht als freigegeben, auch wenn die Liste das (noch) nicht weiss.

    Wozu: Die Schlusspruefung speichert in zwei Schritten, erst den Tresor, dann die Liste. Bricht sie
    dazwischen ab (Strom weg, Datei gesperrt), stuende eine durchgefallene Regel weiter als freigegeben
    in der Liste, und der Abendlauf wuerde sie handeln. Die Datei selbst bleibt unveraendert.
    Rueckgabe: (Liste, Namen der so gesperrten Regeln)."""
    tresor = tresor or ORDNER / TRESOR
    try:
        durchgefallen = {n for n, h in holdout_blicke(tresor).items() if not h["bestanden"]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as ex:
        melde(f"  HINWEIS: {Path(tresor).name} ist nicht lesbar ({type(ex).__name__}). Die Sperren aus der "
              "Schlusspruefung konnten nicht nachgesehen werden.")
        return freigabe, []
    gesperrt = [n for n, e in freigabe.get("regeln", {}).items() if e.get("freigegeben") and n in durchgefallen]
    if not gesperrt:
        return freigabe, []
    regeln = {n: ({**e, "freigegeben": False} if n in gesperrt else e) for n, e in freigabe["regeln"].items()}
    return {**freigabe, "regeln": regeln}, gesperrt


def veraltete_quellen(regel: Regel, heute=None) -> list[DatenStand]:
    """Die Zusatzquellen der Regel, deren Stand zu alt (oder unbekannt) ist. Leer = alles frisch genug."""
    return [q for q in getattr(regel, "staende", None) or [] if q.veraltet(heute)]


def veraltet_melden(regeln: list[Regel], heute=None) -> list[str]:
    """Je Regel mit zu alten Zusatzdaten ein Satz fuer die Ausgabe: was zu alt ist und wie man es erneuert."""
    zeilen = []
    for r in regeln:
        for q in veraltete_quellen(r, heute):
            zeilen.append(f"{r.name}: {q.text()}, erlaubt sind {q.max_alter_tage} Tage."
                          + (f" Erneuern: {q.erneuern}" if q.erneuern else ""))
    return zeilen


def letzter_kurs(daten: dict, name: str) -> pd.Timestamp | None:
    """Der letzte Tag, fuer den die Kurstabelle 'name' einen Schlusskurs hat. None = keine Kurstabelle
    (Zusatzdaten ohne Spalte Close haben ihren eigenen Stand, siehe DatenStand)."""
    tabelle = daten.get(name)
    if not isinstance(tabelle, pd.DataFrame) or "Close" not in tabelle.columns:
        return None
    tag = tabelle["Close"].last_valid_index()
    return None if tag is None else pd.Timestamp(tag)


def stehengebliebene_kurse(regel: Regel, heute: pd.Timestamp) -> list[str]:
    """Kurse, die die Regel nur LIEST (zum Beispiel der Dollar fuer ein Gold-Signal) und die nicht frisch
    sind. Je Kurs ein kurzer Text. Die gehandelten Maerkte selbst prueft stimmen_heute() je Markt. Zwei Faelle:
      - Der letzte Wert ist aelter als MAX_DATEN_ALTER_TAGE.
      - Am Ende der Tabelle fehlen Werte. So sieht es aus, wenn der Lader die Tabelle auf den Kalender des
        Marktes gebracht und eine Luecke nur ein paar Tage lang mit dem letzten bekannten Wert gefuellt hat
        (signale.lade_daten: hoechstens 3 Tage) und die Luecke laenger ist. Der letzte GEFUELLTE Tag sieht dann
        frisch aus, die Regel rechnet ihr Gewicht fuer heute aber aus "kein Wert" - und ein Signal, das Punkte
        zaehlt, macht daraus still "raus".
    Die Pruefung gilt je Datenpaket der Regel: Teilen sich mehrere Regeln ein Paket (die Gold-Signale), schweigen
    alle, auch die, die den stehengebliebenen Kurs gar nicht lesen. Lieber eine Stimme zu wenig."""
    texte = []
    for name, tabelle in regel.daten.items():
        tag = None if name in regel.maerkte else letzter_kurs(regel.daten, name)
        if tag is None:
            continue
        ende = pd.Timestamp(tabelle.index[-1])
        if tag < ende:
            texte.append(f"{name}: am Ende fehlen Kurse (letzter Wert {tag.date()}, Tabelle bis {ende.date()})")
        elif (heute - tag).days > MAX_DATEN_ALTER_TAGE:
            texte.append(f"{name}: letzter Wert {tag.date()}")
    return texte


def stimmen_heute(regeln: list[Regel], freigabe: dict, heute: pd.Timestamp | None = None) -> list[dict]:
    """Jede Regel rechnet ihr Gewicht fuer den letzten Tag. Freigegebene Regeln nutzen die Parameter
    aus der Pruefung, alle anderen ihre Standard-Parameter (nur zum Mitschreiben).
    Sind die ZUSATZDATEN einer Regel zu alt (siehe DatenStand), gibt sie heute keine Stimme ab: Gewicht
    None und ein Fehlertext, der mit VERALTET beginnt. Dasselbe gilt, wenn ein Kurs stehen geblieben ist,
    den die Regel nur liest (stehengebliebene_kurse).

    Eine Luecke (NaN) am Ende der Gewichte heisst wie im Backtest "keine neue Entscheidung, die letzte gilt
    weiter" (validierung.gewichte_fuellen) und NICHT "Daten veraltet". Ob die Daten frisch sind, entscheidet
    der letzte Tag, bis zu dem die Regel gerechnet hat und fuer den es einen Kurs des Marktes gibt. Dieser
    Tag steht auch als 'datum' in der Stimme."""
    heute = pd.Timestamp(heute or pd.Timestamp.today().normalize())
    eintraege = freigabe.get("regeln", {})
    stimmen = []
    for r in regeln:
        e = eintraege.get(r.name, {})
        geprueft = bool(e.get("freigegeben"))
        uebung = r.name in UEBUNGSREGELN and not geprueft
        frei = geprueft or uebung
        params = e.get("params") if geprueft and e.get("params") else r.standard
        zu_alt = veraltete_quellen(r, heute)
        if zu_alt:
            # Keine Stimme statt einer Stimme mit eingefrorenen Daten: Freigegeben heisst das "unklar"
            # (halten), im Schatten bleibt der Tag ohne Eintrag.
            gewichte, fehler = None, f"{VERALTET} ({'; '.join(q.text() for q in zu_alt)})"
        else:
            try:
                gewichte, fehler = r.strategie(r.daten, params), ""
                stehen = stehengebliebene_kurse(r, heute)
                if stehen:                           # keine Stimme statt einer Stimme mit eingefrorenen Kursen
                    gewichte, fehler = None, f"Daten veraltet ({'; '.join(stehen)})"
            except Exception as ex:                  # noqa: BLE001
                gewichte, fehler = None, f"{type(ex).__name__}: {ex}"
        for markt in r.maerkte:                      # Korb-Regel: eine Zeile je Markt
            # freigegeben = darf heute mitstimmen (geprueft ODER Uebung); geprueft = hat die Pruefung bestanden
            zeile = {"regel": r.name, "bereich": r.bereich, "ziel": markt, "mt5": MT5_SYMBOL.get(markt),
                     "freigegeben": frei, "geprueft": geprueft, "uebung": uebung, "handelbar": r.handelbar,
                     "params": params,
                     "gewicht": None, "anteil": None, "datum": None, "fehler": fehler}
            if gewichte is not None:
                try:
                    g = gewichte[markt].dropna()
                    if g.empty:
                        raise ValueError("die Regel hat fuer diesen Markt noch nie etwas entschieden")
                    stand = pd.Timestamp(gewichte.index[-1])         # bis hierhin hat die Regel gerechnet
                    kurs = letzter_kurs(r.daten, markt)
                    stand = stand if kurs is None else min(stand, kurs)
                    zeile["gewicht"], zeile["datum"] = float(g.iloc[-1]), stand
                    zeile["anteil"] = zeile["gewicht"] / r.voll      # 1.0 = dieser Markt ist ganz belegt
                    if (heute - stand).days > MAX_DATEN_ALTER_TAGE:
                        zeile["fehler"] = f"Daten veraltet (letzter Tag {stand.date()})"
                except Exception as ex:              # noqa: BLE001
                    zeile["fehler"] = f"{type(ex).__name__}: {ex}"
            stimmen.append(zeile)
    return stimmen


def _anteil(z: dict) -> float:
    """Wie stark die Stimme 'investiert' sagt: 1.0 = ganz. Bei Korb-Regeln Gewicht / Platz je Markt."""
    return z["anteil"] if z.get("anteil") is not None else z["gewicht"]


class Erwartet(dict):
    """MT5-Symbol -> Namen der Regeln, die abstimmen muessen (Ergebnis von erwartete_regeln).
    nur_uebung: die Namen darunter, die NUR Uebungsregel sind, also die Pruefung nicht bestanden haben."""
    nur_uebung: frozenset = frozenset()


def erwartete_regeln(freigabe: dict) -> Erwartet:
    """MT5-Symbol -> Namen der Regeln, die heute fuer dieses Symbol abstimmen MUESSEN: die
    freigegebenen, handelbaren Regeln aus der Freigabe-Liste und die Uebungsregeln.

    Wozu: Faellt abends eine Datenquelle aus, fehlen ihre Regeln einfach in der Liste der Stimmen.
    Ohne diesen Abgleich saehe das aus wie "keine freigegebene Regel", und eine offene Position wuerde
    verkauft. entscheiden() macht daraus "unklar": kein Kauf, kein Verkauf, der Stop bleibt.
    Unter dem Schluessel None stehen Uebungsregeln, deren Symbol unbekannt ist (kein Eintrag in der
    Liste): Fehlt so eine, ist vorsichtshalber jedes Symbol unklar."""
    eintraege = freigabe.get("regeln", {})
    erwartet = Erwartet()
    erwartet.nur_uebung = frozenset(n for n in UEBUNGSREGELN if not eintraege.get(n, {}).get("freigegeben"))
    for name, e in eintraege.items():
        if not (e.get("freigegeben") or name in UEBUNGSREGELN):
            continue
        if not e.get("handelbar", bool(e.get("mt5"))):       # z. B. Korb ohne genug MT5-Symbole
            continue
        for markt in e.get("maerkte") or [e.get("ziel")]:
            if markt in MT5_SYMBOL:
                erwartet.setdefault(MT5_SYMBOL[markt], []).append(name)
    for name in sorted(UEBUNGSREGELN - set(eintraege)):
        erwartet.setdefault(None, []).append(name)
    return erwartet


def entscheiden(stimmen: list[dict], symbole: list[str],
                erwartet: dict[str | None, list[str]] | None = None) -> dict[str, Entscheidung]:
    """Abstimmung je MT5-Symbol: Nur FREIGEGEBENE Regeln zaehlen. Investiert wird, wenn die MEHRHEIT
    von ihnen "investiert" sagt (eine Regel sagt das, wenn ihr Platz mindestens halb belegt ist).
    Gleichstand heisst nicht investiert. Ohne freigegebene Regel: nicht investiert (so hast du es gewaehlt).
    Korb-Regeln stimmen nur mit, wenn sie als Ganzes handelbar sind (siehe Regel.handelbar).
    Eine Uebungsregel entscheidet nur, solange es fuer das Symbol KEINE Regel gibt, die die Pruefung
    bestanden hat. Gibt es eine, schweigt die Uebungsregel: Sie darf eine bestandene Regel nie ueberstimmen.
    erwartet (aus erwartete_regeln): Fehlt eine Regel, die abstimmen muesste, ist das Symbol unklar."""
    ergebnis = {}
    geladen = {z["regel"] for z in stimmen}
    erwartet = erwartet or {}
    nur_uebung = getattr(erwartet, "nur_uebung", frozenset())
    for sym in symbole:
        frei = [z for z in stimmen if z["mt5"] == sym and z["freigegeben"] and z.get("handelbar", True)]
        fehlt = [n for n in erwartet.get(sym, []) + erwartet.get(None, []) if n not in geladen]
        bestanden = [z for z in frei if not z.get("uebung")]
        fehlt_bestanden = [n for n in fehlt if n not in nur_uebung]
        schweigt = ""
        if bestanden or fehlt_bestanden:             # es gibt eine bestandene Regel: Sie entscheidet allein
            stumm = [z["regel"] for z in frei if z.get("uebung")]
            schweigt = f" [Uebungsregel stimmt nicht mit: {', '.join(stumm)}]" if stumm else ""
            frei, fehlt = bestanden, fehlt_bestanden
        if fehlt:
            ergebnis[sym] = Entscheidung(sym, None, "Regel konnte nicht geladen werden: " + ", ".join(fehlt)
                                         + " (Internet oder Schluessel pruefen; gibt es die Regel mit Absicht "
                                         'nicht mehr: python regeln_pruefen.py --vergessen "Regelname")',
                                         [z["regel"] for z in frei])
            continue
        if not frei:
            ergebnis[sym] = Entscheidung(sym, False, "keine freigegebene Regel")
            continue
        kaputt = [z for z in frei if z["fehler"]]
        if kaputt:
            ergebnis[sym] = Entscheidung(sym, None, "Regel ohne aktuelle Daten: " + "; ".join(
                f"{z['regel']} ({z['fehler']})" for z in kaputt), [z["regel"] for z in frei])
            continue
        mittel = sum(_anteil(z) for z in frei) / len(frei)
        ja = sum(_anteil(z) >= 0.5 for z in frei)
        nur_spiel = all(z.get("uebung") for z in frei)           # dann hat KEINE von ihnen die Pruefung bestanden
        uebung = " [UEBUNG: " + ", ".join(z["regel"] for z in frei) + "]" if nur_spiel else schweigt
        art = "Uebungsregeln" if nur_spiel else "freigegebenen Regeln"
        # Mehrheit der Regeln, nicht Mittel der Gewichte: Sonst koennte EINE Regel mit vollem Gewicht
        # zwei Regeln ueberstimmen, die fast ganz draussen sind. Das Mittel steht nur zur Auskunft dabei.
        ergebnis[sym] = Entscheidung(sym, ja > len(frei) / 2, f"{ja} von {len(frei)} {art} "
                                     f"sagen investiert (Mittel {mittel:.2f}){uebung}", [z["regel"] for z in frei])
    return ergebnis


STIMMEN_SPALTEN = ["lauf", "regel", "bereich", "ziel", "mt5", "freigegeben", "gewicht", "datum", "fehler", "uebung"]
LAUF_FORMAT = "%Y-%m-%d %H:%M:%S"    # mit Sekunden: Zwei Laeufe in derselben Minute bleiben unterscheidbar
# Nur diese Schreibweisen gelten beim Lesen. So schreibt Argos, und so schreibt ein deutsches Excel beim Speichern.
DATUM_FORMATE = ("%Y-%m-%d", "%d.%m.%Y")
ZEIT_FORMATE = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M")


def nachtrag_datei(datei: Path) -> Path:
    """Die Ausweich-Datei neben einem Protokoll: regeln_stimmen.csv -> regeln_stimmen_nachtrag.csv."""
    return datei.with_name(f"{datei.stem}_nachtrag{datei.suffix}")


def protokoll_text(datei: Path) -> str:
    """Eine Protokoll-Datei als Text lesen, auch wenn ein anderes Programm (Excel) sie mit einem
    unsichtbaren Vorspann (BOM) oder als ANSI statt UTF-8 gespeichert hat. Die Kodierung ist nie ein
    Grund fuer einen Absturz."""
    roh = Path(datei).read_bytes()
    for kodierung in ("utf-8-sig", "cp1252"):
        try:
            return roh.decode(kodierung)
        except UnicodeDecodeError:
            continue
    return roh.decode("latin-1")


def protokoll_zeilen(datei: Path) -> tuple[list[str], list[list[str]], list[int]]:
    """Eine Protokoll-Datei lesen. Rueckgabe: Kopfzeile, die heilen Zeilen (alle Felder als Text) und die
    Nummern der kaputten Zeilen (andere Zahl von Feldern als die Kopfzeile; gezaehlt wie im Editor ab 1).

    Gelesen wird Zeile fuer Zeile: Bricht ein Lauf mitten im Schreiben ab, verdirbt die halbe Zeile nur
    sich selbst und nicht die ganze Datei. (stimmen_protokollieren schreibt jede Stimme in EINE Zeile.)"""
    import csv
    kopf, zeilen, kaputt = [], [], []
    for nummer, zeile in enumerate(protokoll_text(datei).split("\n"), start=1):
        zeile = zeile.rstrip("\r")
        if not zeile.strip():
            continue
        try:
            felder = next(csv.reader([zeile], delimiter=";"))
        except csv.Error:
            felder = []
        if not kopf:
            kopf = [f.strip() for f in felder]
        elif len(felder) == len(kopf):
            zeilen.append(felder)
        else:
            kaputt.append(nummer)
    return kopf, zeilen, kaputt


def protokoll_zeit(spalte: pd.Series, formate: tuple[str, ...] = DATUM_FORMATE) -> tuple[pd.Series, pd.Series]:
    """Text -> Zeitpunkt, nur nach den festen Formaten. Nie raten: Was zu keinem passt, bleibt leer (NaT).
    Ohne festes Format raet pandas aus der ersten Zeile, und '01.09.2026' wird still zum 9. Januar.
    Rueckgabe: (Zeitpunkte, Marke 'stand im deutschen Format TT.MM.JJJJ')."""
    text = spalte.fillna("").astype(str).str.strip()
    zeit = pd.Series(pd.NaT, index=spalte.index, dtype="datetime64[ns]")
    deutsch = pd.Series(False, index=spalte.index)
    for f in formate:
        offen = zeit.isna() & (text != "")
        if not offen.any():
            break
        gelesen = pd.to_datetime(text[offen], format=f, errors="coerce")
        zeit[offen] = gelesen
        if f.startswith("%d."):
            deutsch[gelesen.dropna().index] = True
    return zeit, deutsch


def protokoll_zahl(spalte: pd.Series) -> pd.Series:
    """Text -> Zahl. Punkt oder Komma als Dezimalzeichen (0.5 und 0,5). Stehen beide da, ist das letzte
    das Dezimalzeichen (10.012,37 und 10,012.37). Alles andere bleibt leer (NaN) und wird nicht geraten."""
    text = spalte.fillna("").astype(str).str.strip()

    def eine(t: str) -> str:
        if "," in t and "." in t:
            tausender = "." if t.rfind(",") > t.rfind(".") else ","
            t = t.replace(tausender, "")
        return t.replace(",", ".")

    return pd.to_numeric(text.map(eine), errors="coerce")


def protokoll_anhaengen(datei: Path, zeilen: list[list], kopf: list[str]) -> None:
    """Zeilen an eine Protokoll-Datei haengen, in EINEM Schreibvorgang. Eine neue Datei bekommt die Kopfzeile.
    Hoert die Datei nicht mit einem Zeilenende auf (ein frueherer Lauf brach mitten in einer Zeile ab),
    kommt zuerst eines: Sonst klebt die erste neue Zeile an der halben, und beide sind verloren."""
    import csv
    import io
    puffer = io.StringIO(newline="")
    schreiber = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    if not datei.exists() or datei.stat().st_size == 0:
        schreiber.writerow(kopf)
    else:
        with datei.open("rb") as f:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                puffer.write("\r\n")
    schreiber.writerows(zeilen)
    with datei.open("ab") as f:
        f.write(puffer.getvalue().encode("utf-8"))


def _spalte_uebung_ergaenzen(datei: Path) -> None:
    """Eine aeltere Datei ohne die Spalte 'uebung' einmal ergaenzen (alte Zeilen: uebung leer)."""
    import csv
    import io
    if not datei.exists() or datei.stat().st_size == 0:
        return
    with datei.open("rb") as f:
        erste = f.readline().decode("utf-8-sig", errors="replace")
    if "uebung" in [feld.strip() for feld in next(csv.reader([erste.strip()], delimiter=";"), [])]:
        return
    alt = list(csv.reader(io.StringIO(protokoll_text(datei), newline=""), delimiter=";"))
    if not alt or "regel" not in alt[0]:             # keine Stimmen-Datei von Argos: lieber nichts umbauen
        return
    puffer = io.StringIO(newline="")
    csv.writer(puffer, delimiter=";").writerows([alt[0] + ["uebung"]] + [z + [""] for z in alt[1:] if z])
    zwischen = datei.with_name(datei.name + ".neu")
    zwischen.write_bytes(puffer.getvalue().encode("utf-8"))
    os.replace(zwischen, datei)


def stimmen_protokollieren(stimmen: list[dict], datei: Path) -> Path:
    """Alle Stimmen (auch die nicht freigegebenen) mitschreiben: so siehst du spaeter, ob eine
    Regel im Schatten gut gelegen haette.

    Spalte 'freigegeben': 1 nur, wenn die Regel die Pruefung BESTANDEN hat. Eine Uebungsregel handelt
    zwar mit Spielgeld, hat aber nicht bestanden: Sie steht mit freigegeben = 0 und uebung = 1 da.
    Eine aeltere Datei ohne die Spalte 'uebung' wird einmal ergaenzt (alte Zeilen: uebung leer).

    Laesst sich die Datei nicht schreiben (z. B. gerade in Excel offen), gehen die Stimmen des Abends
    nicht verloren: Sie kommen in die Nachbardatei ..._nachtrag.csv und werden beim naechsten Lauf, der
    wieder schreiben kann, VOR den neuen Stimmen einsortiert. Die Auswertung liest beide Dateien.
    Rueckgabe: die Datei, in die geschrieben wurde."""
    lauf = pd.Timestamp.now().strftime(LAUF_FORMAT)
    zeilen = []
    for z in stimmen:
        uebung = bool(z.get("uebung"))
        geprueft = bool(z.get("geprueft", z["freigegeben"] and not uebung))
        zeilen.append([lauf, z["regel"], z["bereich"], z["ziel"], z["mt5"] or "", int(geprueft),
                       "" if z["gewicht"] is None else z["gewicht"],
                       "" if z["datum"] is None else f"{z['datum']:%Y-%m-%d}",
                       " ".join(str(z["fehler"] or "").split()),     # immer EINE Zeile je Stimme
                       int(uebung)])
    nachtrag = nachtrag_datei(datei)
    try:
        _spalte_uebung_ergaenzen(datei)
        if nachtrag.exists():
            _, wartend, _ = protokoll_zeilen(nachtrag)
            protokoll_anhaengen(datei, wartend, STIMMEN_SPALTEN)
            nachtrag.unlink()
        protokoll_anhaengen(datei, zeilen, STIMMEN_SPALTEN)
        return datei
    except OSError:
        protokoll_anhaengen(nachtrag, zeilen, STIMMEN_SPALTEN)
        return nachtrag
