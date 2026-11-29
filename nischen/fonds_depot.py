"""
Diagnose: Fonds-Regel mit festem Kapital
========================================

Die Studie "Abschlaege bei geschlossenen Fonds" (nischen/fonds_studie.py) hat ihr Depot als einfaches Mittel aller
im Monat gehaltenen Positionen gerechnet. Das zaehlt eine mitten im Monat gekaufte Position erst ab dem Kauftag,
aber mit vollem Gewicht: als haette das Geld dafuer bis dahin bereitgelegen. Dieses Programm rechnet DIESELBEN
Positionen mit einem echten Depot nach:

    20 Plaetze, je Kauf ein Zwanzigstel des Depotwerts, hoechstens das vorhandene Bargeld.
    Ist kein Platz frei, verfaellt die Position. Bargeld bringt 0 % Zins. Kosten wie in der Studie.

Es ist eine Diagnose (Eintrag "Diagnose: Fonds-Regel mit festem Kapital" in HYPOTHESEN.md). Sie entscheidet nichts,
gibt kein Urteil und aendert die Studie nicht. Kurse ab 2023 werden nicht abgefragt.

Start (im Projektordner):
    python -m nischen.fonds_depot          echte Daten aus der Ablage nischen/cache, wenige Minuten
    python -m nischen.fonds_depot --demo   kuenstliche Daten, nichts aus dem Netz

Ergebnis: nischen/ergebnisse/fonds_depot_<Laufkennung>.md und .json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ORDNER = Path(__file__).resolve().parent
PROJEKT = ORDNER.parent
if str(PROJEKT) not in sys.path:
    sys.path.insert(0, str(PROJEKT))

import laufzettel                                                     # noqa: E402
from nischen import fonds_studie as fs                                # noqa: E402
from referenz import branchen_studie as bs                            # noqa: E402
from referenz.branchen_studie import StudienAbbruch, pwert, zahl      # noqa: E402
from unternehmen import insider_studie as st                          # noqa: E402

DIAGNOSE = "Diagnose: Fonds-Regel mit festem Kapital"                 # Ueberschrift in HYPOTHESEN.md
PLAETZE = 20
START = pd.Timestamp("2006-12-31")                                    # Depotwert 1, alles Bargeld
LAUFZETTEL = fs.LAUFZETTEL
LAUFZETTEL_DEMO = fs.LAUFZETTEL_DEMO


def _wert(platz: dict, tag: pd.Timestamp) -> float:
    """Wert einer gehaltenen Position zum letzten Kurs bis einschliesslich 'tag'."""
    kurse = platz["kurse"]
    return platz["stueck"] * float(kurse.iloc[kurse.index.searchsorted(tag, side="right") - 1])


def depot(positionen: list[dict], kosten: float, plaetze: int = PLAETZE) -> dict:
    """Fuehrt das Depot Tag fuer Tag. Rueckgabe: Tageswerte, Anteil des investierten Geldes, Zaehlung."""
    kaeufe: dict[pd.Timestamp, list[dict]] = {}
    tage: set[pd.Timestamp] = set()
    for p in positionen:
        kaeufe.setdefault(p["kurse"].index[0], []).append(p)
        tage.update(p["kurse"].index)
    bar, offen, werte, anteil, gekauft, verfallen = 1.0, [], {}, {}, 0, 0
    for tag in sorted(tage):
        bleibt = []
        for platz in offen:                                           # 1. verkaufen
            if platz["ende"] <= tag:
                bar += _wert(platz, tag) * (1.0 - kosten)
            else:
                bleibt.append(platz)
        offen = bleibt
        for p in sorted(kaeufe.get(tag, []), key=lambda p: (p["z"], p["ticker"])):   # 2. kaufen
            betrag = min((bar + sum(_wert(platz, tag) for platz in offen)) / plaetze, bar)
            if len(offen) >= plaetze or betrag <= 0:
                verfallen += 1
                continue
            bar -= betrag
            offen.append({"kurse": p["kurse"], "ende": p["kurse"].index[-1],
                          "stueck": betrag * (1.0 - kosten) / float(p["kurse"].iloc[0])})
            gekauft += 1
        gebunden = sum(_wert(platz, tag) for platz in offen)
        werte[tag] = bar + gebunden
        anteil[tag] = gebunden / (bar + gebunden)
    return {"werte": pd.Series(werte, dtype=float), "anteil": pd.Series(anteil, dtype=float),
            "gekauft": gekauft, "verfallen": verfallen}


def depot_monate(werte: pd.Series) -> pd.Series:
    """Monatsrenditen des Depots im Messfenster der Studie. Vor dem ersten Kauf ist der Wert 1."""
    soll = pd.period_range(fs.FENSTER_VON, fs.FENSTER_BIS, freq="M")
    reihe = pd.concat([pd.Series({START: 1.0}), werte[werte.index > START]])
    enden = reihe.groupby(reihe.index.to_period("M")).last().reindex(
        pd.period_range(soll[0] - 1, soll[-1], freq="M")).ffill()
    return (enden / enden.shift(1) - 1.0).reindex(soll)


def rechnen(positionen: list[dict], vergleich: pd.Series) -> dict:
    einfach = depot(positionen, fs.KOSTEN_JE_SEITE)
    doppelt = depot(positionen, 2 * fs.KOSTEN_JE_SEITE)
    regel, regel_doppelt = depot_monate(einfach["werte"]), depot_monate(doppelt["werte"])
    b = st.BOOTSTRAP
    haupt = bs.vorteil(st._sim(regel), st._sim(vergleich), b["durchlaeufe"], b["block"], b["seed"])
    studie, _ = fs.regel_monate(positionen, fs.KOSTEN_JE_SEITE)       # die Rechnung der Studie, zum Danebenlegen
    im_fenster = einfach["anteil"][einfach["anteil"].index > START]
    return {"fenster": {"von": fs.FENSTER_VON, "bis": fs.FENSTER_BIS, "monate": int(len(regel))},
            "plaetze": PLAETZE, "haupt": haupt,
            "doppelte_kosten": float(bs.sharpe(regel_doppelt.to_numpy()) - bs.sharpe(vergleich.to_numpy())),
            "studie_unterschied": float(bs.sharpe(studie.to_numpy()) - bs.sharpe(vergleich.to_numpy())),
            "jahre": st.je_jahr(regel, vergleich),
            "kennzahlen": {"depot": st.kennzahlen(regel), "studie": st.kennzahlen(studie),
                           "vergleich": st.kennzahlen(vergleich)},
            "positionen": {"kandidaten": len(positionen), "gekauft": einfach["gekauft"],
                           "verfallen": einfach["verfallen"],
                           "investiert_mittel": float(im_fenster.mean()) if len(im_fenster) else 0.0},
            "monate": {"depot": {str(m): float(w) for m, w in regel.items()},
                       "vergleich": {str(m): float(w) for m, w in vergleich.items()}}}


def bericht_text(e: dict) -> str:
    h, k, p = e["haupt"], e["kennzahlen"], e["positionen"]
    proz = lambda w, vz=True: zahl(100 * w, 2, vz) + " %"             # noqa: E731
    t = [f"# {DIAGNOSE}" + ("  (KÜNSTLICHE DATEN)" if e["kuenstlich"] else ""), "",
         f"Lauf {e['lauf_id']}. Das ist eine Diagnose: Sie entscheidet nichts und gibt kein Urteil.",
         "Das Urteil der Studie „Abschläge bei geschlossenen Fonds“ bleibt, wie es eingetragen ist.", "",
         f"Messfenster {e['fenster']['von']} bis {e['fenster']['bis']}, {e['fenster']['monate']} Monate. "
         "Kurse ab 2023 wurden nicht abgefragt.", "",
         f"Depot: {e['plaetze']} Plätze, je Kauf ein Zwanzigstel des Depotwerts, Bargeld ohne Zins.", "",
         "## Sharpe-Unterschied zum Vergleich nach Kosten", "",
         "| Rechnung | Unterschied |", "|---|---:|",
         f"| Rechnung der Studie (Mittel aller Positionen) | {zahl(e['studie_unterschied'], 2, True)} |",
         f"| Depot mit festem Kapital | {zahl(h['unterschied'], 2, True)} (p {pwert(h['p'])}) |",
         f"| Depot mit festem Kapital, doppelte Kosten | {zahl(e['doppelte_kosten'], 2, True)} |", "",
         "## Kennzahlen", "",
         "| | Ertrag pro Jahr | Schwankung pro Jahr | Sharpe | Größter Rückgang |", "|---|---:|---:|---:|---:|"]
    for name, schluessel in (("Depot mit festem Kapital", "depot"), ("Rechnung der Studie", "studie"),
                             ("Vergleich (alle Fonds halten)", "vergleich")):
        z = k[schluessel]
        t.append(f"| {name} | {proz(z['ertrag_jahr'])} | {proz(z['schwankung_jahr'], False)} | "
                 f"{zahl(z['sharpe'], 2)} | {proz(z['rueckgang'])} |")
    t += ["", f"Positionen der Studie: {p['kandidaten']}. Gekauft: {p['gekauft']}. Verfallen, weil kein Platz frei "
          f"war: {p['verfallen']}.", f"Im Mittel investiert: {proz(p['investiert_mittel'], False)} des Depots.", "",
          "| Jahr | Vorsprung des Depots (Summe der Monatsunterschiede) |", "|---|---:|"]
    t += [f"| {jahr} | {proz(wert)} |" for jahr, wert in e["jahre"]["jahre"].items()]
    t += ["", f"Code: {e['code']}."]
    return "\n".join(t) + "\n"


def code_diagnose() -> str:
    import hashlib
    h = hashlib.sha256()
    for pfad in (Path(__file__), Path(fs.__file__)):
        h.update(pfad.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def main(argv=None, datei: Path | None = None, laden=None, cache: Path | None = None) -> int:
    ap = argparse.ArgumentParser(description=f"{DIAGNOSE} (HYPOTHESEN.md)")
    ap.add_argument("--demo", action="store_true", help="künstliche Daten (zeigt nur, dass alles läuft)")
    ap.add_argument("--ausgabe", default=str(fs.ERGEBNISSE))
    a = ap.parse_args(argv)
    ausgabe = Path(a.ausgabe)
    try:
        if a.demo:
            laden = laden or fs.demo_laden(vorteil=0.004)
        elif laden is None:
            laden, cache = fs.yahoo_laden, cache or fs.CACHE
        print("Kurse und Fondswerte laden (aus der Ablage, wo vorhanden) ...")
        daten, geladen = fs.alle_laden(laden, cache, bekannt=None if a.demo or laden is not fs.yahoo_laden
                                       else fs.bekannt_aus_datencheck())
        vergleich, fonds_je_monat = fs.vergleich_monate(daten)
        positionen, zaehlung = fs.positionen_bilden(daten)
        fs.pruefen(geladen, fonds_je_monat, positionen, mindestens=30 if a.demo else fs.POSITIONEN_MINDESTENS)
    except (StudienAbbruch, RuntimeError) as fehler:
        print(fehler)
        print("Nichts gerechnet.")
        return 2
    zettel = laufzettel.neu(datei or (LAUFZETTEL_DEMO if a.demo else LAUFZETTEL), vorsatz="S", studie=DIAGNOSE,
                            lauf_art="diagnose", kuenstlich=bool(a.demo), fenster=[fs.FENSTER_VON, fs.FENSTER_BIS],
                            code_studie=code_diagnose(), plaetze=PLAETZE, kosten=fs.KOSTEN_JE_SEITE,
                            zaehlung=zaehlung, geladen=geladen)
    e = rechnen(positionen, vergleich)
    e.update({"lauf_id": zettel.lauf_id, "kuenstlich": bool(a.demo), "code": code_diagnose(), "geladen": geladen})
    name = "fonds_depot_demo" if a.demo else f"fonds_depot_{zettel.lauf_id}"
    ausgabe.mkdir(parents=True, exist_ok=True)
    e["datei"] = str(ausgabe / f"{name}.md")
    (ausgabe / f"{name}.json").write_text(json.dumps(bs._json(e), ensure_ascii=False, indent=1), encoding="utf-8")
    (ausgabe / f"{name}.md").write_text(bericht_text(e), encoding="utf-8")
    zettel.schreibe(laufzettel.ENDE, haupt=e["haupt"], bericht=e["datei"])
    h, p = e["haupt"], e["positionen"]
    print(f"\n{DIAGNOSE}" + ("  (KÜNSTLICHE DATEN)" if a.demo else ""))
    print(f"Positionen der Studie: {p['kandidaten']}, gekauft {p['gekauft']}, verfallen {p['verfallen']}")
    print(f"Sharpe-Unterschied in der Rechnung der Studie: {zahl(e['studie_unterschied'], 2, True)}")
    print(f"Sharpe-Unterschied mit festem Kapital:         {zahl(h['unterschied'], 2, True)}, p {pwert(h['p'])}")
    print("Das ist eine Diagnose. Sie entscheidet nichts.")
    print(f"Bericht: {e['datei']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
