"""
Risiko-Schicht fuer die Trading-KI
==================================

Grundidee: Die Strategie (spaeter die KI) darf nur VORSCHLAGEN. Jede Order muss
hier durch den RisikoManager, bevor sie ausgefuehrt wird - im Backtest genauso
wie spaeter beim Broker. So gibt es eine einzige Stelle, an der Risiko geregelt wird.

Die zehn Bausteine (Nummern wie in deiner Liste):
  1  Dynamic Position Sizing    -> positionsgroesse()
  2  Daily Loss Circuit Breaker -> update()  + Pruefung in pruefe_order()
  3  Volatility-Aware Stops     -> atr(), stop_kurs(), nachziehen()
  4  Maximum Drawdown Guardian  -> update()  + Pruefung in pruefe_order()
  5  Correlation Risk Manager   -> _klumpen_kuerzen()
  6  Spread Protection          -> Pruefung in pruefe_order()
  7  Slippage Protection        -> limitkurs(), pruefe_fill()
  8  Event Risk Lock            -> lade_termine(), event_sperre()
  9  Exposure Budgeting         -> _budget_kuerzen()
  10 Emergency Kill Switch      -> notaus_ausloesen(), kaufsperre_ausloesen(), fehler_melden(), pruefe_kurs()

Wichtige Regel: Orders, die eine Position SCHLIESSEN oder verkleinern, sind immer
erlaubt (ausser beim Notaus). Risiko abbauen darf man immer, nur neues Risiko
aufbauen wird gebremst.

Notaus und Kaufsperre (Awas Entscheidung vom 22.11.2026):
  Notaus (NOTAUS.txt)         stoppt ALLES, auch Schliessen und Stops. Nur von Hand: Du legst die Datei an.
  Kaufsperre (KAUFSPERRE.txt) sperrt nur neue Kaeufe. Ausgeloest von drei technischen Fehlern in Folge und
                              vom Alarm des Verfalls-Checks. Schliessen und Stops setzen bleibt erlaubt.
  Beide bleiben, bis du die Datei loeschst, erst wenn du den Grund kennst.
"""
from __future__ import annotations

import csv
import datetime as dt
import math
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd


# ---------------------------------------------------------------------------
# Einstellungen: alle Grenzen an einer Stelle. Hier drehst du an den Schrauben.
# Alle Prozentangaben als Dezimalzahl: 0.01 = 1 %.
# ---------------------------------------------------------------------------
@dataclass
class RisikoEinstellungen:
    # 1 Dynamic Position Sizing
    risiko_pro_trade: float = 0.01       # greift der Stop, verlierst du max. 1 % des Kontos
    max_positionswert: float = 0.30      # eine einzelne Position hoechstens 30 % des Kontos
    ganze_stuecke: bool = True           # auf ganze Aktien abrunden

    # 3 Volatility-Aware Stops
    atr_tage: int = 14                   # ATR = durchschnittliche Tagesschwankung
    stop_atr_faktor: float = 3.0         # Stop liegt 3 ATR unter dem Einstieg
    stop_nachziehen: bool = True         # jeden Abend nachziehen (Trailing Stop). False: Er bleibt, wo er beim Kauf lag
    # Nach einem Stop so viele Handelstage nicht neu kaufen, egal was die Regel in der Zeit sagt.
    # None = wie bisher: erst wieder kaufen, wenn die Regel einmal "raus" gesagt hat (das kann Monate
    # dauern, solange der Trend haelt).
    sperre_nach_stop_tage: int | None = None

    # 2 Daily Loss Circuit Breaker
    max_tagesverlust: float = 0.03       # mehr als 3 % Verlust an einem Tag ...
    tagesverlust_pause_tage: int = 1     # ... dann so viele Handelstage (Mo bis Fr) keine neuen Trades

    # 4 Maximum Drawdown Guardian
    dd_warnung: float = 0.10             # ab 10 % unter dem Hoechststand: halbe Positionsgroesse
    dd_sperre: float = 0.20              # ab 20 %: keine neuen Trades, bis du entsperrst

    # 5 Correlation Risk Manager
    korrelation_grenze: float = 0.70     # ab dieser Korrelation gelten zwei Werte als "Klumpen"
    korrelation_tage: int = 60           # Zeitfenster fuer die Korrelation
    max_klumpenrisiko: float = 0.02      # gemeinsames Stop-Risiko eines Klumpens max. 2 %

    # 6 Spread Protection
    max_spread: float = 0.005            # Spread ueber 0,5 % -> nicht handeln
    max_spread_faktor: float = 3.0       # oder mehr als 3x so hoch wie normal

    # 7 Slippage Protection
    max_slippage: float = 0.01           # Kauf hoechstens 1 % ueber dem erwarteten Kurs

    # 8 Event Risk Lock
    event_tage_vorher: int = 1           # Sperre ab 1 Tag vor dem Termin ...
    event_tage_nachher: int = 0          # ... bis 0 Tage danach (also inkl. Termintag)

    # 9 Exposure Budgeting
    max_exposure_konto: float = 1.00     # alle Positionen zusammen max. 100 % (kein Hebel)
    max_exposure_markt: float = 0.60     # ein Markt (z. B. "Aktien USA") max. 60 %
    max_exposure_strategie: float = 1.00 # eine Strategie max. 100 %
    max_offenes_risiko: float = 0.05     # Summe aller Stop-Risiken max. 5 % des Kontos
    # Was als Stop-Risiko einer offenen Position zaehlt (fuer max_offenes_risiko und max_klumpenrisiko).
    # False = wie bisher: aktueller Kurs bis Stop. True: nur der Einsatz, also Kaufkurs bis Stop.
    # Das gehoert zum festen Stop: Bleibt der Stop am Kauf liegen, waere sonst jeder Kursgewinn "Risiko",
    # und nach einem laengeren Anstieg liessen die Budgets keinen neuen Kauf mehr zu.
    stop_risiko_ab_kauf: bool = False

    # 10 Emergency Kill Switch
    max_fehler_in_folge: int = 3         # 3 technische Fehler hintereinander -> Kaufsperre (nicht Notaus)
    max_kurssprung: float = 0.25         # Kurs springt > 25 % -> vermutlich Datenfehler


