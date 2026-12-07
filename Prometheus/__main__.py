"""Prometheus: die Befehle der Literaturkartei. Alles läuft offline."""

from __future__ import annotations

import json
import sqlite3
import sys
from argparse import ArgumentParser
from pathlib import Path

from . import karte as karten

BEISPIEL = Path(__file__).resolve().parent / "beispiele" / "uebungskarte.json"
REGISTER = {"fixture": "Übungsregister", "research": "Forschungsregister"}
WORT = {
    "review": {"draft": "Entwurf", "verified": "bestätigt", "rejected": "verworfen"},
    "costs": {"net": "nach Handelskosten", "gross": "ohne Handelskosten", "not_reported": "nicht berichtet",
              "not_applicable": "passt hier nicht"},
    "replication": {"not_searched": "nicht gesucht", "none_found": "keine gefunden",
                    "supports": "stützt die Behauptung", "mixed": "uneinheitlich", "contradicts": "widerspricht",
                    "not_applicable": "passt hier nicht"},
    "data": {"free": "frei verfügbar", "paid": "nur gegen Bezahlung", "unavailable": "nicht zu bekommen",
             "unknown": "unklar", "not_applicable": "passt hier nicht"},
    "stelle": {"page_label": "Seite", "section": "Abschnitt", "equation": "Gleichung", "table": "Tabelle",
               "figure": "Abbildung", "note": "Anmerkung"},
}


def _json(wert, **form):
    """JSON für die Ausgabe. Kann das Fenster oder die Umleitung kein UTF-8, werden Sonderzeichen als \\u....
    geschrieben. So bleibt die Ausgabe gültiges JSON mit unverändertem Inhalt, statt dass Zeichen zu "?" werden."""
    kodierung = (getattr(sys.stdout, "encoding", None) or "utf-8").lower().replace("-", "").replace("_", "")
    return json.dumps(wert, ensure_ascii=kodierung != "utf8", indent=2, allow_nan=False, **form)


def _zaehlung(karte):
    zahl = karten.zusammenfassung(karte)
    return f"{zahl['claims']} ({zahl['verified']} bestätigt, {zahl['draft']} Entwurf, {zahl['rejected']} verworfen)"


def _hinweise(karte):
    hinweise = karten.hinweise(karte)
    return ["Hinweise zur Beleglage:", *(f"  - {satz}" for satz in hinweise)] if hinweise else []


def _check(args):
    karte = karten.verlange_gueltig(karten.lade(args.datei))
    if args.json:
        return {"valid": True, "id": karte["id"], "version": karte["version"], "title": karte["title"],
                "locator": karten.fundort(karte), "claims": karten.zusammenfassung(karte),
                "hinweise": karten.hinweise(karte)}
    return "\n".join([f"{karte['id']}, Fassung {karte['version']}: gültig.",
                      f"  Titel:        {karte['title']}",
                      f"  Fundort:      {karten.fundort(karte)}",
                      f"  Behauptungen: {_zaehlung(karte)}",
                      *_hinweise(karte),
                      "Es wurde nichts gespeichert."])


def _profil(args):
    return "research" if getattr(args, "forschung", False) else "fixture"


def _demo(args):
    from .integration import aufnehmen

    return aufnehmen(karten.lade(BEISPIEL), profile="fixture", home=args.home)


def _add(args):
    from .integration import aufnehmen

    return aufnehmen(karten.lade(args.datei), profile=_profil(args), home=args.home)


