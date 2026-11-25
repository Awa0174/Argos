"""
Risiko-Diagnose: Wo bleibt der Ertrag, wenn die SMA-200-Regel durch die Risiko-Schicht laeuft?

Im Validierungsbericht bringt die einfache SMA-200-Regel einige Prozent pro Jahr, dieselbe Regel mit
Risiko-Schicht aber fast nichts. Dieses Programm misst, woran das liegt. Es aendert nichts an der
Risiko-Schicht, es schaut nur zu:

  1  Der Vergleich: einfache Regel gegen Risiko-Schicht (gleiche Daten, gleicher Zeitraum)
  2  Die Regel sagt "kaufen", aber es gibt keine Position: wie oft und warum?
  3  EINEN Baustein abschalten, alle anderen bleiben an: was kostet dieser eine Baustein?
  4  Gegenprobe: alle Bausteine aus. Dann muss ungefaehr die einfache Regel herauskommen.
  5  Jahr fuer Jahr
  6  Wie gross eine Position wird (Rechenbeispiel)
  7  Kurz gesagt, und was man daraus NICHT lesen darf
  8  Die Notbremse: eine geaenderte Fassung der Risiko-Schicht (fester Stop, kurze Sperre), gemessen an
     drei Grenzen, die vorher im Hypothesen-Buch standen

Start:
  python risiko_diagnose.py           echte Kurse von Yahoo (nur Entwicklungs-Zeitraum, der Holdout bleibt zu)
  python risiko_diagnose.py --demo    ohne Internet, kuenstliche Kurse (nur zum Ausprobieren)

Am Ende steht alles auch in risiko_diagnose_bericht.txt.

WICHTIG: Das ist eine Erklaerung, keine Empfehlung. Einen Schutz abzuschalten, nur weil er im Rueckblick
Ertrag gekostet hat, waere genau der Fehler, vor dem die fuenf Pruefungen schuetzen sollen.
Abschnitt 8 aendert nichts an der Risiko-Schicht. Er misst nur. Eingeschaltet wird die Notbremse von Hand
(siehe ANLEITUNG_RISIKO.md), und erst nach Awas ausdruecklichem Ja.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

import pandas as pd

import backtest_mit_risiko as b
import validierung as v
from risiko import NOTBREMSE, RisikoEinstellungen, RisikoManager, atr, lade_termine

ORDNER = Path(__file__).parent
WERTE = list(b.WERTE)
START = "2005-01-01"
SMA_TAGE = 200
KOSTEN = v.KostenModell()        # dieselben Kosten wie in validierung_starten.py
HOLDOUT_ANTEIL = 0.2             # die letzten 20 % der Zeit bleiben zu, wie ueberall im Projekt
AUS = 1e9                        # "praktisch unendlich": schaltet eine Grenze ab, ohne risiko.py anzufassen

GEGENPROBE_GRENZE = 0.005        # so weit (0,5 Prozentpunkte CAGR) darf die Gegenprobe von der einfachen Regel weg sein

EINFACH = "Einfache Regel SMA 200"
WIE_SIE_IST = "Risiko-Schicht wie sie ist"
GEGENPROBE = "alle Bausteine aus (Gegenprobe)"
NOTBREMSE_NAME = "Notbremse (fester Stop, kurze Sperre)"
NOTBREMSE_OHNE_NACHTRAG = "Notbremse ohne Nachtrag (nur zum Vergleich)"

# Die drei Grenzen aus HYPOTHESEN.md, Eintrag "Risiko-Schicht: Notbremse". Sie standen dort, BEVOR die
# Notbremse zum ersten Mal mit echten Kursen gerechnet wurde. Verglichen wird immer mit der einfachen Regel.
# Hier nichts aendern: Wer eine Grenze nach der Messung verschiebt, hat keine Grenze mehr.
NOTBREMSE_MIN_INVESTIERT = 0.80      # mindestens 80 % so stark investiert wie die einfache Regel
NOTBREMSE_MAX_DD_SCHLECHTER = 0.03   # groesster Rueckgang hoechstens 3 Prozentpunkte schlechter
NOTBREMSE_MAX_CAGR_DARUNTER = 0.02   # Ertrag pro Jahr hoechstens 2 Prozentpunkte darunter


@dataclass(frozen=True)
class Variante:
    name: str
    einstellungen: dict = field(default_factory=dict)   # geaenderte Werte in RisikoEinstellungen
    schalter: dict = field(default_factory=dict)        # geaenderte Schalter in backtest()
    ohne_termine: bool = False
    feste_groesse: float | None = None                  # Anteil am Konto je Kauf statt der Risiko-Formel


class FesteGroesse(RisikoManager):
    """Wie der RisikoManager, nur die Groessen-Formel ist ersetzt: Jeder Kauf ist ein fester Anteil am
    Konto statt "so gross, dass der Stop 1 % kostet". Die halbe Groesse in der Verlustphase bleibt.

    Fund der zweiten Gegenpruefung (20.11.2026): Vorher wurde die feste Groesse ueber die Einstellungen
    nachgebaut (Risiko 100 %, Obergrenze 1/Anzahl). Die Verlustphase halbiert aber nur das Risiko-Geld,
    nicht die Obergrenze. Die Zeile hat deshalb zwei Bausteine auf einmal abgeschaltet."""

    def __init__(self, anteil: float, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.anteil = anteil

    def positionsgroesse(self, kontostand: float, einstieg: float, stop: float) -> float:
        if abs(einstieg - stop) <= 0:
            return 0.0
        anteil = self.anteil / 2 if self.drawdown >= self.e.dd_warnung else self.anteil
        return self._runden(kontostand * anteil / einstieg)


@dataclass
class Lauf:
    name: str
    renditen: pd.Series          # Tagesrendite des Kontos
    investiert: pd.Series        # Anteil des Kontos in Positionen, je Tag
    statistik: dict              # aus backtest(): trades, stops, signal_tage, ohne_position, ...
    protokoll: list[str]


def bausteine(anzahl_werte: int) -> list[Variante]:
    """Je Zeile EIN abgeschalteter Baustein, in der Reihenfolge, in der ein Trade sie durchlaeuft."""
    e = RisikoEinstellungen()
    return [
        Variante("ohne Sperre nach einem Stop", schalter={"wiedereinstieg_sperre": False}),
        Variante("Stop wird nicht nachgezogen", schalter={"stop_nachziehen": False}),
        Variante("ganz ohne Stops", schalter={"stops_aktiv": False}),
        Variante(f"Groesse fest 1/{anzahl_werte} statt {e.risiko_pro_trade:.0%} Risiko",
                 feste_groesse=1.0 / anzahl_werte),
        Variante("ohne Budgets (Markt, Risiko, Klumpen)",
                 {"max_exposure_markt": AUS, "max_exposure_strategie": AUS, "max_offenes_risiko": AUS,
                  "max_klumpenrisiko": AUS}),
        Variante(f"ohne halbe Groesse ab {e.dd_warnung:.0%} Verlust", {"dd_warnung": AUS}),
        Variante(f"ohne Sperre ab {e.dd_sperre:.0%} Verlust", {"dd_sperre": AUS}),
        Variante("ohne Pause nach Tagesverlust", {"max_tagesverlust": AUS}),
        Variante("ohne Limit beim Kauf", {"max_slippage": AUS}),
        Variante("ohne Termin-Sperre", ohne_termine=True),
        Variante("auch Bruchteile von Stuecken", {"ganze_stuecke": False}),
    ]


def alles_aus(anzahl_werte: int) -> Variante:
    """Alle Bausteine gleichzeitig aus. Uebrig bleibt nur: kein Hebel (hoechstens 100 % investiert)."""
    einstellungen, schalter = {"max_spread": AUS, "max_kurssprung": AUS}, {}
    for baustein in bausteine(anzahl_werte):
        einstellungen.update(baustein.einstellungen)
        schalter.update(baustein.schalter)
    return Variante(GEGENPROBE, einstellungen, schalter, ohne_termine=True, feste_groesse=1.0 / anzahl_werte)


def notbremse(nachtrag: bool = True) -> Variante:
    """Die Fassung aus dem Hypothesen-Buch: Stop nicht nachziehen, nach einem Stop 14 Handelstage Pause,
    und (Nachtrag vor der ersten Messung) die Budgets zaehlen als Stop-Risiko nur den Einsatz.
    nachtrag=False: die Fassung, wie sie zuerst aufgeschrieben war. Sie wird nur zum Vergleich gerechnet
    und entscheidet nichts."""
    if nachtrag:
        return Variante(NOTBREMSE_NAME, dict(NOTBREMSE))
    return Variante(NOTBREMSE_OHNE_NACHTRAG, dict(NOTBREMSE, stop_risiko_ab_kauf=False))


def notbremse_urteil(einfach, bremse) -> dict:
    """Die Notbremse gegen die drei Grenzen aus dem Hypothesen-Buch. einfach, bremse: Zeilen der Tabelle
    (CAGR, MaxDD, investiert). Trifft auch nur eine Grenze nicht zu, ist die Notbremse widerlegt.
    Fehlt eine Zahl (NaN), gilt die Grenze als verletzt: lieber zu streng als zu freundlich."""
    winzig = 1e-12                                       # nur gegen Rundungsreste beim Rechnen mit Kommazahlen
    anteil = bremse["investiert"] / einfach["investiert"] if einfach["investiert"] > 0 else float("nan")
    tiefer = einfach["MaxDD"] - bremse["MaxDD"]          # MaxDD ist negativ. Plus heisst: Die Notbremse fiel tiefer
    darunter = einfach["CAGR"] - bremse["CAGR"]
    punkte = [
        {"name": f"Mindestens {NOTBREMSE_MIN_INVESTIERT:.0%} so stark investiert wie die einfache Regel",
         "bremse": bremse["investiert"], "einfach": einfach["investiert"], "wert": anteil,
         "eingehalten": bool(anteil >= NOTBREMSE_MIN_INVESTIERT - winzig)},
        {"name": f"Groesster Rueckgang hoechstens {NOTBREMSE_MAX_DD_SCHLECHTER * 100:.2f} Prozentpunkte schlechter",
         "bremse": bremse["MaxDD"], "einfach": einfach["MaxDD"], "wert": tiefer,
         "eingehalten": bool(tiefer <= NOTBREMSE_MAX_DD_SCHLECHTER + winzig)},
        {"name": f"Ertrag pro Jahr hoechstens {NOTBREMSE_MAX_CAGR_DARUNTER * 100:.2f} Prozentpunkte darunter",
         "bremse": bremse["CAGR"], "einfach": einfach["CAGR"], "wert": darunter,
         "eingehalten": bool(darunter <= NOTBREMSE_MAX_CAGR_DARUNTER + winzig)},
    ]
    return {"punkte": punkte, "widerlegt": not all(x["eingehalten"] for x in punkte)}


def laufe(daten: dict[str, pd.DataFrame], variante: Variante | None = None, termine=(),
          sma_tage: int = SMA_TAGE) -> Lauf:
    """Ein Backtest durch die Risiko-Schicht. Ohne Variante: genau so, wie sie eingestellt ist
    (dasselbe wie mit_risiko() in validierung_starten.py)."""
    variante = variante or Variante(WIE_SIE_IST)
    einstellungen = replace(RisikoEinstellungen(), **variante.einstellungen)
    termine = [] if variante.ohne_termine else list(termine)
    if variante.feste_groesse is None:
        risiko = RisikoManager(einstellungen, termine=termine)
    else:
        risiko = FesteGroesse(variante.feste_groesse, einstellungen, termine=termine)
    df = b.backtest(daten, risiko, sma_tage=sma_tage, kosten=KOSTEN.satz(), gebuehr_fix=KOSTEN.gebuehr_fix,
                    **variante.schalter)
    start = df.index[sma_tage]                           # vorher gibt es noch keinen SMA, also kein Signal
    return Lauf(variante.name, df["konto"].pct_change().fillna(0.0).loc[start:], df["investiert"].loc[start:],
                dict(df.attrs), list(risiko.protokoll))


def einfache_regel(daten: dict[str, pd.DataFrame], sma_tage: int = SMA_TAGE) -> Lauf:
    """Die Regel ohne Risiko-Schicht: ueber dem SMA investiert, das Konto gleichmaessig verteilt."""
    sim = v.simuliere(daten, v.sma_strategie(daten, {"sma": sma_tage}), KOSTEN, korb_umschichten=False)
    start = sim.renditen.index[sma_tage]
    return Lauf(EINFACH, sim.renditen.loc[start:], sim.gewichte.sum(axis=1).loc[start:],
                {"trades": sim.trades}, [])


def _zeile(lauf: Lauf) -> dict:
    k = v.kennzahlen(lauf.renditen)
    return {"CAGR": k["CAGR"], "Vola": k["Vola"], "Sharpe": k["Sharpe"], "MaxDD": k["MaxDD"],
            "investiert": float(lauf.investiert.mean()), "Trades": lauf.statistik.get("trades"),
            "Stops": lauf.statistik.get("stops"), "gesperrt": lauf.statistik.get("dd_sperre_tage")}


def gruende(statistik: dict) -> pd.Series:
    """Alle Wert-Tage mit Kaufsignal, aufgeteilt: mit Position oder ohne (und dann: warum)."""
    ohne = dict(sorted(statistik["ohne_position"].items(), key=lambda kv: -kv[1]))
    return pd.Series({"mit Position": statistik["signal_tage"] - sum(ohne.values()), **ohne}, dtype=float)


def je_jahr(einfach: Lauf, risiko: Lauf, name: str = WIE_SIE_IST) -> pd.DataFrame:
    """Ertrag je Jahr: einfache Regel gegen einen Lauf durch die Risiko-Schicht (Spalte 'name')."""
    jahr = lambda s: s.index.year                                              # noqa: E731
    stops = pd.Series([int(z[:4]) for z in risiko.protokoll if "Stop bei" in z], dtype=int).value_counts()
    t = pd.DataFrame({
        EINFACH: (1 + einfach.renditen).groupby(jahr(einfach.renditen)).prod() - 1,
        name: (1 + risiko.renditen).groupby(jahr(risiko.renditen)).prod() - 1,
        "investiert": risiko.investiert.groupby(jahr(risiko.investiert)).mean(),
    })
    t["Stops"] = stops.reindex(t.index).fillna(0).astype(int)
    return t


def rechenbeispiel(daten: dict[str, pd.DataFrame], e: RisikoEinstellungen | None = None) -> pd.DataFrame:
    """Typische Positionsgroesse je Wert (Median ueber den Zeitraum), Schritt fuer Schritt."""
    e = e or RisikoEinstellungen()
    zeilen = {}
    for t, d in daten.items():
        abstand = (e.stop_atr_faktor * atr(d["High"], d["Low"], d["Close"], e.atr_tage) / d["Close"]).dropna()
        roh = e.risiko_pro_trade / abstand               # so viel vom Konto, dass der Stop genau 1 % kostet
        zeilen[t] = {"Stop-Abstand": abstand.median(), "ergibt Position": roh.median(),
                     "nach Obergrenze": roh.clip(upper=e.max_positionswert).median()}
    return pd.DataFrame(zeilen).T


def eingriffe(protokoll: list[str]) -> dict[str, int]:
    """Wie oft hat welcher Baustein eingegriffen? (aus dem Protokoll der Risiko-Schicht gezaehlt)"""
    stichworte = {"Stop bei": "Stop ausgeloest", "Exposure-Budget": "Budget gekuerzt (Konto/Markt/Strategie)",
                  "Gesamtrisiko": "Risiko-Budget gekuerzt", "Klumpenrisiko": "Klumpen-Budget gekuerzt",
                  "halbe Groesse": "halbe Groesse (Verlustphase)", "Slippage-Schutz": "Limit nicht erreicht",
                  "Tagesverlust": "Pause nach Tagesverlust", "neue Trades gesperrt": "Drawdown-Sperre",
                  "Event-Sperre": "Termin-Sperre", "NOTAUS": "Notaus", "KAUFSPERRE": "Kaufsperre"}
    zaehler: dict[str, int] = {}
    for zeile in protokoll:
        for wort, name in stichworte.items():
            if wort in zeile:
                zaehler[name] = zaehler.get(name, 0) + 1
    return dict(sorted(zaehler.items(), key=lambda kv: -kv[1]))


def diagnose(daten: dict[str, pd.DataFrame], termine=(), sma_tage: int = SMA_TAGE, melde=None) -> dict:
    """Rechnet alles. daten: NUR der Entwicklungs-Zeitraum (den Holdout vorher abschneiden!)."""
    melde = melde or (lambda text: None)
    index = next(iter(daten.values())).index
    termine = [t for t in termine if index[0].date() <= t[0] <= index[-1].date()]
    varianten = [x for x in bausteine(len(daten)) if termine or not x.ohne_termine]

    alle = len(varianten) + 5
    melde(f"rechne 1 von {alle}: {EINFACH}")
    einfach = einfache_regel(daten, sma_tage)
    melde(f"rechne 2 von {alle}: {WIE_SIE_IST}")
    ist = laufe(daten, None, termine, sma_tage)
    laeufe = []
    for nr, variante in enumerate(varianten + [alles_aus(len(daten)), notbremse(), notbremse(nachtrag=False)],
                                  start=3):
        melde(f"rechne {nr} von {alle}: {variante.name}")
        laeufe.append(laufe(daten, variante, termine, sma_tage))
    bremse, ohne_nachtrag = laeufe[-2], laeufe[-1]

    tabelle = pd.DataFrame({x.name: _zeile(x) for x in [einfach, ist] + laeufe}).T
    tabelle["Unterschied"] = tabelle["CAGR"] - tabelle.loc[WIE_SIE_IST, "CAGR"]
    s, sb = ist.statistik, bremse.statistik
    return {
        "notbremse": {
            # Fassungen der Risiko-Schicht, die an diesen Daten gemessen wurden: wie sie ist, je eine
            # Zeile in Abschnitt 3, die Gegenprobe und die beiden Zeilen der Notbremse
            "fassungen": len(varianten) + 4,
            "urteil": notbremse_urteil(tabelle.loc[EINFACH], tabelle.loc[NOTBREMSE_NAME]),
            "urteil_ohne_nachtrag": notbremse_urteil(tabelle.loc[EINFACH], tabelle.loc[NOTBREMSE_OHNE_NACHTRAG]),
            "gruende_ohne_nachtrag": gruende(ohne_nachtrag.statistik),
            "gruende": gruende(sb), "signal_tage": sb["signal_tage"], "kaeufe": len(sb["einstiege"]),
            "stops": sb["stops"], "dd_sperre_tage": sb["dd_sperre_tage"],
            "haltedauer_mittel": float(pd.Series(sb["haltedauer"], dtype=float).mean()),
            "haltedauer_median": float(pd.Series(sb["haltedauer"], dtype=float).median()),
            "jahre": je_jahr(einfach, bremse, NOTBREMSE_NAME),
        },
        "tabelle": tabelle, "bausteine": [x.name for x in varianten], "termine_im_zeitraum": len(termine),
        "von": einfach.renditen.index[0], "bis": einfach.renditen.index[-1],
        "gruende": gruende(s), "signal_tage": s["signal_tage"], "eingriffe": eingriffe(ist.protokoll),
        "kaeufe": len(s["einstiege"]), "stops": s["stops"], "dd_sperre_tage": s["dd_sperre_tage"],
        "einstieg_mittel": float(pd.Series(s["einstiege"], dtype=float).mean()),
        "haltedauer_mittel": float(pd.Series(s["haltedauer"], dtype=float).mean()),
        "haltedauer_median": float(pd.Series(s["haltedauer"], dtype=float).median()),
        "jahre": je_jahr(einfach, ist), "rechnung": rechenbeispiel(daten),
    }


# ---------------------------------------------------------------------------
# Bericht
# ---------------------------------------------------------------------------
def _p(x, stellen: int = 1) -> str:
    return "     -" if x is None or pd.isna(x) else f"{x:.{stellen}%}"


def _tabelle_text(t: pd.DataFrame, mit_unterschied: bool) -> list[str]:
    breite = max(len(n) for n in t.index) + 2
    ganz = lambda x: "-" if pd.isna(x) else int(x)                             # noqa: E731
    kopf = f"{'':<{breite}}{'CAGR':>8}{'Vola':>8}{'Sharpe':>8}{'MaxDD':>9}{'investiert':>12}{'Trades':>8}{'Stops':>7}"
    zeilen = [kopf + (f"{'gesperrt':>10}{'Unterschied':>13}" if mit_unterschied else "")]
    for name, z in t.iterrows():
        text = (f"{name:<{breite}}{_p(z['CAGR'], 2):>8}{_p(z['Vola'], 2):>8}{z['Sharpe']:>8.2f}{_p(z['MaxDD'], 2):>9}"
                f"{_p(z['investiert'], 0):>12}{ganz(z['Trades']):>8}{ganz(z['Stops']):>7}")
        if mit_unterschied:
            text += f"{ganz(z['gesperrt']):>10}{z['Unterschied'] * 100:>+10.2f} PP"
        zeilen.append(text)
    return zeilen


def bericht(e: dict, quelle: str, holdout_start=None) -> list[str]:
    t, linie = e["tabelle"], "=" * 100
    ist, einfach, gegen = t.loc[WIE_SIE_IST], t.loc[EINFACH], t.loc[GEGENPROBE]
    aus = [linie, "Risiko-Diagnose: Wo bleibt der Ertrag, wenn die SMA-200-Regel durch die Risiko-Schicht laeuft?",
           linie, f"Daten: {quelle}, ausgewertet vom {e['von'].date()} bis {e['bis'].date()}."]
    if holdout_start is not None:
        aus.append(f"Der Holdout (alles ab {holdout_start.date()}) bleibt zu. Dieses Programm fasst ihn nicht an.")
    if "KUENSTLICH" in quelle:
        aus.append("ACHTUNG: kuenstliche Kurse. Die Zahlen zeigen nur, dass das Programm laeuft. "
                   "Ueber echte Maerkte sagen sie nichts.")

    aus += ["", "1  Der Vergleich",
            "   CAGR = Wachstum pro Jahr, Vola = Schwankung pro Jahr, Sharpe = Ertrag geteilt durch Schwankung,",
            "   MaxDD = groesster Rueckgang vom Hoch, investiert = Anteil des Kontos, der im Mittel in",
            "   Positionen steckte (der Rest lag als Bargeld herum).", ""]
    aus += _tabelle_text(t.loc[[EINFACH, WIE_SIE_IST]], False)

    g = e["gruende"]
    aus += ["", '2  Die Regel sagt "kaufen", aber es gibt keine Position: wie oft und warum?',
            f"   Gezaehlt wird jeder Wert an jedem Tag einzeln. Es gab {e['signal_tage']} solche Wert-Tage "
            "mit Kaufsignal.", ""]
    for name, anzahl in g.items():
        aus.append(f"   {name:<46}{int(anzahl):>7}   {_p(anzahl / max(e['signal_tage'], 1), 0):>5}")
    aus += ["", f"   Kaeufe: {e['kaeufe']}, davon endeten {e['stops']} am Stop (der Rest am Verkaufssignal der Regel",
            "   oder ist am Ende noch offen).",
            f"   Eine Position wurde im Mittel {e['haltedauer_mittel']:.0f} Handelstage gehalten "
            f"(die Haelfte hoechstens {e['haltedauer_median']:.0f} Tage).",
            f"   Ein Kauf war im Mittel {_p(e['einstieg_mittel'], 0)} des Kontos gross.",
            f"   Tage mit Drawdown-Sperre (ab da kauft die Risiko-Schicht gar nicht mehr): {e['dd_sperre_tage']}."]
    if e["eingriffe"]:
        aus += ["", "   Wie oft welcher Baustein eingegriffen hat:"]
        aus += [f"   {name:<46}{anzahl:>7}" for name, anzahl in e["eingriffe"].items()]
        aus += ["   (Gezaehlt sind Zeilen im Protokoll: bei der halben Groesse jede Order, bei der Drawdown-Sperre nur",
                "   der Tag, an dem sie ausloest. Die Zahlen lassen sich deshalb nicht miteinander vergleichen.)"]

    aus += ["", "3  Einen Baustein abschalten, alle anderen bleiben an",
            "   Jede Zeile zeigt die Regel OHNE diesen einen Baustein. Unterschied = CAGR dieser Zeile minus CAGR",
            '   der Zeile "wie sie ist", in Prozentpunkten (PP). Plus heisst: Dieser Baustein hat Ertrag gekostet.',
            "   gesperrt = Tage mit Drawdown-Sperre. Die Sperre geht im Backtest nie wieder auf (im echten Betrieb",
            "   hebst du sie von Hand auf). Steht dort eine grosse Zahl, hat ab da nur noch die Sperre gewirkt,",
            "   und die Zeile sagt wenig ueber den abgeschalteten Baustein.", ""]
    aus += _tabelle_text(t.loc[[WIE_SIE_IST] + e["bausteine"]], True)
    if not e["termine_im_zeitraum"]:
        aus.append("   (Termin-Sperre: Im Zeitraum liegt kein Termin aus termine.csv. "
                   "Der Baustein hat hier nichts getan.)")

    abstand = abs(gegen["CAGR"] - einfach["CAGR"])
    aus += ["", "4  Gegenprobe: alle Bausteine aus",
            "   Sind alle Bausteine aus, muss ungefaehr die einfache Regel herauskommen. Dann stimmt das Geruest",
            "   (Signal, Ausfuehrung, Kosten). Ob jeder einzelne Baustein richtig rechnet, pruefen die Tests in",
            "   test_risiko.py, nicht diese Gegenprobe.", ""]
    aus += _tabelle_text(t.loc[[EINFACH, GEGENPROBE]], False)
    aus.append(f"   Abstand: {abstand * 100:.2f} Prozentpunkte CAGR, erlaubt sind {GEGENPROBE_GRENZE * 100:.2f}. "
               + ("Gegenprobe bestanden." if abstand <= GEGENPROBE_GRENZE else "Gegenprobe NICHT bestanden."))
    aus.append("   Beide Rechnungen halten Stuecke bis zum Ausstiegssignal. Rundung auf ganze Stuecke und")
    aus.append("   die Verteilung des verfuegbaren Geldes bei gleichzeitigen Kaeufen koennen zu Abweichungen fuehren.")
    if abstand > GEGENPROBE_GRENZE:
        aus += ["   Lies Abschnitt 3 deshalb mit Vorsicht: Ein Unterschied, der kleiner ist als dieser Abstand,",
                "   sagt nichts. Der grosse Abstand kann vom Laufenlassen kommen oder von einem Fehler im Geruest.",
                "   Das laesst sich aus dieser Zahl allein nicht trennen."]

    aus += ["", "5  Jahr fuer Jahr (Ertrag im Jahr; investiert und Stops gehoeren zur Risiko-Schicht)", ""]
    j = e["jahre"]
    aus.append(f"   {'Jahr':<6}{'Einfache Regel':>16}{'Risiko-Schicht':>16}{'investiert':>12}{'Stops':>7}")
    for jahr, z in j.iterrows():
        aus.append(f"   {jahr:<6}{_p(z[EINFACH]):>16}{_p(z[WIE_SIE_IST]):>16}{_p(z['investiert'], 0):>12}"
                   f"{int(z['Stops']):>7}")

    r, ein = e["rechnung"], RisikoEinstellungen()
    aus += ["", "6  Wie gross eine Position wird (typische Werte im Zeitraum)",
            f"   Der Stop liegt {ein.stop_atr_faktor:g} ATR unter dem Kurs (ATR = uebliche Tagesschwankung). "
            f"Die Groesse wird so gewaehlt,",
            f"   dass ein Stop-Treffer {ein.risiko_pro_trade:.0%} des Kontos kostet, hoechstens aber "
            f"{ein.max_positionswert:.0%} des Kontos je Wert.", "",
            f"   {'Wert':<6}{'Stop-Abstand':>14}{'ergibt Position':>18}{'nach Obergrenze':>18}"]
    for wert, z in r.iterrows():
        aus.append(f"   {wert:<6}{_p(z['Stop-Abstand']):>14}{_p(z['ergibt Position'], 0):>18}"
                   f"{_p(z['nach Obergrenze'], 0):>18}")
    aus.append("   Der Stop wird jeden Abend nachgezogen. Faellt der Kurs irgendwann um den Stop-Abstand unter den")
    aus.append("   letzten Schlusskurs, ist die Position weg, auch mitten im Aufwaertstrend.")
    halbiert = e["eingriffe"].get("halbe Groesse (Verlustphase)", 0)
    if halbiert:
        aus.append(f"   Steht das Konto {ein.dd_warnung:.0%} oder mehr unter seinem Hoch, wird die Groesse halbiert. "
                   f"Das traf {halbiert} Orders")
        aus.append(f"   (bei {e['kaeufe']} Kaeufen). Deshalb kann der mittlere Kauf in Abschnitt 2 kleiner sein "
                   "als hier.")

    b_t = t.loc[e["bausteine"]]
    groesster = b_t["Unterschied"].abs().idxmax()
    haupt = g.drop("mit Position")
    aus += ["", "7  Kurz gesagt",
            f"   Die Risiko-Schicht hatte im Mittel {_p(ist['investiert'], 0)} des Kontos investiert, "
            f"die einfache Regel {_p(einfach['investiert'], 0)}."]
    if len(haupt) and haupt.iloc[0] > 0:
        aus.append('   Haeufigster Grund fuer "Signal an, aber keine Position":')
        aus.append(f"     {haupt.index[0]} ({_p(haupt.iloc[0] / max(e['signal_tage'], 1), 0)} aller Wert-Tage "
                   "mit Kaufsignal).")
    aus.append("   Der Baustein mit der groessten Wirkung auf den Ertrag:")
    aus.append(f'     "{groesster}" ({b_t.loc[groesster, "Unterschied"] * 100:+.2f} Prozentpunkte CAGR).')
    if b_t.loc[groesster, "gesperrt"] > 0:
        aus.append(f"     Achtung: In dieser Zeile war das Konto an {int(b_t.loc[groesster, 'gesperrt'])} Tagen "
                   "gesperrt. Dann hat dort")
        aus.append("     vor allem die Sperre gewirkt (siehe Hinweis in Abschnitt 3).")
    aus += ["",
            "   Was man daraus NICHT lesen darf:",
            "   - Das ist eine Erklaerung, keine Empfehlung. Ein Schutz, der im Rueckblick Ertrag gekostet hat, kann",
            "     trotzdem richtig sein. Er ist fuer seltene grosse Verluste da, und die kommen nicht in jedem",
            "     Zeitraum vor.",
            "   - Jede Zeile ist ein Versuch an denselben Daten. Wer sich danach die beste Zeile aussucht, hat sie an",
            "     genau diesen Daten ausgesucht. Eine geaenderte Risiko-Schicht gehoert deshalb zuerst ins",
            "     Hypothesen-Buch (was wird geaendert und warum) und wird dann geprueft wie jede Regel.",
            "   - Bausteine wirken zusammen. Eine Sperre nach dem Stop kostet nur dann viel, wenn der Stop oft",
            "     ausloest. Die Unterschiede der Zeilen lassen sich deshalb nicht einfach zusammenzaehlen.",
            "   - Vergangene Kurse sagen nicht, was kommt. Gewinn verspricht keine dieser Zeilen."]
    if e.get("notbremse"):
        aus += _notbremse_text(e)
    return aus


def _notbremse_text(e: dict) -> list[str]:
    """Abschnitt 8: die Notbremse gegen die drei Grenzen aus dem Hypothesen-Buch."""
    t, n, ein = e["tabelle"], e["notbremse"], RisikoEinstellungen()
    tage = NOTBREMSE["sperre_nach_stop_tage"]
    aus = ["", "8  Die Notbremse: eine geaenderte Risiko-Schicht, vorher aufgeschrieben",
           "   Was anders ist:",
           "   - Der Stop bleibt, wo er beim Kauf lag. Er wird nicht mehr jeden Abend nachgezogen.",
           f"   - Nach einem Stop wird {tage} Handelstage lang nicht neu gekauft. Danach wieder, sobald die Regel "
           '"kaufen" sagt.',
           f"   - Die Budgets fuer das Stop-Risiko (alle Positionen zusammen {ein.max_offenes_risiko:.0%}, ein Klumpen "
           f"{ein.max_klumpenrisiko:.0%}) zaehlen nur den Einsatz:",
           '     Kaufkurs bis Stop. Sonst waere bei festem Stop jeder Kursgewinn "Risiko", und neue Kaeufe waeren',
           "     bald gesperrt.",
           f"   Alles andere bleibt, wie es ist (Stop-Abstand {ein.stop_atr_faktor:g} ATR, {ein.risiko_pro_trade:.0%} "
           "Risiko je Kauf, Verlust-Sperren).",
           '   Die Idee und die drei Grenzen stehen in HYPOTHESEN.md (Eintrag "Risiko-Schicht: Notbremse"). Sie',
           "   standen dort, bevor diese Zeilen zum ersten Mal gerechnet wurden. Der dritte Punkt kam als Nachtrag",
           '   dazu, auch er vor der ersten Messung. Die Zeile "ohne Nachtrag" zeigt, was er ausmacht. Sie',
           "   entscheidet nichts.",
           ""]
    aus += _tabelle_text(t.loc[[EINFACH, WIE_SIE_IST, NOTBREMSE_NAME, NOTBREMSE_OHNE_NACHTRAG]], False)

    u = n["urteil"]
    aus += ["", "   Die drei Grenzen fuer die Notbremse (verglichen wird immer mit der einfachen Regel):"]
    for nr, x in enumerate(u["punkte"], start=1):
        aus += [f"   {nr}  {x['name']}",
                f"      {_grenze_zahl(nr, x):<82}{'eingehalten' if x['eingehalten'] else 'VERLETZT'}"]
    verletzt = [str(nr) for nr, x in enumerate(u["punkte"], start=1) if not x["eingehalten"]]
    if u["widerlegt"]:
        aus += ["", f"   Ergebnis: Grenze {' und '.join(verletzt)} "
                    f"{'ist' if len(verletzt) == 1 else 'sind'} verletzt. Damit ist die Notbremse WIDERLEGT.",
                "   Sie wird nicht Standard. Die Grenzen werden nicht nachtraeglich verschoben."]
    else:
        aus += ["", "   Ergebnis: Alle drei Grenzen sind eingehalten. Die Notbremse ist auf diesen Daten NICHT "
                    "widerlegt.",
                "   Das ist keine Freigabe und kein Versprechen (siehe unten)."]

    alt, im_weg = n["urteil_ohne_nachtrag"], ["Risiko-Budget voll", "Klumpen-Budget voll"]
    budget = lambda g: int(sum(g.get(name, 0) for name in im_weg))             # noqa: E731
    aus += ["", "   Zum Vergleich die Fassung ohne Nachtrag (sie entscheidet nichts):",
            "   " + ", ".join(f"Grenze {nr} {'eingehalten' if x['eingehalten'] else 'VERLETZT'}"
                              for nr, x in enumerate(alt["punkte"], start=1)) + ".",
            f"   Bei ihr stand an {budget(n['gruende_ohne_nachtrag'])} Wert-Tagen mit Kaufsignal ein volles Budget "
            f"fuer das Stop-Risiko im Weg,",
            f"   bei der Notbremse an {budget(n['gruende'])}."]

    g = n["gruende"]
    aus += ["", "   Die Notbremse im Einzelnen:",
            f"   Kaeufe: {n['kaeufe']}, davon endeten {n['stops']} am Stop. Eine Position wurde im Mittel "
            f"{n['haltedauer_mittel']:.0f} Handelstage",
            f"   gehalten (die Haelfte hoechstens {n['haltedauer_median']:.0f} Tage). "
            f"Wert-Tage mit Kaufsignal: {n['signal_tage']}, davon:"]
    for name, anzahl in g.items():
        aus.append(f"   {name:<46}{int(anzahl):>7}   {_p(anzahl / max(n['signal_tage'], 1), 0):>5}")
    if n["dd_sperre_tage"]:
        aus += [f"   ACHTUNG: An {n['dd_sperre_tage']} Tagen war das Konto gesperrt ({ein.dd_sperre:.0%} unter seinem "
                "Hoch). Die Sperre geht im Backtest",
                "   nie wieder auf. Ab da hat die Notbremse nur noch zugeschaut, die Zahlen oben sind davon gepraegt."]

    j = n["jahre"].join(e["jahre"][WIE_SIE_IST])
    aus += ["", "   Jahr fuer Jahr (investiert und Stops gehoeren zur Notbremse):", "",
            f"   {'Jahr':<6}{'Einfache Regel':>16}{'wie sie ist':>14}{'Notbremse':>12}{'investiert':>12}{'Stops':>7}"]
    for jahr, z in j.iterrows():
        aus.append(f"   {jahr:<6}{_p(z[EINFACH]):>16}{_p(z[WIE_SIE_IST]):>14}{_p(z[NOTBREMSE_NAME]):>12}"
                   f"{_p(z['investiert'], 0):>12}{int(z['Stops']):>7}")

    aus += ["",
            "   Was das bedeutet, und was nicht:",
            f"   - Mit diesen beiden Zeilen sind an genau diesen Daten {n['fassungen']} Fassungen der Risiko-Schicht "
            "gemessen. Die",
            "     Notbremse wurde ausgesucht, NACHDEM die Zeilen in Abschnitt 3 bekannt waren. Ein gutes Ergebnis ist",
            "     deshalb schwaecher, als es aussieht.",
            '   - "Nicht widerlegt" hiesse nur: Die Schicht veraendert die Regel auf diesen Daten nicht mehr stark.',
            "     Ob sie in Zukunft schuetzt, zeigt nur neue Zeit, also das Paper Trading.",
            "   - Zwei Schwaechen sieht diese Messung nicht. Erstens: Nach einem langen Anstieg liegt der feste Stop",
            "     weit unter dem Kurs. Laeuft der Abendlauf wochenlang nicht, schuetzt der Stop nur noch den Einsatz",
            "     und nicht mehr die Gewinne. Hier rechnet die Regel jeden Abend, im echten Betrieb nur, wenn der Lauf",
            "     laeuft. Zweitens: Die Budgets begrenzen mit der Notbremse nur noch den Verlust des Einsatzes, nicht",
            "     mehr, wie viel das Konto von heute aus verliert, wenn alle Stops zugleich greifen.",
            "   - Standard bleibt die Risiko-Schicht, wie sie ist. Eingeschaltet wird die Notbremse nur von Hand und",
            "     erst nach deinem ausdruecklichen Ja. Wie das geht, steht in ANLEITUNG_RISIKO.md.",
            "   - Gewinn verspricht auch diese Zeile nicht."]
    return aus


def _grenze_zahl(nr: int, x: dict) -> str:
    """Eine Grenze der Notbremse in Zahlen, als Satz."""
    if nr == 1:
        return f"Notbremse {_p(x['bremse'], 1)}, einfache Regel {_p(x['einfach'], 1)}: das sind {_p(x['wert'], 1)}."
    worte = ("schlechter", "besser") if nr == 2 else ("darunter", "darueber")
    return (f"Notbremse {_p(x['bremse'], 2)}, einfache Regel {_p(x['einfach'], 2)}: "
            f"{abs(x['wert']) * 100:.2f} Prozentpunkte {worte[0] if x['wert'] >= 0 else worte[1]}.")


def lade(demo: bool) -> dict[str, pd.DataFrame]:
    if demo:
        return b.demo_daten(WERTE, "2005-01-03", tage=5200, seed=7)
    return b.lade_ohlc(WERTE, START)


def main(argv: list[str] | None = None) -> list[str]:
    argv = sys.argv[1:] if argv is None else argv
    demo = "--demo" in argv
    entwicklung, holdout_start = v.teile_holdout(lade(demo), HOLDOUT_ANTEIL)
    termine_datei = ORDNER / "termine.csv"
    termine = lade_termine(termine_datei) if termine_datei.exists() else []
    print("Das dauert etwa eine Minute: Jede Zeile ist ein eigener Backtest ueber alle Jahre.")
    ergebnis = diagnose(entwicklung, termine, melde=print)
    quelle = ", ".join(entwicklung) + (" (KUENSTLICH)" if demo else " (Yahoo)")
    zeilen = bericht(ergebnis, quelle, holdout_start)
    print("\n" + "\n".join(zeilen))
    v.schreibe_sicher(ORDNER / "risiko_diagnose_bericht.txt", "\n".join(zeilen) + "\n")
    print("\nBericht gespeichert: risiko_diagnose_bericht.txt")
    return zeilen


if __name__ == "__main__":
    main()
