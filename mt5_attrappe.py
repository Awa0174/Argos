"""
Nachgebauter MetaTrader-5-Broker ("Fake-MT5") fuer die Tests und fuer die Vorfuehrung
=====================================================================================
Er spielt den Broker: Kerzen, Kurse, Konto, Positionen, Orders. Anders als ein starres Testobjekt merkt er sich,
was eine Order bewirkt: Ein Kauf legt eine Position an, ein Verkauf nimmt sie weg, eine Stop-Aenderung setzt den
Stop. So laesst sich pruefen, ob Argos beim Broker NACHSIEHT, statt der Antwort blind zu glauben.

Stoerungen (stoerung=... oder der Reihe nach in stoerungen=[...], je Order eine):
  None                   alles normal
  "antwort_verloren"     Die Order wird ausgefuehrt, aber es kommt keine Antwort zurueck (None).
  "fehler_danach"        Die Order wird ausgefuehrt, dann reisst die Verbindung ab (ConnectionError).
  "teilweise"            Nur die halbe Menge wird ausgefuehrt (Code 10010).
  "ohne_stop"            Der Kauf wird ausgefuehrt, aber der Broker legt keinen Stop an.
  "stop_bleibt"          Der Broker meldet eine Stop-Aenderung als erledigt, aendert den Stop aber nicht.
  "zeit_abgelaufen"      Code 10012, nichts ausgefuehrt.
  "zeit_abgelaufen_doch" Code 10012, die Order ist trotzdem ausgefuehrt.
  eine Zahl              Der Broker lehnt mit diesem Code ab.
Das aeltere  antwort=...  gilt weiter: eine Zahl (Ablehnung), "nichts" (None, nichts ausgefuehrt) oder ein Fehler,
der geworfen wird (nichts ausgefuehrt).

Dies ist kein echter Broker. Was hier gelingt, ist gegen MetaTrader 5 selbst noch nicht bewiesen.
"""
from __future__ import annotations

import datetime as dt
import math
from types import SimpleNamespace as NS

import numpy as np


