"""
Backtest MIT Risiko-Schicht: gleiche SMA-200-Regel wie erster_backtest.py,
aber jetzt fuer mehrere Werte gleichzeitig und jede Order laeuft durch risiko.py.

Ablauf pro Handelstag:
  1. Eroeffnung: Orders vom Vorabend ausfuehren (Kauf als Limit-Order = Slippage-Schutz)
  2. Im Tagesverlauf: Stop-Loss pruefen (Tagestief unter Stop -> raus)
  3. Schluss: Konto bewerten, RisikoManager.update() (Tagesverlust, Drawdown)
  4. Schluss: Signale berechnen -> Orders fuer morgen, Stops nachziehen

Start:        python backtest_mit_risiko.py
Ohne Internet: python backtest_mit_risiko.py --demo   (kuenstliche Kurse, nur zum Ausprobieren)
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from erster_backtest import kennzahlen
from risiko import (Order, Position, RisikoEinstellungen, RisikoManager, atr,
                    lade_termine)

# ---- Einstellungen ----
WERTE = {                 # Ticker -> Markt (fuer das Exposure-Budget je Markt)
    "SPY": "Aktien USA",
    "QQQ": "Aktien USA",
    "GLD": "Rohstoffe",
    "TLT": "Anleihen",
}
START = "2005-01-01"
SMA_TAGE = 200
KOSTEN = 0.001            # 0,1 % pro Kauf/Verkauf (Gebuehr + halber Spread)
START_KAPITAL = 10_000
STRATEGIE = "SMA200"
ORDNER = Path(__file__).parent


def lade_ohlc(ticker: list[str], start: str) -> dict[str, pd.DataFrame]:
    import yfinance as yf
    roh = yf.download(ticker, start=start, auto_adjust=True, progress=False, group_by="ticker")
    if roh.empty:
        raise SystemExit("Keine Daten erhalten. Internet pruefen oder mit --demo starten.")
    daten = {t: roh[t][["Open", "High", "Low", "Close"]] for t in ticker}
    return _angleichen(daten)


def demo_daten(ticker: list[str], start: str, tage: int = 3000, seed: int = 1) -> dict[str, pd.DataFrame]:
    """Kuenstliche, teilweise korrelierte Kurse - nur damit der Code ohne Internet laeuft."""
    rng = np.random.default_rng(seed)
    index = pd.bdate_range(start, periods=tage)
    markt = rng.normal(0.0003, 0.011, tage)
    daten = {}
    for i, t in enumerate(ticker):
        eigen = rng.normal(0.0002, 0.009, tage)
        anteil = 0.9 if i < 2 else 0.1                  # die ersten zwei laufen fast gleich
        r = anteil * markt + (1 - anteil) * eigen
        close = 100 * np.exp(np.cumsum(r))
        open_ = close * np.exp(rng.normal(0, 0.004, tage))
        high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.006, tage)))
        low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.006, tage)))
        daten[t] = pd.DataFrame({"Open": open_, "High": high, "Low": low, "Close": close}, index=index)
    return daten


def _angleichen(daten: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Nur Tage behalten, an denen ALLE Werte Kurse haben."""
    gemeinsam = None
    for df in daten.values():
        idx = df.dropna().index
        gemeinsam = idx if gemeinsam is None else gemeinsam.intersection(idx)
    return {t: df.loc[gemeinsam] for t, df in daten.items()}


def _kurz(grund: str) -> str:
    """Ablehnungsgrund der Risiko-Schicht -> kurzer Name fuer die Statistik."""
    for wort, name in (("Notaus", "Notaus"), ("Kaufsperre", "Kaufsperre"), ("Drawdown-Sperre", "Drawdown-Sperre"),
                       ("Tagesverlust-Sperre", "Tagesverlust-Pause"), ("Event-Sperre", "Termin-Sperre"),
                       ("Spread", "Spread-Schutz")):
        if wort in grund:
            return name
    if "Menge 0" in grund:                               # welches Budget hat die Order auf 0 gekuerzt?
        for teil in grund.split("; ")[1:]:
            if "auf 0 gekuerzt" in teil:
                for wort, name in (("Exposure-Budget Konto", "Konto schon voll investiert"),
                                   ("Exposure-Budget Markt", "Markt-Budget voll"),
                                   ("Exposure-Budget Strategie", "Strategie-Budget voll"),
                                   ("Gesamtrisiko", "Risiko-Budget voll"), ("Klumpenrisiko", "Klumpen-Budget voll")):
                    if wort in teil:
                        return name
        return "Menge 0 (schon ein Stueck waere zu gross)"
    return grund