def _list(args):
    from .integration import liste

    profil = _profil(args)
    stand = liste(profile=profil, home=args.home)
    if stand["zustand"] == "anderes_profil":
        raise ValueError(f"In {stand['register']} liegt ein {REGISTER.get(stand['liegt'], 'anderes Register')}, "
                         f"kein {REGISTER[profil]}.")
    if args.json:
        return {"register": stand["register"], "profile": profil, "zustand": stand["zustand"],
                "karten": [{"id": zeile["body"]["id"], "version": zeile["version"], "title": zeile["title"],
                            "year": zeile["body"]["year"], "authors": zeile["body"]["authors"],
                            "locator": zeile["body"]["locator"], "claims": karten.zusammenfassung(zeile["body"]),
                            "sha256": zeile["sha256"], "recorded_at": zeile["recorded_at"]}
                           for zeile in stand["karten"]]}
    if stand["zustand"] == "fehlt":
        return f"Das {REGISTER[profil]} gibt es noch nicht ({stand['register']}). Es wurde nichts angelegt."
    if not stand["karten"]:
        return f"Noch keine Literaturkarten im {REGISTER[profil]} ({stand['register']})."
    anzahl = "1 Literaturkarte" if len(stand["karten"]) == 1 else f"{len(stand['karten'])} Literaturkarten"
    zeilen = [f"{anzahl} im {REGISTER[profil]} ({stand['register']}):"]
    for zeile in stand["karten"]:
        body = zeile["body"]
        zeilen.append(f"  {body['id']}  Fassung {zeile['version']}  {body['year']}  {body['authors'][0]}: "
                      f"{zeile['title']}  [Behauptungen: {_zaehlung(body)}]")
    return "\n".join(zeilen)


def _behauptung(behauptung):
    beleg = behauptung["evidence"]
    zeitraum = beleg["sample"]
    zeitraum = (f"{zeitraum['start']} bis {zeitraum['end']}" if isinstance(zeitraum, dict) else
                {"not_reported": "nicht berichtet", "not_applicable": "passt hier nicht"}[zeitraum])
    stellen = "; ".join(", ".join(f"{wort} {stelle[name]}" for name, wort in WORT["stelle"].items() if name in stelle)
                        for stelle in behauptung["source_locations"]) or "keine angegeben"
    zeilen = [f"{behauptung['id']}  [{WORT['review'][behauptung['review_status']]}]  {behauptung['claim_type']}",
              f"  {behauptung['statement']}",
              f"  Fundstelle:            {stellen}"]
    if behauptung.get("reported_numbers"):
        zeilen.append("  Zahlen des Artikels:   " + "; ".join(f"{zahl['name']} = {zahl['value']} {zahl['unit']}"
                                                             for zahl in behauptung["reported_numbers"]))
    zeilen += [f"  Zeitraum der Autoren:  {zeitraum}",
               f"  Handelskosten:         {WORT['costs'][beleg['costs']]}",
               f"  Nachprüfung durch andere: {WORT['replication'][beleg['replication']]}",
               f"  Daten:                 {WORT['data'][beleg['data_availability']]}"]
    if "review" in behauptung:
        pruefung = behauptung["review"]
        zeilen.append(f"  Geprüft:               {pruefung['by']} am {pruefung['at']}"
                      + (f" ({pruefung['note']})" if "note" in pruefung else ""))
    return zeilen


def _show(args):
    from .integration import zeige

    profil = _profil(args)
    zeile = zeige(args.kennung, args.version, profile=profil, home=args.home)
    karte = karten.karte_aus(zeile["title"], zeile["body"])
    if args.output and not args.karte:
        raise ValueError("--output gehört zu --karte: Es schreibt die gespeicherte Fassung als Kartendatei.")
    if args.karte:
        if not args.output:
            return _json(karte)
        if args.output.exists():
            raise ValueError(f"{args.output} gibt es schon. Bitte einen anderen Dateinamen wählen.")
        text = json.dumps(karte, ensure_ascii=False, indent=2, allow_nan=False)
        args.output.write_text(text + "\n", encoding="utf-8")
        return f"{karte['id']}, Fassung {zeile['version']} als Kartendatei geschrieben: {args.output}"
    if args.json:
        return {name: zeile[name] for name in ("id", "version", "latest_version", "title", "body", "sha256",
                                               "author", "recorded_at")}
    erfassung = karte["extraction"]
    zeilen = [f"{karte['id']}, Fassung {zeile['version']} von {zeile['latest_version']} ({REGISTER[profil]})",
              f"  Titel:        {karte['title']}",
              f"  Quelle:       {karte['citation']}",
              f"  Fundort:      {karte['locator']}",
              f"  Art:          {karte['edition']}, Begutachtung: {karte['peer_review']}",
              f"  Erfasst:      {erfassung['method']} von {erfassung['by']} am {erfassung['at']}, "
              f"Grundlage: {erfassung['basis']}"]
    if karte.get("idea_refs"):
        zeilen.append(f"  Ideenkarten:  {', '.join(karte['idea_refs'])}")
    if "change_note" in karte:
        zeilen.append(f"  Änderung:     {karte['change_note']}")
    zeilen += [f"  Gespeichert:  {zeile['recorded_at']} (UTC), Prüfsumme {zeile['sha256'][:12]}",
               "  Nachgerechnet: nein (Stufe 1 rechnet nichts nach)",
               f"  Behauptungen: {_zaehlung(karte)}"]
    for behauptung in karte["claims"]:
        zeilen += ["", *_behauptung(behauptung)]
    if karten.hinweise(karte):
        zeilen += ["", *_hinweise(karte)]
    return "\n".join(zeilen)


