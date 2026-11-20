"""
ALLE Regeln mit denselben Massstaeben pruefen und die Freigabe-Liste schreiben.
================================================================================

Start (aus trading_ki, mit aktivierter .venv):
  python regeln_pruefen.py               echte Daten (Yahoo + deine Schluessel), schreibt regeln_freigabe.json
  python regeln_pruefen.py --demo        kuenstliche Daten, nur Funktionstest (schreibt regeln_freigabe_demo.json)
  python regeln_pruefen.py --nur Gold-Signale Grundregel     Teil-Lauf: nur diese Bereiche, nur zum Anschauen
                                                             (Namen siehe regeln.QUELLEN)

Fuer JEDE Regel dieselben fuenf Pruefungen (nur auf den Entwicklungsdaten, der Holdout bleibt zu):
  1  Walk-Forward haelt                       (12: Vorteil im Training UND in den Testjahren bleibt
                                                  mindestens die Haelfte davon uebrig)
  2  Sharpe > 0 bei doppelten Kosten         (14: ueberlebt sie teurere Ausfuehrung?)
  3  besser als den Wert einfach zu halten   (15: lohnt sich der Aufwand?)
  4  Timing besser als Zufall, p < 0,05      (19: steckt der Gewinn im Timing oder nur im Markt?)
  5  Deflated Sharpe signifikant             (19: Huerde steigt mit der Zahl ALLER getesteten Varianten)
Vorher: Blick-in-die-Zukunft-Check (11). Wer da durchfaellt, ist sofort raus.
Noch davor: Die Regel braucht einen Eintrag in HYPOTHESEN.md (erst die Idee, dann der Test).

Freigegeben wird eine Regel nur, wenn sie ALLE fuenf besteht (MIN_PUNKTE).
"Freigegeben" heisst NICHT "macht Gewinn", sondern: darf im Paper Trading mit Spielgeld handeln.
Ergebnis auch in regeln_bericht.txt.

Das Versuchsbuch (versuchsbuch.json): Jede Variante, die je mit echten Daten gerechnet wurde, wird
dort eingetragen und zaehlt fuer immer bei Pruefung 5 mit. Deshalb vergibt und entzieht nur der
Gesamt-Lauf (ohne --nur) Freigaben; ein Teil-Lauf laesst regeln_freigabe.json unveraendert.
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
VERSUCHSBUCH = "versuchsbuch.json"   # liegt neben regeln_freigabe.json, entsteht lokal

bericht: list[str] = []


def sag(text: str = ""):
    print(text)
    bericht.append(str(text))


def ueberschrift(text: str):
    sag()
    sag("=" * 78)
    sag(text)
    sag("=" * 78)


def leeres_ergebnis(regel: rg.Regel) -> dict:
    """Der Teil des Ergebnisses, der schon vor jeder Rechnung feststeht."""
    e = {"bereich": regel.bereich, "ziel": regel.ziel, "mt5": regel.mt5_symbol,
         "handelbar": regel.handelbar, "freigegeben": False, "punkte": 0}
    if regel.ziele:
        e["maerkte"] = regel.maerkte
    return e


def pruefe(regel: rg.Regel, buch: v.Versuchsbuch, zufall_laeufe: int) -> dict:
    """Eine Regel pruefen. Rueckgabe: Zwischenergebnis (Deflated Sharpe kommt am Ende dazu).
    Jede gerechnete Variante wird ins Versuchsbuch eingetragen."""
    if regel.ziele:                                  # Korb-Regel: viele Maerkte, ein Portfolio
        ueberschrift(f"{regel.name}   [{regel.bereich}, handelt {len(regel.maerkte)} Maerkte als ein Portfolio: "
                     f"{', '.join(regel.maerkte)}]")
    else:
        ueberschrift(f"{regel.name}   [{regel.bereich}, handelt {regel.ziel} -> MT5 {regel.mt5_symbol or 'keins'}]")
    ergebnis = leeres_ergebnis(regel)
    entw, _ = v.teile_holdout(regel.daten, HOLDOUT_ANTEIL)
    index = entw[regel.ziel].index
    jahre = len(index) / 252
    if jahre < 4:
        sag(f"  zu wenig Entwicklungsdaten ({jahre:.1f} Jahre) - nicht pruefbar")
        return {**ergebnis, "urteil": "zu wenig Daten"}

    fehler = v.pruefe_lookahead(regel.strategie, entw, regel.standard, stichproben=regel.lookahead_stichproben)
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
    for schluessel, r in wf.renditen_je_param.items():
        buch.eintragen(regel.name, json.loads(schluessel), v.sharpe(r.loc[index[regel.vorlauf]:]))
    von, bis = oos.index[0], oos.index[-1]
    params = json.loads(wf.tabelle["bester_Param"].iloc[-1])
    ueb = wf.uebertragung()
    sag(f"  12 Walk-Forward {von.date()} bis {bis.date()} ({training} Jahre lernen, 1 testen): "
        f"Sharpe im Training {ueb.training:.2f}, in den Testjahren {ueb.test:.2f} -> {ueb.text}")
    sag(f"     zuletzt gewaehlt {params}")

    stress = v.kosten_stresstest(regel.strategie, entw, regel.standard, KOSTEN, faktoren=(1, 2))
    kosten2 = float(stress.loc["Kosten x2", "Sharpe"])
    sag(f"  14 Sharpe bei normalen / doppelten Kosten: {stress.loc['Kosten x1', 'Sharpe']:.2f} / {kosten2:.2f}")

    # Vergleich fuer Pruefung 3: normal "den Wert einfach halten", bei Korb-Regeln ihr eigener Vergleich
    # (derselbe Korb mit denselben festen Gewichten, nur ohne die Regel)
    if regel.vergleich is not None:
        g_vergleich, vergleich_name = regel.vergleich(entw, regel.standard), regel.vergleich_name or "Vergleich"
    else:
        g_vergleich, vergleich_name = v.halten_strategie({regel.ziel: entw[regel.ziel]}), f"{regel.ziel} halten"
    halten = v.simuliere(entw, g_vergleich, KOSTEN).renditen.loc[von:bis]
    k_oos, k_halten = v.kennzahlen(oos), v.kennzahlen(halten)
    sag(f"  15 Regel: Sharpe {k_oos['Sharpe']:.2f}, CAGR {k_oos['CAGR']:.1%}, MaxDD {k_oos['MaxDD']:.1%}   |   "
        f"{vergleich_name}: Sharpe {k_halten['Sharpe']:.2f}, CAGR {k_halten['CAGR']:.1%}, "
        f"MaxDD {k_halten['MaxDD']:.1%}")

    g_std = regel.strategie(entw, regel.standard)
    zufall = v.zufallstest(entw, g_std, KOSTEN, durchlaeufe=zufall_laeufe)
    sag(f"  19 Timing besser als Zufall? p = {zufall.p_wert:.3f} ({zufall.beschreibung})")
    belegt = g_std[regel.maerkte].abs().sum(axis=1)
    if regel.ziele:
        sag(f"     Mindestens ein Markt belegt an {(belegt > 0).mean():.0%} der Tage, "
            f"im Mittel {belegt.mean():.0%} des Kontos investiert")
    else:
        sag(f"     Investiert an {(belegt > 0).mean():.0%} der Tage")

    return {**ergebnis, "params": params, "_oos": oos,
            "werte": {"wf_training": round(ueb.training, 3), "wf_test": round(ueb.test, 3),
                      "wf_bestanden": ueb.bestanden, "sharpe_kosten_x2": round(kosten2, 3),
                      "sharpe_oos": round(float(k_oos["Sharpe"]), 3),
                      "sharpe_halten": round(float(k_halten["Sharpe"]), 3),
                      "cagr_oos": round(float(k_oos["CAGR"]), 4), "maxdd_oos": round(float(k_oos["MaxDD"]), 4),
                      "zufall_p": round(float(zufall.p_wert), 4)}}


def urteil(e: dict, alle_sharpes: list[float], freigabe_erlaubt: bool = True) -> dict:
    """Die fuenf Pruefungen auswerten (braucht die Sharpes ALLER Varianten fuer die Deflated Sharpe).
    freigabe_erlaubt=False: Punkte werden gezaehlt, aber es gibt keine Freigabe (Versuchsbuch unvollstaendig)."""
    w = e["werte"]
    dsr = v.deflated_sharpe(e["_oos"], alle_sharpes)
    w["deflated_p"] = round(float(dsr.p_wert), 4)
    # Nur zur Einordnung: so viel Sharpe haette die Regel in ihren Testjahren fuer Pruefung 5 gebraucht
    w["sharpe_noetig"] = round(float(v.mindest_sharpe(e["_oos"], v.erwartetes_maximum(alle_sharpes))), 3)
    pruefungen = {
        "walk_forward": bool(w["wf_bestanden"]),
        "doppelte_kosten": bool(w["sharpe_kosten_x2"] > 0),
        "besser_als_halten": bool(w["sharpe_oos"] > w["sharpe_halten"]),
        "timing_kein_zufall": bool(w["zufall_p"] < 0.05),
        "deflated_sharpe": bool(dsr.signifikant),
    }
    punkte = sum(pruefungen.values())
    bestanden = punkte >= MIN_PUNKTE
    frei = bestanden and freigabe_erlaubt
    text = f"{punkte}/5"
    if frei:
        text += " -> FREIGEGEBEN fuer Paper Trading"
    elif bestanden:
        text += " (keine Freigabe: Versuchsbuch unvollstaendig)"
    return {**{k: x for k, x in e.items() if not k.startswith("_")}, "pruefungen": pruefungen,
            "punkte": punkte, "freigegeben": frei, "urteil": text}


KURZ = {"walk_forward": "1 WF", "doppelte_kosten": "2 Kosten", "besser_als_halten": "3 Halten",
        "timing_kein_zufall": "4 Timing", "deflated_sharpe": "5 Deflated"}


def gesamt_tabelle(ergebnisse: dict) -> pd.DataFrame:
    """Eine Zeile je Regel: welche der fuenf Pruefungen bestanden sind und wie weit Pruefung 5 weg ist."""
    zeilen = []
    for name, e in ergebnisse.items():
        z = {"Regel": name, "Urteil": e["urteil"]}
        if "pruefungen" in e:
            z.update({KURZ[k]: "ja" if ok else "-" for k, ok in e["pruefungen"].items()})
            z["Sharpe Test"] = f"{e['werte']['sharpe_oos']:.2f}"
            z["noetig fuer 5"] = f"{e['werte']['sharpe_noetig']:.2f}"
            z["Idee vorab"] = "ja" if e.get("hypothese_vorab") else "nein"
        zeilen.append(z)
    spalten = ["Regel", *KURZ.values(), "Sharpe Test", "noetig fuer 5", "Idee vorab", "Urteil"]
    return pd.DataFrame(zeilen).reindex(columns=spalten).fillna("")


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--demo", action="store_true")
    a.add_argument("--nur", nargs="*", help="nur diese Bereiche, z. B. --nur Grundregel Gold-Signale")
    a.add_argument("--zufall", type=int, default=ZUFALL_DURCHLAEUFE, help="Durchlaeufe Zufallstest")
    args = a.parse_args(argv)
    bericht.clear()

    sag(f"Regel-Pruefung {dt.datetime.now():%Y-%m-%d %H:%M}, Daten: "
        f"{'KUENSTLICH (nur Funktionstest)' if args.demo else 'echt (Yahoo und deine Quellen)'}")
    teil_lauf = bool(args.nur) and not args.demo
    regeln, hinweise = rg.sammeln(demo=args.demo, nur=args.nur)
    sag(f"{len(regeln)} Regeln geladen.")

    # Demo-Laeufe rechnen mit einem Buch im Speicher: kuenstliche Versuche gehoeren nicht ins echte Buch
    buch = v.Versuchsbuch(None if args.demo else rg.ORDNER / VERSUCHSBUCH)
    vorher = len(buch)
    datei = rg.FREIGABE_DEMO if args.demo else rg.FREIGABE_DATEI
    alt = rg.freigabe_laden(datei)

    hypothesen = rg.hypothesen_laden()
    zwischen = {}
    for r in regeln:
        leer = leeres_ergebnis(r)
        eintrag = rg.hypothese_fuer(r.name, hypothesen)
        if eintrag is None or not hypothesen[eintrag]["vollstaendig"]:
            # Erst die Idee aufschreiben, dann testen: ohne Eintrag sieht die Regel keine Kurse
            grund = "keine Hypothese hinterlegt" if eintrag is None else "Hypothese unvollstaendig"
            sag(f"\n{r.name}: {grund} -> nicht geprueft (siehe {rg.HYPOTHESEN_DATEI.name})")
            zwischen[r.name] = {**leer, "urteil": f"nicht geprueft: {grund}"}
            continue
        try:
            zwischen[r.name] = pruefe(r, buch, args.zufall)
            zwischen[r.name]["hypothese_vorab"] = hypothesen[eintrag]["vorab"]
        except Exception as ex:                      # noqa: BLE001 - eine kaputte Regel stoppt nicht alle
            sag(f"  Fehler: {type(ex).__name__}: {ex}")
            zwischen[r.name] = {**leer, "urteil": f"Fehler: {ex}"}

    buch.speichern()
    alle_sharpes = buch.sharpes()
    # Ist das Buch kleiner als beim letzten Gesamt-Lauf, fehlen Versuche (Datei geloescht?): dann
    # waere die Huerde von Pruefung 5 zu niedrig. Lieber nichts freigeben als zu leicht freigeben.
    buch_vollstaendig = len(buch) >= alt.get("versuche_gezaehlt", 0)
    ergebnisse = {n: (urteil(e, alle_sharpes, buch_vollstaendig) if "_oos" in e else e)
                  for n, e in zwischen.items()}

    huerde = v.erwartetes_maximum(alle_sharpes)
    ueberschrift(f"Gesamturteil (Pruefung 5 zaehlt {len(alle_sharpes)} Varianten aus dem Versuchsbuch, "
                 f"davon {len(alle_sharpes) - vorher} neu; Huerde: Sharpe {huerde:.2f})")
    sag(gesamt_tabelle(ergebnisse).to_string(index=False) if ergebnisse else "  keine Regel geprueft")
    sag("\n  Lesehilfe: 'Sharpe Test' = Sharpe der Regel in den Testjahren. 'noetig fuer 5' = so hoch "
        "haette er fuer Pruefung 5 sein muessen.")
    sag("             'Idee vorab' = Die Idee stand in HYPOTHESEN.md, BEVOR die Regel echte Kurse gesehen hat.")
    if not buch_vollstaendig:
        sag(f"\n  ACHTUNG: Das Versuchsbuch enthaelt nur {len(buch)} Varianten, beim letzten Gesamt-Lauf waren "
            f"es {alt['versuche_gezaehlt']}. Wurde {VERSUCHSBUCH} geloescht? In diesem Lauf wird nichts freigegeben.")
    frei = [n for n, e in ergebnisse.items() if e["freigegeben"]]
    if teil_lauf:
        sag(f"\n  TEIL-LAUF (--nur): nur zum Anschauen. 5 von 5 haetten: {', '.join(frei) if frei else 'keine'}.")
        sag("  Freigaben vergibt und entzieht nur der Gesamt-Lauf:  python regeln_pruefen.py")
    else:
        sag(f"\n  Freigegeben: {', '.join(frei) if frei else 'KEINE - dann eroeffnet das Paper Trading nichts Neues.'}")
        ohne_mt5 = [n for n in frei if not ergebnisse[n].get("handelbar", bool(ergebnisse[n]["mt5"]))]
        if ohne_mt5:
            sag(f"  Freigegeben, aber bei MT5 noch nicht handelbar (Symbole fehlen): {', '.join(ohne_mt5)}")

    ueberschrift("Was (noch) nicht mitmacht")
    for h in hinweise:
        sag(f"  {h.bereich:<18} {h.regeln:<14} {h.grund}" + (f"  ->  {h.was_tun}" if h.was_tun else ""))
    if args.demo:
        sag("\n  ACHTUNG: Kuenstliche Kurse. Die Freigaben aus diesem Lauf zaehlen NICHT fuers Paper Trading.")

    inhalt = {"geprueft_am": dt.datetime.now().isoformat(timespec="minutes"), "kuenstlich": args.demo,
              "min_punkte": MIN_PUNKTE, "versuche_gezaehlt": len(buch), "deflated_huerde": round(huerde, 3),
              "regeln": ergebnisse, "hinweise": [h.__dict__ for h in hinweise]}
    name = "regeln_bericht_demo.txt" if args.demo else "regeln_bericht_teil.txt" if teil_lauf else "regeln_bericht.txt"
    (rg.ORDNER / name).write_text("\n".join(bericht), encoding="utf-8")
    if teil_lauf:
        print(f"\nGespeichert: {name}. {datei.name} bleibt unveraendert (Teil-Lauf).")
    else:
        datei.write_text(json.dumps(inhalt, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nGespeichert: {datei.name} und {name}")
    return inhalt


if __name__ == "__main__":
    main()