def backtest(daten: dict[str, pd.DataFrame], risiko: RisikoManager,
             sma_tage: int = SMA_TAGE, kosten: float = KOSTEN, *, gebuehr_fix: float = 0.0,
             wiedereinstieg_sperre: bool = True, stops_aktiv: bool = True,
             stop_nachziehen: bool = True) -> pd.DataFrame:
    """sma_tage und kosten sind optional (Standard wie oben). validierung_starten.py
    nutzt sie, um andere SMA-Laengen und Kostenmodelle durch die Risiko-Schicht zu schicken.
    gebuehr_fix: feste Gebuehr je ausgefuehrter Order in Konto-Waehrung (Kauf, Verkauf, Stop). Standard 0.
    Wer mit der einfachen Regel aus validierung.py vergleicht, muss sie mitgeben, sonst rechnet dieser
    Backtest mit weniger Kosten als die einfache Regel.

    Die drei Schalter am Ende gibt es nur fuer risiko_diagnose.py: Jeder schaltet EINEN Baustein ab,
    um zu messen, was er kostet. Standard = alles an = das Verhalten wie bisher. Eine Ausnahme seit dem
    20.11.2026: Mit ganze_stuecke=False wird die Grenze "nicht mehr als das Bargeld" nicht mehr auf ganze
    Stuecke abgerundet (vorher immer). Mit den Standard-Einstellungen ist das Ergebnis exakt das alte.
      wiedereinstieg_sperre  nach einem Stop erst wieder kaufen, wenn der Kurs einmal unter dem SMA war
      stops_aktiv            Stop-Loss im Tagesverlauf ausloesen
      stop_nachziehen        den Stop jeden Abend nachziehen (Trailing Stop)
    Zwei Einstellungen der Risiko-Schicht wirken hier genauso wie im Paper Trading (siehe risiko.NOTBREMSE):
      e.stop_nachziehen=False        der Stop bleibt, wo er beim Kauf lag
      e.sperre_nach_stop_tage=N      nach einem Stop wird an N Abenden nicht neu bestellt (der Abend des
                                     Stop-Tages zaehlt mit). Am Abend des N-ten Handelstags danach darf die
                                     Regel wieder bestellen, gekauft wird also fruehestens am Tag N+1 nach
                                     dem Stop. Diese Pause endet NUR durch Zeit: Sagt die Regel zwischendurch
                                     "raus" und wieder "rein", bleibt sie trotzdem bis zum Ende bestehen.

    Rueckgabe: Tabelle je Tag (konto, positionen, investiert = Anteil des Kontos in Positionen).
    In .attrs steht die Statistik: trades, stops, signal_tage, ohne_position (warum trotz Signal keine
    Position), einstiege (Groesse je Kauf als Anteil am Konto), haltedauer (Tage), dd_sperre_tage."""
    e = risiko.e
    ticker = list(daten)
    index = daten[ticker[0]].index
    close = pd.DataFrame({t: daten[t]["Close"] for t in ticker})
    sma = close.rolling(sma_tage).mean()
    atr_df = pd.DataFrame({t: atr(daten[t]["High"], daten[t]["Low"], daten[t]["Close"], e.atr_tage)
                           for t in ticker})
    korr_alle = close.pct_change().rolling(e.korrelation_tage).corr()

    kasse = float(START_KAPITAL)
    positionen: dict[str, Position] = {}
    orders: list[Order] = []
    kontoverlauf = []
    trades = 0
    ausgestoppt = set()   # nach einem Stop erst wieder einsteigen, wenn der Kurs einmal unter dem SMA war
    frei_ab: dict[str, int] = {}     # nur mit e.sperre_nach_stop_tage: Tag (Nummer), an dessen Abend die Pause endet
    # Nur Statistik (aendert nichts am Ablauf): siehe Docstring
    stops, signal_tage, dd_sperre_tage = 0, 0, 0
    ohne_position: dict[str, int] = {}
    einstiege, haltedauer, gekauft_am = [], [], {}

    for i, datum in enumerate(index):
        tag = {t: daten[t].loc[datum] for t in ticker}
        nicht_gekauft, heute_gestoppt = {}, set()        # Ticker -> warum aus der Order keine Position wurde

        # 10 Kill Switch: Datencheck
        daten_ok = all(risiko.pruefe_kurs(t, float(tag[t]["Open"]),
                                          float(close[t].iloc[i - 1]) if i else None) for t in ticker)
        if daten_ok:
            risiko.erfolg_melden()

        # --- 1. Eroeffnung: Orders von gestern ausfuehren
        konto_open = kasse + sum(p.menge * float(tag[p.ticker]["Open"]) for p in positionen.values())
        korrelationen = korr_alle.loc[index[i - 1]] if i else None
        for order in orders:
            o = tag[order.ticker]
            if not order.oeffnet:                         # Verkaufen
                p = positionen.pop(order.ticker, None)
                if p:
                    kasse += p.menge * float(o["Open"]) * (1 - kosten) - gebuehr_fix
                    trades += 1
                    haltedauer.append(i - gekauft_am.pop(order.ticker, i))
                continue
            ent = risiko.pruefe_order(order, datum, positionen, konto_open,
                                      spread=kosten * 2, normaler_spread=kosten * 2,
                                      korrelationen=korrelationen)
            if not ent.erlaubt:
                nicht_gekauft[order.ticker] = _kurz(ent.gruende[0])
                continue
            # 7 Slippage: Limit-Kauf. Oeffnet der Kurs zu hoch, warten wir, ob er
            # im Tagesverlauf noch aufs Limit faellt - sonst keine Ausfuehrung.
            limit = risiko.limitkurs(order)
            if float(o["Open"]) <= limit:
                preis = float(o["Open"])
            elif float(o["Low"]) <= limit:
                preis = limit
            else:
                risiko._log(f"{datum.date()} {order.ticker}: Slippage-Schutz, Open "
                            f"{float(o['Open']):.2f} > Limit {limit:.2f} - nicht gekauft")
                nicht_gekauft[order.ticker] = "Limit nicht erreicht (Slippage-Schutz)"
                continue
            risiko.pruefe_fill(order, preis)
            bezahlbar = (kasse - gebuehr_fix) / (preis * (1 + kosten))         # nicht mehr als Cash
            menge = min(ent.menge, np.floor(bezahlbar) if e.ganze_stuecke else bezahlbar)
            if menge <= 0:
                nicht_gekauft[order.ticker] = "kein Geld in der Kasse"
                continue
            kasse -= menge * preis * (1 + kosten) + gebuehr_fix
            positionen[order.ticker] = Position(order.ticker, menge, preis, order.stop,
                                                order.markt, order.strategie)
            trades += 1
            einstiege.append(menge * preis / konto_open)
            gekauft_am[order.ticker] = i
        orders = []

        # --- 2. Stops im Tagesverlauf
        for t, p in list(positionen.items()):
            if stops_aktiv and float(tag[t]["Low"]) <= p.stop:
                preis = min(float(tag[t]["Open"]), p.stop)   # Kursluecke: schlechter als Stop
                kasse += p.menge * preis * (1 - kosten) - gebuehr_fix
                risiko._log(f"{datum.date()} {t}: Stop bei {preis:.2f} ausgeloest")
                del positionen[t]
                if wiedereinstieg_sperre:
                    ausgestoppt.add(t)
                    if e.sperre_nach_stop_tage is not None:
                        frei_ab[t] = i + e.sperre_nach_stop_tage
                heute_gestoppt.add(t)
                trades += 1
                stops += 1
                haltedauer.append(i - gekauft_am.pop(t, i))

        # --- 3. Schluss: bewerten
        for t, p in positionen.items():
            p.kurs = float(tag[t]["Close"])
        konto = kasse + sum(p.menge * p.kurs for p in positionen.values())
        risiko.update(datum, konto)
        kontoverlauf.append((datum, konto, len(positionen), 1 - kasse / konto if konto > 0 else 0.0))
        dd_sperre_tage += int(risiko.dd_gesperrt)

        # --- 4. Signale fuer morgen
        for t in ticker:
            if pd.isna(sma[t].iloc[i]) or pd.isna(atr_df[t].iloc[i]):
                continue
            kurs, a = float(close[t].iloc[i]), float(atr_df[t].iloc[i])
            ueber_sma = kurs > sma[t].iloc[i]
            if t in frei_ab:                             # Pause mit fester Dauer: Sie endet nur durch Zeit
                if i >= frei_ab[t]:
                    ausgestoppt.discard(t)
                    del frei_ab[t]
            elif not ueber_sma:                          # Standard: Die Regel hat einmal "raus" gesagt
                ausgestoppt.discard(t)
            if ueber_sma:                                # Statistik: Signal an - und wenn keine Position: warum?
                signal_tage += 1
                if t not in positionen:
                    grund = ("heute ausgestoppt" if t in heute_gestoppt
                             else "Wiedereinstiegs-Sperre nach Stop" if t in ausgestoppt
                             else nicht_gekauft.get(t, "Order fuer morgen (ein Tag Verzug)"))
                    ohne_position[grund] = ohne_position.get(grund, 0) + 1
            if t in positionen:
                if not ueber_sma:
                    orders.append(Order(t, -1, kurs, oeffnet=False))
                elif stop_nachziehen and e.stop_nachziehen:
                    risiko.nachziehen(positionen[t], kurs, a)          # 3 Trailing Stop
            elif ueber_sma and t not in ausgestoppt:
                orders.append(Order(t, +1, kurs, stop=risiko.stop_kurs(kurs, a),
                                    markt=WERTE.get(t, "unbekannt"), strategie=STRATEGIE))

    df = pd.DataFrame(kontoverlauf, columns=["datum", "konto", "positionen", "investiert"]).set_index("datum")
    df.attrs.update(trades=trades, stops=stops, signal_tage=signal_tage, ohne_position=ohne_position,
                    einstiege=einstiege, haltedauer=haltedauer, dd_sperre_tage=dd_sperre_tage)
    return df


