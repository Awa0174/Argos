"""Lesendes MT5-Werkzeug für Datumsabdeckung und Ausführungsdaten."""
import argparse
import datetime as dt
from pathlib import Path

import pandas as pd

from echtdaten import archiv
from ereignisse import kalender
from intraday.studie import (ORDERFRIST, REFERENZALTER, ausfuehrungsquote, kontrollpunkte, lade_zeitraum,
                             referenzquote, ticks_tabelle, zeitpunkt)
from validierung import schreibe_sicher


RAHMEN = {"M1": 1, "M5": 5, "M30": 30}
SYMBOLFELDER = ("trade_mode", "trade_contract_size", "trade_tick_size",
                "trade_tick_value", "point", "swap_mode", "swap_long", "swap_short")
ORDNER = Path(__file__).resolve().parent / "ergebnisse"


def zeitgrenzen(mt5, symbol, *, namen=RAHMEN):
    """Terminalhistorie zählen. Ausschließlich Zeitspalten der Randkerzen lesen."""
    ausgabe = {}
    for name in namen:
        rahmen = getattr(mt5, "TIMEFRAME_" + name)
        letzte = mt5.copy_rates_from_pos(symbol, rahmen, 0, 1)
        if letzte is None or len(letzte) == 0:
            ausgabe[name] = None
            continue
        # MT5 bietet in Python keinen Aufruf für das Datum der ersten geladenen Kerze.
        # Positionssuche mit Zweierpotenzen und anschließend binär eingrenzen.
        gut, leer = 0, 1
        while True:
            probe = mt5.copy_rates_from_pos(symbol, rahmen, leer, 1)
            if probe is None or len(probe) == 0:
                break
            gut, leer = leer, leer * 2
        while leer - gut > 1:
            mitte = (leer + gut) // 2
            probe = mt5.copy_rates_from_pos(symbol, rahmen, mitte, 1)
            if probe is not None and len(probe):
                gut = mitte
            else:
                leer = mitte
        erste = mt5.copy_rates_from_pos(symbol, rahmen, gut, 1)
        if erste is None or not len(erste):
            raise RuntimeError("MT5-Historie hat sich während der Randabfrage geändert. Bitte erneut prüfen.")
        ausgabe[name] = (
            pd.to_datetime(int(erste[0]["time"]), unit="s", utc=True).tz_convert(kalender.ZONE),
            pd.to_datetime(int(letzte[0]["time"]), unit="s", utc=True).tz_convert(kalender.ZONE),
            gut + 1,
        )
    return ausgabe


def fehlende_kerzen(kerzen, tage, minuten):
    vorhanden = pd.DatetimeIndex(kerzen)
    return pd.Series({
        tag: len(pd.date_range(kalender.eroeffnung(tag), kalender.schluss(tag),
                               freq=f"{minuten}min", inclusive="left").difference(vorhanden))
        for tag in tage
    }, dtype=int)


def _tickprobe(mt5, symbol, anker, name, schluss):
    referenz = name in {"schluss_vortag", "signal"}
    von = anker - REFERENZALTER if referenz else anker
    bis = anker - pd.Timedelta(milliseconds=1) if referenz else min(anker + ORDERFRIST, schluss - pd.Timedelta(milliseconds=1))
    roh = mt5.copy_ticks_range(symbol, von.to_pydatetime(), bis.to_pydatetime(), mt5.COPY_TICKS_INFO)
    ticks = ticks_tabelle(roh)
    ticks = ticks.loc[von:bis]
    quote = (referenzquote(ticks, anker, REFERENZALTER) if referenz
             else ausfuehrungsquote(ticks, anker, ORDERFRIST, schluss))
    spread = 10_000 * (quote.ask - quote.bid) / ((quote.ask + quote.bid) / 2) if quote is not None else None
    return ticks, spread, roh is None


def spaete_signalquotes(mt5, von, bis, zeitraum):
    """Nur die Minute vor 15:30 NY abrufen, unabhängig von den vorhandenen Fills."""
    zeitraum.pruefen(von, bis)
    zeilen = []
    brauchbar = 0
    abruf_fehler = 0
    for tag in kalender.handelstage(von, bis):
        if kalender.ist_kurzer_tag(tag):
            continue
        anker = zeitpunkt(tag, "einstieg")
        ticks, spread, fehler = _tickprobe(mt5, "US500", anker, "signal", kalender.schluss(tag))
        abruf_fehler += int(fehler)
        brauchbar += int(spread is not None)
        if not ticks.empty:
            zeilen.append(ticks.reset_index()[["zeit_utc", "bid", "ask"]])
    if not brauchbar:
        raise RuntimeError(f"MT5 lieferte keinen gültigen Quote vor 15:30 Uhr. Abruffehler: {abruf_fehler}")
    return pd.concat(zeilen, ignore_index=True), brauchbar, abruf_fehler