class FakeMT5:
    ACCOUNT_TRADE_MODE_DEMO, ACCOUNT_TRADE_MODE_REAL = 0, 2
    TIMEFRAME_D1 = 16408
    TRADE_ACTION_DEAL, TRADE_ACTION_SLTP = 1, 6
    ORDER_TYPE_BUY, ORDER_TYPE_SELL = 0, 1
    ORDER_TIME_GTC = 0
    ORDER_FILLING_FOK, ORDER_FILLING_IOC, ORDER_FILLING_RETURN = 0, 1, 2
    TRADE_RETCODE_DONE = 10009

    def __init__(self, trend=+1, demo=True, positionen=None, letzte_kerze=None, antwort=None, stoerung=None,
                 stoerungen=None, schlupf=0.0):
        """letzte_kerze: Tag der juengsten Tageskerze (sonst feste Kerzen, die im August 2025 enden).
        antwort: was order_send zurueckgibt - eine Zahl (Code einer Ablehnung), "nichts" (None) oder ein Fehler.
        schlupf: um so viel schlechter als angefragt wird ein Kauf ausgefuehrt (in Kurspunkten)."""
        self.modus = 0 if demo else 2
        self.gesendet = []
        self.positionen = positionen or []
        self.antwort = antwort
        self.stoerung = stoerung
        self.stoerungen = list(stoerungen or [])
        self.schlupf = schlupf
        self.geschaefte = []                              # was history_deals_get zeigt
        self.naechste_nummer = 1000
        self.fehler = (1, "Success")
        rng = np.random.default_rng(3)
        n = 600
        close = 4000 * np.exp(np.cumsum(rng.normal(0.002 * trend, 0.008, n)))
        # Wie MT5: Sekunden seit 1970, die Zeit des Brokers so geschrieben, als waere sie UTC (paper_trading_mt5
        # liest sie mit pd.to_datetime(unit="s") zurueck). Bis zum 22.11.2026 rechnete die Attrappe hier mit der
        # Zeitzone des Rechners: Auf dem Laptop (Berlin) begann die letzte Kerze am Vortag um 23 Uhr, und zwei
        # Tests scheiterten nur dort (Fund vom Laptop).
        t0 = int(dt.datetime(2024, 1, 1, tzinfo=dt.timezone.utc).timestamp())
        if letzte_kerze is not None:
            t0 = int(dt.datetime.combine(letzte_kerze, dt.time(), tzinfo=dt.timezone.utc).timestamp()) - (n - 1) * 86400
        self.rates = np.zeros(n, dtype=[("time", "i8"), ("open", "f8"), ("high", "f8"), ("low", "f8"),
                                        ("close", "f8"), ("tick_volume", "i8"), ("spread", "i4"),
                                        ("real_volume", "i8")])
        self.rates["time"] = t0 + np.arange(n) * 86400
        self.rates["close"] = close
        self.rates["open"] = close * 0.999
        self.rates["high"] = close * 1.006
        self.rates["low"] = close * 0.994
        self.rates["spread"] = 50                         # 50 Punkte a 0.01 = 0.5
        # Dahinter die heutige, noch laufende Kerze (wie bei MT5). Sie zaehlt mit, wenn man ab Position 0 fragt;
        # tageskerzen() fragt ab 1 und laesst sie weg. Bis zum 22.11.2026 kannte die Attrappe sie nicht (Fund der
        # Gegenpruefung): Ob die laufende Kerze wirklich wegbleibt, prueft jetzt ein Test.
        self.laufend = self.rates[-1:].copy()
        self.laufend["time"] += 86400
        self.letzter = float(close[-1])

    def initialize(self): return True
    def shutdown(self): pass
    def last_error(self): return self.fehler
    def account_info(self):
        return NS(login=123, company="Testbroker", server="Demo", currency="EUR",
                  equity=10_000.0, balance=10_000.0, trade_mode=self.modus)
    def symbol_select(self, s, an): return True
    def symbols_get(self, group=""): return [NS(name="US500", description="S&P 500")]
    def copy_rates_from_pos(self, s, tf, start, n):
        """Wie MT5: Position 0 ist die laufende Kerze, start zaehlt von dort zurueck."""
        alle = np.concatenate([self.rates, self.laufend])
        ende = max(0, len(alle) - start)                  # weiter zurueck als die Geschichte: nichts
        return alle[max(0, ende - n):ende]
    def symbol_info(self, s):
        # 1 Lot = 1 x Index, 1 Punkt Bewegung = 1 EUR
        return NS(trade_tick_value=0.01, trade_tick_size=0.01, volume_min=0.1, volume_max=100,
                  volume_step=0.1, filling_mode=2, digits=2, point=0.01)
    def symbol_info_tick(self, s): return NS(bid=self.letzter - 0.25, ask=self.letzter + 0.25)
    def positions_get(self, **k): return self.positionen

    def history_deals_get(self, *zeitraum, ticket=None, position=None, **k):
        if ticket is not None:
            return tuple(g for g in self.geschaefte if g.ticket == ticket)
        if position is not None:
            return tuple(g for g in self.geschaefte if g.position_id == position)
        return tuple(self.geschaefte)

    # ---- Orders ----
    def _nummer(self) -> int:
        self.naechste_nummer += 1
        return self.naechste_nummer

    def _wirken(self, anfrage: dict, anteil: float = 1.0, ohne_stop: bool = False, stop_bleibt: bool = False):
        """Die Order wirklich ausfuehren: Positionen aendern. Rueckgabe (Kurs, Menge, Nummer des Geschaefts)."""
        if self.positionen is None:
            self.positionen = []
        if anfrage["action"] == self.TRADE_ACTION_SLTP:
            for p in self.positionen:
                if p.ticket == anfrage.get("position") and not stop_bleibt:
                    p.sl = anfrage.get("sl", p.sl)
            return 0.0, 0.0, 0
        menge = anfrage["volume"]
        if anteil < 1.0:
            schritt = self.symbol_info(anfrage["symbol"]).volume_step
            menge = round(math.floor(menge * anteil / schritt + 1e-9) * schritt, 8)
        geschaeft = self._nummer()
        if anfrage["type"] == self.ORDER_TYPE_BUY:
            kurs = anfrage.get("price", self.letzter) + self.schlupf
            position = NS(symbol=anfrage["symbol"], magic=anfrage.get("magic"), volume=menge, price_open=kurs,
                          sl=0.0 if ohne_stop else anfrage.get("sl", 0.0), tp=anfrage.get("tp", 0.0),
                          price_current=kurs, ticket=self._nummer())
            self.positionen.append(position)
            nummer, eingang = position.ticket, 0
        else:
            kurs = anfrage.get("price", self.letzter)
            nummer, eingang = anfrage.get("position"), 1
            for p in list(self.positionen):
                if p.ticket == nummer:
                    p.volume = round(p.volume - menge, 8)
                    if p.volume <= 1e-9:
                        self.positionen.remove(p)
        self.geschaefte.append(NS(ticket=geschaeft, position_id=nummer, symbol=anfrage["symbol"],
                                  magic=anfrage.get("magic"), volume=menge, price=kurs, commission=0.0, swap=0.0,
                                  fee=0.0, entry=eingang, comment=anfrage.get("comment", "")))
        return kurs, menge, geschaeft

    def order_send(self, anfrage):
        self.gesendet.append(anfrage)
        if isinstance(self.antwort, Exception):
            raise self.antwort
        if self.antwort == "nichts":
            return None
        if self.antwort is not None:
            return NS(retcode=self.antwort, comment="rejected", price=0)
        stoerung = self.stoerungen.pop(0) if self.stoerungen else self.stoerung
        if isinstance(stoerung, int):
            return NS(retcode=stoerung, comment="rejected", price=0)
        if stoerung == "zeit_abgelaufen":
            return NS(retcode=10012, comment="timeout", price=0)
        kurs, menge, geschaeft = self._wirken(anfrage, anteil=0.5 if stoerung == "teilweise" else 1.0,
                                              ohne_stop=stoerung == "ohne_stop",
                                              stop_bleibt=stoerung == "stop_bleibt")
        if stoerung == "antwort_verloren":
            return None
        if stoerung == "fehler_danach":
            raise ConnectionError("Verbindung weg")
        if stoerung == "zeit_abgelaufen_doch":
            return NS(retcode=10012, comment="timeout", price=0)
        code = 10010 if stoerung == "teilweise" else self.TRADE_RETCODE_DONE
        return NS(retcode=code, comment="done", price=kurs or anfrage.get("price", 0), volume=menge,
                  deal=geschaeft, order=geschaeft)