def auswertung(df: pd.DataFrame, daten: dict[str, pd.DataFrame], risiko: RisikoManager):
    start = df.index[SMA_TAGE]
    df = df.loc[start:]
    halten = pd.DataFrame({t: d["Close"] for t, d in daten.items()}).loc[start:].pct_change().mean(axis=1)
    print(f"\nZeitraum {df.index[0].date()} bis {df.index[-1].date()}, Trades: {df.attrs.get('trades')}")
    print(f"Endkapital: {df['konto'].iloc[-1]:,.0f} (Start {START_KAPITAL:,})")
    print(pd.DataFrame({
        "SMA200 mit Risiko": kennzahlen(df["konto"].pct_change().fillna(0)),
        "Gleichgewichtet halten": kennzahlen(halten.fillna(0)),
    }))
    zaehler = {}
    for zeile in risiko.protokoll:
        for stichwort in ["Exposure-Budget", "Gesamtrisiko", "Klumpenrisiko", "halbe Groesse", "Event-Sperre",
                          "Tagesverlust", "neue Trades gesperrt", "Spread", "Slippage-Schutz",
                          "Stop bei", "NOTAUS", "KAUFSPERRE", "Technischer Fehler"]:
            if stichwort in zeile:
                zaehler[stichwort] = zaehler.get(stichwort, 0) + 1
    print("\nWas die Risiko-Schicht getan hat:", zaehler or "nichts")
    print("Letzte Eintraege im Protokoll:")
    for zeile in risiko.protokoll[-8:]:
        print("  ", zeile)