# Die "Notbremse" (HYPOTHESEN.md, Eintrag "Risiko-Schicht: Notbremse"). Drei Dinge gehoeren zusammen:
#   1. Der Stop bleibt, wo er beim Kauf lag.
#   2. Nach einem Stop wird genau so lange pausiert, wie das ATR-Fenster lang ist (14 Handelstage). Danach
#      besteht die ATR-Messung nur noch aus Tagen nach dem Stop, der naechste Kauf passt also zur neuen Lage.
#   3. Die Budgets fuer das Stop-Risiko zaehlen nur den Einsatz (Nachtrag im Hypothesen-Buch, vor der
#      ersten Messung): Bei festem Stop waere sonst jeder Kursgewinn "Risiko".
# Das ist NICHT der Standard und hat nichts mit der Datei NOTAUS.txt zu tun (die stoppt alle Orders).
# Einschalten: RisikoEinstellungen(**NOTBREMSE). Im Paper Trading gilt sie seit dem 20.11.2026 (Awas Ja nach der
# Messung, paper_trading_mt5.RISIKO_FASSUNG). Die Standardwerte oben bleiben, wie sie sind: Backtest und
# Validierung rechnen weiter damit.
NOTBREMSE = {"stop_nachziehen": False, "sperre_nach_stop_tage": RisikoEinstellungen.atr_tage,
             "stop_risiko_ab_kauf": True}
# Die Fassungen mit Namen. paper_trading_mt5.py waehlt eine davon (RISIKO_FASSUNG).
FASSUNGEN = {"standard": {}, "notbremse": NOTBREMSE}


# ---------------------------------------------------------------------------
# Datenobjekte
# ---------------------------------------------------------------------------
@dataclass
class Position:
    ticker: str
    menge: float          # positiv = long, negativ = short
    einstieg: float
    stop: float
    markt: str = "unbekannt"
    strategie: str = "unbekannt"
    kurs: float = 0.0     # letzter bekannter Kurs

    def __post_init__(self):
        if not self.kurs:
            self.kurs = self.einstieg

    @property
    def wert(self) -> float:
        """Marktwert (Exposure) der Position, immer positiv."""
        return abs(self.menge) * self.kurs

    @property
    def stop_risiko(self) -> float:
        """So viel Geld geht verloren, wenn jetzt der Stop greift."""
        return max(0.0, (self.kurs - self.stop) * self.menge)

    @property
    def einsatz_risiko(self) -> float:
        """So viel vom EINSATZ geht verloren, wenn der Stop greift: Kaufkurs bis Stop. Kursgewinne zaehlen
        nicht mit. Steht der Kurs schon unter dem Kaufkurs, zaehlt nur noch der Rest bis zum Stop.
        Nie mehr als stop_risiko."""
        naeher = min(self.kurs, self.einstieg) if self.menge > 0 else max(self.kurs, self.einstieg)
        return max(0.0, (naeher - self.stop) * self.menge)


