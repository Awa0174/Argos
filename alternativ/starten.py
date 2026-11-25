"""
Alternative Daten (Kategorie H, Ideen 71 bis 80) in einem Durchlauf - mit Validierung.

Start (PowerShell, im Ordner trading_ki, .venv aktiv). WICHTIG: mit "-m" und Punkt:
  python -m alternativ.starten --demo        ohne Internet und ohne Schluessel, alles KUENSTLICH
  python -m alternativ.starten               echte Daten (EIA braucht EIA_API_KEY, Cass braucht FRED_API_KEY)
  python -m alternativ.starten --lage        nur das heutige Lagebild (schnell)
  python -m alternativ.starten --neu-laden   Zwischenspeicher alternativ/cache/ ignorieren
  python -m alternativ.starten --demo --holdout "76b Oel-Knappheit (USO)"
                                             Holdout-Schalter, nur noch mit --demo als Funktionstest.
                                             Mit echten Daten: python regeln_pruefen.py --holdout "Regelname"
  python -m alternativ.starten --rauschen a.csv b.csv
                                             79: zwei Google-Trends-Downloads desselben Begriffs vergleichen

Fehlt ein Schluessel oder ist eine Quelle nicht erreichbar, wird nur dieser Teil uebersprungen.
Ergebnis steht auch in alternativ/alternativ_bericht.txt.
"""
from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd

import validierung as v

from . import basis as b
from . import energie, fracht, schifffahrt, suchinteresse, wetter

KOSTEN = v.KostenModell()
HOLDOUT_ANTEIL = 0.2
VORLAUF = 260
ZIELE = ["USO", "UNG", "SPY", "BDRY", "CORN"]
MARKT = "SPY"
EREIGNIS_ORDNER = b.ORDNER / "ereignisse"

bericht: list[str] = []


def sag(text: str = ""):
    print(text)
    bericht.append(str(text))


def ueberschrift(text: str):
    sag()
    sag("=" * 78)
    sag(text)
    sag("=" * 78)


# ===========================================================================
# Laden
# ===========================================================================
DEMO_START = {"USO": "2006-04-10", "UNG": "2007-04-18", "SPY": "2005-01-03",
              "BDRY": "2018-03-22", "CORN": "2010-06-09"}


def demo_kurse(ticker: list[str], ende: str = "2026-11-13", seed: int = 21) -> dict[str, pd.DataFrame]:
    """Zufallskurse ohne jeden Zusammenhang zu den alternativen Daten."""
    rng = np.random.default_rng(seed)
    out = {}
    for t in ticker:
        index = pd.bdate_range(DEMO_START.get(t, "2010-01-04"), ende)
        r = rng.normal(0.0002, 0.015, len(index))
        close = 50 * np.exp(np.cumsum(r))
        opn = close * np.exp(rng.normal(0, 0.004, len(index)))
        out[t] = pd.DataFrame({"Open": opn, "High": np.maximum(opn, close), "Low": np.minimum(opn, close),
                               "Close": close}, index=index)
    return out


def _versuch(name: str, fn, hinweise: list[str]):
    """Eine Quelle laden. Fehlt ein Schluessel oder das Netz, geht es ohne sie weiter."""
    try:
        return fn()
    except SystemExit as grund:
        hinweise.append(f"{name}: uebersprungen - {str(grund).splitlines()[0]}")
    except Exception as fehler:                       # unerwartetes Format o. Ae.
        hinweise.append(f"{name}: uebersprungen - {type(fehler).__name__}: {fehler}")
    return None