if __name__ == "__main__":
    demo = "--demo" in sys.argv
    daten = demo_daten(list(WERTE), "2015-01-01") if demo else lade_ohlc(list(WERTE), START)
    if not demo:
        # Echte Kurse: Die letzten 20 % der Zeit bleiben zu (Holdout). SPY und GLD stehen mit SMA 200 auch in
        # der Regel-Zentrale. Ihre Schlusspruefung waere nicht mehr blind, wenn die Kurve hier bis heute liefe.
        import validierung
        daten, holdout_start = validierung.teile_holdout(daten, 0.2)
        print(f"Die Zeit ab {holdout_start.date()} bleibt zu (Holdout, die letzten 20 %). Sie gehoert der "
              f"Schlusspruefung in regeln_pruefen.py.")
    termine_datei = ORDNER / "termine.csv"
    risiko = RisikoManager(RisikoEinstellungen(),
                           termine=lade_termine(termine_datei) if termine_datei.exists() else [])
    df = backtest(daten, risiko)
    auswertung(df, daten, risiko)

    (ORDNER / "risiko_protokoll.txt").write_text("\n".join(risiko.protokoll), encoding="utf-8")
    print("\nKomplettes Protokoll: risiko_protokoll.txt")

    if not demo:
        import matplotlib.pyplot as plt
        df["konto"].plot(logy=True, title="SMA200 mit Risiko-Schicht")
        plt.ylabel("Kontowert (log)")
        plt.tight_layout()
        plt.show()
