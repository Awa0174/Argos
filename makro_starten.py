"""
Makro und Zentralbanken (Kategorie D, Punkte 31 bis 35) in einem Durchlauf, mit Validierung.

Start (PowerShell, im Ordner trading_ki, .venv aktiv):
  python makro_starten.py --demo          ohne Internet und ohne Schluessel, alles KUENSTLICH
  python makro_starten.py                 echte Daten von FRED/ALFRED (braucht FRED_API_KEY)
  python makro_starten.py --neu-laden     FRED-Daten neu holen statt aus makro_cache/
  python makro_starten.py --texte-laden   vorher Fed-Statements von federalreserve.gov holen
  python makro_starten.py --termine       termine_makro.csv (CPI- und Arbeitsmarkt-Termine) schreiben
  python makro_starten.py --demo --holdout   Holdout-Schalter, nur noch mit --demo als Funktionstest.
                                          Mit echten Daten: python regeln_pruefen.py --holdout "Regelname"

Ergebnis steht auch in makro_bericht.txt.
"""
import json
import sys
from pathlib import Path

import pandas as pd

import makro_daten as md
import makro_signale as ms
import makro_strategie as mst
import validierung as v
import zentralbank_sprache as zs

ORDNER = Path(__file__).parent
TICKER = "GLD"
START = "2005-01-01"
KOSTEN = v.KostenModell()
HOLDOUT_ANTEIL = 0.2
GITTER = v.parameter_gitter(signal=list(mst.SIGNAL_GRUPPEN), schwelle=[0.0])   # 4 Versuche

bericht: list[str] = []


def sag(text: str = ""):
    print(text)
    bericht.append(str(text))


def ueberschrift(text: str):
    sag()
    sag("=" * 78)
    sag(text)
    sag("=" * 78)


def lade(demo: bool, neu_laden: bool, max_alter_stunden: float | None = None,
         gescheitert: dict | None = None) -> tuple[dict, dict]:
    """Rueckgabe: (quellen, kurse).
    max_alter_stunden: FRED-Reihen, deren Datei im Cache aelter ist, werden erneuert (None = nie von selbst).
    gescheitert: hier traegt sich ein, was sich nicht erneuern liess (Reihe -> Grund); dann gilt der alte Stand."""
    if demo:
        import makro_demo
        from backtest_mit_risiko import demo_daten
        quellen = makro_demo.demo_makro()
        quellen["texte"] = makro_demo.demo_texte()
        kurse = demo_daten([TICKER], "2005-01-03", tage=5400, seed=11)
        return quellen, kurse
    quellen = {}
    gescheitert = {} if gescheitert is None else gescheitert
    for name, fred_id in mst.FRED_ID.items():
        print(f"  lade {fred_id} ({name}) ...")
        # Ist FRED gerade nicht erreichbar, nicht bei jeder weiteren Reihe wieder lange warten
        frist = None if gescheitert else max_alter_stunden
        quellen[name] = md.lade_vintages(fred_id, neu_laden=neu_laden, max_alter_stunden=frist,
                                         gescheitert=gescheitert)
    quellen["texte"] = zs.lade_texte()
    from backtest_mit_risiko import lade_ohlc
    return quellen, lade_ohlc([TICKER], START)