def lade(demo: bool, neu_laden: bool) -> tuple[dict, dict, pd.DataFrame | None, list[str]]:
    """Rueckgabe: (kurse, quellen, portwatch_roh, hinweise)."""
    hinweise: list[str] = []
    trends = suchinteresse.dateien()
    ticker = sorted(set(ZIELE) | {t for t, _ in trends.values()})
    if demo:
        kurse = demo_kurse(ticker)
        roh_energie, cass, roh_wetter = energie.demo_roh(), fracht.demo_cass(), wetter.demo_roh()
        portwatch = schifffahrt.demo_roh()
        trends_reihen = {"alt:trends:DEMO_demo": suchinteresse.demo_reihe()}
        kurse["DEMO"] = demo_kurse(["DEMO"], seed=99)["DEMO"]
        trends_ticker = {"alt:trends:DEMO_demo": "DEMO"}
    else:
        kurse = b.lade_kurse(ticker)
        roh_energie = _versuch("76 Energie (EIA)", lambda: energie.lade_alles(neu_laden), hinweise)
        cass = _versuch("75 Cass-Frachtindex (FRED)", lambda: fracht.lade_cass(neu_laden), hinweise)
        roh_wetter = _versuch("78 Wetter (Open-Meteo)", lambda: wetter.lade_alles(neu_laden=neu_laden), hinweise)
        portwatch = _versuch("73/74 Schifffahrt (PortWatch)", lambda: schifffahrt.lade_engpaesse(neu_laden),
                             hinweise)
        trends_reihen, trends_ticker = {}, {}
        for q, (t, pfad) in trends.items():
            s = _versuch(f"79 {pfad.name}", lambda p=pfad: suchinteresse.lese_trends_csv(p), hinweise)
            if s is not None:
                trends_reihen[q], trends_ticker[q] = s, t

    # Kalender fuer "ab wann nutzbar": die Handelstage von SPY (laengste Historie)
    tage = kurse[MARKT].index if MARKT in kurse else next(iter(kurse.values())).index
    quellen: dict[str, pd.DataFrame] = {}
    if roh_energie is not None:
        quellen.update(energie.als_quellen(roh_energie, tage))
    quellen.update(fracht.als_quellen(cass, tage))
    if roh_wetter is not None:
        quellen.update(wetter.als_quellen(roh_wetter, tage))
    for q, s in trends_reihen.items():
        quellen[q] = suchinteresse.als_quelle(s, tage)
    quellen["_trends_ticker"] = trends_ticker
    return kurse, quellen, portwatch, hinweise


def verzug_pruefen(quelle: str, tab: pd.DataFrame) -> list[str]:
    """Mindestabstand Periode -> nutzbar je Quelle (siehe basis.pruefe_verzug)."""
    mindest = {energie.QUELLE_OEL: energie.OEL_TAGE_NACH_PERIODE, energie.QUELLE_GAS: energie.GAS_TAGE_NACH_PERIODE,
               fracht.QUELLE_CASS: 10, wetter.QUELLE_GAS: wetter.VERZUG_TAGE, wetter.QUELLE_MAIS: wetter.VERZUG_TAGE}
    return b.pruefe_verzug(tab, mindest.get(quelle, 7))


def gesamt_katalog(quellen: dict) -> dict:
    k = {}
    k.update(energie.katalog())
    k.update(fracht.katalog())
    k.update(wetter.katalog())
    k.update(suchinteresse.katalog(quellen.get("_trends_ticker", {})))
    return k


def daten_fuer(strategie, kurse: dict, quellen: dict) -> dict | None:
    """Kurse des Ziels ZUERST (teile_holdout richtet sich nach der ersten Tabelle), dann die Quelle."""
    if strategie.ziel not in kurse or (strategie.quelle and strategie.quelle not in quellen):
        return None
    d = {strategie.ziel: kurse[strategie.ziel]}
    if strategie.quelle:
        d[strategie.quelle] = quellen[strategie.quelle]
    return d


