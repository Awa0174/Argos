"""
Nachrichtenmotor starten (Kategorie E, Ideen 41-50)
==================================================

Im Hauptordner (dort, wo README.md liegt) und mit aktivierter .venv:

  python -m nachrichten.starten --demo
        Kuenstliche Nachrichtenwelt, kein Internet noetig. Zeigt alle Bausteine.

  python -m nachrichten.starten --gdelt "gold OR \\"federal reserve\\"" --zeitraum 3d
        Holt Meldungen von GDELT (letzte 3 Tage), speichert sie im Archiv und wertet aus.
        --sprache german   nur deutschsprachige Quellen

  python -m nachrichten.starten --rss
        Holt die amtlichen Feeds (Fed, EZB, SEC) als Primaerquellen ins Archiv.

  python -m nachrichten.starten --archiv
        Wertet nur das vorhandene Archiv aus (nachrichten_archiv.jsonl), ohne Abruf.

  --kurs GLD   zusaetzlich Marktreaktion (47) gegen Tageskurse von Yahoo pruefen

Der Bericht steht danach in nachrichten_bericht.txt (wird nicht ins Repo uebernommen).
"""
from __future__ import annotations

import argparse
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd

from nachrichten import marktreaktion, motor, sammler, sprachen, stimmung
from nachrichten.meldung import lade_archiv, speichere_archiv

ARCHIV = Path("nachrichten_archiv.jsonl")
BERICHT = Path("nachrichten_bericht.txt")


def _abschnitt(titel: str) -> str:
    return f"\n{'=' * 78}\n{titel}\n{'=' * 78}\n"