def main():
    demo = "--demo" in sys.argv
    if "--holdout" in sys.argv:
        v.holdout_tuer_pruefen(demo)                 # mit echten Daten: nur noch ueber regeln_pruefen.py
    if "--texte-laden" in sys.argv and not demo:
        print("Lade Fed-Statements ...")
        print(f"  {zs.fed_statements_herunterladen()} neue Texte gespeichert")
    if "--termine" in sys.argv and not demo:
        md.termine_csv_schreiben({"US-Inflation CPI": md.lade_veroeffentlichungstermine(10),
                                  "US-Arbeitsmarktbericht": md.lade_veroeffentlichungstermine(50)},
                                 ORDNER / "termine_makro.csv", ab="2025-01-01")
        print("termine_makro.csv geschrieben (termine.csv bleibt unveraendert)")

    quellen, kurse = lade(demo, "--neu-laden" in sys.argv)
    tage = kurse[TICKER].index
    sag(f"Kurse: {TICKER} {tage[0].date()} bis {tage[-1].date()}  "
        f"({'KUENSTLICH' if demo else 'Yahoo'}),  Makro: {'KUENSTLICH' if demo else 'FRED/ALFRED'}")
    for name, r in quellen.items():
        if isinstance(r, md.VintageReihe):
            sag(f"  {name:<22} {len(r.vintage_daten()):5d} Datenstaende, "
                f"Daten bis {r.aktuell().index[-1].date()}")
    texte = quellen.get("texte")
    sag(f"  {'Zentralbank-Texte':<22} {0 if texte is None else len(texte):5d}")

    # ------------------------------------------------------------ 32
    ueberschrift("32  Veroeffentlichungszeiten: wann war welche Zahl WIRKLICH bekannt?")
    for name in ["PAYEMS", "Gesamt"]:
        if name in quellen:
            fid = mst.FRED_ID[name]
            erst = quellen[name].erstveroeffentlichung()
            sag(f"  {fid:<10} {md.VEROEFFENTLICHUNG[fid][1]}")
            sag(f"             Verzug Monat -> Veroeffentlichung: Median {erst['verzug_tage'].median():.0f} Tage, "
                f"Uhrzeit {md.uhrzeit_von(fid)} New York -> zaehlt ab Schlusskurs desselben Tages")
    sag("\n  Was waere, wenn man es FALSCH macht (heutige Daten ab Monatsbeginn benutzt)?")
    if "PAYEMS" in quellen:
        vg = md.zeitreihen_vergleich(quellen["PAYEMS"], ms.monatsveraenderung, tage, "08:30")
        for k, w in vg.items():
            sag(f"    {k:<42} {w:10.3f}" if isinstance(w, float) else f"    {k:<42} {w}")

    sag("\n  Zukunfts-Test der Makro-Merkmale (ganzes Archiv vs. Archiv von damals):")
    def bauen(q):
        return mst.baue_merkmale(q, tage, mit_nowcast=False)
    fehler_makro = md.pruefe_makro_lookahead(bauen, quellen, tage, stichproben=6)
    sag("  OK - kein Merkmal nutzt Daten, die es am jeweiligen Tag noch nicht gab." if not fehler_makro
        else "  FEHLER:\n    " + "\n    ".join(fehler_makro))
    if fehler_makro:
        sys.exit("Abbruch: Makro-Merkmale schauen in die Zukunft.")

    # ------------------------------------------------------------ 34
    if "PAYEMS" in quellen:
        ueberschrift("34  Arbeitsmarkt: wie verlaesslich ist die erste Meldung?")
        rt = ms.revisionstabelle(quellen["PAYEMS"])
        for k, w in ms.revisions_statistik(rt).items():
            sag(f"  {k:<36} {w:10.2f}" if isinstance(w, float) else f"  {k:<36} {w}")
        sag("  (Einheit: Tausend Stellen. Letzte Monate, Erstmeldung vs. heute:)")
        sag(rt.tail(6).round(0).to_string())

    # ------------------------------------------------------------ 33
    teile = {n: quellen[n] for n in ["Gesamt", *ms.CPI_GEWICHTE] if n in quellen}
    if teile:
        ueberschrift("33  Inflation nach Bestandteilen (Stand heute, Raten in %)")
        sag(ms.komponenten_tabelle(teile).to_string(float_format=lambda x: f"{x:7.2f}"))
        nowcast = None
        if "Energie" in quellen and "GASREGW" in quellen:
            nowcast = ms.energie_nowcast(quellen["Energie"], quellen["GASREGW"])
            tr = ms.nowcast_treffsicherheit(nowcast, quellen["Energie"])
            if len(tr):
                sag(f"\n  Energie-Nowcast aus Benzinpreisen, {len(tr)} Monate, jeweils VOR der Meldung geschaetzt:")
                sag(f"    mittlerer Fehler Nowcast:            {tr['fehler_nowcast'].abs().mean():.2f} Prozentpunkte")
                sag(f"    mittlerer Fehler 'wie letzte Monate': {tr['fehler_naiv'].abs().mean():.2f} Prozentpunkte")
            if len(nowcast):
                z = nowcast.iloc[-1]
                sag(f"    Letzte Schaetzung (fuer {pd.Timestamp(z['zielmonat']).strftime('%Y-%m')}): "
                    f"Energie {z['prognose']:+.2f} % zum Vormonat")

        # -------------------------------------------------------- 31
        ueberschrift("31  Ueberraschungen: gemeldet vs. erwartet")
        konsens = ms.lade_konsens(ORDNER / "konsens.csv")
        sag(f"  konsens.csv: {len(konsens)} eigene Konsenswerte" if len(konsens)
            else "  konsens.csv nicht gefunden -> nur Modell-Erwartung (siehe Anleitung)")
        if "Gesamt" in quellen:
            erw = ms.cpi_erwartung(teile, quellen["Gesamt"], nowcast)
            u = ms.ueberraschungen(ms.neue_werte(quellen["Gesamt"], ms.prozent_zum_vormonat), erw,
                                   konsens, "CPIAUCSL")
            sag("  CPI gesamt (% zum Vormonat), letzte 6 Meldungen:")
            sag(u[["veroeffentlicht", "monat", "erstwert", "erwartung", "quelle", "z"]].tail(6)
                .to_string(index=False, float_format=lambda x: f"{x:6.2f}"))
        if "PAYEMS" in quellen:
            u = ms.ueberraschungen(ms.neue_werte(quellen["PAYEMS"]), None, konsens, "PAYEMS")
            sag("\n  Arbeitsmarkt (Tausend neue Stellen), letzte 6 Meldungen:")
            sag(u[["veroeffentlicht", "monat", "erstwert", "erwartung", "quelle", "z"]].tail(6)
                .to_string(index=False, float_format=lambda x: f"{x:7.1f}"))
    else:
        konsens = None

    # ------------------------------------------------------------ 35
    if texte is not None and len(texte):
        ueberschrift("35  Zentralbank-Sprache")
        a = zs.analyse(texte)
        sag(a[["bank", "datum", "haltung", "falke", "taube", "aehnlichkeit", "neue_saetze"]].tail(8)
            .to_string(index=False, float_format=lambda x: f"{x:5.2f}"))
        for bank, gruppe in texte.sort_values("datum").groupby("bank"):
            if len(gruppe) >= 2:
                vgl = zs.vergleiche(gruppe["text"].iloc[-2], gruppe["text"].iloc[-1])
                sag(f"\n  {bank}: was ist im letzten Text ({gruppe['datum'].iloc[-1].date()}) neu?")
                for s in vgl["neue_saetze"][:5]:
                    sag(f"    + {s[:110]}")
                for s in vgl["entfernte_saetze"][:5]:
                    sag(f"    - {s[:110]}")
    else:
        sag("\n35  Keine Zentralbank-Texte gefunden (python makro_starten.py --texte-laden).")

    # ------------------------------------------------------------ Validierung
    ueberschrift("Validierung: Beispiel-Strategie 'Gold nach Makro-Score' (Hypothese, kein Versprechen)")
    merkmale = mst.baue_merkmale(quellen, tage, konsens)
    strategie = mst.baue_gold_strategie(merkmale, TICKER)
    sag("  Signale: " + ", ".join(merkmale.columns))

    fehler = v.pruefe_lookahead(strategie, kurse, {"signal": "alle"})
    sag("  11 Replay-Check: " + ("OK" if not fehler else "FEHLER\n    " + "\n    ".join(fehler)))
    if fehler:
        sys.exit("Abbruch: Look-ahead-Bias.")

    entw, holdout_start = v.teile_holdout(kurse, HOLDOUT_ANTEIL)
    e_index = entw[TICKER].index
    sag(f"  16 Holdout ab {holdout_start.date()} bleibt zu. Geforscht wird bis {e_index[-1].date()}.")

    def bewerte(params):
        return v.simuliere(entw, strategie(entw, params), KOSTEN).renditen

    wf = v.walk_forward(bewerte, GITTER, e_index, training_jahre=4, test_jahre=1, vorlauf_tage=252)
    sag("\n  12 Walk-Forward (4 Jahre waehlen, 1 Jahr testen):")
    sag(wf.tabelle.to_string(index=False, float_format=lambda x: f"{x:6.2f}"))
    sag(f"  Effizienz {wf.effizienz:.2f}, Parameter stabil: {'ja' if wf.parameter_stabil else 'NEIN'}")
    oos = wf.oos_renditen
    von, bis = oos.index[0], oos.index[-1]
    halten = v.simuliere(entw, v.halten_strategie(entw), KOSTEN).renditen.loc[von:bis]
    kandidaten = {"Makro-Score (Walk-Forward)": oos, f"{TICKER} halten": halten,
                  "Cash": pd.Series(0.0, index=oos.index)}
    for name in mst.SIGNAL_GRUPPEN:
        kandidaten[f"nur '{name}'"] = bewerte({"signal": name, "schwelle": 0.0}).loc[von:bis]
    sag("\n  15 Benchmarks (gleicher Zeitraum):")
    sag(v.zeige(v.benchmark_tabelle(kandidaten)[["CAGR", "Vola", "Sharpe", "MaxDD"]]))

    stress = v.kosten_stresstest(strategie, entw, {"signal": "alle", "schwelle": 0.0}, KOSTEN)
    alle_sharpes = [v.sharpe(r.loc[e_index[252]:]) for r in wf.renditen_je_param.values()]
    dsr = v.deflated_sharpe(oos, alle_sharpes)
    zufall = v.zufallstest(entw, strategie(entw, {"signal": "alle"}), KOSTEN, durchlaeufe=300)
    gegen = v.vorteil_gegen(oos, halten)
    sag(f"\n  19 Deflated Sharpe: p = {dsr.p_wert:.3f} ({dsr.beschreibung})")
    sag(f"     Timing vs. Zufall: p = {zufall.p_wert:.3f} ({zufall.beschreibung})")
    sag(f"     vs. {TICKER} halten: p = {gegen.p_wert:.3f} ({gegen.beschreibung})")

    ueberschrift("Gesamturteil (nur Entwicklungsdaten)")
    punkte = {
        "Makrodaten zeitlich sauber (32)": not fehler_makro,
        "Kein Blick in die Zukunft (11)": not fehler,
        "Walk-Forward-Effizienz >= 0,5 (12)": wf.effizienz >= 0.5,
        "Ueberlebt doppelte Kosten (14)": stress.loc["Kosten x2", "Sharpe"] > 0,
        f"Besser als {TICKER} halten, signifikant (15)": gegen.signifikant,
        "Deflated Sharpe signifikant (19)": dsr.signifikant,
        "Timing besser als Zufall (19)": zufall.signifikant,
    }
    for name, ok in punkte.items():
        sag(f"  [{'x' if ok else ' '}] {name}")
    sag(f"\n  {sum(punkte.values())} von {len(punkte)} Pruefungen bestanden.")
    if demo:
        sag("  ACHTUNG: Kuenstliche Daten ohne echten Zusammenhang zwischen Makro und Gold.")
        sag("  Entscheidend sind 'Timing besser als Zufall' und 'Besser als halten': die MUESSEN hier")
        sag("  durchfallen. Dass andere Haken gesetzt sind, zeigt: einzelne Tests allein reichen nie.")

    if "--holdout" in sys.argv:
        ueberschrift("16  HOLDOUT - einmaliger Schlusstest")
        params = json.loads(wf.tabelle["bester_Param"].iloc[-1])
        ho = v.simuliere(kurse, strategie(kurse, params), KOSTEN).renditen.loc[holdout_start:]
        hh = v.simuliere(kurse, v.halten_strategie(kurse), KOSTEN).renditen.loc[holdout_start:]
        sag(v.zeige(v.benchmark_tabelle({"Makro-Score (Holdout)": ho, "Halten (Holdout)": hh})
                    [["CAGR", "Sharpe", "MaxDD"]]))
        tresor = v.HoldoutTresor(ORDNER / "holdout_tresor_demo.json")
        for w in tresor.oeffnen("Makro-Gold", params, holdout_start, v.kennzahlen(ho)):
            sag(f"  WARNUNG: {w}")

    (ORDNER / "makro_bericht.txt").write_text("\n".join(bericht), encoding="utf-8")
    print("\nBericht gespeichert: makro_bericht.txt")


if __name__ == "__main__":
    main()