# ===========================================================================
# Pruefen
# ===========================================================================
def pruefe_signal(name, strategie, gitter, standard, entw, alle_sharpes, zufall_laeufe) -> dict:
    ueberschrift(name)
    ziel = strategie.ziel
    index = entw[ziel].index
    fehler = v.pruefe_lookahead(strategie, entw, standard)
    if fehler:
        sag("  FEHLER Blick in die Zukunft:\n    " + "\n    ".join(fehler[:3]))
        return {"Signal": name, "Urteil": "DURCHGEFALLEN (Look-ahead)"}
    sag("  11 Kein Blick in die Zukunft: OK (auch die alternativen Daten sind am Stichtag abgeschnitten)")

    def bewerte(p):
        return v.simuliere(entw, strategie(entw, p), KOSTEN).renditen

    wf = v.walk_forward(bewerte, gitter, index, training_jahre=4, test_jahre=1, vorlauf_tage=VORLAUF)
    oos = wf.oos_renditen
    alle_sharpes.extend(v.sharpe(r.loc[index[VORLAUF]:]) for r in wf.renditen_je_param.values())
    von, bis = oos.index[0], oos.index[-1]
    sag(f"  12 Walk-Forward {von.date()} bis {bis.date()}: Effizienz {wf.effizienz:.2f}, "
        f"Parameter stabil: {'ja' if wf.parameter_stabil else 'NEIN'}, "
        f"zuletzt gewaehlt: {wf.tabelle['bester_Param'].iloc[-1]}")

    stress = v.kosten_stresstest(strategie, entw, standard, KOSTEN, faktoren=(1, 2))
    sag(f"  14 Sharpe bei normalen / doppelten Kosten: {stress.loc['Kosten x1', 'Sharpe']:.2f} / "
        f"{stress.loc['Kosten x2', 'Sharpe']:.2f}")

    halten = v.simuliere(entw, v.halten_strategie({ziel: entw[ziel]}), KOSTEN).renditen
    tabelle = v.benchmark_tabelle({"Signal (Walk-Forward)": oos, f"{ziel} halten": halten.loc[von:bis]})
    sag("  15 Vergleich im selben Zeitraum:")
    for zeile in v.zeige(tabelle[["CAGR", "Vola", "Sharpe", "MaxDD"]]).splitlines():
        sag("     " + zeile)
    gg = v.vorteil_gegen(oos, halten.loc[von:bis])
    sag(f"     vs. {ziel} halten: {gg.beschreibung}, p = {gg.p_wert:.2f}")

    g_std = strategie(entw, standard)
    zufall = v.zufallstest(entw, g_std, KOSTEN, durchlaeufe=zufall_laeufe)
    sag(f"  19 Timing besser als Zufall? p = {zufall.p_wert:.3f} ({zufall.beschreibung})")
    sag(f"     Investiert: {(g_std[ziel] > 0).mean():.0%} der Tage, Orders: {v.simuliere(entw, g_std, KOSTEN).trades}")

    k = v.kennzahlen(oos)
    return {"Signal": name, "Sharpe OOS": k["Sharpe"], "CAGR": k["CAGR"], "MaxDD": k["MaxDD"],
            "WF-Eff.": wf.effizienz, "Zufall p": zufall.p_wert, "vs halten p": gg.p_wert,
            "_oos": oos, "_kosten2": stress.loc["Kosten x2", "Sharpe"], "_halten": v.sharpe(halten.loc[von:bis])}


def tabelle_text(df: pd.DataFrame, prozent=()) -> str:
    t = df.copy().astype(object)
    for sp in df.columns:
        if pd.api.types.is_numeric_dtype(df[sp]):
            fmt = "{:7.1%}" if sp in prozent else "{:7.2f}"
            t[sp] = [fmt.format(x) if pd.notna(x) else "" for x in df[sp]]
    return t.to_string()