def bericht(meldungen, verzoegerung: timedelta, kurse: pd.Series | None = None,
            handelstage: pd.DatetimeIndex | None = None, geplant: pd.DataFrame | None = None) -> str:
    tab = motor.analysiere(meldungen, verzoegerung)
    if tab.empty:
        return "Keine Meldungen - nichts auszuwerten.\n"
    pd.set_option("display.width", 160)
    pd.set_option("display.max_colwidth", 60)
    teile = []

    teile.append(_abschnitt("Ueberblick (41)"))
    teile.append(f"Meldungen: {len(tab)}   Quellen: {tab['quelle'].nunique()}   "
                 f"Sprachen: {', '.join(f'{k} {v}' for k, v in tab['sprache'].value_counts().items())}\n"
                 f"Zeitraum (verfuegbar ab, UTC): {tab['verfuegbar_ab'].min():%Y-%m-%d %H:%M} bis "
                 f"{tab['verfuegbar_ab'].max():%Y-%m-%d %H:%M}   Verzoegerung: {verzoegerung}\n")

    teile.append(_abschnitt("Zeitstempel (45)"))
    warn = tab["zeitwarnungen"].str.split(" \\| ").explode().dropna()
    warn = warn[warn != ""].str.replace(r"\s*\(.*$", "", regex=True).str.split(":").str[0]
    teile.append((warn.value_counts().to_string() if len(warn) else "keine Auffaelligkeiten") + "\n")

    teile.append(_abschnitt("Dubletten (43) und Unabhaengigkeit (44)"))
    kopien = (~tab["erstfassung"]).sum()
    teile.append(f"Kopien (keine Erstfassung): {kopien} von {len(tab)} ({kopien / len(tab):.0%})\n")
    teile.append(tab["quellen_status"].value_counts().to_string() + "\n\n")
    g = tab.groupby("geschichte").agg(meldungen=("id", "size"), unabhaengig=("unabhaengig", "sum"),
                                     titel=("titel", "first"), kategorie=("kategorie", "first"))
    g = g.sort_values(["meldungen", "unabhaengig"], ascending=False).head(8)
    teile.append("Groesste Geschichten (Meldungen / davon unabhaengige Belegketten):\n")
    teile.append(g[["meldungen", "unabhaengig", "kategorie", "titel"]].to_string() + "\n")

    teile.append(_abschnitt("Ereignis-Kategorien (42)"))
    teile.append(tab["kategorie"].value_counts().to_string() + "\n")

    teile.append(_abschnitt("Neuigkeit (48)"))
    teile.append(f"Durchschnitt: {tab['neuigkeit'].mean():.2f}   Anteil wenig neu (< 0,5): "
                 f"{(tab['neuigkeit'] < 0.5).mean():.0%}\n")

    teile.append(_abschnitt("Primaerquellen (46)"))
    teile.append(tab["primaer_status"].value_counts().to_string() + "\n")
    abw = tab[tab["primaer_status"] == "zahlen_abweichend"]
    if len(abw):
        teile.append("\nVon Hand pruefen (Zahlen stehen nicht in der Primaerquelle):\n")
        teile.append(abw[["verfuegbar_ab", "quelle", "titel"]].head(10).to_string(index=False) + "\n")

    teile.append(_abschnitt("Sprachen (50)"))
    _, zus = sprachen.sprachvergleich(meldungen, verzoegerung=verzoegerung)
    teile.append("\n".join(f"{k}: {v:.2f}" if isinstance(v, float) else f"{k}: {v}" for k, v in zus.items()) + "\n")

    if handelstage is not None:
        teile.append(_abschnitt("Tagesmerkmale fuer Strategien und Stimmungswandel (49)"))
        tm = motor.tagesmerkmale(tab, handelstage)
        spalten = [c for c in tm.columns if c.startswith("ereignisse_") and tm[c].sum() > 0]
        teile.append("Summe ueber alle Tage:\n" + tm[spalten + ["belege", "meldungen_roh"]].sum().to_string() + "\n")
        verlauf = stimmung.stimmungsverlauf(stimmung.bewerte_stimmung(
            [m for m in meldungen if m.id in set(tab.loc[tab["zaehlt"], "id"])], verzoegerung), handelstage)
        wandel = stimmung.stimmungswandel(verlauf)
        teile.append(f"\nTage mit deutlichem Stimmungswandel: {int((wandel['wandel'] != 0).sum())} "
                     f"(Aufhellung {int((wandel['wandel'] > 0).sum())}, Eintruebung {int((wandel['wandel'] < 0).sum())})\n")
        teile.append("Letzte 5 Handelstage:\n" + wandel[["anzahl", "stimmung", "z", "wandel"]].tail(5).round(3).to_string() + "\n")
        fehler = motor.pruefe_motor_lookahead(meldungen, handelstage, verzoegerung=verzoegerung)
        teile.append("\nPruefung 'kein Blick in die Zukunft': " + ("BESTANDEN\n" if not fehler else "FEHLER\n  " + "\n  ".join(fehler[:5]) + "\n"))

    if kurse is not None:
        teile.append(_abschnitt("Marktreaktion (47) - FORSCHUNG, schaut absichtlich in die Zukunft"))
        z = tab[tab["zaehlt"] & (tab["stimmung"] != 0)]
        ereignisse = pd.DataFrame({"zeit": z["verfuegbar_ab"], "kategorie": z["kategorie"],
                                   "erwartung": [marktreaktion.erwartung_aus_stimmung(s) for s in z["stimmung"]]})
        if geplant is not None and len(geplant):
            zins = geplant[geplant["art"] == "zins"]
            demo_ereignisse = pd.DataFrame({
                "zeit": [pd.Timestamp(f"{d.date()} 14:00", tz="America/New_York").tz_convert("UTC") for d in zins["tag"]],
                "kategorie": "zinsentscheid (Demo-Wahrheit)", "erwartung": zins["erwartung_gold"].values})
            ereignisse = pd.concat([ereignisse, demo_ereignisse], ignore_index=True)
        mr = marktreaktion.marktreaktion(ereignisse, kurse)
        teile.append(marktreaktion.zusammenfassung(mr).to_string() + "\n")
        teile.append("Unter ~30 Ereignissen je Gruppe sind die Anteile kaum aussagekraeftig (siehe von/bis).\n")
    return "".join(teile)