@dataclass
class Order:
    ticker: str
    richtung: int                  # +1 = kaufen (long), -1 = verkaufen (short)
    erwarteter_kurs: float         # Kurs, mit dem die Strategie rechnet
    oeffnet: bool = True           # True = baut Risiko auf, False = schliesst/verkleinert
    stop: float | None = None      # Stop-Kurs (fuer neue Positionen Pflicht)
    menge: float | None = None     # None = RisikoManager rechnet die Groesse aus
    markt: str = "unbekannt"
    strategie: str = "unbekannt"


@dataclass
class Entscheidung:
    erlaubt: bool
    menge: float = 0.0
    gruende: list[str] = field(default_factory=list)

    def __str__(self):
        status = "ERLAUBT" if self.erlaubt else "ABGELEHNT"
        return f"{status} (Menge {self.menge:g}): " + "; ".join(self.gruende)


# ---------------------------------------------------------------------------
# Hilfsfunktionen
# ---------------------------------------------------------------------------
def atr(high: pd.Series, low: pd.Series, close: pd.Series, tage: int = 14) -> pd.Series:
    """Average True Range: wie stark schwankt der Kurs typischerweise pro Tag?
    True Range = groesste der drei Spannen: Hoch-Tief, |Hoch-Vortagesschluss|, |Tief-Vortagesschluss|.
    (Die Vortagesspannen erfassen Kursluecken ueber Nacht.)"""
    vortag = close.shift(1)
    true_range = pd.concat(
        [high - low, (high - vortag).abs(), (low - vortag).abs()], axis=1
    ).max(axis=1)
    return true_range.rolling(tage).mean()


def lade_termine(pfad: str | Path) -> list[tuple[dt.date, str]]:
    """Liest termine.csv (Spalten: datum;ereignis;wichtigkeit). Nur 'hoch' zaehlt."""
    termine = []
    with open(pfad, encoding="utf-8") as f:
        for zeile in csv.DictReader(f, delimiter=";"):
            if zeile.get("wichtigkeit", "hoch").strip().lower() == "hoch":
                datum = dt.date.fromisoformat(zeile["datum"].strip())
                termine.append((datum, zeile["ereignis"].strip()))
    return sorted(termine)


def handelstag_danach(datum: dt.date, tage: int) -> dt.date:
    """Das Datum, das so viele Handelstage (Montag bis Freitag) nach 'datum' liegt. Aus Freitag plus 1 wird
    Montag. Feiertage kennt die Rechnung nicht: Nach einem Verlust am Tag vor einem Feiertag endet die
    Pause am Feiertag selbst."""
    while tage > 0:
        datum += dt.timedelta(days=1)
        if datum.weekday() < 5:
            tage -= 1
    return datum


def _als_datum(d) -> dt.date:
    if isinstance(d, dt.datetime):
        return d.date()
    if hasattr(d, "date"):          # pandas Timestamp
        return d.date()
    return d