def ereignisse_auswerten(kurse: dict, portwatch: pd.DataFrame | None):
    """77 (eigene Ereignis-Listen) und 74/58 (Stoerungen an Meerengen) als Ereignisstudie."""
    if MARKT not in kurse:
        return
    studien = []
    if portwatch is not None and len(portwatch):
        st = schifffahrt.stoerungen(portwatch)
        sag(f"  PortWatch: {len(st)} Stoerungen erkannt (Rueckgang > 30 % gegen Vorjahr):")
        for _, z in st.iterrows():
            sag(f"    {z['datum'].date()}  {z['meerenge']:<28} {z['rueckgang_prozent']:+.0f} %  "
                f"(Daten bekannt ab {z['bekannt_ab'].date()})")
        for t in ["USO", "BDRY"]:
            if t in kurse and len(st):
                studien.append((f"Meerengen-Stoerungen -> {t}", t, st["bekannt_ab"]))
    if EREIGNIS_ORDNER.exists():
        for pfad in sorted(EREIGNIS_ORDNER.glob("*.csv")):
            ticker = pfad.stem.split("_", 1)[0].upper()
            if ticker not in kurse:
                kurse.update(_versuch(ticker, lambda: b.lade_kurse([ticker]), []) or {})
            if ticker in kurse:
                studien.append((f"{pfad.name} -> {ticker}", ticker, b.lese_ereignisse(pfad)["bekannt_ab"]))
            else:
                sag(f"  {pfad.name}: keine Kurse fuer {ticker}")
    if not studien:
        sag("  Keine Ereignis-Listen. Eigene Liste: alternativ/ereignisse/TICKER_name.csv (siehe Anleitung).")
    for titel, ticker, termine in studien:
        from ereignisse import register, auswertung
        zeilen = []
        for nummer, datum in enumerate(termine):
            zeit = pd.Timestamp(datum)
            if zeit.tzinfo is None:
                zeit = zeit.tz_localize("America/New_York")
            ende = zeit if zeit != zeit.normalize() else zeit + pd.DateOffset(days=1) - pd.Timedelta(seconds=1)
            zeilen.append(dict(id=str(nummer), familie=titel, bekannt_ab=zeit, bekannt_bis=ende))
        if not zeilen:
            continue
        zeiten = register.zeitpunkte(pd.DataFrame(zeilen))
        tabelle, _ = auswertung.ereignis_tabelle(kurse[ticker], kurse[MARKT], zeiten,
                                                holdout_ab="2022-07-05")
        nutzbar = tabelle[tabelle["grund"] == ""]
        if nutzbar.empty:
            sag(f"  {titel}: kein vollstaendiges Ereignis im Entwicklungsfenster")
            continue
        kosten = 2 * (KOSTEN.satz() + KOSTEN.gebuehr_fix / KOSTEN.konto)
        netto = nutzbar["handelbar_20"] - kosten
        sag(f"  {titel}: {len(netto)} Ereignisse, marktbereinigt ab Einstieg bis Tag 20 "
            f"{netto.mean():+.2%} nach modellierten Kosten der Fondsorder. "
            f"Fonds brutto {nutzbar['wert_20'].mean():+.2%}, Markt {nutzbar['markt_20'].mean():+.2%}, "
            f"Luecke {nutzbar['luecke'].mean():+.2%}, "
            f"p={auswertung.vorzeichen_tausch_p(netto):.3f}. Explorative Auswertung.")


# ===========================================================================
def main(argv: list[str] | None = None):
    argv = sys.argv[1:] if argv is None else argv
    bericht.clear()
    if "--rauschen" in argv:
        i = argv.index("--rauschen")
        a, c = suchinteresse.lese_trends_csv(argv[i + 1]), suchinteresse.lese_trends_csv(argv[i + 2])
        for k, w in suchinteresse.rausch_vergleich(a, c).items():
            sag(f"  {k:<42} {w:.3f}" if isinstance(w, float) else f"  {k:<42} {w}")
        return speichern()

    demo = "--demo" in argv
    if "--holdout" in argv:
        v.holdout_tuer_pruefen(demo)                 # mit echten Daten: nur noch ueber regeln_pruefen.py
    zufall_laeufe = 60 if "--schnell" in argv else 300
    kurse, quellen, portwatch, hinweise = lade(demo, "--neu-laden" in argv)
    sag(f"Daten: {'KUENSTLICH (--demo) - Ergebnisse sagen nichts ueber echte Maerkte' if demo else 'echt'}")
    for t, df in kurse.items():
        sag(f"  Kurse {t:<6} {df.index[0].date()} bis {df.index[-1].date()}")
    for q, tab in quellen.items():
        if not q.startswith("_"):
            sag(f"  {q:<28} {len(tab):6d} Werte, letzte Periode {tab['periode'].iloc[-1].date()}, "
                f"nutzbar ab {tab.index[-1].date()}")
    for h in hinweise:
        sag(f"  {h}")
    for q in [q for q in quellen if not q.startswith("_")]:
        fehler = verzug_pruefen(q, quellen[q])
        if fehler:
            sag(f"  FEHLER {q}: Werte zu frueh datiert, Quelle wird nicht benutzt:\n    " + "\n    ".join(fehler))
            del quellen[q]

    ueberschrift("Lagebild (zum Anschauen, keine Handelsempfehlung)")
    lage = {**energie.lagebild(quellen), **fracht.lagebild(quellen, kurse), **wetter.lagebild(quellen),
            **suchinteresse.lagebild(quellen)}
    if portwatch is not None and len(portwatch):
        lage.update(schifffahrt.lagebild(portwatch))
    for k, w in lage.items():
        sag(f"  {k:<58} {w}")
    if "--lage" in argv:
        return speichern()

    ueberschrift("Ereignisstudien (77, 74/58): Reaktion NACH Bekanntwerden, bereinigt um den Markt")
    ereignisse_auswerten(kurse, portwatch)

    katalog = gesamt_katalog(quellen)
    zeilen, alle_sharpes = [], []
    for name, (strategie, gitter, standard) in katalog.items():
        daten = daten_fuer(strategie, kurse, quellen)
        if daten is None:
            zeilen.append({"Signal": name, "Urteil": "keine Daten"})
            continue
        entw, _ = v.teile_holdout(daten, HOLDOUT_ANTEIL)
        try:
            zeilen.append(pruefe_signal(name, strategie, gitter, standard, entw, alle_sharpes, zufall_laeufe))
        except ValueError as fehler:
            sag(f"  uebersprungen: {fehler}")
            zeilen.append({"Signal": name, "Urteil": "zu wenig Historie"})

    ueberschrift(f"Gesamturteil - Huerde wegen {len(alle_sharpes)} getesteter Varianten")
    for z in zeilen:
        if "_oos" not in z:
            continue
        dsr = v.deflated_sharpe(z["_oos"], alle_sharpes)
        z["DSR p"] = dsr.p_wert
        punkte = [z["WF-Eff."] >= 0.5, z["_kosten2"] > 0, z["Sharpe OOS"] > z["_halten"],
                  z["Zufall p"] < 0.05, dsr.signifikant]
        z["Urteil"] = f"{sum(punkte)}/5" + (" -> Kandidat" if all(punkte) else "")
    tabelle = pd.DataFrame([{k: w for k, w in z.items() if not k.startswith("_")} for z in zeilen]).set_index("Signal")
    sag(tabelle_text(tabelle, ("CAGR", "MaxDD")))
    sag("\n  Urteil = bestandene Pruefungen: WF-Effizienz >= 0,5 | Sharpe > 0 bei doppelten Kosten |")
    sag("  besser als Ziel halten | Timing besser als Zufall | Deflated Sharpe signifikant.")
    sag("  'Kandidat' heisst NICHT 'macht Gewinn', sondern: lohnt Paper Trading.")
    if demo:
        sag("  ACHTUNG: Kuenstliche Daten ohne eingebauten Zusammenhang. Das Urteil sagt nur, dass der Code laeuft.")

    if "--holdout" in argv:
        holdout_pruefen(argv, katalog, kurse, quellen)
    return speichern()