def main(argv=None):
    for strom in (sys.stdout, sys.stderr):                  # ein altes Windows-Fenster kennt nicht jedes Zeichen
        if hasattr(strom, "reconfigure"):
            strom.reconfigure(errors="replace")
    genau = {"allow_abbrev": False}                         # "--f" darf nicht als "--forschung" durchgehen
    parser = ArgumentParser(prog="python -m Prometheus", **genau,
                            description="Prometheus Stufe 1: Literaturkarten prüfen, speichern und ansehen.")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    check = befehle.add_parser("check", **genau,
                               help="Eine Kartendatei prüfen. Öffnet kein Register und speichert nichts.")
    check.add_argument("datei", type=Path, help="die Kartendatei (JSON)")
    check.add_argument("--json", action="store_true", help="Ergebnis als JSON ausgeben")
    demo = befehle.add_parser("demo", **genau, help="Die erfundene Übungskarte im Übungsregister speichern")
    add = befehle.add_parser("add", **genau, help="Eine Karte prüfen und speichern")
    add.add_argument("datei", type=Path, help="die Kartendatei (JSON)")
    add.add_argument("--forschung", action="store_true",
                     help="dauerhaft im Forschungsregister speichern (nur echte, geprüfte Karten)")
    liste = befehle.add_parser("list", **genau, help="Alle gespeicherten Karten auflisten (nur lesen)")
    show = befehle.add_parser("show", **genau, help="Eine gespeicherte Karte ansehen (nur lesen)")
    show.add_argument("kennung", help="Kennung der Karte, zum Beispiel PRO-PUB-0001")
    show.add_argument("--version", type=int, help="eine ältere Fassung statt der neuesten")
    show.add_argument("--karte", action="store_true",
                      help="die gespeicherte Fassung wieder als Kartendatei (JSON) ausgeben")
    show.add_argument("--output", type=Path,
                      help="mit --karte: gleich in diese Datei schreiben (UTF-8, überschreibt nichts)")
    for befehl in (liste, show):
        befehl.add_argument("--forschung", action="store_true", help="das Forschungsregister statt des Übungsregisters")
        befehl.add_argument("--json", action="store_true", help="Ergebnis als JSON ausgeben")
    for befehl in (demo, add, liste, show):
        befehl.add_argument("--home", type=Path,
                            help="Registerordner, zum Beispiel ein Wegwerf-Ordner zum Ausprobieren "
                                 "(sonst MNEMOSYNE_HOME, sonst das gemeinsame Register)")
    args = parser.parse_args(argv)
    try:
        ergebnis = {"check": _check, "demo": _demo, "add": _add, "list": _list, "show": _show}[args.befehl](args)
    except sqlite3.Error as fehler:
        print(f"Prometheus: Das Register lässt sich gerade nicht lesen oder schreiben ({fehler}). Läuft noch ein "
              "anderer Befehl, der es benutzt?", file=sys.stderr)
        return 2
    except OSError as fehler:
        print(f"Prometheus: Eine Datei oder ein Ordner lässt sich nicht lesen oder schreiben ({fehler}).",
              file=sys.stderr)
        return 2
    except ValueError as fehler:                            # auch ResearchError von Mnemosyne ist ein ValueError
        print(f"Prometheus: {fehler}", file=sys.stderr)
        return 2
    if not isinstance(ergebnis, str):
        ergebnis = _json(ergebnis, sort_keys=True)
    print(ergebnis)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
