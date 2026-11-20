"""
ALLE Regeln mit denselben Massstaeben pruefen und die Freigabe-Liste schreiben.
================================================================================

Start (aus trading_ki, mit aktivierter .venv):
  python regeln_pruefen.py               echte Daten (Yahoo + deine Schluessel), schreibt regeln_freigabe.json
  python regeln_pruefen.py --demo        kuenstliche Daten, nur Funktionstest (schreibt regeln_freigabe_demo.json)
  python regeln_pruefen.py --nur Gold-Signale Grundregel     nur diese Bereiche (Namen siehe regeln.QUELLEN)

Fuer JEDE Regel dieselben fuenf Pruefungen (nur auf den Entwicklungsdaten, der Holdout bleibt zu):
  1  Walk-Forward haelt                       (12: Vorteil im Training UND in den Testjahren bleibt
                                                  mindestens die Haelfte davon uebrig)
  2  Sharpe > 0 bei doppelten Kosten         (14: ueberlebt sie teurere Ausfuehrung?)
  3  besser als den Wert einfach zu halten   (15: lohnt sich der Aufwand?)
  4  Timing besser als Zufall, p < 0,05      (19: steckt der Gewinn im Timing oder nur im Markt?)
  5  Deflated Sharpe signifikant             (19: Huerde steigt mit der Zahl ALLER getesteten Varianten)
Vorher: Blick-in-die-Zukunft-Check (11). Wer da durchfaellt, ist sofort raus.

Freigegeben wird eine Regel nur, wenn sie ALLE fuenf besteht (MIN_PUNKTE).
"Freigegeben" heisst NICHT "macht Gewinn", sondern: darf im Paper Trading mit Spielgeld handeln.
Ergebnis auch in regeln_bericht.txt.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

import pandas as pd

import regeln as rg
import validierung as v

KOSTEN = v.KostenModell()
HOLDOUT_ANTEIL = 0.2          # dieselbe Grenze wie in den anderen Pruefprogrammen
MIN_PUNKTE = 5                # so viele der 5 Pruefungen muessen bestanden sein
ZUFALL_DURCHLAEUFE = 300

bericht: list[str] = []


def sag(text: str = ""):
    print(text)
    bericht.append(str(text))


def ueberschrift(text: str):
    sag()
    sag("=" * 78)
    sag(text)
    sag("=" * 78)


def pruefe(regel: rg.Regel, alle_sharpes: list[float], zufall_laeufe: int) -> dict:
    """Eine Regel pruefen. Rueckgabe: Zwischenergebnis (Deflated Sharpe kommt am Ende dazu)."""
    ueberschrift(f"{regel.name}   [{regel.bereich}, handelt {regel.ziel} -> MT5 {regel.mt5_symbol or 'keins'}]")
    ergebnis = {"bereich": regel.bereich, "ziel": regel.ziel, "mt5": regel.mt5_symbol,
                "freigegeben": False, "punkte": 0}
    entw, _ = v.teile_holdout(regel.daten, HOLDOUT_ANTEIL)
    index = entw[regel.ziel].index
    jahre = len(index) / 252
    if jahre < 4:
        sag(f"  zu wenig Entwicklungsdaten ({jahre:.1f} Jahre) - nicht pruefbar")
        return {**ergebnis, "urteil": "zu wenig Daten"}

    fehler = v.pruefe_lookahead(regel.strategie, entw, regel.standard)
    if fehler:
        sag("  11 FEHLER Blick in die Zukunft:\n    " + "\n    ".join(fehler[:3]))
        return {**ergebnis, "urteil": "durchgefallen: Blick in die Zukunft"}
    sag("  11 Kein Blick in die Zukunft: OK")

    def bewerte(p):
        return v.simuliere(entw, regel.strategie(entw, p), KOSTEN).renditen

    training = 4 if jahre >= 7 else 2
    wf = v.walk_forward(bewerte, regel.gitter, index, training_jahre=training, test_jahre=1,
                        vorlauf_tage=regel.vorlauf)
    oos = wf.oos_renditen
    alle_sharpes.extend(v.sharpe(r.loc[index[regel.vorlauf]:]) for r in wf.renditen_je_param.values())
    von, bis = oos.index[0], oos.index[-1]
    params = json.loads(wf.tabelle["bester_Param"].iloc[-1])
    ueb = wf.uebertragung()
    sag(f"  12 Walk-Forward {von.date()} bis {bis.date()} ({training} Jahre lernen, 1 testen): "
        f"Sharpe im Training {ueb.training:.2f}, in den Testjahren {ueb.test:.2f} -> {ueb.text}")
    sag(f"     zuletzt gewaehlt {params}")

    stress = v.kosten_stresstest(regel.strategie, entw, regel.standard, KOSTEN, faktoren=(1, 2))
    kosten2 = float(stress.loc["Kosten x2", "Sharpe"])
    sag(f"  14 Sharpe bei normalen / doppelten Kosten: {stress.loc['Kosten x1', 'Sharpe']:.2f} / {kosten2:.2f}")

    halten = v.simuliere(entw, v.halten_strategie({regel.ziel: entw[regel.ziel]}), KOSTEN).renditen.loc[von:bis]
    k_oos, k_halten = v.kennzahlen(oos), v.kennzahlen(halten)
    sag(f"  15 Regel: Sharpe {k_oos['Sharpe']:.2f}, CAGR {k_oos['CAGR']:.1%}, MaxDD {k_oos['MaxDD']:.1%}   |   "
        f"{regel.ziel} halten: Sharpe {k_halten['Sharpe']:.2f}, CAGR {k_halten['CAGR']:.1%}, "
        f"MaxDD {k_halten['MaxDD']:.1%}")

    g_std = regel.strategie(entw, regel.standard)
    zufall = v.zufallstest(entw, g_std, KOSTEN, durchlaeufe=zufall_laeufe)
    sag(f"  19 Timing besser als Zufall? p = {zufall.p_wert:.3f} ({zufall.beschreibung})")
    sag(f"     Investiert an {(g_std[regel.ziel] > 0).mean():.0%} der Tage")

    return {**ergebnis, "params": params, "_oos": oos,
            "werte": {"wf_training": round(ueb.training, 3), "wf_test": round(ueb.test, 3),
                      "wf_bestanden": ueb.bestanden, "sharpe_kosten_x2": round(kosten2, 3),
                      "sharpe_oos": round(float(k_oos["Sharpe"]), 3),
                      "sharpe_halten": round(float(k_halten["Sharpe"]), 3),
                      "cagr_oos": round(float(k_oos["CAGR"]), 4), "maxdd_oos": round(float(k_oos["MaxDD"]), 4),
                      "zufall_p": round(float(zufall.p_wert), 4)}}


def urteil(e: dict, alle_sharpes: list[float]) -> dict:
    """Die fuenf Pruefungen auswerten (braucht die Sharpes ALLER Varianten fuer die Deflated Sharpe)."""
    w = e["werte"]
    dsr = v.deflated_sharpe(e["_oos"], alle_sharpes)
    w["deflated_p"] = round(float(dsr.p_wert), 4)
    pruefungen = {
        "walk_forward": bool(w["wf_bestanden"]),
        "doppelte_kosten": bool(w["sharpe_kosten_x2"] > 0),
        "besser_als_halten": bool(w["sharpe_oos"] > w["sharpe_halten"]),
        "timing_kein_zufall": bool(w["zufall_p"] < 0.05),
        "deflated_sharpe": bool(dsr.signifikant),
    }
    punkte = sum(pruefungen.values())
    frei = punkte >= MIN_PUNKTE
    return {**{k: x for k, x in e.items() if not k.startswith("_")}, "pruefungen": pruefungen,
            "punkte": punkte, "freigegeben": frei,
            "urteil": f"{punkte}/5" + (" -> FREIGEGEBEN fuer Paper Trading" if frei else "")}


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--demo", action="store_true")
    a.add_argument("--nur", nargs="*", help="nur diese Bereiche, z. B. --nur Grundregel Gold-Signale")
    a.add_argument("--zufall", type=int, default=ZUFALL_DURCHLAEUFE, help="Durchlaeufe Zufallstest")
    args = a.parse_args(argv)
    bericht.clear()

    sag(f"Regel-Pruefung {dt.datetime.now():%Y-%m-%d %H:%M}, Daten: "
        f"{'KUENSTLICH (nur Funktionstest)' if args.demo else 'echt (Yahoo und deine Quellen)'}")
    regeln, hinweise = rg.sammeln(demo=args.demo, nur=args.nur)
    sag(f"{len(regeln)} Regeln geladen.")

    zwischen, alle_sharpes = {}, []
    for r in regeln:
        try:
            zwischen[r.name] = pruefe(r, alle_sharpes, args.zufall)
        except Exception as ex:                      # noqa: BLE001 - eine kaputte Regel stoppt nicht alle
            sag(f"  Fehler: {type(ex).__name__}: {ex}")
            zwischen[r.name] = {"bereich": r.bereich, "ziel": r.ziel, "mt5": r.mt5_symbol,
                                "freigegeben": False, "punkte": 0, "urteil": f"Fehler: {ex}"}

    ergebnisse = {n: (urteil(e, alle_sharpes) if "_oos" in e else e) for n, e in zwischen.items()}

    ueberschrift(f"Gesamturteil (Huerde der Deflated Sharpe wegen {len(alle_sharpes)} getesteter Varianten)")
    tab = pd.DataFrame([{"Regel": n, "Bereich": e["bereich"], "MT5": e["mt5"] or "-", "Urteil": e["urteil"]}
                        for n, e in ergebnisse.items()])
    sag(tab.to_string(index=False) if len(tab) else "  keine Regel geprueft")
    frei = [n for n, e in ergebnisse.items() if e["freigegeben"]]
    sag(f"\n  Freigegeben: {', '.join(frei) if frei else 'KEINE - dann eroeffnet das Paper Trading nichts Neues.'}")
    ohne_mt5 = [n for n in frei if not ergebnisse[n]["mt5"]]
    if ohne_mt5:
        sag(f"  Freigegeben, aber ohne MT5-Symbol (noch nicht handelbar): {', '.join(ohne_mt5)}")

    ueberschrift("Was (noch) nicht mitmacht")
    for h in hinweise:
        sag(f"  {h.bereich:<18} {h.regeln:<14} {h.grund}" + (f"  ->  {h.was_tun}" if h.was_tun else ""))
    if args.demo:
        sag("\n  ACHTUNG: Kuenstliche Kurse. Die Freigaben aus diesem Lauf zaehlen NICHT fuers Paper Trading.")

    datei = rg.FREIGABE_DEMO if args.demo else rg.FREIGABE_DATEI
    alt = rg.freigabe_laden(datei)
    if args.nur and alt.get("regeln"):              # Teil-Lauf: alte Ergebnisse der anderen Bereiche behalten
        ergebnisse = {**alt["regeln"], **ergebnisse}
    inhalt = {"geprueft_am": dt.datetime.now().isoformat(timespec="minutes"), "kuenstlich": args.demo,
              "min_punkte": MIN_PUNKTE, "regeln": ergebnisse,
              "hinweise": [h.__dict__ for h in hinweise]}
    datei.write_text(json.dumps(inhalt, indent=2, ensure_ascii=False), encoding="utf-8")
    (rg.ORDNER / ("regeln_bericht_demo.txt" if args.demo else "regeln_bericht.txt")).write_text(
        "\n".join(bericht), encoding="utf-8")
    print(f"\nGespeichert: {datei.name} und Bericht")
    return inhalt


if __name__ == "__main__":
    main()