def datencheck(mt5, symbol, von, bis, zeitraum, vollstaendig, sichern):
    zeitraum.pruefen(von, bis)
    tage = kalender.handelstage(von, bis)
    tage = pd.DatetimeIndex([tag for tag in tage if kalender.schluss(tag) < pd.Timestamp.now(tz="UTC")])
    if tage.empty:
        raise ValueError("Keine abgeschlossene US-Sitzung im gewählten Zeitraum.")
    spez = mt5.symbol_info(symbol)
    if spez is None:
        raise ValueError(f"Symbol {symbol} fehlt im Terminal.")
    felder = {feld: getattr(spez, feld, None) for feld in SYMBOLFELDER}
    modus = {0: "gesperrt", 1: "nur Long", 2: "nur Short", 3: "nur Schließen", 4: "beide Richtungen"}
    terminal = mt5.terminal_info()
    namen = ", ".join(sorted(s.name for s in mt5.symbols_get() or ()))
    text = [f"# Intraday-Datencheck · {symbol}", "",
            f"Abgeschlossene Sitzungen {tage[0].date()} bis {tage[-1].date()}",
            f"Zeitzone der Sitzungen {kalender.ZONE}, Archivzeit UTC",
            f"Terminal-Maxbars {getattr(terminal, 'maxbars', 'unbekannt')}",
            f"Broker-Handelsmodus {modus.get(felder['trade_mode'], 'unbekannt')}",
            f"Sichtbare Symbole {namen or 'unbekannt'}", "",
            "Spezifikation " + ", ".join(f"{k}={v}" for k, v in felder.items()),
            "Die NYSE-Zeiten definieren das Prüffenster. Broker-Sitzungen separat verifizieren.", ""]
    for name, minuten in RAHMEN.items():
        roh = mt5.copy_rates_range(symbol, getattr(mt5, "TIMEFRAME_" + name),
                                   kalender.eroeffnung(tage[0]).to_pydatetime().astimezone(dt.timezone.utc),
                                   (kalender.schluss(tage[-1]) - pd.Timedelta(seconds=1)).to_pydatetime().astimezone(dt.timezone.utc))
        if roh is None or len(roh) == 0:
            text.append(f"## {name} · keine Kerzen im abgefragten Fenster")
            continue
        df = pd.DataFrame(roh)
        zeit = pd.to_datetime(df.time, unit="s", utc=True)
        lokal = zeit.dt.tz_convert(kalender.ZONE)
        if not all(von <= tag <= bis for tag in lokal.dt.date.unique()):
            raise ValueError("MT5 hat Kerzen außerhalb des erlaubten Datumsfensters geliefert.")
        df = df.assign(zeit_utc=zeit)
        sichern(name, df)
        fehlt = fehlende_kerzen(zeit, tage, minuten)
        text.extend([f"## {name}", f"{len(df)} Kerzen von {zeit.min()} bis {zeit.max()}. "
                     f"{int((fehlt == 0).sum())}/{len(fehlt)} Sitzungen vollständig.",
                     f"Doppelte Kerzenzeitpunkte {int(zeit.duplicated().sum())}."])
        for monat, gruppe in fehlt.groupby(fehlt.index.to_period("M")):
            text.append(f"- {monat} · {int((gruppe == 0).sum())}/{len(gruppe)} vollständig, {int(gruppe.sum())} Kerzen fehlen")
        raster = pd.DatetimeIndex([moment for tag in tage for moment in
                                   pd.date_range(kalender.eroeffnung(tag), kalender.schluss(tag),
                                                 freq=f"{minuten}min", inclusive="left")])
        spreads = df.loc[(df.spread >= 0) & zeit.isin(raster), "spread"].groupby(lokal.dt.strftime("%H:%M")).agg(
            anzahl="size", median="median", p95=lambda s: s.quantile(.95))
        sichern(name + "_kerzenspread", spreads.reset_index(names="uhrzeit_ny"))
        text.append("Kerzenspread je Uhrzeit in Punkten im Archiv, separate Tickprüfung unten.")
    normale = pd.DatetimeIndex([tag for tag in tage if not kalender.ist_kurzer_tag(tag)])
    if vollstaendig or normale.empty:
        stichprobe = normale
    else:
        stichprobe = pd.DatetimeIndex(
            [tag for _, monat in pd.Series(normale, index=normale).groupby(normale.to_period("M"))
             for tag in monat.iloc[sorted({0, len(monat)//2, len(monat)-1})]])
    zeilen, alle_ticks = [], []
    alle_tage = kalender.handelstage(von - dt.timedelta(days=14), bis)
    for tag in stichprobe:
        vortag = alle_tage[alle_tage.get_loc(tag) - 1]
        for name, anker in kontrollpunkte(tag, vortag).items():
            if anker.tz_convert(kalender.ZONE).date() < zeitraum.beginn:
                continue
            ticks, spread, fehler = _tickprobe(mt5, symbol, anker, name, kalender.schluss(tag))
            zeilen.append({"sitzung": tag.date(), "punkt": name, "anker_utc": anker,
                           "spread_bp": spread, "abruf_fehler": fehler})
            if len(ticks):
                alle_ticks.append(ticks.reset_index().assign(sitzung=tag.date(), punkt=name))
    text.extend(["", "## Historische Quote-Fenster",
                 f"{len(stichprobe)}/{len(normale)} reguläre Sitzungen geprüft. "
                 + ("Vollprüfung." if vollstaendig else "Stichprobe über die verfügbaren Monate.")])
    if zeilen:
        df = pd.DataFrame(zeilen)
        sichern("quote_abdeckung", df)
        if alle_ticks:
            sichern("ticks", pd.concat(alle_ticks, ignore_index=True))
        voll = df.groupby("sitzung").spread_bp.count().eq(4)
        text.append(f"Alle vier Fenster brauchbar · {int(voll.sum())}/{len(stichprobe)} Sitzungen.")
        for name, gruppe in df.groupby("punkt"):
            werte = gruppe.spread_bp.dropna()
            spread = f"Median {werte.median():.2f} bp, P95 {werte.quantile(.95):.2f} bp" if len(werte) else "keine gültigen Spreads"
            text.append(f"- {name} · {len(werte)}/{len(stichprobe)} brauchbar, {int(gruppe.abruf_fehler.sum())} Abruffehler, {spread}")
    return "\n".join(text) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="US500")
    parser.add_argument("--nur-datumsgrenzen", action="store_true",
                        help="Berichtet nur Randzeitpunkte und Kerzenzahl der Terminalhistorie")
    parser.add_argument("--von", type=dt.date.fromisoformat)
    parser.add_argument("--bis", type=dt.date.fromisoformat)
    parser.add_argument("--alle-quote-fenster", action="store_true")
    args = parser.parse_args()
    if not args.nur_datumsgrenzen:
        try:
            zeitraum = lade_zeitraum()
            von = args.von or zeitraum.beginn
            bis = args.bis or zeitraum.holdout - dt.timedelta(days=1)
            zeitraum.pruefen(von, bis)
        except (OSError, ValueError, KeyError) as fehler:
            parser.exit(1, f"{fehler}\n")
    try:
        import MetaTrader5 as mt5
    except ImportError as fehler:
        parser.exit(1, f"MT5-Python-Modul fehlt: {fehler}\n")
    if not mt5.initialize():
        parser.exit(1, f"MT5-Verbindung fehlgeschlagen, Fehlercode {mt5.last_error()[0]}.\n")
    try:
        if not mt5.symbol_select(args.symbol, True):
            parser.exit(1, f"{args.symbol}: nicht im Terminal auswählbar.\n")
        if args.nur_datumsgrenzen:
            for name, werte in zeitgrenzen(mt5, args.symbol).items():
                print(f"{name}: {werte[0]} bis {werte[1]}, {werte[2]} Kerzen" if werte else f"{name}: keine sichtbare Historie")
            return
        jetzt = archiv.jetzt_utc()
        dateien = []

        def sichern(name, daten):
            inhalt = daten.to_csv(index=False, lineterminator="\n").encode("utf-8")
            pfad = archiv.ablegen("mt5_intraday", f"{args.symbol}_{name}", inhalt, "csv", zeit=jetzt)
            dateien.append(str(pfad.relative_to(archiv.ORDNER)))

        text = datencheck(mt5, args.symbol, von, bis, zeitraum, args.alle_quote_fenster, sichern)
        ORDNER.mkdir(parents=True, exist_ok=True)
        ziel = ORDNER / f"datencheck_{jetzt:%Y%m%dT%H%M%SZ}.md"
        schreibe_sicher(ziel, text + "\n## Archiv\n" + "\n".join(f"- {pfad}" for pfad in dateien) + "\n")
        print(text)
        print(ziel)
    finally:
        mt5.shutdown()


if __name__ == "__main__":
    main()