def main(argv=None):
    p = argparse.ArgumentParser(description="Argos Nachrichtenmotor (Ideen 41-50)")
    quelle = p.add_mutually_exclusive_group(required=True)
    quelle.add_argument("--demo", action="store_true", help="kuenstliche Daten, ohne Internet")
    quelle.add_argument("--gdelt", metavar="SUCHE", help='GDELT-Suche, z. B. "gold"')
    quelle.add_argument("--rss", action="store_true", help="amtliche Feeds (Fed, EZB, SEC) abrufen")
    quelle.add_argument("--archiv", action="store_true", help="nur das vorhandene Archiv auswerten")
    p.add_argument("--stand", help="Archivfassung zu diesem Zeitpunkt (ISO-Zeit mit Zeitzone)")
    p.add_argument("--zeitraum", default="3d", help="GDELT-Zeitraum, z. B. 24h, 3d, 2w (Standard 3d)")
    p.add_argument("--sprache", default=None, help="GDELT-Quellsprache, z. B. german, english, spanish")
    p.add_argument("--kurs", default=None, help="Yahoo-Ticker fuer die Marktreaktion, z. B. GLD")
    p.add_argument("--verzoegerung", type=int, default=None,
                   help="Minuten Verzoegerung fuer die Verfuegbarkeit (Standard: 15 bei GDELT, sonst 0)")
    a = p.parse_args(argv)

    kurse = handelstage = geplant = None
    if a.demo:
        from nachrichten.demo import demo_welt
        welt = demo_welt()
        meldungen, kurse, handelstage, geplant = welt["meldungen"], welt["gold"], welt["handelstage"], welt["geplant"]
        verz = timedelta(minutes=a.verzoegerung or 0)
        print("DEMO: alle Meldungen und Kurse sind erfunden - Ergebnisse sagen nichts ueber echte Maerkte.")
    else:
        neue = []
        try:
            if a.gdelt:
                neue = sammler.hole_gdelt(a.gdelt, zeitraum=a.zeitraum, sprache=a.sprache)
            elif a.rss:
                for name, url in sammler.FREIE_FEEDS.items():
                    try:
                        neue += sammler.hole_rss(url)
                    except ConnectionError as e:
                        print(f"{name}: {e}")
        except ConnectionError as e:
            sys.exit(f"Abruf fehlgeschlagen: {e}")
        neue, stat = sammler.sammle(neue)
        if a.gdelt or a.rss:
            print(f"Abgerufen: {stat['eingang']}, gesperrt (Lizenz): {stat['gesperrt']}, "
                  f"neu im Archiv: {speichere_archiv(neue, ARCHIV)}")
        meldungen = lade_archiv(ARCHIV, stand=a.stand)
        if not meldungen:
            sys.exit(f"Archiv {ARCHIV} ist leer. Erst mit --gdelt oder --rss Meldungen holen.")
        standard = 15 if any(m.herkunft == "gdelt" for m in meldungen) else 0
        verz = timedelta(minutes=standard if a.verzoegerung is None else a.verzoegerung)
        if a.kurs:
            import yfinance as yf
            start = min(m.veroeffentlicht for m in meldungen) - timedelta(days=120)
            roh = yf.download(a.kurs, start=start.date().isoformat(), auto_adjust=True, progress=False)
            if roh.empty:
                print(f"Keine Kurse fuer {a.kurs} erhalten - Marktreaktion wird uebersprungen.")
            else:
                kurse = roh["Close"].squeeze()
        tage_von = min(m.veroeffentlicht for m in meldungen).date()
        tage_bis = max(m.veroeffentlicht for m in meldungen).date()
        handelstage = kurse.index if kurse is not None else pd.bdate_range(tage_von, tage_bis + timedelta(days=3))

    text = bericht(meldungen, verz, kurse, handelstage, geplant)
    BERICHT.write_text(text, encoding="utf-8")
    print(text)
    print(f"Bericht gespeichert: {BERICHT.resolve()}")


if __name__ == "__main__":
    main()