# ---------------------------------------------------------------------------
# Der RisikoManager
# ---------------------------------------------------------------------------
class RisikoManager:
    def __init__(self, einstellungen: RisikoEinstellungen | None = None,
                 termine: list[tuple[dt.date, str]] | None = None,
                 notaus_datei: str | Path | None = None, kaufsperre_datei: str | Path | None = None):
        self.e = einstellungen or RisikoEinstellungen()
        self.termine = termine or []
        # Notaus-Datei: existiert sie, ist der Handel gestoppt. Du kannst sie auch
        # selbst anlegen (manueller Notaus) und zum Entsperren loeschen.
        self.notaus_datei = Path(notaus_datei) if notaus_datei else None
        # Kaufsperre-Datei: existiert sie, wird nichts Neues gekauft. Schliessen und Stops gehen weiter.
        # Ein Alarm (technische Fehler, Verfalls-Check) legt sie an, zum Entsperren loeschst du sie.
        self.kaufsperre_datei = Path(kaufsperre_datei) if kaufsperre_datei else None

        self.hoechststand = None          # fuer Drawdown
        self.letzter_kontostand = None
        self.letztes_datum = None
        self.tagesstart = None            # Kontostand zu Beginn des Tages
        self.tagesverlust_sperre_bis = None
        self.dd_gesperrt = False
        self.notaus_aktiv = False
        self.notaus_grund = ""
        self.alarm_sperre = False         # Kaufsperre aus einem Alarm (technische Fehler, Verfalls-Check)
        self.alarm_grund = ""
        self.alarm_nicht_gespeichert = ""  # Fehlertext, wenn sich KAUFSPERRE.txt nicht schreiben liess
        self.fehler_in_folge = 0
        self.orderfehler_in_folge = 0     # gescheiterte Orders in Folge (der Abendlauf merkt sie sich ueber Laeufe)
        self.protokoll: list[str] = []    # alles, was die Risiko-Schicht tut

    def _log(self, text: str):
        self.protokoll.append(text)

    # ------------------------------------------------------------------ 10
    def notaus_ausloesen(self, grund: str):
        """Emergency Kill Switch: ab jetzt wird JEDE Order abgelehnt."""
        if not self.notaus_aktiv:
            self._log(f"NOTAUS: {grund}")
        self.notaus_aktiv = True
        self.notaus_grund = grund
        if self.notaus_datei:
            self.notaus_datei.write_text(f"{dt.datetime.now():%Y-%m-%d %H:%M}  {grund}\n",
                                         encoding="utf-8")

    def ist_notaus(self) -> bool:
        if self.notaus_datei and self.notaus_datei.exists() and not self.notaus_aktiv:
            self.notaus_aktiv = True
            self.notaus_grund = "Notaus-Datei vorhanden (manuell oder aus frueherem Lauf)"
            self._log(f"NOTAUS: {self.notaus_grund}")
        return self.notaus_aktiv

    def notaus_zuruecksetzen(self):
        """Nur von Hand aufrufen, nachdem du den Fehler verstanden hast."""
        self.notaus_aktiv = False
        self.notaus_grund = ""
        self.fehler_in_folge = 0
        if self.notaus_datei and self.notaus_datei.exists():
            self.notaus_datei.unlink()
        self._log("Notaus zurueckgesetzt")

    def kaufsperre_ausloesen(self, grund: str):
        """Kaufsperre aus einem Alarm: ab jetzt wird nichts Neues gekauft. Schliessen und Stops setzen bleibt
        erlaubt, denn das macht das Risiko kleiner (anders als der Notaus). Mit kaufsperre_datei bleibt die Sperre
        auch fuer die naechsten Laeufe, bis die Datei geloescht wird. Jeder neue Grund kommt als eigene Zeile
        dazu, ein frueherer Grund in der Datei bleibt stehen.
        Laesst sich die Datei nicht schreiben, gilt die Sperre trotzdem in diesem Lauf. Der Fehler wird nicht
        weitergereicht (er wuerde sonst den Lauf mitten im Handeln abbrechen), sondern steht in
        alarm_nicht_gespeichert und im Protokoll."""
        vorher = self.ist_alarm_sperre()                    # liest auch eine Sperre aus einem frueheren Lauf
        if vorher and grund in self.alarm_grund:
            return                                          # derselbe Grund steht schon da
        self._log(f"KAUFSPERRE{' (weiterer Grund)' if vorher else ''}: {grund}. Es wird nichts Neues gekauft, "
                  "Schliessen und Stops gehen weiter.")
        self.alarm_sperre = True
        self.alarm_grund = f"{self.alarm_grund}; {grund}" if vorher and self.alarm_grund else grund
        if self.kaufsperre_datei:
            try:                                            # anhaengen: ein frueherer Grund bleibt lesbar
                with self.kaufsperre_datei.open("a", encoding="utf-8") as datei:
                    datei.write(f"{dt.datetime.now():%Y-%m-%d %H:%M}  {grund}\n")
                self.alarm_nicht_gespeichert = ""
            except OSError as fehler:
                self.alarm_nicht_gespeichert = f"{type(fehler).__name__}: {fehler}"
                self._log(f"KAUFSPERRE.txt liess sich nicht schreiben ({self.alarm_nicht_gespeichert}). Die Sperre "
                          "gilt in diesem Lauf" + (", was unter dem Namen schon liegt, sperrt weiter"
                                                   if self.kaufsperre_datei.exists() else
                                                   ", ist aber morgen nicht mehr da"))

    def ist_alarm_sperre(self) -> bool:
        """True, solange eine Kaufsperre aus einem Alarm gilt, auch eine aus einem frueheren Lauf (Datei)."""
        if self.kaufsperre_datei and self.kaufsperre_datei.exists() and not self.alarm_sperre:
            self.alarm_sperre = True
            try:
                zeilen = [z.strip() for z in self.kaufsperre_datei.read_text(encoding="utf-8").splitlines()
                          if z.strip()]
            except (OSError, UnicodeDecodeError):
                zeilen = []
            text = (zeilen[-1][:200] if len(zeilen) == 1 else
                    f"{len(zeilen)} Eintraege, zuletzt: {zeilen[-1][:200]}" if zeilen else "")
            self.alarm_grund = (f"KAUFSPERRE.txt vorhanden ({text})" if text else
                                "KAUFSPERRE.txt vorhanden (aus frueherem Lauf oder von Hand)")
            self._log(f"KAUFSPERRE: {self.alarm_grund}")
        return self.alarm_sperre

    def kaufsperre_aufheben(self):
        """Nur von Hand, nachdem du den Grund verstanden hast: Alarm-Sperre und Fehlerzaehler zuruecksetzen,
        KAUFSPERRE.txt loeschen. Die Sperre nach Orderfehlern hat ihren eigenen Weg (ordererfolg_melden)."""
        self.alarm_sperre = False
        self.alarm_grund = ""
        self.fehler_in_folge = 0
        if self.kaufsperre_datei and self.kaufsperre_datei.exists():
            self.kaufsperre_datei.unlink()
        self._log("Kaufsperre aus Alarm aufgehoben")

    def fehler_melden(self, grund: str):
        """Technischer Fehler (Verbindung weg, Daten kaputt ...). Nach max_fehler_in_folge in Folge gilt die
        Kaufsperre, NICHT der Notaus: Der Notaus wuerde auch das Schliessen und das Setzen eines Stops verbieten."""
        self.fehler_in_folge += 1
        self._log(f"Technischer Fehler {self.fehler_in_folge}/{self.e.max_fehler_in_folge}: {grund}")
        if self.fehler_in_folge == self.e.max_fehler_in_folge:   # einmal je Serie, nicht bei jedem weiteren
            self.kaufsperre_ausloesen(f"{self.fehler_in_folge} technische Fehler in Folge, zuletzt: {grund}")

    def erfolg_melden(self):
        self.fehler_in_folge = 0

    def orderfehler_melden(self, grund: str):
        """Eine Order ist gescheitert: abgelehnt, ohne eindeutige Antwort, oder der Broker zeigt danach etwas
        anderes als gemeldet. Diese Serie zaehlt getrennt von den uebrigen technischen Fehlern. Sie endet nur
        durch eine ausgefuehrte und beim Broker bestaetigte Order (ordererfolg_melden), NICHT durch einen
        gueltigen Kurs. Der Abendlauf merkt sie sich ueber das Ende eines Laufs hinaus (paper_zustand.json).

        Nach max_fehler_in_folge solchen Fehlern gilt die Kaufsperre: Es wird nichts Neues gekauft. Schliessen
        und Stops setzen bleibt erlaubt, denn das macht das Risiko kleiner. Der Notaus (NOTAUS.txt) wird dadurch
        NICHT ausgeloest: Er wuerde auch das Setzen eines fehlenden Stops verbieten."""
        self.orderfehler_in_folge += 1
        self._log(f"Orderfehler {self.orderfehler_in_folge}/{self.e.max_fehler_in_folge}: {grund}")
        if self.orderfehler_in_folge == self.e.max_fehler_in_folge:
            self._log(f"KAUFSPERRE: {self.orderfehler_in_folge} Orderfehler in Folge. Es wird nichts Neues gekauft, "
                      "bis eine Order wieder ausgefuehrt und bestaetigt ist oder die Sperre von Hand aufgehoben wird.")

    def ordererfolg_melden(self):
        """Eine Order ist ausgefuehrt UND beim Broker bestaetigt: Die Serie der Orderfehler endet."""
        if self.orderfehler_in_folge:
            aufgehoben = ""
            if self.orderfehler_sperre:
                aufgehoben = (" Die Kaufsperre nach Orderfehlern ist aufgehoben." +
                              (" Die Kaufsperre aus dem Alarm gilt weiter." if self.ist_alarm_sperre() else ""))
            self._log(f"Orderfehler-Serie beendet nach {self.orderfehler_in_folge} in Folge: Eine Order ist "
                      "ausgefuehrt und beim Broker bestaetigt." + aufgehoben)
        self.orderfehler_in_folge = 0

    @property
    def orderfehler_sperre(self) -> bool:
        """True nach max_fehler_in_folge gescheiterten Orders in Folge: kein neuer Kauf."""
        return self.orderfehler_in_folge >= self.e.max_fehler_in_folge

    @property
    def kaufsperre(self) -> bool:
        """True, wenn eine der beiden Kaufsperren gilt: nach einer Serie von Orderfehlern oder aus einem Alarm
        (technische Fehler, Verfalls-Check, KAUFSPERRE.txt). Dann wird nichts Neues gekauft."""
        return self.orderfehler_sperre or self.ist_alarm_sperre()

    @property
    def kaufsperre_grund(self) -> str:
        """Warum nichts gekauft wird, fuer Ausgabe und Auftragsbuch. Leer, wenn keine Kaufsperre gilt."""
        gruende = []
        if self.ist_alarm_sperre():
            gruende.append(self.alarm_grund)
        if self.orderfehler_sperre:
            gruende.append(f"{self.orderfehler_in_folge} Orderfehler in Folge")
        return "; ".join(gruende)

    def pruefe_kurs(self, ticker: str, kurs: float, letzter_kurs: float | None = None) -> bool:
        """Plausibilitaetscheck fuer Kursdaten. False = Daten nicht benutzen."""
        if kurs is None or not math.isfinite(kurs) or kurs <= 0:
            self.fehler_melden(f"{ticker}: ungueltiger Kurs {kurs}")
            return False
        if letzter_kurs and abs(kurs / letzter_kurs - 1) > self.e.max_kurssprung:
            self.fehler_melden(f"{ticker}: Kurssprung {letzter_kurs:.2f} -> {kurs:.2f}")
            return False
        return True

    def sicher_ausfuehren(self, funktion, *args, **kwargs):
        """Fuer spaeter (Broker): fuehrt z. B. order_senden() aus. Wirft die Funktion
        einen Fehler, wird er gezaehlt statt das Programm unkontrolliert weiterlaufen zu lassen."""
        if self.ist_notaus():
            raise RuntimeError(f"Notaus aktiv: {self.notaus_grund}")
        try:
            ergebnis = funktion(*args, **kwargs)
        except Exception as fehler:          # bewusst breit: jeder Fehler zaehlt
            self.fehler_melden(f"{getattr(funktion, '__name__', 'Funktion')}: {fehler!r}")
            return None
        self.erfolg_melden()
        return ergebnis

    # ------------------------------------------------------------- 2 + 4
    def update(self, datum, kontostand: float):
        """Nach jeder Bewertung des Kontos aufrufen (im Backtest: jeden Tagesschluss)."""
        datum = _als_datum(datum)
        if self.letztes_datum is None or datum != self.letztes_datum:
            # Neuer Tag: Startwert ist der letzte Stand vom Vortag
            self.tagesstart = self.letzter_kontostand or kontostand
        self.letztes_datum = datum
        self.letzter_kontostand = kontostand

        # 2 Daily Loss Circuit Breaker
        tagesverlust = 1 - kontostand / self.tagesstart
        if tagesverlust > self.e.max_tagesverlust:
            # Handelstage, nicht Kalendertage: Sonst waere die Pause nach einem Verlust am Freitag schon am
            # Samstag vorbei und haette am Montag nie gegolten (Fund der zweiten Gegenpruefung, 20.11.2026).
            bis = handelstag_danach(datum, self.e.tagesverlust_pause_tage)
            if self.tagesverlust_sperre_bis != bis:
                self._log(f"{datum}: Tagesverlust {tagesverlust:.1%} -> keine neuen Trades bis {bis}")
            self.tagesverlust_sperre_bis = bis

        # 4 Maximum Drawdown Guardian
        self.hoechststand = max(self.hoechststand or kontostand, kontostand)
        if self.drawdown >= self.e.dd_sperre and not self.dd_gesperrt:
            self.dd_gesperrt = True
            self._log(f"{datum}: Drawdown {self.drawdown:.1%} -> neue Trades gesperrt "
                      f"(entsperren mit drawdown_entsperren())")

    @property
    def drawdown(self) -> float:
        if not self.hoechststand:
            return 0.0
        return 1 - self.letzter_kontostand / self.hoechststand

    def drawdown_entsperren(self):
        """Bewusste Entscheidung von dir: Hoechststand neu setzen und weiterhandeln."""
        self.dd_gesperrt = False
        self.hoechststand = self.letzter_kontostand
        self._log("Drawdown-Sperre manuell aufgehoben")

    # ------------------------------------------------------------------ 8
    def event_sperre(self, datum) -> str | None:
        """Liefert den Namen des Termins, wenn wegen ihm gerade nicht gehandelt wird."""
        datum = _als_datum(datum)
        for termin, name in self.termine:
            tage_bis = (termin - datum).days
            if -self.e.event_tage_nachher <= tage_bis <= self.e.event_tage_vorher:
                return f"{name} am {termin}"
        return None

    # ------------------------------------------------------------------ 3
    def stop_kurs(self, einstieg: float, atr_wert: float, richtung: int = 1) -> float:
        """Stop-Abstand passt sich der Volatilitaet an: ruhiger Markt = enger Stop."""
        return einstieg - richtung * self.e.stop_atr_faktor * atr_wert

    def nachziehen(self, position: Position, kurs: float, atr_wert: float) -> float:
        """Trailing Stop: Stop nur in Gewinnrichtung nachziehen, nie zurueck."""
        neu = self.stop_kurs(kurs, atr_wert, 1 if position.menge > 0 else -1)
        if position.menge > 0:
            position.stop = max(position.stop, neu)
        else:
            position.stop = min(position.stop, neu)
        return position.stop

    # ------------------------------------------------------------------ 1
    def positionsgroesse(self, kontostand: float, einstieg: float, stop: float) -> float:
        """Menge so waehlen, dass ein Stop-Treffer genau risiko_pro_trade kostet.
        Hohe Volatilitaet -> weiter Stop -> automatisch kleinere Position."""
        stop_abstand = abs(einstieg - stop)
        if stop_abstand <= 0:
            return 0.0
        risiko_geld = kontostand * self.e.risiko_pro_trade
        if self.drawdown >= self.e.dd_warnung:      # 4: in der Verlustphase halbe Groesse
            risiko_geld /= 2
        menge = risiko_geld / stop_abstand
        menge = min(menge, kontostand * self.e.max_positionswert / einstieg)
        return self._runden(menge)

    def _runden(self, menge: float) -> float:
        menge = max(0.0, menge)
        return float(math.floor(menge)) if self.e.ganze_stuecke else menge

    def _stop_risiko(self, p: Position) -> float:
        """Stop-Risiko einer offenen Position, wie es die Budgets zaehlen (siehe stop_risiko_ab_kauf)."""
        return p.einsatz_risiko if self.e.stop_risiko_ab_kauf else p.stop_risiko

    # ------------------------------------------------------------------ 9
    def _budget_kuerzen(self, order: Order, menge: float, positionen: dict[str, Position],
                        kontostand: float, gruende: list[str]) -> float:
        kurs = order.erwarteter_kurs
        risiko_je_stueck = abs(kurs - order.stop)
        budgets = [
            ("Konto", self.e.max_exposure_konto, lambda p: True),
            (f"Markt {order.markt}", self.e.max_exposure_markt, lambda p: p.markt == order.markt),
            (f"Strategie {order.strategie}", self.e.max_exposure_strategie,
             lambda p: p.strategie == order.strategie),
        ]
        for name, grenze, gehoert_dazu in budgets:
            belegt = sum(p.wert for p in positionen.values() if gehoert_dazu(p))
            frei = max(0.0, grenze * kontostand - belegt)
            if menge * kurs > frei:
                menge = self._runden(frei / kurs)
                gruende.append(f"Exposure-Budget {name}: auf {menge:g} gekuerzt")
        offen = sum(self._stop_risiko(p) for p in positionen.values())
        frei = max(0.0, self.e.max_offenes_risiko * kontostand - offen)
        if risiko_je_stueck > 0 and menge * risiko_je_stueck > frei:
            menge = self._runden(frei / risiko_je_stueck)
            gruende.append(f"Gesamtrisiko-Budget: auf {menge:g} gekuerzt")
        return menge

    # ------------------------------------------------------------------ 5
    def _klumpen_kuerzen(self, order: Order, menge: float, positionen: dict[str, Position],
                         kontostand: float, korrelationen: pd.DataFrame | None,
                         gruende: list[str]) -> float:
        if korrelationen is None or order.ticker not in korrelationen.index:
            return menge
        klumpen = []
        for p in positionen.values():
            if p.ticker == order.ticker or p.ticker not in korrelationen.columns:
                continue
            gleiche_richtung = (p.menge > 0) == (order.richtung > 0)
            k = korrelationen.loc[order.ticker, p.ticker]
            if gleiche_richtung and pd.notna(k) and k >= self.e.korrelation_grenze:
                klumpen.append(p)
        if not klumpen:
            return menge
        belegt = sum(self._stop_risiko(p) for p in klumpen)
        frei = max(0.0, self.e.max_klumpenrisiko * kontostand - belegt)
        risiko_je_stueck = abs(order.erwarteter_kurs - order.stop)
        if risiko_je_stueck > 0 and menge * risiko_je_stueck > frei:
            menge = self._runden(frei / risiko_je_stueck)
            namen = ", ".join(p.ticker for p in klumpen)
            gruende.append(f"Klumpenrisiko mit {namen}: auf {menge:g} gekuerzt")
        return menge

    # ------------------------------------------------------------------ 7
    def limitkurs(self, order: Order) -> float:
        """Schlechtester Kurs, den wir akzeptieren. Als Limit-Order an den Broker schicken:
        dann kann die Ausfuehrung nie schlechter werden."""
        return order.erwarteter_kurs * (1 + order.richtung * self.e.max_slippage)

    def pruefe_fill(self, order: Order, ausfuehrungskurs: float, orderfehler: bool = False) -> bool:
        """Nach der Ausfuehrung: lag der Kurs trotzdem ausserhalb? Dann stimmt technisch
        etwas nicht (falscher Ordertyp, Broker-Fehler) -> zaehlt als Fehler.
        orderfehler=True (Abendlauf): Der Fehler zaehlt in der Serie der Orderfehler, die ein gueltiger Kurs
        nicht beendet."""
        abweichung = order.richtung * (ausfuehrungskurs / order.erwarteter_kurs - 1)
        if abweichung > self.e.max_slippage + 1e-9:
            melden = self.orderfehler_melden if orderfehler else self.fehler_melden
            melden(f"{order.ticker}: Slippage {abweichung:.2%} trotz Limit")
            return False
        return True

    # ----------------------------------------------------- Hauptfunktion
    def pruefe_order(self, order: Order, datum, positionen: dict[str, Position],
                     kontostand: float, spread: float | None = None,
                     normaler_spread: float | None = None,
                     korrelationen: pd.DataFrame | None = None) -> Entscheidung:
        """Entscheidet ueber eine Order. Reihenfolge: harte Sperren zuerst,
        danach Groesse berechnen und durch alle Budgets kuerzen."""
        datum = _als_datum(datum)

        # 10 Notaus blockiert alles
        if self.ist_notaus():
            return self._ablehnen(order, datum, f"Notaus aktiv: {self.notaus_grund}")

        # Schliessen/Verkleinern ist immer erlaubt
        if not order.oeffnet:
            return Entscheidung(True, order.menge or 0.0, ["Risiko abbauen ist immer erlaubt"])

        # Kaufsperre: nach einer Serie gescheiterter Orders (nur der Abendlauf zaehlt sie) oder aus einem Alarm
        if self.kaufsperre:
            return self._ablehnen(order, datum, f"Kaufsperre: {self.kaufsperre_grund}")

        if order.stop is None:
            return self._ablehnen(order, datum, "Keine Stop-Angabe - ohne Stop kein Einstieg")

        # 8 Event Risk Lock
        termin = self.event_sperre(datum)
        if termin:
            return self._ablehnen(order, datum, f"Event-Sperre: {termin}")

        # 2 Daily Loss Circuit Breaker
        if self.tagesverlust_sperre_bis and datum <= self.tagesverlust_sperre_bis:
            return self._ablehnen(order, datum, f"Tagesverlust-Sperre bis {self.tagesverlust_sperre_bis}")

        # 4 Maximum Drawdown Guardian
        if self.dd_gesperrt:
            return self._ablehnen(order, datum, f"Drawdown-Sperre ({self.drawdown:.1%})")

        # 6 Spread Protection
        if spread is not None:
            if spread > self.e.max_spread:
                return self._ablehnen(order, datum, f"Spread {spread:.2%} > {self.e.max_spread:.2%}")
            if normaler_spread and spread > self.e.max_spread_faktor * normaler_spread:
                return self._ablehnen(order, datum,
                                      f"Spread {spread:.2%} ist mehr als {self.e.max_spread_faktor:g}x normal")

        gruende = []
        # 1 Dynamic Position Sizing (+ Halbierung durch 4)
        menge = self.positionsgroesse(kontostand, order.erwarteter_kurs, order.stop)
        if self.drawdown >= self.e.dd_warnung:
            gruende.append(f"Drawdown {self.drawdown:.1%}: halbe Groesse")
        if order.menge is not None and order.menge < menge:
            menge = self._runden(order.menge)

        # 9 Exposure Budgeting
        menge = self._budget_kuerzen(order, menge, positionen, kontostand, gruende)
        # 5 Correlation Risk Manager
        menge = self._klumpen_kuerzen(order, menge, positionen, kontostand, korrelationen, gruende)

        if menge <= 0:
            return self._ablehnen(order, datum, "Menge 0 nach Risiko-Pruefung; " + "; ".join(gruende))
        if gruende:
            self._log(f"{datum} {order.ticker}: " + "; ".join(gruende))
        gruende.insert(0, f"Groesse {menge:g} (Risiko {menge * abs(order.erwarteter_kurs - order.stop):.0f})")
        return Entscheidung(True, menge, gruende)

    def _ablehnen(self, order: Order, datum, grund: str) -> Entscheidung:
        self._log(f"{datum} {order.ticker}: abgelehnt - {grund}")
        return Entscheidung(False, 0.0, [grund])