def holdout_pruefen(argv, katalog, kurse, quellen):
    pos = argv.index("--holdout")
    if pos + 1 >= len(argv) or argv[pos + 1] not in katalog:
        sys.exit("Bitte ein Signal genau so nennen wie in der Tabelle, z. B. "
                 '--holdout "76b Oel-Knappheit (USO)". Moeglich: ' + ", ".join(katalog))
    name = argv[pos + 1]
    strategie, gitter, _ = katalog[name]
    daten = daten_fuer(strategie, kurse, quellen)
    entw, holdout_start = v.teile_holdout(daten, HOLDOUT_ANTEIL)
    ueberschrift(f"16 HOLDOUT fuer {name} - der einmalige, ehrliche Schlusstest")
    wf = v.walk_forward(lambda p: v.simuliere(entw, strategie(entw, p), KOSTEN).renditen,
                        gitter, entw[strategie.ziel].index, training_jahre=4, test_jahre=1, vorlauf_tage=VORLAUF)
    params = json.loads(wf.tabelle["bester_Param"].iloc[-1])
    r = v.simuliere(daten, strategie(daten, params), KOSTEN).renditen.loc[holdout_start:]
    h = v.simuliere(daten, v.halten_strategie({strategie.ziel: daten[strategie.ziel]}), KOSTEN).renditen
    k, kh = v.kennzahlen(r), v.kennzahlen(h.loc[holdout_start:])
    sag(f"  Parameter (nur aus der Entwicklungszeit): {params}")
    sag(f"  Holdout ab {holdout_start.date()}: Sharpe {k['Sharpe']:.2f} (halten {kh['Sharpe']:.2f}), "
        f"CAGR {k['CAGR']:.1%}, MaxDD {k['MaxDD']:.1%}")
    for w in v.HoldoutTresor(b.ORDNER / "holdout_tresor_demo.json").oeffnen(name, params, holdout_start, k):
        sag(f"  WARNUNG: {w}")


def speichern():
    pfad = b.ORDNER / "alternativ_bericht.txt"
    pfad.write_text("\n".join(bericht), encoding="utf-8")
    print(f"\nBericht gespeichert: {pfad}")
    return bericht


if __name__ == "__main__":
    main()
