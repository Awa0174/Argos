"""
ALLE Regeln mit denselben Massstaeben pruefen und die Freigabe-Liste schreiben.
================================================================================

Start (aus trading_ki, mit aktivierter .venv):
  python regeln_pruefen.py               echte Daten (Yahoo + deine Schluessel), schreibt regeln_freigabe.json
  python regeln_pruefen.py --demo        kuenstliche Daten, nur Funktionstest (schreibt regeln_freigabe_demo.json)
  python regeln_pruefen.py --nur Gold-Signale Grundregel     Teil-Lauf: nur diese Bereiche, nur zum Anschauen
                                                             (Namen siehe regeln.QUELLEN)
  python regeln_pruefen.py --holdout "Regelname"             Schlusspruefung: den Holdout fuer EINE freigegebene
                                                             Regel EINMAL oeffnen (siehe unten)
  python regeln_pruefen.py --vergessen "Regelname"           eine Regel, die es mit Absicht nicht mehr gibt, aus
                                                             der Freigabe-Liste nehmen
  python regeln_pruefen.py --kurse-von P261121-...           Nachrechnung: einen frueheren Lauf mit seinen
                                                             eingefrorenen Kursen noch einmal rechnen (laufzettel.py)

Jeder Lauf schreibt einen Laufzettel (laufzettel.jsonl): Code, Einstellungen, Zufallszahl und je Regel der
Stand ihrer Kurse. Bei echten Daten liegen die Kurse danach eingefroren im Ordner kurse_archiv.

Fuer JEDE Regel dieselben fuenf Pruefungen (nur auf den Entwicklungsdaten, der Holdout bleibt zu):
  1  Walk-Forward haelt                       (12: Vorteil im Training UND in den Testjahren bleibt
                                                  mindestens die Haelfte davon uebrig)
  2  Sharpe > 0 bei doppelten Kosten         (14: ueberlebt sie teurere Ausfuehrung?)
  3  besser als den Wert einfach zu halten   (15: lohnt sich der Aufwand?)
  4  Timing besser als Zufall, p < 0,05      (19: steckt der Gewinn im Timing oder nur im Markt?)
  5  Deflated Sharpe signifikant             (19: Huerde steigt mit der Zahl ALLER getesteten Varianten)
Alle fuenf messen dieselbe Spur: die Testjahre des Walk-Forward, in jedem Jahr mit dem Parameter, der
im Training davor am besten war. Gelernt wird auf 2, 3 oder 4 Jahren, je nach Laenge der Daten (lern_jahre).
Gehandelt wird eine freigegebene Regel mit dem Parameter des LETZTEN Testjahres, fest bis zum naechsten
Gesamt-Lauf. Diese Wahl ist alt: Ihre Lernjahre enden ein bis zwei Jahre vor dem Ende der Entwicklungsdaten,
dazu kommt der Holdout (20 % der Zeit). Naeher heran geht es nicht, ohne in den Holdout zu schauen.
Vorher: Blick-in-die-Zukunft-Check (11). Wer da durchfaellt, ist sofort raus. Regeln, die ein vorab
gebautes Merkmal mitbringen (Makro-Score, Konflikt-Index), muessen zusaetzlich zeigen, dass es sich
aus den Rohdaten von damals genauso ergibt (Bau-Check). Ohne Bau-Check werden sie nicht geprueft.
Als "mitgebracht" gilt alles, was mehr ist als eine Einstellung: Tabellen, Listen von Tagen, ein gelerntes
Modell, ein Zwischenspeicher, eine Datei, die beim Rechnen gelesen wird (validierung.fertige_daten).
Noch davor: Die Regel braucht einen Eintrag in HYPOTHESEN.md (erst die Idee, dann der Test).

Freigegeben wird eine Regel nur, wenn sie ALLE fuenf besteht (MIN_PUNKTE).
"Freigegeben" heisst NICHT "macht Gewinn", sondern: darf im Paper Trading mit Spielgeld handeln.
Ergebnis auch in regeln_bericht.txt.

Konnte eine bisher freigegebene Regel diesmal nicht geprueft werden (kein Internet, Schluessel fehlt, ein
Kurs fehlt, Fehler beim Rechnen, oder sie wurde einfach nicht gefunden), bleibt ihre Freigabe vorerst stehen
und wird als "nicht neu geprueft" markiert. Das gilt hoechstens 45 Tage ab dem ersten Lauf, der sie nicht
pruefen konnte. Danach verfaellt die Freigabe, auch wenn kein Gesamt-Lauf mehr laeuft (der Abendlauf achtet
selbst darauf). Eine Freigabe wird also nie still entzogen: entweder durch eine echte Pruefung, durch den
Verfall oder bewusst mit --vergessen.

Das Versuchsbuch (versuchsbuch.json): Jede Variante, die je mit echten Daten gerechnet wurde, wird
dort eingetragen und zaehlt fuer immer bei Pruefung 5 mit. Deshalb vergibt und entzieht nur der
Gesamt-Lauf (ohne --nur) Freigaben; ein Teil-Lauf laesst regeln_freigabe.json unveraendert.
Wird eine Regel unter gleichem Namen umgebaut (sie rechnet in vergangenen Jahren deutlich anders),
bleibt ihr alter Stand als eigener Versuch im Buch. Daneben liegt pruefung5_stand.json: welche
Varianten je im Buch standen und wie hoch die Huerde schon einmal war. Fehlen im Buch Varianten von
frueher, wird nichts freigegeben, und die Huerde faellt nie unter ihren bisherigen Hoechstwert.
Bewusst neu anfangen heisst: pruefung5_stand.json umbenennen (regeln_freigabe.json NICHT loeschen).

Die Schlusspruefung (--holdout): Die letzten 20 % der Zeit sieht keine der fuenf Pruefungen. Erst wenn
eine Regel freigegeben ist, darf dieser Rest fuer sie EINMAL geoeffnet werden. Das hier ist die einzige
Tuer dafuer (die aelteren Pruefprogramme oeffnen ihn mit echten Daten nicht mehr). Der Massstab steht
vorher fest: Sharpe im Holdout ueber 0 UND mindestens die Haelfte des Sharpe aus den Testjahren.
Wer durchfaellt, verliert die Freigabe und bleibt gesperrt. Jeder Blick steht in holdout_tresor.json.
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
from pathlib import Path
from typing import Callable

import pandas as pd

import laufzettel as lz
import regeln as rg
import validierung as v

KOSTEN = v.KostenModell()
HOLDOUT_ANTEIL = 0.2          # dieselbe Grenze wie in den anderen Pruefprogrammen
MIN_PUNKTE = 5                # so viele der 5 Pruefungen muessen bestanden sein
ZUFALL_DURCHLAEUFE = 300
VERSUCHSBUCH = "versuchsbuch.json"   # liegt neben regeln_freigabe.json, entsteht lokal
STAND = "pruefung5_stand.json"       # Gedaechtnis neben dem Buch: welche Varianten es je gab, hoechste Huerde
MAX_TAGE_OHNE_PRUEFUNG = rg.MAX_TAGE_OHNE_PRUEFUNG   # so lange bleibt eine Freigabe ohne neue Pruefung stehen
# Grund im Vermerk, wenn eine bisher freigegebene Regel fehlt und KEINE Quelle einen Ausfall gemeldet hat
OHNE_MELDUNG = "Regel wurde nicht gefunden, keine Quelle hat einen Ausfall gemeldet"
ZUSATZ_ZU_ALT = "nicht geprueft: Zusatzdaten zu alt"     # Urteil, wenn sie vor dem Ende der Entwicklungsdaten enden

# --- Schlusspruefung auf dem Holdout (alles hier ist VOR dem ersten Blick festgelegt) ---
TRESOR = rg.TRESOR                    # merkt sich jeden Blick in den Holdout (liegt lokal)
TRESOR_DEMO = rg.TRESOR_DEMO
TUER = rg.TUER                        # so sind im Tresor die Blicke markiert, die ueber diese Tuer gingen
HOLDOUT_MIN_TAGE = 252               # ist der Holdout kuerzer, sagt er nichts: dann bleibt er lieber zu
HOLDOUT_SHARPE_ANTEIL = 0.5          # so viel vom Sharpe der Testjahre muss im Holdout uebrig bleiben
HOLDOUT_WORT = "OEFFNEN"             # dieses Wort tippt man zur Bestaetigung
# Laufen die Wochenrenditen zweier Regeln auf den Entwicklungsdaten so gleich (Korrelation), ist es dieselbe
# Wette: Dann gilt ein Blick in den Holdout fuer beide, egal wie die zweite heisst.
HOLDOUT_GLEICHLAUF = 0.95
# Bei diesen Regeln war der Holdout schon vor dem 20.11.2026 zu sehen: Drei Lern-Programme zeigten SMA 200 mit
# echten Kursen bis zum letzten Tag (seitdem enden sie an der Holdout-Grenze). Die Tuer sagt das dazu.
HOLDOUT_SCHON_GESEHEN = {
    "SMA 200 (SPY)": 'erster_backtest.py und der Reiter "Backtest & Risiko" zeigten genau diese Regel bis zum '
                     'letzten Tag',
    "SMA 200 (GLD)": 'backtest_mit_risiko.py und der Reiter "Backtest & Risiko" zeigten GLD mit SMA 200 als Teil '
                     'eines Korbs aus vier Werten',
}

# Wie viele Jahre der Walk-Forward lernt, bevor er ein Jahr testet: (ab so vielen nutzbaren Jahren, Lernjahre).
# Darunter sind es 2 Jahre. Siehe lern_jahre().
LERN_JAHRE = ((8, 4), (6, 3))
WENIG_TESTJAHRE = 3                  # darunter steht im Bericht eine Warnung
# Ab diesem Sharpe in den Testjahren warnt der Bericht: Bei Regeln auf Tageskursen ist so ein Wert fast immer
# ein Fehler (meist ein Blick in die Zukunft, den kein Check sehen kann), kein Fund. Nur eine Warnung.
SHARPE_ZU_SCHOEN = 3.0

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


def lookahead_varianten(regel: rg.Regel) -> list[dict]:
    """Alle Parameter-Saetze, mit denen die Regel je rechnen kann: der Standard und jede Variante des
    Gitters. Der Walk-Forward darf jede davon waehlen, also muss jede den Check bestehen."""
    return list({json.dumps(p, sort_keys=True, default=str): p for p in [regel.standard, *regel.gitter]}.values())


def lern_jahre(nutzbar: int) -> int:
    """Wie viele Jahre der Walk-Forward lernt, bevor er ein Jahr testet: 2, 3 oder 4.

    nutzbar: Entwicklungstage NACH dem Vorlauf. Mehr Lernjahre gibt es erst, wenn danach noch genug Testjahre
    bleiben: 3 Jahre ab 6 nutzbaren Jahren, 4 Jahre ab 8. So wird die Zahl der Testjahre nie kleiner, wenn
    Daten dazukommen (siehe zahl_testjahre). Bis zum 20.11.2026 sprang das Lernen bei 7 Jahren von 2 auf 4:
    Ein einziger Tag mehr Daten konnte aus drei Testjahren eines machen, und alle fuenf Pruefungen stuetzten
    sich ploetzlich auf 252 Tage."""
    for ab, jahre in LERN_JAHRE:
        if nutzbar >= ab * 252:
            return jahre
    return 2


def zahl_testjahre(nutzbar: int) -> int:
    """So viele Testjahre misst der Walk-Forward bei so vielen nutzbaren Tagen (0 = nicht pruefbar)."""
    return max(0, (nutzbar - lern_jahre(nutzbar) * 252) // 252)


def zusatz_tabellen(regel: rg.Regel) -> list[str]:
    """Die Tabellen in den Daten einer Regel, die keine Kurse sind (ohne Open und Close): Oel-Lager, Wetter,
    Suchdaten. Der Blick-in-die-Zukunft-Check kuerzt so eine Tabelle nur am Stichtag ab. Nachbauen kann er sie
    nicht. Liegt dort ein fertig gerechnetes Merkmal, sieht er einen Fehler beim Bauen deshalb nicht."""
    return [name for name, tabelle in regel.daten.items()
            if not {"Open", "Close"} <= set(getattr(tabelle, "columns", ()))]


def pruefe(regel: rg.Regel, buch: v.Versuchsbuch, zufall_laeufe: int, seed: int = 0) -> dict:
    """Eine Regel pruefen. Rueckgabe: Zwischenergebnis (Deflated Sharpe kommt am Ende dazu).
    Jede gerechnete Variante wird ins Versuchsbuch eingetragen.
    seed: Startwert fuer die Stichproben-Tage im Blick-in-die-Zukunft-Check (main nimmt jeden Tag einen anderen)."""
    if regel.ziele:                                  # Korb-Regel: viele Maerkte, ein Portfolio
        ueberschrift(f"{regel.name}   [{regel.bereich}, handelt {len(regel.maerkte)} Maerkte als ein Portfolio: "
                     f"{', '.join(regel.maerkte)}]")
    else:
        ueberschrift(f"{regel.name}   [{regel.bereich}, handelt {regel.ziel} -> MT5 {regel.mt5_symbol or 'keins'}]")
    ergebnis = leeres_ergebnis(regel)
    entw, holdout_start = v.teile_holdout(regel.daten, HOLDOUT_ANTEIL)
    ergebnis["holdout_start"] = str(holdout_start.date())      # ab hier hat die Pruefung NICHTS gesehen
    index = entw[regel.ziel].index
    # Zusatzdaten (Makro-Zahlen, Konflikt-Index, Suchdaten), die nicht erneuert wurden: Die fuenf Pruefungen
    # rechnen nur bis zum Holdout und sind davon fast nie betroffen. Abends stimmt die Regel so aber nicht mit.
    for q in rg.veraltete_quellen(regel):
        if q.stand is None or pd.Timestamp(q.stand) < index[-1]:
            sag(f"  Zusatzdaten zu alt ({q.text()}): Sie enden vor dem Ende der Entwicklungsdaten "
                f"({index[-1].date()}).")
            sag(f"  Die Pruefung wuerde am Ende mit eingefrorenen Daten rechnen - nicht pruefbar. Erneuern: "
                f"{q.erneuern}")
            return {**ergebnis, "urteil": ZUSATZ_ZU_ALT}
        sag(f"  HINWEIS: Zusatzdaten nicht aktuell ({q.text()}, erlaubt sind {q.max_alter_tage} Tage). Fuer "
            f"die fuenf Pruefungen")
        sag(f"           reicht der Stand. Abends stimmt die Regel so aber nicht mit. Erneuern: {q.erneuern}")
    jahre = len(index) / 252
    nutzbar = len(index) - regel.vorlauf             # nur die Tage NACH dem Vorlauf kann der Walk-Forward nutzen
    training = lern_jahre(nutzbar)
    if jahre < 4 or zahl_testjahre(nutzbar) < 1:
        sag(f"  zu wenig Entwicklungsdaten ({jahre:.1f} Jahre, davon {max(nutzbar, 0) / 252:.1f} nach dem "
            f"Vorlauf) - nicht pruefbar")
        return {**ergebnis, "urteil": "zu wenig Daten"}

    # JEDE Variante pruefen, nicht nur den Standard: Schaut nur eine in die Zukunft, hat sie den besten
    # Sharpe, der Walk-Forward waehlt genau sie, und sie stuende als Parameter in der Freigabe-Liste.
    varianten, verglichen = lookahead_varianten(regel), 0
    with v.dateien_beobachten() as gelesen:          # liest die Regel beim Rechnen eine Datei? (siehe unten)
        for p in varianten:
            fehler = v.pruefe_lookahead(regel.strategie, entw, p, stichproben=regel.lookahead_stichproben,
                                        seed=seed)
            verglichen += fehler.verglichen
            if fehler:
                sag(f"  11 FEHLER Blick in die Zukunft (Variante {p}):\n    " + "\n    ".join(fehler[:3]))
                return {**ergebnis, "urteil": "durchgefallen: Blick in die Zukunft"}
    umfang = (f"{len(varianten)} Variante{'n' if len(varianten) != 1 else ''}, zusammen {verglichen} Tage "
              f"verglichen, Startwert {seed}")
    if regel.bau_check is not None:
        # Das Merkmal dieser Regel wurde VOR der Pruefung aus Rohdaten gebaut und steckt fertig in der
        # Strategie. Kurse kuerzen reicht da nicht: Es wird aus den Rohdaten von damals nachgebaut.
        fehler = regel.bau_check()
        if fehler:
            sag("  11 FEHLER Blick in die Zukunft beim Bauen des Merkmals:\n    " + "\n    ".join(fehler[:3]))
            return {**ergebnis, "urteil": "durchgefallen: Blick in die Zukunft"}
        sag(f"  11 Kein Blick in die Zukunft: OK ({umfang}; auch das vorab gebaute Merkmal: aus den Rohdaten")
        sag("     von damals nachgebaut)")
    else:
        # Erst NACH den Aufrufen fragen: Dann ist auch sichtbar, was sich die Regel beim Rechnen gemerkt hat.
        mitgebracht = v.fertige_daten(regel.strategie, hoechstens=3)
        mitgebracht += [f"liest beim Rechnen die Datei {d}" for d in sorted(set(gelesen))[:3]]
        if mitgebracht:
            sag("  11 NICHT PRUEFBAR: Die Regel bringt mehr mit als Einstellungen (fertig gerechnete Daten, ein "
                "gelerntes")
            sag("     Modell, eine Datei). Ob darin ein Blick in die Zukunft steckt, sieht der Check so nicht. "
                "Sie braucht")
            sag("     einen Bau-Check (bau_check in regeln.py) und wird bis dahin nicht geprueft. Gefunden:")
            for fund in mitgebracht:
                sag(f"       - {fund}")
            return {**ergebnis, "urteil": "nicht geprueft: Bau-Check fehlt"}
        sag(f"  11 Kein Blick in die Zukunft: OK ({umfang})")
    zusatz = zusatz_tabellen(regel)
    if zusatz:
        # Fund der kleinen Gegenpruefung (20.11.2026): Ein fertiges Merkmal als eigene Tabelle in 'daten' lief
        # durch alle Schritte. Der Check kann das nicht erkennen, also sagt er wenigstens, was er nicht prueft.
        namen = ", ".join(f"'{n}'" for n in zusatz[:4]) + (" ..." if len(zusatz) > 4 else "")
        sag(f"     Hinweis: Neben Kursen liest die Regel auch {namen}. Solche Tabellen kuerzt der Check nur,")
        sag("     er baut sie nicht nach. Fuer Rohdaten genuegt das. Ein fertig gerechnetes Merkmal in so einer")
        sag("     Tabelle sieht nur ein Bau-Check (siehe ANLEITUNG_REGELN.md).")

    gemerkt = {}

    def gewichte(p):                                 # jede Variante nur einmal rechnen
        k = json.dumps(p, sort_keys=True)
        if k not in gemerkt:
            gemerkt[k] = regel.strategie(entw, p)
        return gemerkt[k]

    def bewerte(p):
        return v.simuliere(entw, gewichte(p), KOSTEN).renditen

    wf = v.walk_forward(bewerte, regel.gitter, index, training_jahre=training, test_jahre=1,
                        vorlauf_tage=regel.vorlauf)
    oos = wf.oos_renditen
    for schluessel, r in wf.renditen_je_param.items():
        nach_vorlauf = r.loc[index[regel.vorlauf]:]
        buch.eintragen(regel.name, json.loads(schluessel), v.sharpe(nach_vorlauf), v.jahres_renditen(nach_vorlauf))
    von, bis = oos.index[0], oos.index[-1]
    params = json.loads(wf.tabelle["bester_Param"].iloc[-1])
    ueb = wf.uebertragung()
    n_test = len(wf.fenster)
    sag(f"  12 Walk-Forward {von.date()} bis {bis.date()} ({training} Jahre lernen, 1 testen, "
        f"{n_test} Testjahr{'e' if n_test != 1 else ''}): "
        f"Sharpe im Training {ueb.training:.2f}, in den Testjahren {ueb.test:.2f} -> {ueb.text}")
    if n_test < WENIG_TESTJAHRE:
        sag(f"     ACHTUNG: nur {n_test} Testjahr{'e' if n_test != 1 else ''}. Alle fuenf Pruefungen stuetzen sich "
            f"auf {len(oos)} Tage. Das ist wenig: Ein gutes Ergebnis kann hier leicht Zufall sein.")
    sag(f"     zuletzt gewaehlt {params}")

    # Pruefung 2 und 4 messen dieselbe Spur wie 1, 3 und 5 und wie spaeter der Handel: die Testjahre,
    # in jedem Jahr mit dem Parameter, der im Training davor gewonnen hat (nicht mehr den Standard-
    # Parameter ueber die ganze Zeit). Wechselt der Parameter zwischen zwei Jahren, kostet das mit.
    spur = v.gewichte_der_testjahre(wf, gewichte, index)
    kosten1 = v.sharpe(v.simuliere(entw, spur, KOSTEN).renditen.loc[von:bis])
    kosten2 = v.sharpe(v.simuliere(entw, spur, KOSTEN.mal(2)).renditen.loc[von:bis])
    sag(f"  14 Sharpe der Testjahre bei normalen / doppelten Kosten: {kosten1:.2f} / {kosten2:.2f}")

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
    if k_oos["Sharpe"] > SHARPE_ZU_SCHOEN:
        sag(f"     WARNUNG: Ein Sharpe von {k_oos['Sharpe']:.2f} in den Testjahren ist zu schoen, um wahr zu sein "
            f"(ueber {SHARPE_ZU_SCHOEN:.0f}).")
        sag("     Bei Regeln auf Tageskursen steckt dahinter fast immer ein Fehler, meist ein Blick in die Zukunft")
        sag("     in den Daten der Regel. Erst die Daten und ihren Bau pruefen, dann dem Ergebnis glauben.")

    zufall = v.zufallstest(entw, spur, KOSTEN, durchlaeufe=zufall_laeufe)
    sag(f"  19 Timing besser als Zufall? p = {zufall.p_wert:.3f} ({zufall.beschreibung})")
    belegt = spur[regel.maerkte].abs().sum(axis=1)
    if regel.ziele:
        sag(f"     In den Testjahren mindestens ein Markt belegt an {(belegt > 0).mean():.0%} der Tage, "
            f"im Mittel {belegt.mean():.0%} des Kontos investiert")
    else:
        sag(f"     In den Testjahren investiert an {(belegt > 0).mean():.0%} der Tage")

    # _spuren: was die Regel auf den Entwicklungsdaten tut, je Variante des Gitters (fuer die Holdout-Sperre).
    # Vor Kosten: Die Spur soll zeigen, wann die Regel im Markt war, nicht was das Handeln kostet.
    spuren = {schluessel: v.wochen_spur(v.simuliere(entw, gewichte(json.loads(schluessel)), KOSTEN).brutto)
              for schluessel in wf.renditen_je_param}
    return {**ergebnis, "params": params, "_oos": oos, "_spuren": spuren,
            "werte": {"wf_training": round(ueb.training, 3), "wf_test": round(ueb.test, 3),
                      "lernjahre": training, "testjahre": n_test,
                      "wf_bestanden": ueb.bestanden, "sharpe_kosten_x2": round(kosten2, 3),
                      "sharpe_oos": round(float(k_oos["Sharpe"]), 3),
                      "sharpe_halten": round(float(k_halten["Sharpe"]), 3),
                      "cagr_oos": round(float(k_oos["CAGR"]), 4), "maxdd_oos": round(float(k_oos["MaxDD"]), 4),
                      "zufall_p": round(float(zufall.p_wert), 4)}}


def urteil(e: dict, alle_sharpes: list[float], freigabe_erlaubt: bool = True,
           gruppen: list[str] | None = None, mindest_huerde: float = 0.0) -> dict:
    """Die fuenf Pruefungen auswerten (braucht die Sharpes ALLER Varianten fuer die Deflated Sharpe).
    freigabe_erlaubt=False: Punkte werden gezaehlt, aber es gibt keine Freigabe (Versuchsbuch unvollstaendig).
    gruppen: je Variante der Name ihrer Regel (siehe validierung.erwartetes_maximum).
    mindest_huerde: so hoch war die Huerde von Pruefung 5 schon einmal. Darunter wird nie gerechnet."""
    w = e["werte"]
    dsr = v.deflated_sharpe(e["_oos"], alle_sharpes, gruppen, mindest_huerde)
    w["deflated_p"] = round(float(dsr.p_wert), 4)
    # Nur zur Einordnung: so viel Sharpe haette die Regel in ihren Testjahren fuer Pruefung 5 gebraucht
    huerde = v.huerde_mit_hoechststand(alle_sharpes, gruppen, mindest_huerde)
    w["sharpe_noetig"] = round(float(v.mindest_sharpe(e["_oos"], huerde)), 3)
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
    def zahl(wert) -> str:                           # uebernommene alte Eintraege haben nicht jede Zahl
        return "" if wert is None else f"{wert:.2f}"
    zeilen = []
    for name, e in ergebnisse.items():
        z = {"Regel": name, "Urteil": e["urteil"]}
        if "pruefungen" in e:
            z.update({KURZ[k]: "ja" if ok else "-" for k, ok in e["pruefungen"].items() if k in KURZ})
            z["Sharpe Test"] = zahl(e.get("werte", {}).get("sharpe_oos"))
            z["noetig fuer 5"] = zahl(e.get("werte", {}).get("sharpe_noetig"))
            z["Idee vorab"] = "ja" if e.get("hypothese_vorab") else "nein"
        zeilen.append(z)
    spalten = ["Regel", *KURZ.values(), "Sharpe Test", "noetig fuer 5", "Idee vorab", "Urteil"]
    return pd.DataFrame(zeilen).reindex(columns=spalten).fillna("")


def ausgefallene_uebernehmen(ergebnisse: dict, alt: dict, hinweise: list, heute: dt.date,
                             nicht_pruefbar: dict[str, str] | None = None) -> tuple[list, list]:
    """Eine Freigabe darf nie still verschwinden, nur weil die Regel diesmal nicht geprueft werden konnte.

    Stand eine Regel bisher als freigegeben in der Liste und wurde in diesem Lauf NICHT wirklich geprueft,
    bleibt ihr alter Eintrag stehen, mit dem Vermerk 'nicht neu geprueft seit ...'. Das gilt in drei Faellen:
      1. Eine Quelle hat einen Ausfall gemeldet (kein Internet, Schluessel, Datei oder ein Kurs fehlt).
      2. Die Regel fehlt, OHNE dass jemand einen Ausfall gemeldet hat (Sicherheitsnetz: z. B. ein Kurs,
         den Yahoo nur heute nicht liefert). Gibt es die Regel mit Absicht nicht mehr, nimmt
         --vergessen sie aus der Liste (siehe vergessen()).
      3. Die Regel wurde geladen, aber die Pruefung kam nicht zu Ende (nicht_pruefbar: Regelname -> Grund,
         z. B. Fehler beim Rechnen oder diesmal zu wenig Daten erhalten).
    Der Vermerk gilt hoechstens MAX_TAGE_OHNE_PRUEFUNG Tage ab dem ERSTEN Lauf, der die Regel nicht pruefen
    konnte. Danach verfaellt die Freigabe: Eine Regel, die sich nicht mehr pruefen laesst, soll nicht ewig
    handeln duerfen. Auch das Ergebnis einer Schlusspruefung (Holdout) bleibt so erhalten.
    Traegt die Eintraege in 'ergebnisse' ein. Rueckgabe: (behalten, verfallen), die Namen fuer den Bericht."""
    nicht_pruefbar = nicht_pruefbar or {}
    behalten, verfallen = [], []
    for name, e in alt.get("regeln", {}).items():
        if not (e.get("freigegeben") or e.get("holdout")):
            continue
        if name in ergebnisse:
            if not (e.get("freigegeben") and name in nicht_pruefbar):
                continue                             # wurde in diesem Lauf wirklich neu geprueft
            grund = nicht_pruefbar[name]
        elif e.get("entfernt_am"):                   # mit --vergessen bewusst aus der Liste genommen
            if e.get("holdout"):                     # nur die Schlusspruefung bleibt als Sperre stehen
                ergebnisse[name] = e
            continue
        else:
            grund = next((h.grund for h in hinweise if h.bereich == e.get("bereich") and (
                h.ausfall == "bereich" or (h.ausfall == "regel" and h.regeln == name))), OHNE_MELDUNG)
        seit = e.get("nicht_neu_geprueft_seit") or str(heute)
        basis = str(e.get("urteil", "")).split(" | nicht neu geprueft")[0]
        neu = {**e, "nicht_neu_geprueft_seit": seit, "urteil": f"{basis} | nicht neu geprueft seit {seit} ({grund})"}
        tage = rg.tage_seit(seit, heute)
        if e.get("freigegeben") and (tage is None or tage > MAX_TAGE_OHNE_PRUEFUNG):
            neu.update(freigegeben=False, urteil=f"{basis} | nicht neu geprueft seit {seit}: Freigabe verfallen")
            verfallen.append(name)
        elif e.get("freigegeben"):
            behalten.append(name)
        ergebnisse[name] = neu
    return behalten, verfallen


def vergessen(name: str, demo: bool = False) -> dict | None:
    """Eine Regel, die es mit Absicht nicht mehr gibt, aus der Freigabe-Liste nehmen (--vergessen).

    Wozu: Fehlt eine bisher freigegebene Regel, haelt der Gesamt-Lauf ihre Freigabe bis zu 45 Tage fest
    (es koennte ja nur ein Ausfall sein), und abends ist ihr Markt so lange 'unklar'. Hast du die Regel
    selbst entfernt oder umbenannt, beendest du das hiermit sofort. Die Freigabe ist dann weg: Abends
    gilt fuer ihren Markt 'keine freigegebene Regel', eine offene Position wird verkauft.
    Das Ergebnis einer Schlusspruefung (Holdout) bleibt stehen, eine Sperre laesst sich so nicht loeschen.
    Rueckgabe: der geaenderte Eintrag, oder None, wenn nichts geaendert wurde."""
    datei = rg.FREIGABE_DEMO if demo else rg.FREIGABE_DATEI
    try:
        liste = rg.freigabe_laden(datei)
    except ValueError as ex:
        print(ex)
        return None
    e = liste.get("regeln", {}).get(name)
    if e is None:
        frei = [n for n, x in liste.get("regeln", {}).items() if x.get("freigegeben")]
        print(f'"{name}" steht nicht in {datei.name}. Bitte den Namen genau so schreiben wie im Bericht.')
        print("Freigegeben sind dort: " + (", ".join(frei) if frei else "keine Regel"))
        return None
    if e.get("entfernt_am"):
        print(f'"{name}" wurde schon am {e["entfernt_am"]} entfernt.')
        return None
    war_frei = bool(e.get("freigegeben"))
    heute = str(dt.date.today())
    basis = str(e.get("urteil", "")).split(" | nicht neu geprueft")[0]
    e = {**e, "freigegeben": False, "entfernt_am": heute, "urteil": f"{basis} | auf Wunsch entfernt am {heute}"}
    e.pop("nicht_neu_geprueft_seit", None)
    liste["regeln"][name] = e
    v.schreibe_sicher(datei, json.dumps(liste, indent=2, ensure_ascii=False))
    print(f'"{name}" ist aus der Freigabe-Liste genommen ({datei.name}).')
    if war_frei:
        print("Ihre Freigabe ist damit weg. Der naechste Abendlauf verkauft eine offene Position dieser Regel,")
        print("wenn keine andere freigegebene Regel fuer denselben Markt 'investiert' sagt.")
    if e.get("holdout"):
        print("Das Ergebnis ihrer Schlusspruefung (Holdout) bleibt gespeichert.")
    print("Gibt es die Regel doch noch im Code, prueft der naechste Gesamt-Lauf sie wieder ganz normal.")
    return e


def holdout_blicke(tresor: Path) -> dict[str, dict]:
    """Regelname -> Ergebnis ihrer Schlusspruefung, gelesen aus dem Tresor (siehe regeln.holdout_blicke)."""
    return rg.holdout_blicke(tresor)


FASSUNG_ANDERS = "Holdout bestanden nur mit einer frueheren Fassung, die heutige ist dort NICHT geprueft"
FASSUNG_UNKLAR = "Holdout bestanden, ob mit der heutigen Fassung, laesst sich nicht pruefen"
GEERBT_TROTZ_BESTANDEN = "Holdout bestanden, die heutige Fassung ist aber dieselbe Wette wie die durchgefallene"


def holdout_eintragen(e: dict, h: dict, fassung: dict | None = None, geerbt: dict | None = None) -> None:
    """Das Ergebnis einer Schlusspruefung in den Eintrag einer Regel schreiben. Wer im Holdout
    durchgefallen ist, verliert die Freigabe und bleibt gesperrt - egal, was die fuenf Pruefungen sagen.

    fassung (nur bei einem bestandenen eigenen Blick, siehe regeln.gepruefte_fassung): Laeuft die heute
    gewaehlte Variante wie die damals gepruefte? Wenn nicht, sagt das Urteil das dazu. Das 'bestanden' gilt
    fuer die gepruefte Fassung, nicht fuer den Namen. Ohne Angabe bleibt es beim einfachen 'bestanden'.
    geerbt (nur bei einem bestandenen eigenen Blick): Die heutige Variante ist dieselbe Wette wie eine
    ANDERE Regel, die im Holdout durchgefallen ist. Dann ist sie gesperrt wie jede Regel, die diese Sperre
    erbt. Der eigene Blick bleibt unter 'holdout' stehen, die geerbte Sperre steht daneben."""
    e["holdout"] = h
    e.pop("holdout_fassung", None)
    e.pop("holdout_geerbt", None)
    basis, _, vermerk = str(e.get("urteil", "")).partition(" | nicht neu geprueft")
    basis = basis.split(" | Holdout")[0]
    vermerk = " | nicht neu geprueft" + vermerk if vermerk else ""      # siehe ausgefallene_uebernehmen()
    wie = f' (als "{h["wie"]}")' if h.get("wie") else ""                # Sperre von derselben Wette geerbt
    if h["bestanden"] and geerbt:
        e["holdout_geerbt"] = geerbt
        if fassung:
            e["holdout_fassung"] = fassung
        e["freigegeben"] = False
        e["urteil"] = (basis.replace(" -> FREIGEGEBEN fuer Paper Trading", "")
                       + f' | {GEERBT_TROTZ_BESTANDEN} "{geerbt["wie"]}": gesperrt' + vermerk)
    elif h["bestanden"]:
        text = "Holdout bestanden"
        if fassung:
            e["holdout_fassung"] = fassung
            if fassung.get("urteil") == "anders":
                # drei Stellen: 0,947 ist "anders", mit zwei Stellen stuende dort die Grenze 0,95
                text = f"{FASSUNG_ANDERS} (Gleichlauf {fassung['gleichlauf']:.3f})"
            elif fassung.get("urteil") == "unklar":
                text = FASSUNG_UNKLAR
        e["urteil"] = f"{basis} | {text}{wie}{vermerk}"
    else:
        e["freigegeben"] = False
        e["urteil"] = (basis.replace(" -> FREIGEGEBEN fuer Paper Trading", "")
                       + f" | Holdout NICHT bestanden{wie}: gesperrt" + vermerk)


def _bleibt_zu(grund: str) -> None:
    sag(f"\n  Der Holdout bleibt ZU: {grund}")
    sag("  Es wurde nichts gerechnet und nichts gespeichert.")


def uebungsregel(name: str, demo: bool) -> bool:
    """Handelt 'name' auch OHNE Freigabe weiter mit Spielgeld (siehe regeln.UEBUNGSREGELN)? Die kuenstliche
    Liste eines Demo-Laufs handelt nie, dort gibt es also keine Uebungsregel."""
    return name in rg.UEBUNGSREGELN and not demo


UEBUNG_TROTZDEM = ["Sie ist aber als Uebungsregel eingetragen (regeln.UEBUNGSREGELN) und handelt deshalb weiter",
                   "mit Spielgeld auf dem Demokonto: als Uebung, nicht als gepruefte Regel."]


def _holdout_zeigen(h: dict, vergleich: str, warnungen: list[str], demo: bool, gespeichert: str,
                    uebung: bool = False) -> None:
    """Ergebnis einer Schlusspruefung anzeigen und an holdout_bericht.txt anhaengen. Das passiert immer
    ZULETZT: Erst wenn Tresor und Freigabe-Liste stimmen, bekommt jemand das Ergebnis zu sehen.
    uebung: Die Regel ist eine Uebungsregel. Dann stimmt "bleibt gesperrt" nicht ganz, und das wird gesagt."""
    sag(f"\n  ERGEBNIS: Sharpe im Holdout {h['sharpe']:.2f} (noetig waren mehr als 0 und mindestens "
        f"{h['noetig']:.2f})  ->  {'BESTANDEN' if h['bestanden'] else 'NICHT BESTANDEN'}")
    sag(f"            Rendite pro Jahr {h['cagr']:+.1%}, groesster Rueckgang {h['maxdd']:.1%}.   {vergleich}")
    if h["bestanden"]:
        sag("  Die Regel bleibt freigegeben. Das ist KEIN Gewinnversprechen: Es heisst nur, dass sie auch auf")
        sag("  Daten, die beim Bauen und Pruefen niemand gesehen hat, nicht zusammengebrochen ist.")
    else:
        if uebung:
            sag("  Die Regel verliert ihre Freigabe: Als gepruefte Regel zaehlt sie nicht mehr.")
            for zeile in UEBUNG_TROTZDEM:
                sag(f"  {zeile}")
            sag("  Soll sie auch das nicht mehr, nimm ihren Namen in regeln.py aus UEBUNGSREGELN.")
        else:
            sag("  Die Regel verliert ihre Freigabe und bleibt gesperrt. Im Schattenbetrieb schreibt sie weiter mit.")
        sag("  Bitte jetzt NICHT an der Regel drehen und noch einmal schauen: Dann waere der Holdout nur noch")
        sag("  eine weitere Stellschraube. Ehrlich ist ab hier nur noch neue Zeit (python schatten_auswerten.py).")
    for w in warnungen:
        sag(f"  Hinweis vom Tresor: {w}")
    name_bericht = "holdout_bericht_demo.txt" if demo else "holdout_bericht.txt"
    try:
        with (rg.ORDNER / name_bericht).open("a", encoding="utf-8") as f:
            f.write("\n".join(bericht) + "\n")
        print(f"\nGespeichert: {gespeichert} und {name_bericht}")
    except OSError as ex:                             # der Bericht ist nur eine Kopie fuer dich zum Nachlesen
        print(f"\nGespeichert: {gespeichert}. {name_bericht} liess sich nicht schreiben ({type(ex).__name__}), "
              "das Ergebnis ist trotzdem sicher gespeichert.")


def spuren_der_varianten(regel: rg.Regel, entw: dict, params: dict | None = None) -> dict:
    """Je Variante des Gitters (und fuer 'params', falls sie nicht im Gitter stehen) die Spur der Regel auf den
    Entwicklungsdaten 'entw', vor Kosten. Schluessel wie im Walk-Forward: die Parameter als Text."""
    varianten = {json.dumps(q, sort_keys=True): q for q in [*regel.gitter, *([params] if params else [])]}
    return {schluessel: v.wochen_spur(v.simuliere(entw, regel.strategie(entw, q), KOSTEN).brutto)
            for schluessel, q in varianten.items()}


def tresor_luecke_text(verloren: list[str], tresor_name: str) -> str:
    """Ein Satz dazu, dass die Freigabe-Liste Schlusspruefungen kennt, die im Tresor fehlen."""
    wen = f'"{verloren[0]}"' + (f" und {len(verloren) - 1} weitere" if len(verloren) > 1 else "")
    return (f"Die Freigabe-Liste kennt eine Schlusspruefung fuer {wen}, aber in {tresor_name} steht sie nicht: "
            f"Die Datei fehlt oder ist unvollstaendig (zum Beispiel nach einem Umzug, bei dem nur die Liste mitkam).")


def holdout_oeffnen(name: str, demo: bool = False, eingabe: Callable[[str], str] | None = None) -> dict | None:
    """Die Schlusspruefung: den weggeschlossenen Holdout fuer EINE freigegebene Regel EINMAL oeffnen.

    Ablauf: erst alle Gruende pruefen, aus denen er zu bleibt. Dann zeigen, was passieren wird, und
    eine getippte Bestaetigung verlangen. Erst danach wird gerechnet und sofort gespeichert.
    Rueckgabe: das Ergebnis (so steht es auch in der Freigabe-Liste) oder None, wenn nicht geoeffnet wurde."""
    eingabe = eingabe or input
    bericht.clear()
    datei = rg.FREIGABE_DEMO if demo else rg.FREIGABE_DATEI
    tresor = rg.ORDNER / (TRESOR_DEMO if demo else TRESOR)
    ueberschrift(f"HOLDOUT-Schlusspruefung fuer: {name}"
                 + ("   (KUENSTLICHE Daten, nur Funktionstest)" if demo else ""))
    try:
        freigabe = rg.freigabe_laden(datei)
    except ValueError as ex:
        return _bleibt_zu(str(ex))
    kaputt = tresor_unlesbar(tresor)
    if kaputt:
        return _bleibt_zu(tresor_unlesbar_text(tresor, kaputt, demo))
    eintraege = freigabe.get("regeln", {})

    # ---- 1. Alles, was den Holdout zu haelt. Bis zur Bestaetigung wird im Holdout nichts gerechnet
    #         (nur die Spur der Regel auf den Entwicklungsdaten, fuer den Vergleich mit frueheren Blicken). ----
    if not eintraege:
        return _bleibt_zu(f"{datei.name} gibt es noch nicht oder sie ist leer. Erst kommt der Gesamt-Lauf:  "
                          f"python regeln_pruefen.py{' --demo' if demo else ''}")
    if bool(freigabe.get("kuenstlich")) != demo:
        return _bleibt_zu(f"{datei.name} passt nicht zu diesem Lauf (kuenstliche und echte Daten nie mischen).")
    if name not in eintraege:
        frei = [n for n, x in eintraege.items() if x.get("freigegeben")]
        return _bleibt_zu(f'Eine Regel mit genau dem Namen "{name}" steht nicht in {datei.name}. '
                          f"Freigegeben sind: {', '.join(frei) if frei else 'keine'}.")
    e = eintraege[name]
    blick = holdout_blicke(tresor).get(name)
    if blick and not e.get("holdout"):
        # Der Blick steht im Tresor, fehlt aber in der Liste: Der Lauf damals ist zwischen den zwei
        # Speicherschritten abgebrochen. Jetzt nachtragen - sonst bliebe eine durchgefallene Regel freigegeben.
        holdout_eintragen(e, blick)
        v.schreibe_sicher(datei, json.dumps(freigabe, indent=2, ensure_ascii=False))
        sag(f"  Der Holdout wurde fuer diese Regel schon am {blick['am']} geoeffnet. Das Ergebnis stand im Tresor,")
        sag(f"  fehlte aber in {datei.name}: Der Lauf damals ist vor dem zweiten Speichern abgebrochen.")
        sag("  Es ist jetzt nachgetragen. Gerechnet wurde nichts neu.")
        _holdout_zeigen(blick, f"Sharpe des Vergleichs: {blick['sharpe_vergleich']:.2f}.", [], demo, datei.name,
                        uebung=uebungsregel(name, demo))
        return blick
    frueher = blick or e.get("holdout")
    if frueher:
        ausgang = "bestanden" if frueher["bestanden"] else "nicht bestanden"
        wen = f'die fast gleiche Regel "{frueher["wie"]}"' if frueher.get("wie") else "diese Regel"
        return _bleibt_zu(f"Er wurde fuer {wen} schon am {frueher['am']} geoeffnet (Sharpe "
                          f"{frueher['sharpe']:.2f}, {ausgang}). Ein zweiter Blick waere kein ehrlicher Test mehr.")
    if not e.get("freigegeben"):
        return _bleibt_zu(f"{name} ist nicht freigegeben ({e.get('urteil', 'kein Urteil')}). Geoeffnet wird nur fuer "
                          f"Regeln, die alle fuenf Pruefungen bestanden haben.")
    if e.get("nicht_neu_geprueft_seit"):
        return _bleibt_zu(f"{name} konnte im letzten Gesamt-Lauf nicht neu geprueft werden (Daten fehlten seit "
                          f"{e['nicht_neu_geprueft_seit']}). Erst den Gesamt-Lauf wiederholen:  "
                          f"python regeln_pruefen.py")
    sharpe_test = e.get("werte", {}).get("sharpe_oos")
    if sharpe_test is None:
        return _bleibt_zu(f"In {datei.name} fehlt der Sharpe der Testjahre. Bitte den Gesamt-Lauf neu starten.")
    verloren = [n for n in rg.blicke_ohne_tresor(freigabe, tresor) if n != name]
    if verloren:
        # Die Sperre ueber den Namen traegt die Liste weiter. Die Spuren stehen aber nur im Tresor.
        return _bleibt_zu(
            f"{tresor_luecke_text(verloren, tresor.name)} Ohne ihre Spuren laesst sich nicht pruefen, ob {name} "
            f"dieselbe Wette unter anderem Namen ist. Ausweg 1: {tresor.name} vom alten Rechner zurueckkopieren. "
            f"Ausweg 2: den Gesamt-Lauf starten (python regeln_pruefen.py{' --demo' if demo else ''}). Gibt es "
            f"die Regel noch, baut er ihren Eintrag im Tresor nach.")

    try:
        regeln, _ = rg.sammeln(demo=demo, nur=[e["bereich"]])
    except ValueError as ex:                         # z. B. zwei Regeln mit demselben Namen
        return _bleibt_zu(str(ex))
    regel = next((r for r in regeln if r.name == name), None)
    if regel is None:
        return _bleibt_zu("Die Regel konnte nicht geladen werden (Internet, Schluessel oder Datei fehlt).")
    zu_alt = rg.veraltete_quellen(regel)
    if zu_alt:                                       # sonst rechnete die Regel am Ende mit eingefrorenen Daten
        return _bleibt_zu(
            f"Die Zusatzdaten der Regel sind nicht aktuell ({'; '.join(q.text() for q in zu_alt)}). Im letzten "
            f"Teil des Holdout wuerde sie mit eingefrorenen Daten rechnen, und der eine Blick waere verschenkt. "
            f"Erst erneuern: {'; '.join(sorted({q.erneuern for q in zu_alt if q.erneuern})) or 'siehe Anleitung'}")
    _, start = v.teile_holdout(regel.daten, HOLDOUT_ANTEIL)
    if e.get("holdout_start"):                       # nie frueher beginnen, als die Pruefung aufgehoert hat
        start = max(start, pd.Timestamp(e["holdout_start"]))
    index = regel.daten[regel.ziel].index
    tage = int((index >= start).sum())
    if tage < HOLDOUT_MIN_TAGE:
        return _bleibt_zu(f"Er ist fuer diese Regel erst {tage} Handelstage lang. Unter {HOLDOUT_MIN_TAGE} sagt die "
                          f"Schlusspruefung nichts, und der eine Blick waere verschenkt.")
    params = e.get("params") or regel.standard
    noetig = max(0.0, HOLDOUT_SHARPE_ANTEIL * float(sharpe_test))
    begonnen = rg.holdout_begonnen(tresor).get(name)     # Blick vermerkt, aber nie ein Ergebnis gespeichert
    # Dieselbe Wette unter anderem Namen? Verglichen wird, was die Regel VOR dem Holdout tut: ihre gewaehlte
    # Variante und ihr ganzes Gitter mit dem, was der Tresor zu frueheren Blicken kennt (rg.wette_vergleichen).
    entw = {t: df.loc[df.index < start] for t, df in regel.daten.items()}
    spuren = spuren_der_varianten(regel, entw, params)

    def ausgang(eintrag: dict) -> str:
        erg = eintrag.get("ergebnis", {})
        return "noch ohne Ergebnis" if "bestanden" not in erg else (
            "bestanden" if erg["bestanden"] else "nicht bestanden")
    doppelt = rg.aehnlicher_blick(tresor, name, spuren, HOLDOUT_GLEICHLAUF, params)
    if doppelt:
        eintrag, g = doppelt
        return _bleibt_zu(
            f'Er wurde schon am {eintrag["zeit"]} fuer die Regel "{eintrag["strategie"]}" geoeffnet '
            f"({ausgang(eintrag)}). {name} ist dieselbe Wette: Die gewaehlte Variante laeuft auf den "
            f"Entwicklungsdaten fast genauso wie eine Variante von damals (Gleichlauf der Wochenrenditen {g:.2f}, "
            f"ab {HOLDOUT_GLEICHLAUF:.2f} gilt es als dieselbe Wette). Ein zweiter Blick unter anderem Namen "
            f"waere kein ehrlicher Test mehr.")
    unklar = rg.nicht_vergleichbarer_blick(tresor, name, spuren, regel.maerkte, start, params, HOLDOUT_GLEICHLAUF)
    if unklar:
        return _bleibt_zu(
            f'Er wurde schon am {unklar["zeit"]} fuer die Regel "{unklar["strategie"]}" geoeffnet '
            f"({ausgang(unklar)}). Ob {name} dieselbe Wette ist, laesst sich nicht pruefen: Vor dem damaligen "
            f"Holdout gibt es fuer Varianten, auf die es ankommt, weniger als {v.GLEICHLAUF_MIN_WOCHEN} gemeinsame "
            f"Wochen, in denen beide Regeln schon handeln (oder der alte Eintrag hat keine Spur). Beide handeln "
            f"denselben Markt, und der Holdout von damals ueberschneidet sich mit dem von heute. Im Zweifel "
            f"bleibt er zu.")

    # ---- 2. Zeigen, was passiert, und bestaetigen lassen ----
    sag(f"  Regel:        {name}   [{regel.bereich}, handelt {', '.join(regel.maerkte)}], Parameter {params}")
    sag(f"  Freigegeben:  im Gesamt-Lauf vom {str(freigabe.get('geprueft_am', '?')).replace('T', ' ')}, "
        f"Sharpe in den Testjahren {float(sharpe_test):.2f}")
    sag(f"  Holdout:      {start.date()} bis {index[-1].date()}, {tage} Handelstage ({tage / 252:.1f} Jahre). "
        f"Diese Tage hat noch keine Pruefung gesehen.")
    sag(f"  Massstab:     Bestanden ist nur, wenn der Sharpe im Holdout ueber 0 liegt UND mindestens {noetig:.2f}")
    sag("                erreicht (die Haelfte des Sharpe aus den Testjahren). Das steht fest, bevor jemand hinschaut.")
    sag(f"  Ehrlich dazu: {tage / 252:.1f} Jahre sind wenig. Ein gemessener Sharpe ist hier nur auf etwa "
        f"+/- {v.sharpe_unsicherheit(float(sharpe_test), tage):.1f} genau.")
    sag("                Auch diese Pruefung kann also eine gute Regel ablehnen oder eine schlechte durchlassen.")
    sag("  Folgen:       Faellt die Regel durch, verliert sie die Freigabe und bleibt gesperrt.")
    sag("                Das geht nur EINMAL. Danach ist der Holdout fuer diese Regel verbraucht.")
    if uebungsregel(name, demo):
        sag("  Uebungsregel: Faellt sie durch, zaehlt sie nicht mehr als gepruefte Regel.")
        for zeile in UEBUNG_TROTZDEM:
            sag(f"                {zeile}")
    if name in HOLDOUT_SCHON_GESEHEN and not demo:
        sag(f"  Nicht blind:  Vor dem 20.11.2026 war dieser Holdout schon zu sehen: {HOLDOUT_SCHON_GESEHEN[name]}.")
        sag("                Das Ergebnis zaehlt deshalb weniger als bei einer Regel, deren Holdout niemand kannte.")
    if begonnen:
        sag(f"  Hinweis:      Dieser Blick wurde schon am {begonnen['zeit']} begonnen, aber nicht zu Ende gebracht.")
        sag("                Damals wurde kein Ergebnis gespeichert und keines angezeigt. Er wird jetzt zu Ende")
        sag("                gerechnet und zaehlt weiter als der eine Blick.")
    for blick in v.HoldoutTresor(tresor).bisherige_blicke()[-3:]:
        if blick is not begonnen and not (begonnen and blick["strategie"] == name):
            sag(f"  Schon geoeffnet: {blick['zeit']} fuer {blick['strategie']}")
    sag(f"\n  Wenn du sicher bist: Tippe {HOLDOUT_WORT} und druecke Enter. Alles andere bricht ab.")
    try:
        antwort = eingabe("  > ")
    except EOFError:
        antwort = ""
    if antwort.strip().upper() not in (HOLDOUT_WORT, "\u00d6FFNEN"):
        return _bleibt_zu("nicht bestaetigt.")

    # ---- 3. Erst den Blick im Tresor vermerken, dann rechnen (Regel mit den freigegebenen Parametern,
    #         Kosten wie immer), dann das Ergebnis speichern, ZULETZT zeigen. So gibt es nie ein Ergebnis
    #         ohne Eintrag, und niemand sieht ein Ergebnis, das nicht gespeichert ist. ----
    tresor_buch, warnungen = v.HoldoutTresor(tresor), []
    if not begonnen:
        try:
            warnungen = tresor_buch.oeffnen(name, params, start, {
                "tuer": TUER, "status": "begonnen", "am": dt.datetime.now().strftime("%Y-%m-%d %H:%M")},
                spuren=spuren, maerkte=regel.maerkte)
        except OSError as ex:                        # Tresor nicht beschreibbar: dann lieber gar nicht schauen
            return _bleibt_zu(str(ex))
    r = v.simuliere(regel.daten, regel.strategie(regel.daten, params), KOSTEN).renditen.loc[start:]
    if regel.vergleich is not None:
        g_vergleich, vergleich_name = regel.vergleich(regel.daten, regel.standard), regel.vergleich_name or "Vergleich"
    else:
        g_vergleich = v.halten_strategie({regel.ziel: regel.daten[regel.ziel]})
        vergleich_name = f"{regel.ziel} halten"
    k = v.kennzahlen(r)
    kh = v.kennzahlen(v.simuliere(regel.daten, g_vergleich, KOSTEN).renditen.loc[start:])
    sharpe = float(k["Sharpe"])
    bestanden = bool(sharpe > 0 and sharpe >= noetig)
    h = {"am": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "start": str(start.date()),
         "bis": str(r.index[-1].date()), "tage": len(r), "sharpe": round(sharpe, 3), "noetig": round(noetig, 3),
         "bestanden": bestanden, "cagr": round(float(k["CAGR"]), 4), "maxdd": round(float(k["MaxDD"]), 4),
         "sharpe_vergleich": round(float(kh["Sharpe"]), 3), "params": params}
    # zuerst der Tresor ... (mit den Spuren von HEUTE: Ein begonnener Blick kann aelter sein als der letzte
    # Gesamt-Lauf, und die Regel rechnet inzwischen vielleicht mit einer anderen Variante)
    tresor_buch.nachtragen(name, {"tuer": TUER, **h}, TUER, params, start, spuren=spuren, maerkte=regel.maerkte)
    freigabe = rg.freigabe_laden(datei)
    holdout_eintragen(freigabe["regeln"][name], h)
    v.schreibe_sicher(datei, json.dumps(freigabe, indent=2, ensure_ascii=False))     # ... dann die Liste
    _holdout_zeigen(h, f"Zum Vergleich {vergleich_name}: Sharpe {kh['Sharpe']:.2f}, Rendite pro Jahr "
                       f"{kh['CAGR']:+.1%}.", warnungen, demo, f"{tresor.name}, {datei.name}",
                    uebung=uebungsregel(name, demo))
    return h


def tresor_unlesbar(tresor: Path) -> str:
    """'' = der Tresor laesst sich lesen (oder es gibt ihn noch nicht). Sonst der Grund in einem Wort.
    Gefragt wird VOR dem Rechnen: Vorher fiel eine leere oder halbe Datei erst ganz am Ende des Gesamt-Laufs
    auf, mit einer Python-Fehlermeldung und ohne dass Liste oder Bericht geschrieben wurden."""
    try:
        blicke = v.HoldoutTresor(tresor).bisherige_blicke()
        if not isinstance(blicke, list) or not all(isinstance(b, dict) for b in blicke):
            return "falscher Aufbau"                 # z. B. "{}" oder "null": gueltiges JSON, aber keine Blicke
        holdout_blicke(tresor)
        return ""
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as ex:
        return type(ex).__name__


def tresor_unlesbar_text(tresor: Path, grund: str, demo: bool) -> str:
    return (f"{tresor.name} laesst sich nicht lesen ({grund}). In der Datei steht jeder Blick in den Holdout.\n"
            f"Ausweg 1: eine Kopie der Datei zurueckspielen.\n"
            f"Ausweg 2: die Datei umbenennen (nicht loeschen) und den Gesamt-Lauf starten "
            f"(python regeln_pruefen.py{' --demo' if demo else ''}).\n"
            f"Die Sperren, die in der Freigabe-Liste stehen, gelten dabei weiter, und der Lauf baut ihre "
            f"Eintraege im Tresor nach.")


def gedaechtnis_fehlt() -> bool:
    """Gab es in diesem Ordner noch KEINEN Gesamt-Lauf? Dann fehlt die Freigabe-Liste.
    Das ist beim allerersten Lauf so - und nach einem Umzug auf einen neuen Rechner, wenn nur das Repo
    kopiert wurde: Die Dateien, in denen sich die Pruefung etwas merkt, stehen in .gitignore und reisen
    nicht mit. Gefragt wird nach der Liste und nicht nach 'irgendeiner dieser Dateien': Schon ein Teil-Lauf
    (--nur) legt Versuchsbuch und Stand an. Danach haette der Gesamt-Lauf geschwiegen, der die Freigaben vergibt."""
    return not rg.FREIGABE_DATEI.exists()


def gedaechtnis_warnung() -> list[str]:
    """Die Warnung dazu. Sie nennt auch, welche der anderen Gedaechtnis-Dateien hier (noch) nicht liegen."""
    andere = [TRESOR, VERSUCHSBUCH, STAND]
    da = [n for n in andere if (rg.ORDNER / n).exists()]
    zeilen = [f"ACHTUNG: In diesem Ordner gab es noch keinen Gesamt-Lauf (die Freigabe-Liste {rg.FREIGABE_DATEI.name} "
              "fehlt)."]
    if len(da) < len(andere):
        zeilen.append(f"  Auch nicht da: {', '.join(n for n in andere if n not in da)}.")
    if da:
        zeilen.append(f"  Schon da: {', '.join(da)}.")
    if VERSUCHSBUCH in da or STAND in da:
        zeilen += ["  Versuchsbuch und Stand legt schon ein Teil-Lauf (--nur) an. Stammen sie von diesem Rechner,",
                   "  ersetzen sie die Dateien vom alten Rechner nicht."]
    return zeilen + [
        "  Ist das wirklich dein allererster Gesamt-Lauf? Dann ist alles in Ordnung.",
        "  Bist du von einem anderen Rechner umgezogen, fehlt hier dessen Gedaechtnis: Sperren aus der",
        "  Schlusspruefung und gezaehlte Versuche sind dann vergessen. Eine durchgefallene Regel koennte wieder",
        "  freigegeben werden, und Pruefung 5 waere zu leicht. Kopiere die Dateien vom alten Rechner und starte",
        "  den Lauf noch einmal (welche Dateien, steht in LAPTOP_EINRICHTEN.md im Abschnitt 'Umzug auf einen",
        "  neuen Rechner').",
    ]


def zaehlung_fehlt(alt: dict, im_buch: int) -> list[str]:
    """Die Freigabe-Liste stammt aus einem Ordner, in dem schon Versuche gezaehlt wurden - hier liegen aber
    weder Versuchsbuch noch Stand. So sieht es nach einem Umzug aus, bei dem nur ein Teil der Dateien mitkam.
    Die Luecke im Buch faellt dann nicht von selbst auf: Der Stand, der sie melden wuerde, fehlt ja auch.
    Nur ein Hinweis, keine Sperre: Wer bewusst neu anfaengt, darf das (und liest ihn genau einmal)."""
    gezaehlt = int(alt.get("versuche_gezaehlt", 0) or 0)
    if not alt.get("stand_datei") or not gezaehlt or im_buch or (rg.ORDNER / STAND).exists():
        return []
    return [f"HINWEIS: Die Freigabe-Liste kennt {gezaehlt} gezaehlte Versuche, hier liegen aber weder {VERSUCHSBUCH} "
            f"noch {STAND}.",
            "  Sind sie bei einem Umzug auf dem alten Rechner geblieben? Dann kopiere sie hierher und starte den Lauf",
            "  noch einmal. Sonst beginnt die Zaehlung fuer Pruefung 5 jetzt neu: Varianten von Regeln, die es nicht",
            "  mehr gibt, zaehlen dann nicht mehr mit. Erhalten bleibt nur der bisherige Hoechstwert der Huerde."]


# ---- Laufzettel (Fahrplan vom 21.11.2026, Punkt 5): Womit hat der Lauf gerechnet? Siehe laufzettel.py -------
# Diese Werte einer Regel haengen nur an Kursen, Code und Zufallszahl. Sie muessen bei einer Nachrechnung mit
# eingefrorenen Kursen wieder herauskommen. Pruefung 5 (deflated_p, sharpe_noetig) haengt zusaetzlich am
# Versuchsbuch, das seit dem Lauf gewachsen sein kann, und zaehlt beim Vergleich deshalb nicht mit.
FESTE_WERTE = ("wf_training", "wf_test", "lernjahre", "testjahre", "wf_bestanden", "sharpe_kosten_x2", "sharpe_oos",
               "sharpe_halten", "cagr_oos", "maxdd_oos", "zufall_p")


def laufzettel_beginnen(args, regeln: list, seed: int, teil_lauf: bool):
    """Den Laufzettel dieses Laufs beginnen: Einstellungen, Code, Umgebung und je Regel der Stand ihrer Tabellen.
    Bei echten Kursen werden die Tabellen dabei eingefroren (Ordner kurse_archiv). Ein Fehler hier bricht die
    Pruefung nie ab: Dann gibt es fuer diesen Lauf keinen Zettel. Rueckgabe: das Buch des Zettels oder None."""
    try:
        archiv = None if args.demo else rg.ORDNER / lz.ARCHIV
        gemessen, je_regel = {}, {}
        for r in regeln:
            daten = {}
            for name, tabelle in r.daten.items():
                if (name, id(tabelle)) not in gemessen:      # dieselbe Tabelle in mehreren Regeln: einmal messen
                    gemessen[(name, id(tabelle))] = lz.einfrieren({name: tabelle}, archiv)[name]
                daten[name] = gemessen[(name, id(tabelle))]
            zusatz = [{"quelle": q.quelle, "stand": None if q.stand is None or pd.isna(q.stand)
                       else f"{pd.Timestamp(q.stand):%Y-%m-%d}"} for q in getattr(r, "staende", None) or []]
            je_regel[r.name] = {"bereich": r.bereich, "maerkte": r.maerkte, "varianten": len(r.gitter),
                                "daten": daten, "zusatz": zusatz, "merkmal_vorab_gebaut": r.bau_check is not None}
        art = ("kuenstlich" if args.demo else "Nachrechnung" if args.kurse_von else "Teil-Lauf" if teil_lauf
               else "Gesamt-Lauf")
        zettel = lz.neu(rg.ORDNER / (lz.DATEI_DEMO if args.demo else lz.DATEI), art_des_laufs=art,
                        kuenstlich=bool(args.demo), nur=args.nur or [], kurse_von=args.kurse_von, seed=seed,
                        zufall=args.zufall, kosten=dataclasses.asdict(KOSTEN),
                        einstellungen={"holdout_anteil": HOLDOUT_ANTEIL, "min_punkte": MIN_PUNKTE,
                                       "lern_jahre": LERN_JAHRE, "holdout_gleichlauf": HOLDOUT_GLEICHLAUF},
                        regeln=je_regel)
        if zettel.nicht_geschrieben:                 # sonst stuende eine Kennung in der Liste, die es nicht gibt
            sag(f"HINWEIS: Der Laufzettel liess sich nicht schreiben ({zettel.nicht_geschrieben[0]}). Fuer diesen "
                "Lauf gibt es keinen. Die Pruefung laeuft trotzdem.")
            return None
        ohne = sorted({name for r in je_regel.values() for name, e in r["daten"].items() if e.get("nicht_abgelegt")})
        sag(f"Laufzettel {zettel.lauf_id}: Code, Einstellungen und der Stand von {len(gemessen)} Tabellen sind "
            f"festgehalten ({lz.DATEI_DEMO if args.demo else lz.DATEI})."
            + ("" if args.demo else f" Die Kurse liegen eingefroren in {lz.ARCHIV}."))
        if ohne and not args.demo:
            sag(f"HINWEIS: Nicht eingefroren: {', '.join(ohne)}. Dieser Lauf laesst sich fuer die Regeln mit diesen "
                "Tabellen nicht nachrechnen.")
        return zettel
    except Exception as ex:                          # noqa: BLE001 - der Zettel darf die Pruefung nie stoppen
        sag(f"HINWEIS: Kein Laufzettel fuer diesen Lauf ({type(ex).__name__}: {ex}). Die Pruefung laeuft trotzdem.")
        return None


def uebernommen(e: dict) -> bool:
    """Stammt der Eintrag einer Regel aus einem FRUEHEREN Lauf? Das sind Regeln, die diesmal nicht neu geprueft
    werden konnten (ausgefallene_uebernehmen), und Regeln, die mit --vergessen entfernt wurden und nur wegen
    ihrer Schlusspruefung in der Liste bleiben. Ihre Variante und ihre Kennzahlen hat dieser Lauf nicht gerechnet."""
    return bool(e.get("nicht_neu_geprueft_seit") or e.get("entfernt_am"))


def laufzettel_eintragen(zettel, ergebnisse: dict) -> None:
    """Je Regel festhalten, aus welchem Prueflauf ihr Eintrag stammt. Uebernommene Eintraege behalten die
    Kennung des Laufs, der sie zuletzt wirklich geprueft hat (Fund der Gegenpruefung vom 21.11.2026: Vorher
    nannte die Liste fuer jede Regel den heutigen Lauf, auch wenn deren Variante aus einem frueheren stammte)."""
    for e in ergebnisse.values():
        if not uebernommen(e):
            e["laufzettel"] = zettel.lauf_id if zettel is not None else None


def laufzettel_beenden(zettel, ergebnisse: dict, huerde: float, versuche: int) -> None:
    """Das Ergebnis des Laufs in den Laufzettel schreiben: je Regel Variante, Punkte, Urteil und Kennzahlen.
    Uebernommene Eintraege (siehe uebernommen) stehen dort mit 'uebernommen' und ohne Kennzahlen: Sie wurden in
    diesem Lauf nicht gerechnet, und eine Nachrechnung vergleicht sie deshalb nicht.
    Laeuft erst, NACHDEM die Freigabe-Liste geschrieben ist: Ein Ergebnis im Zettel heisst so, dass der Lauf zu
    Ende kam. Laesst sich das Ergebnis nicht schreiben, steht das im Bericht."""
    if zettel is None:
        return
    regeln = {}
    for n, e in ergebnisse.items():
        if uebernommen(e):
            regeln[n] = {"uebernommen": True, "laufzettel": e.get("laufzettel"), "params": e.get("params"),
                         "freigegeben": bool(e.get("freigegeben")), "urteil": e.get("urteil")}
        else:
            regeln[n] = {"params": e.get("params"), "punkte": e.get("punkte"),
                         "freigegeben": bool(e.get("freigegeben")), "urteil": e.get("urteil"),
                         "holdout_start": e.get("holdout_start"), "werte": e.get("werte") or {}}
    vorher = len(zettel.nicht_geschrieben)
    try:
        zettel.schreibe(lz.ENDE, freigegeben=sorted(n for n, e in ergebnisse.items() if e.get("freigegeben")),
                        huerde=round(float(huerde), 3), versuche=int(versuche), regeln=regeln)
    except Exception as ex:                          # noqa: BLE001
        sag(f"HINWEIS: Das Ergebnis liess sich nicht in den Laufzettel schreiben ({type(ex).__name__}: {ex}).")
        return
    if len(zettel.nicht_geschrieben) > vorher:
        sag(f"HINWEIS: Das Ergebnis liess sich nicht in den Laufzettel schreiben ({zettel.nicht_geschrieben[-1]}). "
            f"Der Lauf {zettel.lauf_id} hat zu Ende gerechnet, steht im Laufzettel aber als 'ohne Ergebnis'.")


def vorlage_lesen(kennung: str) -> dict:
    """--kurse-von: den Laufzettel des frueheren Laufs holen ({'start': ..., 'ende': ...}). Das geschieht VOR dem
    Laden der Regeln, damit ein Tippfehler in der Kennung nicht erst nach Minuten auffaellt.
    Gibt es den Laufzettel nicht: SystemExit. Laeufe mit kuenstlichen Kursen stehen in einer eigenen Datei und
    haben keine eingefrorenen Kurse, sie lassen sich so nicht nachrechnen."""
    laeufe = lz.lese(rg.ORDNER / lz.DATEI)
    if kennung not in laeufe:
        raise SystemExit(f"Abbruch, es wurde nichts geprueft: Den Laufzettel {kennung} gibt es nicht. "
                         "Welche es gibt, zeigt:  python laufzettel.py")
    return laeufe[kennung]


def kurse_einsetzen(regeln: list, vorlage: dict, kennung: str) -> tuple[list, dict[str, str]]:
    """--kurse-von: die eingefrorenen Tabellen eines frueheren Laufs in die Regeln von heute einsetzen.
    Rueckgabe: (Regeln mit den Tabellen von damals, Regelname -> Grund, warum sie sich nicht nachrechnen laesst)."""
    archiv = rg.ORDNER / lz.ARCHIV
    damals_alle = vorlage["start"].get("regeln") or {}
    bleiben, weg, geholt = [], {}, {}
    for r in regeln:
        damals = damals_alle.get(r.name)
        if damals is None:
            weg[r.name] = f"stand nicht im Lauf {kennung}"
            continue
        try:
            daten = {}
            for name in r.daten:                     # die Reihenfolge der Regel bleibt: ihr Ziel-Markt zuerst
                eintrag = damals["daten"].get(name)
                if eintrag is None:
                    raise lz.ArchivFehler(f"die Tabelle {name} gab es damals nicht")
                if eintrag.get("nicht_abgelegt"):
                    raise lz.ArchivFehler(f"{name} wurde damals nicht eingefroren ({eintrag['nicht_abgelegt']})")
                if (name, eintrag["abdruck"]) not in geholt:
                    geholt[(name, eintrag["abdruck"])] = lz.auftauen(name, eintrag, archiv)
                daten[name] = geholt[(name, eintrag["abdruck"])]
        except lz.ArchivFehler as ex:
            weg[r.name] = str(ex)
            continue
        bleiben.append(dataclasses.replace(r, daten=daten))
    return bleiben, weg


def nachrechnung_vergleichen(vorlage: dict, ergebnisse: dict, kennung: str,
                             nicht_eingesetzt: dict[str, str] | None = None) -> list[str]:
    """Kommt bei der Nachrechnung dasselbe heraus wie im Lauf von damals? Verglichen werden je Regel die
    gewaehlte Variante und die Kennzahlen, die nur an Kursen, Code und Zufallszahl haengen (FESTE_WERTE).
    Gezaehlt wird gegen ALLE Regeln des Laufs von damals: Eine Regel, die heute fehlt oder deren Kurse sich nicht
    zurueckholen liessen (nicht_eingesetzt: Name -> Grund), ist nicht nachgerechnet und steht mit Grund da."""
    start, ende = vorlage["start"], vorlage["ende"]
    if ende is None:
        return [f"  Der Lauf {kennung} hat kein Ergebnis geschrieben (abgebrochen?). Es gibt nichts zu vergleichen."]
    nicht_eingesetzt = nicht_eingesetzt or {}
    damals_alle = ende.get("regeln") or {}
    # Eintraege, die der Lauf von damals selbst nur aus einem frueheren Lauf uebernommen hat, hat er nicht gerechnet
    frueher = {n: d for n, d in damals_alle.items() if d.get("uebernommen")}
    damals_alle = {n: d for n, d in damals_alle.items() if n not in frueher}
    gleich, anders, fehlt = [], [], []
    for n, d in damals_alle.items():
        e = ergebnisse.get(n)
        if e is None:
            grund = nicht_eingesetzt.get(n, "heute nicht geladen (umbenannt, entfernt oder Quelle aus)")
            fehlt.append(f"    {n}: {grund}")
            continue
        unterschiede = []
        if json.dumps(e.get("params"), sort_keys=True, default=str) != json.dumps(d.get("params"), sort_keys=True,
                                                                                    default=str):
            unterschiede.append(f"Variante damals {d.get('params')}, heute {e.get('params')}")
        heute_w, damals_w = e.get("werte") or {}, d.get("werte") or {}
        unterschiede += [f"{k} damals {damals_w.get(k)}, heute {heute_w.get(k)}" for k in FESTE_WERTE
                         if heute_w.get(k) != damals_w.get(k)]
        if unterschiede:
            zettel = (start.get("regeln") or {}).get(n, {})
            ohne_eis = zettel.get("merkmal_vorab_gebaut") or any(t.get("nicht_abgelegt")
                                                                 for t in (zettel.get("daten") or {}).values())
            grund = " (die Regel nutzt Daten, die nicht eingefroren sind)" if ohne_eis else ""
            anders.append(f"    {n}{grund}: " + "; ".join(unterschiede[:4])
                          + (f"; und {len(unterschiede) - 4} weitere" if len(unterschiede) > 4 else ""))
        else:
            gleich.append(n)
    zeilen = [f"  NACHRECHNUNG von Lauf {kennung}: {len(gleich)} von {len(damals_alle)} Regeln des Laufs liefern "
              "dieselbe Variante und dieselben Kennzahlen wie damals."]
    if anders:
        zeilen += ["  Abweichend:"] + anders
    if fehlt:
        zeilen += ["  Nicht nachgerechnet:"] + fehlt
    if frueher:
        zeilen += ["  Hat der Lauf damals nicht selbst geprueft (aus einem frueheren Lauf uebernommen), deshalb "
                   "nicht verglichen:"]
        zeilen += [f"    {n}: Eintrag aus Lauf {d.get('laufzettel') or 'unbekannt'}" for n, d in frueher.items()]
    if not damals_alle:
        zeilen.append("  Der Lauf hat keine Regel selbst geprueft. Es gibt nichts nachzurechnen.")
        return zeilen
    code = lz.code_vergleich(start.get("code") or {}, lz.code_abdruck())
    umgebung = lz.umgebung()
    pakete = sorted(f"{k} {w} statt {umgebung.get(k, 'fehlt')}" for k, w in (start.get("umgebung") or {}).items()
                    if umgebung.get(k, "fehlt") != w)
    if code:
        zeilen.append(f"  Der Code ist seit damals anders ({'; '.join(code)}).")
    if pakete:
        zeilen.append(f"  Die Umgebung ist eine andere als damals: {', '.join(pakete)}.")
    if not anders and not fehlt and not code and not pakete:
        zeilen.append("  Kurse, Code und Umgebung sind dieselben. Das Ergebnis ist damit nachgerechnet.")
    elif not anders and not fehlt:
        zeilen.append("  Alle Regeln liefern dasselbe, obwohl sich Code oder Umgebung geaendert haben.")
    zeilen.append("  Pruefung 5 und die Punkte zaehlen hier nicht mit: Sie haengen am Versuchsbuch, das seit damals "
                  "gewachsen sein kann.")
    return zeilen


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--demo", action="store_true")
    a.add_argument("--mnemosyne", action="store_true", help="SMA-Demo vorab registrieren und mit Mnemosyne speichern")
    a.add_argument("--nur", nargs="*", help="nur diese Bereiche, z. B. --nur Grundregel Gold-Signale")
    a.add_argument("--zufall", type=int, default=ZUFALL_DURCHLAEUFE, help="Durchlaeufe Zufallstest")
    a.add_argument("--holdout", metavar="REGELNAME",
                   help="Schlusspruefung: den Holdout fuer EINE freigegebene Regel EINMAL oeffnen")
    a.add_argument("--vergessen", metavar="REGELNAME",
                   help="eine Regel, die es mit Absicht nicht mehr gibt, aus der Freigabe-Liste nehmen")
    a.add_argument("--kurse-von", metavar="LAUFZETTEL", dest="kurse_von",
                   help="Nachrechnung: mit den eingefrorenen Kursen dieses Laufs rechnen (siehe python laufzettel.py). "
                        "Nur zum Anschauen: Freigabe-Liste und Versuchsbuch bleiben unveraendert")
    args = a.parse_args(argv)
    if args.mnemosyne:
        if not args.demo or args.nur is not None or args.kurse_von or args.holdout or args.vergessen:
            a.error("--mnemosyne ist ausschliesslich mit --demo verfuegbar.")
        from Mnemosyne.__main__ import demo, summary
        from Mnemosyne.core import ResearchError

        try:
            sag(json.dumps(summary(demo()), ensure_ascii=True))
        except ResearchError as fehler:               # z. B. Pilot schon mit aelterem Code-Stand gespeichert
            raise SystemExit(f"Mnemosyne: {fehler}") from None
        return None
    if args.kurse_von and (args.demo or args.nur or args.holdout is not None or args.vergessen is not None):
        a.error("--kurse-von passt nicht zu --demo, --nur, --holdout und --vergessen")
    if args.holdout is not None or args.vergessen is not None:
        if args.nur or (args.holdout is not None and args.vergessen is not None):
            a.error("--holdout, --vergessen und --nur passen nicht zusammen")
        if args.vergessen is not None:
            return vergessen(args.vergessen, args.demo)
        try:
            return holdout_oeffnen(args.holdout, args.demo)
        except PermissionError as ex:                # eine Datei liess sich nicht ersetzen (Windows-Sperre)
            raise SystemExit(f"\nAbbruch: {ex}\nStarte den Befehl danach einfach noch einmal. Es wird nichts "
                             "doppelt gezaehlt: Was schon im Tresor steht, wird nur nachgetragen.") from ex
    bericht.clear()

    sag(f"Regel-Pruefung {dt.datetime.now():%Y-%m-%d %H:%M}, Daten: "
        f"{'KUENSTLICH (nur Funktionstest)' if args.demo else 'echt (Yahoo und deine Quellen)'}")
    # Nachrechnung (--kurse-von): rechnet mit den eingefrorenen Kursen eines frueheren Laufs. Sie ist nur zum
    # Anschauen: wie ein Teil-Lauf ohne Freigaben, und wie ein Demo-Lauf mit Versuchsbuch und Stand nur im
    # Speicher. Sonst zaehlten alte Kurse im Versuchsbuch als neue Versuche und machten Pruefung 5 schwerer.
    nachrechnung = bool(args.kurse_von)
    teil_lauf = (bool(args.nur) or nachrechnung) and not args.demo
    # Vor dem Lauf fragen: Er legt die Dateien an. Die Warnung steht in JEDEM Lauf mit echten Daten, bis es
    # die Freigabe-Liste gibt, also auch in Teil-Laeufen und im ersten Gesamt-Lauf danach.
    warnung = [] if args.demo or nachrechnung or not gedaechtnis_fehlt() else gedaechtnis_warnung()
    for zeile in warnung:
        sag(zeile)
    vorlage = vorlage_lesen(args.kurse_von) if nachrechnung else None
    fehlen: dict[str, str] = {}
    kaputt = tresor_unlesbar(rg.ORDNER / (TRESOR_DEMO if args.demo else TRESOR))
    if kaputt:                                       # vor dem Rechnen, nicht erst nach vielen Minuten
        raise SystemExit("Abbruch, es wurde nichts geprueft und nichts gespeichert: " + tresor_unlesbar_text(
            rg.ORDNER / (TRESOR_DEMO if args.demo else TRESOR), kaputt, args.demo))
    try:
        regeln, hinweise = rg.sammeln(demo=args.demo, nur=args.nur)
    except ValueError as ex:                         # z. B. zwei Regeln mit demselben Namen
        raise SystemExit(f"Abbruch, es wurde nichts geprueft und nichts gespeichert: {ex}") from ex
    sag(f"{len(regeln)} Regeln geladen.")
    if nachrechnung:
        regeln, fehlen = kurse_einsetzen(regeln, vorlage, args.kurse_von)
        args.zufall = int(vorlage["start"].get("zufall", args.zufall))
        sag(f"NACHRECHNUNG: {len(regeln)} Regeln rechnen mit den eingefrorenen Kursen von Lauf {args.kurse_von} "
            f"({str(vorlage['start'].get('zeit', ''))[:10]}). Freigabe-Liste und Versuchsbuch bleiben unveraendert.")
        for name, grund in fehlen.items():
            sag(f"  nicht nachrechenbar: {name}: {grund}")
        if not regeln:
            raise SystemExit(f"Abbruch, es wurde nichts geprueft: Keine Regel von heute laesst sich mit den Kursen "
                             f"von Lauf {args.kurse_von} nachrechnen.\n"
                             + "\n".join(f"  {name}: {grund}" for name, grund in fehlen.items()))

    # Demo-Laeufe rechnen mit einem Buch im Speicher: kuenstliche Versuche gehoeren nicht ins echte Buch
    try:
        buch = v.Versuchsbuch(None if args.demo or nachrechnung else rg.ORDNER / VERSUCHSBUCH)
    except ValueError as ex:                         # Buch UND Sicherung nicht lesbar
        raise SystemExit(f"Abbruch, es wurde nichts geprueft und nichts gespeichert.\n{ex}") from ex
    if buch.hinweis:
        sag(f"HINWEIS: {buch.hinweis}")
    vorher = len(buch)
    datei = rg.FREIGABE_DEMO if args.demo else rg.FREIGABE_DATEI
    try:
        alt = rg.freigabe_laden(datei)
    except ValueError as ex:                         # halbe Datei nach einem abgebrochenen Lauf
        sag(f"HINWEIS: {ex}\n         Dieser Lauf schreibt sie neu.")
        alt = {}
    ohne_zaehlung = [] if args.demo or nachrechnung else zaehlung_fehlt(alt, vorher)
    for zeile in ohne_zaehlung:
        sag(zeile)
    # Das Gedaechtnis neben dem Buch (eigene Datei): welche Varianten es je gab und wie hoch die Huerde
    # schon einmal war. Demo-Laeufe haben nichts davon auf der Platte. Aeltere Laeufe fuehrten die Zahl der
    # Varianten in der Freigabe-Liste: Sie wird einmal uebernommen. Eine Liste von diesem Programmstand
    # ('stand_datei') ist dafuer keine Quelle mehr, sonst liesse sich nie bewusst neu anfangen.
    stand = v.VersuchsStand(None) if args.demo or nachrechnung else v.VersuchsStand(
        rg.ORDNER / STAND, 0 if alt.get("stand_datei") else int(alt.get("versuche_gezaehlt", 0) or 0),
        float(alt.get("deflated_huerde", 0.0) or 0.0))

    hypothesen = rg.hypothesen_laden()
    # Der Blick-in-die-Zukunft-Check zieht Stichproben. Jeden Tag andere: So wird ueber viele Laeufe immer
    # mehr abgedeckt, und ein Fehler, der einmal durchrutscht, rutscht nicht jedes Mal durch.
    seed = (dt.date.today() - dt.date(2020, 1, 1)).days
    if vorlage is not None:                          # Nachrechnung: dieselben Stichproben-Tage wie damals
        seed = int(vorlage["start"].get("seed", seed))
    zettel = laufzettel_beginnen(args, regeln, seed, teil_lauf)
    zwischen = {}
    nicht_pruefbar = {}              # Regelname -> Grund: Die Pruefung kam diesmal nicht zu Ende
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
            zwischen[r.name] = pruefe(r, buch, args.zufall, seed)
            zwischen[r.name]["hypothese_vorab"] = hypothesen[eintrag]["vorab"]
            if zwischen[r.name].get("urteil") == "zu wenig Daten":
                nicht_pruefbar[r.name] = "diesmal zu wenig Daten erhalten"
            elif zwischen[r.name].get("urteil") == ZUSATZ_ZU_ALT:
                nicht_pruefbar[r.name] = "Zusatzdaten zu alt"
        except Exception as ex:                      # noqa: BLE001 - eine kaputte Regel stoppt nicht alle
            sag(f"  Fehler: {type(ex).__name__}: {ex}")
            zwischen[r.name] = {**leer, "urteil": f"Fehler: {ex}"}
            nicht_pruefbar[r.name] = f"Fehler bei der Pruefung: {type(ex).__name__}"

    buch.speichern()
    alle_sharpes, gruppen = buch.sharpes(), buch.regeln()
    # Fehlen im Buch Varianten, die schon einmal gezaehlt wurden (Datei geloescht?), waere die Huerde von
    # Pruefung 5 zu niedrig. Lieber nichts freigeben als zu leicht freigeben. Die Luecke laesst sich nicht
    # mit anderen Varianten auffuellen, und sie gilt in jedem Lauf, bis sie behoben ist.
    luecke = stand.luecke(buch)
    buch_vollstaendig = not luecke
    # Die Huerde darf durch zusaetzliche Versuche nie sinken: mindestens ihr bisheriger Hoechstwert.
    mindest_huerde = stand.huerde
    berechnet = v.erwartetes_maximum(alle_sharpes, gruppen)
    try:
        stand.fortschreiben(buch, berechnet)         # JEDER Lauf, auch der Teil-Lauf
    except OSError as ex:
        sag(f"HINWEIS: {STAND} liess sich nicht schreiben ({type(ex).__name__}). Der naechste Lauf holt das nach.")
    ergebnisse = {n: (urteil(e, alle_sharpes, buch_vollstaendig, gruppen, mindest_huerde) if "_oos" in e else e)
                  for n, e in zwischen.items()}
    # Bisher freigegeben, diesmal aber nicht ladbar (Ausfall): Der alte Eintrag bleibt vorerst stehen
    behalten, verfallen = ([], []) if teil_lauf else ausgefallene_uebernehmen(
        ergebnisse, alt, hinweise, dt.date.today(), nicht_pruefbar)
    # Fruehere Schlusspruefungen gelten weiter: Wer im Holdout durchgefallen ist, bleibt gesperrt.
    # Zwei Quellen (Tresor und alte Freigabe-Liste), damit eine geloeschte Datei die Sperre nicht aufhebt.
    tresor = rg.ORDNER / (TRESOR_DEMO if args.demo else TRESOR)
    # Kennt die alte Liste Schlusspruefungen, die im Tresor fehlen (Datei verloren, beim Umzug nicht
    # mitgenommen)? Dann fehlen dort die Spuren, und dieselbe Regel unter anderem Namen bliebe unerkannt.
    # Gibt es die Regel noch, wird ihr Eintrag nachgebaut: Ergebnis aus der Liste, Spuren aus der Regel von heute.
    tresor_luecke, nachgebaut = rg.blicke_ohne_tresor(alt, tresor), []
    geladen = {r.name: r for r in regeln}
    for n in ([] if teil_lauf else tresor_luecke):
        spuren = zwischen.get(n, {}).get("_spuren")
        if not spuren and n in geladen:              # die Pruefung kam nicht bis zu den Spuren: direkt rechnen
            try:
                spuren = spuren_der_varianten(geladen[n], v.teile_holdout(geladen[n].daten, HOLDOUT_ANTEIL)[0])
            except Exception:                        # noqa: BLE001 - eine kaputte Regel stoppt nicht alle
                spuren = None
        if spuren:
            # Welche Variante damals geprueft wurde, steht im Ergebnis. Bei aelteren Eintraegen fehlt das: Dann
            # ist es unsicher, und beim Vergleich zaehlt jede Variante, als waere sie die gepruefte.
            geprueft = alt["regeln"][n]["holdout"].get("params")
            try:
                v.HoldoutTresor(tresor).nachbauen(
                    n, geprueft if geprueft is not None else alt["regeln"][n].get("params") or {},
                    {"tuer": TUER, **alt["regeln"][n]["holdout"]}, spuren, geladen[n].maerkte,
                    variante_unsicher=geprueft is None)
                nachgebaut.append(n)
            except OSError as ex:
                sag(f"HINWEIS: {tresor.name} liess sich nicht schreiben ({type(ex).__name__}).")
    tresor_luecke = [n for n in tresor_luecke if n not in nachgebaut]
    blicke = holdout_blicke(tresor)
    aufgehoben = []                  # (Regel, Quelle): geerbte Sperren, die diesmal nicht mehr gelten
    aufgehoben_eigen = []            # dasselbe fuer Regeln mit eigenem bestandenem Blick
    andere_fassung = []              # (Regel, Vergleich): Holdout bestanden, aber nicht mit der heutigen Variante
    for n, e in ergebnisse.items():
        alt_h = alt.get("regeln", {}).get(n, {}).get("holdout")
        # Der EIGENE Blick gilt fuer immer, egal welche Variante die Regel inzwischen waehlt
        h = blicke.get(n) or (alt_h if alt_h and not alt_h.get("wie") else None)
        if not h:
            # Dieselbe Wette unter anderem Namen: Ist eine Regel, die dasselbe tut, im Holdout schon
            # durchgefallen, gilt ihre Sperre auch hier. Sonst genuegte ein neuer Name fuer einen neuen Versuch.
            # Diese GEERBTE Sperre wird in jedem Gesamt-Lauf neu abgeleitet. Waehlt die Regel inzwischen eine
            # Variante, die etwas anderes tut, faellt sie weg: Einen eigenen Blick hatte die Regel ja nie.
            spuren, gewaehlt = zwischen.get(n, {}).get("_spuren"), zwischen.get(n, {}).get("params")
            # Gefragt wird nur nach DURCHGEFALLENEN Blicken: Ein bestandener, der noch etwas aehnlicher laeuft,
            # darf die Sperre nicht verdecken.
            doppelt = rg.aehnlicher_blick(tresor, n, spuren, HOLDOUT_GLEICHLAUF, gewaehlt, durchgefallen=True)
            if doppelt:
                h = {**{k: w for k, w in doppelt[0]["ergebnis"].items() if k not in ("tuer", "params")},
                     "wie": doppelt[0]["strategie"], "gleichlauf": round(doppelt[1], 3)}
            elif alt_h and rg.geerbte_sperre_haelt(tresor, alt_h["wie"], spuren, gewaehlt, HOLDOUT_GLEICHLAUF):
                h = alt_h                            # nicht neu ableitbar (Quelle oder Spuren fehlen): Sie haelt
            elif alt_h:
                aufgehoben.append((n, alt_h["wie"]))
        if h:
            # 'Bestanden' gilt fuer die Fassung, die damals geprueft wurde, nicht fuer den Namen: Waehlt die Regel
            # inzwischen eine Variante, die anders laeuft, steht das im Urteil. Die Sperre bleibt am Namen.
            fassung, geerbt = None, None
            if h.get("bestanden") and not h.get("wie"):
                spuren, gewaehlt = zwischen.get(n, {}).get("_spuren"), zwischen.get(n, {}).get("params")
                alt_e = alt.get("regeln", {}).get(n, {})
                if spuren:
                    fassung = rg.gepruefte_fassung(tresor, n, spuren, gewaehlt, HOLDOUT_GLEICHLAUF)
                else:                    # diesmal nicht geprueft: das Urteil von damals, sonst die Parameter
                    fassung = alt_e.get("holdout_fassung")
                    if fassung is None and (e.get("params") is None or e.get("params") != h.get("params")):
                        fassung = {"urteil": "unklar", "gleichlauf": None}
                if fassung and fassung.get("urteil") != "gleich":
                    andere_fassung.append((n, fassung))
                # Ein eigener bestandener Blick schuetzt nicht vor der Sperre einer ANDEREN Regel, die dieselbe
                # Wette ist und durchgefallen ist (Fund der Gegenpruefung vom 21.11.2026). Wie oben wird diese
                # Sperre in jedem Gesamt-Lauf neu abgeleitet, und sie haelt, wenn sich das nicht pruefen laesst.
                doppelt = rg.aehnlicher_blick(tresor, n, spuren, HOLDOUT_GLEICHLAUF, gewaehlt, durchgefallen=True)
                alt_geerbt = alt_e.get("holdout_geerbt")
                if doppelt:
                    geerbt = {**{k: w for k, w in doppelt[0]["ergebnis"].items() if k not in ("tuer", "params")},
                              "wie": doppelt[0]["strategie"], "gleichlauf": round(doppelt[1], 3)}
                elif alt_geerbt and rg.geerbte_sperre_haelt(tresor, alt_geerbt["wie"], spuren, gewaehlt,
                                                             HOLDOUT_GLEICHLAUF):
                    geerbt = alt_geerbt
                elif alt_geerbt:
                    aufgehoben_eigen.append((n, alt_geerbt["wie"]))
            holdout_eintragen(e, h, fassung, geerbt)
    behalten = [n for n in behalten if ergebnisse[n]["freigegeben"]]

    huerde = v.huerde_mit_hoechststand(alle_sharpes, gruppen, mindest_huerde)
    ueberschrift(f"Gesamturteil (Pruefung 5 zaehlt {len(alle_sharpes)} Varianten aus dem Versuchsbuch, "
                 f"davon {len(alle_sharpes) - vorher} neu; Huerde: Sharpe {huerde:.2f})")
    sag(gesamt_tabelle(ergebnisse).to_string(index=False) if ergebnisse else "  keine Regel geprueft")
    sag("\n  Lesehilfe: 'Sharpe Test' = Sharpe der Regel in den Testjahren. 'noetig fuer 5' = so hoch "
        "haette er fuer Pruefung 5 sein muessen.")
    sag("             'Idee vorab' = Die Idee stand in HYPOTHESEN.md, BEVOR die Regel echte Kurse gesehen hat.")
    if berechnet < mindest_huerde - 0.005:
        sag(f"\n  HINWEIS: Aus dem Buch von heute ergaebe sich nur die Huerde {berechnet:.2f}. Gerechnet wird mit "
            f"ihrem bisherigen")
        sag(f"  Hoechstwert {mindest_huerde:.2f}: Zusaetzliche Versuche duerfen Pruefung 5 nie leichter machen.")
    if buch.umgebaut:
        sag(f"\n  HINWEIS: {len(buch.umgebaut)} Variante(n) rechnen in vergangenen Jahren anders als beim letzten "
            "Mal (Regel umgebaut,")
        sag("  andere Daten oder anderer Markt). Ihr alter Stand bleibt als eigener Versuch im Buch und zaehlt "
            "bei Pruefung 5 mit:")
        for zeile in buch.umgebaut[:5]:
            sag(f"    {zeile}")
        if len(buch.umgebaut) > 5:
            sag(f"    ... und {len(buch.umgebaut) - 5} weitere")
    if not buch_vollstaendig:
        sag(f"\n  ACHTUNG: Das Versuchsbuch ist unvollstaendig. {luecke}")
        sag(f"  Wurde {VERSUCHSBUCH} geloescht? Solange das so ist, wird nichts freigegeben - auch in spaeteren "
            "Laeufen nicht.")
        sag("  Die Luecke laesst sich nicht mit anderen Varianten auffuellen.")
        sag(f"  Ausweg 1: eine Kopie von {VERSUCHSBUCH} zurueckspielen.")
        sag(f"  Ausweg 2 (bewusster Neuanfang): {STAND} umbenennen (nicht loeschen). Die Freigabe-Liste "
            f"{datei.name}")
        sag("  dabei NICHT loeschen: Ohne sie verkauft der Abendlauf offene Positionen.")
        sag("  Bei Ausweg 2 sind die fehlenden Versuche vergessen und Pruefung 5 ist ab dann zu leicht. "
            "Bitte aufschreiben.")
    if warnung or ohne_zaehlung:                     # noch einmal am Ende: Dort wird der Bericht gelesen
        sag("")
        for zeile in warnung + ohne_zaehlung:
            sag("  " + zeile)
    if nachgebaut:
        sag(f"\n  HINWEIS: {tresor.name} kannte die Schlusspruefung fuer {', '.join(nachgebaut)} nicht mehr "
            "(Datei verloren oder")
        sag("  beim Umzug nicht mitgenommen). Der Eintrag wurde nachgebaut: das Ergebnis aus der Freigabe-Liste, "
            "die Spuren")
        sag("  aus der Regel von heute. Damit wird dieselbe Regel unter einem anderen Namen wieder erkannt.")
    if aufgehoben:
        sag("\n  HINWEIS: Geerbte Sperre aufgehoben: "
            + ", ".join(f'{n} (war gesperrt als "{quelle}")' for n, quelle in aufgehoben) + ".")
        sag("  Die Regel waehlt inzwischen eine Variante, die auf den Entwicklungsdaten nicht mehr so laeuft wie die "
            "Regel,")
        sag("  die im Holdout durchgefallen ist. Einen eigenen Blick in den Holdout hatte sie nie.")
    if aufgehoben_eigen:
        sag("\n  HINWEIS: Geerbte Sperre aufgehoben: "
            + ", ".join(f'{n} (war gesperrt als "{quelle}")' for n, quelle in aufgehoben_eigen) + ".")
        sag("  Die Regel waehlt wieder eine Variante, die nicht mehr so laeuft wie die durchgefallene Regel. Ihr "
            "eigener Blick in den")
        sag("  Holdout (bestanden) bleibt, wie er war. Einen zweiten Blick bekommt sie nicht.")
    if andere_fassung:
        anders = [n for n, f in andere_fassung if f.get("urteil") == "anders"]
        unklar = [n for n, f in andere_fassung if f.get("urteil") != "anders"]
        if anders:
            sag(f"\n  HINWEIS: 'Holdout bestanden' gilt bei {', '.join(anders)} nur fuer eine fruehere Fassung.")
            sag("  Die heute gewaehlte Variante laeuft auf den Entwicklungsdaten anders als die damals gepruefte. "
                "Sie hat den")
            sag("  Holdout nie gesehen, und einen zweiten Blick gibt es nicht. Neue ehrliche Daten liefert nur der "
                "Schattenbetrieb.")
        if unklar:
            sag(f"\n  HINWEIS: Bei {', '.join(unklar)} laesst sich nicht pruefen, ob 'Holdout bestanden' fuer die "
                "heutige Fassung gilt")
            sag("  (die damals gepruefte Variante oder ihre Spur ist nicht bekannt, oder es gibt zu wenig "
                "gemeinsame Wochen).")
    if tresor_luecke:
        sag(f"\n  ACHTUNG: {tresor_luecke_text(tresor_luecke, tresor.name)}")
        sag("  Die Sperre ueber den Namen gilt weiter. Dieselbe Regel unter einem ANDEREN Namen laesst sich aber "
            "nicht mehr")
        sag("  erkennen, weil ihre Spuren fehlen. Solange das so ist, bleibt der Holdout fuer alle anderen Regeln "
            "zu.")
        sag(f"  Ausweg: {tresor.name} vom alten Rechner zurueckkopieren. Oder die Regel wieder in die "
            "Regel-Zentrale aufnehmen")
        sag("  und den Gesamt-Lauf starten: Dann wird ihr Eintrag nachgebaut.")
    frei = [n for n, e in ergebnisse.items() if e["freigegeben"]]
    if nachrechnung:
        sag("")
        for zeile in nachrechnung_vergleichen(vorlage, ergebnisse, args.kurse_von, fehlen):
            sag(zeile)
        sag("  Nur zum Anschauen. Freigaben vergibt und entzieht nur der Gesamt-Lauf:  python regeln_pruefen.py")
    elif teil_lauf:
        sag(f"\n  TEIL-LAUF (--nur): nur zum Anschauen. 5 von 5 haetten: {', '.join(frei) if frei else 'keine'}.")
        sag("  Freigaben vergibt und entzieht nur der Gesamt-Lauf:  python regeln_pruefen.py")
    else:
        sag(f"\n  Freigegeben: {', '.join(frei) if frei else 'KEINE - dann eroeffnet das Paper Trading nichts Neues.'}")
        ohne_mt5 = [n for n in frei if not ergebnisse[n].get("handelbar", bool(ergebnisse[n]["mt5"]))]
        if ohne_mt5:
            sag(f"  Freigegeben, aber bei MT5 noch nicht handelbar (Symbole fehlen): {', '.join(ohne_mt5)}")
        if behalten:
            sag(f"\n  ACHTUNG: Diesmal NICHT neu geprueft: {', '.join(behalten)}")
            for n in behalten:
                sag(f"    {n}: {ergebnisse[n]['urteil'].split(' | nicht neu geprueft ')[-1]}")
            sag(f"  Die Freigabe bleibt vorerst stehen (hoechstens {MAX_TAGE_OHNE_PRUEFUNG} Tage ab dem genannten "
                "Datum). Bitte Internet,")
            sag("  Schluessel und Dateien pruefen und den Lauf wiederholen.")
            sag("  Gibt es eine dieser Regeln mit Absicht nicht mehr:  python regeln_pruefen.py --vergessen "
                '"Regelname"')
        if verfallen:
            sag(f"\n  ACHTUNG: Freigabe verfallen, weil die Regel seit ueber {MAX_TAGE_OHNE_PRUEFUNG} Tagen nicht "
                f"mehr geprueft werden konnte: {', '.join(verfallen)}")
        verloren = [n for n, e in alt.get("regeln", {}).items() if e.get("freigegeben") and n not in verfallen
                    and not ergebnisse.get(n, {}).get("freigegeben")]
        if verloren and not args.demo:
            sag("\n  ACHTUNG: Freigabe verloren seit dem letzten Gesamt-Lauf:")
            for n in verloren:
                sag(f"    {n}: {ergebnisse.get(n, {}).get('urteil', 'steht nicht mehr in der Liste')}")
            sag("  Der naechste Abendlauf verkauft eine offene Position, wenn fuer ihren Markt keine andere "
                "freigegebene Regel 'investiert' sagt.")

    ueberschrift("Was (noch) nicht mitmacht")
    for h in hinweise:
        sag(f"  {h.bereich:<18} {h.regeln:<14} {h.grund}" + (f"  ->  {h.was_tun}" if h.was_tun else ""))
    if args.demo:
        sag("\n  ACHTUNG: Kuenstliche Kurse. Die Freigaben aus diesem Lauf zaehlen NICHT fuers Paper Trading.")

    inhalt = {"geprueft_am": dt.datetime.now().isoformat(timespec="minutes"), "kuenstlich": args.demo,
              "min_punkte": MIN_PUNKTE, "versuche_gezaehlt": max(len(buch), stand.anzahl),
              "deflated_huerde": round(huerde, 3), "huerde_berechnet": round(berechnet, 3),
              "stand_datei": None if args.demo else STAND,
              "laufzettel": zettel.lauf_id if zettel is not None else None,
              "regeln": ergebnisse, "hinweise": [h.__dict__ for h in hinweise]}
    for eintrag in ergebnisse.values():
        if not uebernommen(eintrag):
            eintrag["geprueft_am"] = inhalt["geprueft_am"]
    laufzettel_eintragen(zettel, ergebnisse)
    name = ("regeln_bericht_demo.txt" if args.demo else "regeln_bericht_nachrechnung.txt" if nachrechnung
            else "regeln_bericht_teil.txt" if teil_lauf else "regeln_bericht.txt")
    # Erst die Freigabe-Liste, dann der Bericht: Der Abendlauf liest die Liste. Stuende im Bericht schon
    # "Freigegeben: KEINE", waehrend die alte Liste liegen bleibt, wuerde der Bericht luegen.
    if not teil_lauf:
        try:
            v.schreibe_sicher(datei, json.dumps(inhalt, indent=2, ensure_ascii=False))
        except PermissionError as ex:
            raise SystemExit(f"\nAbbruch: {ex}\nDie alte Freigabe-Liste gilt weiter. {name} wurde NICHT neu "
                             "geschrieben, damit Bericht und Liste zusammenpassen.") from ex
    # Erst jetzt das Ergebnis in den Laufzettel: Bricht der Lauf beim Schreiben der Liste ab, hat er keines
    laufzettel_beenden(zettel, ergebnisse, huerde, max(len(buch), stand.anzahl))
    try:
        (rg.ORDNER / name).write_text("\n".join(bericht), encoding="utf-8")
    except OSError as ex:                             # der Bericht ist nur zum Nachlesen, die Liste zaehlt
        print(f"\nHINWEIS: {name} liess sich nicht schreiben ({type(ex).__name__}). Ist die Datei offen?")
        name = "(Bericht nicht gespeichert)"
    if teil_lauf:
        print(f"\nGespeichert: {name}. {datei.name} bleibt unveraendert "
              f"({'Nachrechnung' if nachrechnung else 'Teil-Lauf'}).")
    else:
        print(f"\nGespeichert: {datei.name} und {name}")
    return inhalt


if __name__ == "__main__":
    main()
