"""
Abendbericht: Was hat der Abendlauf getan, und was zeigt der Broker danach?
===========================================================================
Fahrplan vom 21.11.2026, Stufe 1 des KI-Plans ("Python-Abendbericht").

Der Bericht entsteht NUR aus dem, was der Abendlauf selbst aufgeschrieben hat (paper_auftraege.jsonl, siehe
auftragsbuch.py). Er braucht kein Internet und keine KI. Je Lauf enthaelt er:

  Lauf-ID und Zeit, Datenstand (letzte Tageskerze je Symbol, Datum der Freigabe-Liste), die aktive Fassung der
  Risiko-Schicht und des Codes, je Symbol die Entscheidung der Regeln, je Order Absicht, Antwort des Brokers und
  Abgleich, die gemessenen Kosten (Spanne zwischen Geld- und Briefkurs, Schlupf), den Endzustand beim Broker und
  eine Liste von Auffaelligkeiten. Jede Auffaelligkeit nennt ihre Belege: die Nummern der Eintraege im
  Auftragsbuch (Lauf-ID#Nummer).

Start (in PowerShell, venv aktiv):
  python abendbericht.py            Bericht zum letzten Lauf zeigen und speichern
  python abendbericht.py --lauf ID  Bericht zu einem bestimmten Lauf
  python abendbericht.py --alle     alle Laeufe in einer Zeile je Lauf
  python abendbericht.py --demo     ein KUENSTLICHER Lauf gegen einen nachgebauten Broker, mit Stoerfaellen

Dateien: abendbericht.txt (der letzte Bericht zum Lesen), abendberichte.jsonl (alle Berichte, eine Zeile je Lauf,
fuer Programme). In beiden steht keine Kontonummer, kein Servername, kein Schluessel.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import auftragsbuch as ab

ORDNER = Path(__file__).parent
TEXT_DATEI = "abendbericht.txt"
SAMMEL_DATEI = "abendberichte.jsonl"
BERICHT_FASSUNG = 1
KUENSTLICH_ZEILE = ("*** KUENSTLICHER FALL: Dieser Bericht stammt aus einem nachgebauten Lauf gegen einen "
                    "nachgebauten Broker. Er sagt nichts ueber dein Konto. ***")


# ---- Aus den Eintraegen einen Bericht bauen ---------------------------------------
def laeufe(eintraege: list[dict]) -> list[str]:
    """Die Lauf-IDs in der Reihenfolge, in der die Laeufe begonnen haben."""
    return [e["lauf_id"] for e in eintraege if e["art"] == "LAUF"]


def _beleg(e: dict) -> str:
    return f"{e.get('lauf_id')}#{e.get('nr')}"


def _prozent(teil, ganzes) -> float | None:
    try:
        return round(100.0 * float(teil) / float(ganzes), 4)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _kosten(absicht: dict, antwort: dict | None, abgleich: dict | None) -> dict:
    """Gemessene Kosten einer Order. Spanne: Briefkurs minus Geldkurs im Augenblick der Entscheidung.
    Schlupf: um wie viel schlechter als gewollt wurde ausgefuehrt (positiv = schlechter)."""
    kosten = {}
    bid, ask = absicht.get("bid"), absicht.get("ask")
    if bid is not None and ask is not None:
        kosten["spanne"] = round(ask - bid, 6)
        kosten["spanne_prozent"] = _prozent(ask - bid, (ask + bid) / 2)
    fill = (abgleich or {}).get("kurs") or (antwort or {}).get("kurs")
    gewollt = absicht.get("kurs")
    if fill and gewollt and (abgleich or {}).get("wirksam") and absicht["aktion"] in (ab.KAUF, ab.SCHLIESSEN):
        richtung = +1 if absicht["aktion"] == ab.KAUF else -1
        kosten["schlupf"] = round(richtung * (fill - gewollt), 6)
        kosten["schlupf_prozent"] = _prozent(richtung * (fill - gewollt), gewollt)
    for name in ("kommission", "swap", "gebuehr"):
        if (abgleich or {}).get(name) is not None:
            kosten[name] = abgleich[name]
    return kosten


def baue(eintraege: list[dict], lauf_id: str | None = None) -> dict:
    """Den Bericht zu einem Lauf bauen (ohne Angabe: zum letzten). Rueckgabe: ein dict, das sich als JSON
    speichern laesst. Gibt es den Lauf nicht: ValueError."""
    alle = laeufe(eintraege)
    if not alle:
        raise ValueError("Im Auftragsbuch steht noch kein Lauf.")
    lauf_id = lauf_id or alle[-1]
    meine = [e for e in eintraege if e.get("lauf_id") == lauf_id]
    kopf = next((e for e in meine if e["art"] == "LAUF"), None)
    if kopf is None:
        raise ValueError(f"Lauf {lauf_id} steht nicht im Auftragsbuch. Vorhanden: {', '.join(alle[-5:])}")
    fuss = next((e for e in meine if e["art"] == "LAUF_ENDE"), None)
    regeln = next((e for e in meine if e["art"] == "REGELN"), None)

    antworten = {e["auftrag_id"]: e for e in meine if e["art"] == "ANTWORT"}
    abgleiche = {e["auftrag_id"]: e for e in meine if e["art"] == "ABGLEICH"}
    auftraege = {}
    for e in meine:
        if e["art"] != "ABSICHT":
            continue
        antwort, abgleich = antworten.get(e["auftrag_id"]), abgleiche.get(e["auftrag_id"])
        auftraege.setdefault(e["symbol"], []).append({
            "auftrag_id": e["auftrag_id"], "aktion": e["aktion"], "modus": e.get("modus"),
            "absicht": {k: e.get(k) for k in ("menge", "kurs", "stop", "grund", "bid", "ask", "vorher")},
            "antwort": None if antwort is None else {k: antwort.get(k) for k in (
                "klasse", "text", "retcode", "kommentar", "kurs", "menge", "order", "deal")},
            "abgleich": None if abgleich is None else {k: abgleich.get(k) for k in (
                "ergebnis", "wirksam", "menge", "kurs", "stop", "nachher", "hinweis")},
            "kosten": _kosten(e, antwort, abgleich),
            "belege": [_beleg(x) for x in (e, antwort, abgleich) if x is not None]})

    aegis = {}                                       # Urteile von Aegis je Symbol (paper_trading_mt5.AEGIS_MODUS)
    for e in meine:
        if e["art"] == "AEGIS_URTEIL":
            aegis.setdefault(e.get("symbol"), []).append({**{k: e.get(k) for k in (
                "aktion", "modus", "urteil", "text", "validation_request")}, "beleg": _beleg(e)})

    symbole = []
    for e in meine:
        if e["art"] == "SYMBOL":
            symbole.append({**{k: e.get(k) for k in ("symbol", "letzte_kerze", "kerzen", "schluss", "regeln",
                                                     "investiert", "regel_namen", "status")},
                            "auftraege": auftraege.pop(e["symbol"], []), "aegis": aegis.pop(e["symbol"], []),
                            "beleg": _beleg(e)})
    for symbol, rest in auftraege.items():           # Auftraege ohne Symbol-Zeile (Lauf brach vorher ab)
        symbole.append({"symbol": symbol, "status": "Lauf endete, bevor die Zusammenfassung geschrieben wurde",
                        "auftraege": rest, "aegis": aegis.pop(symbol, []), "beleg": None})

    bericht = {
        "bericht_fassung": BERICHT_FASSUNG, "lauf_id": lauf_id, "kuenstlich": bool(kopf.get("kuenstlich")),
        "tag": kopf.get("tag"), "zeit_start": kopf.get("zeit"), "zeit_ende": (fuss or {}).get("zeit"),
        "modus": kopf.get("modus"),
        "fassungen": {k: kopf.get(k) for k in ("risiko_fassung", "risiko_parameter", "code", "umgebung", "freigabe")},
        "regeln_heute": None if regeln is None else {k: regeln.get(k) for k in ("entschieden", "schatten",
                                                                               "stimmen")},
        "konto": {**(kopf.get("konto") or {}), "equity_ende": (fuss or {}).get("equity")},
        "symbole": symbole, "verwaltet": sorted(kopf.get("symbole") or {}),
        "pruefungen": [{**{k: e.get(k) for k in ("name", "status", "text", "paper_tage", "vorlage_tage")},
                        "beleg": _beleg(e)} for e in meine if e["art"] == "PRUEFUNG"],
        "wiederanlauf": [{**{k: e.get(k) for k in ("auftrag_id", "aus_lauf", "symbol", "aktion", "ergebnis", "folge",
                                                   "hinweis")}, "beleg": _beleg(e)}
                         for e in meine if e["art"] == "WIEDERANLAUF"],
        "endzustand": None if fuss is None else {k: fuss.get(k) for k in (
            "positionen", "orderfehler_in_folge", "kaufsperre", "kaufsperre_grund", "kaufsperre_nicht_gespeichert",
            "notaus", "notaus_grund", "zustand_gespeichert", "abgebrochen", "auftragsbuch_luecken")},
        "risiko_zeilen": (fuss or {}).get("risiko_zeilen") or [],
        "belege": {"kopf": _beleg(kopf), "ende": _beleg(fuss) if fuss else None,
                   "regeln": _beleg(regeln) if regeln else None},
    }
    bericht["auffaelligkeiten"] = auffaelligkeiten(bericht)
    return bericht


def auffaelligkeiten(b: dict) -> list[dict]:
    """Was an diesem Lauf nicht der Normalfall war. Jede Zeile: stufe (ACHTUNG oder HINWEIS), text, belege."""
    funde = []

    def fund(stufe: str, text: str, *belege):
        funde.append({"stufe": stufe, "text": text, "belege": [x for x in belege if x]})

    ende = b["endzustand"]
    if ende is None:
        fund("ACHTUNG", "Der Lauf hat kein Ende geschrieben. Er ist vermutlich abgebrochen. Der naechste Lauf "
             "klaert offene Auftraege zuerst.", b["belege"]["kopf"])
    elif ende.get("abgebrochen"):
        fund("ACHTUNG", f"Der Lauf wurde abgebrochen: {ende['abgebrochen']}", b["belege"]["ende"])
    for w in b["wiederanlauf"]:
        stufe = "ACHTUNG" if w["folge"] in ("vermutlich_stop", "unklar") else "HINWEIS"
        fund(stufe, f"Wiederanlauf: {w['symbol']} {w['aktion']} aus Lauf {w['aus_lauf']} war ohne Abschluss. "
             f"{w['hinweis']}.", w["beleg"])
    for s in b["symbole"]:
        if "uebersprungen" in str(s.get("status")):
            fund("ACHTUNG", f"{s['symbol']} wurde uebersprungen: {s['status']}", s.get("beleg"))
        for a in s["auftraege"]:
            wer = f"{s['symbol']} {a['aktion']}"
            antwort, abgleich = a["antwort"], a["abgleich"]
            if a["modus"] == ab.TROCKENLAUF and antwort is None:
                continue
            if antwort is None:
                fund("ACHTUNG", f"{wer}: Die Absicht steht im Auftragsbuch, eine Antwort nicht.", *a["belege"])
                continue
            klasse = antwort["klasse"]
            if klasse == ab.NICHT_GESENDET:
                fund("ACHTUNG", f"{wer}: nicht gesendet ({antwort.get('text')}).", *a["belege"])
            elif klasse == ab.ABGELEHNT:
                fund("ACHTUNG", f"{wer}: {antwort.get('text')}.", *a["belege"])
            elif klasse == ab.KEINE_ANTWORT:
                nach = (abgleich or {}).get("ergebnis")
                fund("ACHTUNG", f"{wer}: keine eindeutige Antwort vom Broker ({antwort.get('text')}). Nachgesehen: "
                     + {ab.NACHTRAEGLICH: "Die Order ist trotzdem wirksam geworden",
                        ab.NICHT_AUSGEFUEHRT: "Beim Broker hat sich nichts geaendert. Der naechste Lauf sieht "
                                              "noch einmal nach, bevor er etwas sendet",
                        ab.NICHT_PRUEFBAR: "nicht pruefbar, der Broker nannte die Positionen nicht"}.get(
                            nach, "kein Abgleich") + ".", *a["belege"])
            elif klasse == ab.TEILWEISE:
                fund("HINWEIS", f"{wer}: {(abgleich or {}).get('hinweis') or 'nur teilweise ausgefuehrt'}.",
                     *a["belege"])
            if abgleich and abgleich.get("ergebnis") == ab.ABWEICHUNG and klasse != ab.KEINE_ANTWORT:
                fund("ACHTUNG", f"{wer}: Antwort und Broker passen nicht zusammen: {abgleich.get('hinweis')}.",
                     *a["belege"])
            elif abgleich and abgleich.get("ergebnis") == ab.NICHT_PRUEFBAR and klasse in (ab.AUSGEFUEHRT,
                                                                                         ab.TEILWEISE):
                fund("HINWEIS", f"{wer}: ausgefuehrt laut Antwort, aber das Nachsehen beim Broker war nicht "
                     "moeglich.", *a["belege"])
    if ende:
        for symbol, p in sorted((ende.get("positionen") or {}).items()):
            if not p.get("stop"):
                fund("ACHTUNG", f"{symbol}: Die Position hat am Ende des Laufs KEINEN Stop beim Broker.",
                     b["belege"]["ende"])
            if b.get("verwaltet") and symbol not in b["verwaltet"]:
                fund("ACHTUNG", f"{symbol}: Beim Broker liegt eine Position von Argos in einem Symbol, das nicht in "
                     "der Liste SYMBOLE steht. Der Abendlauf verwaltet sie nicht. Bitte in MT5 ansehen.",
                     b["belege"]["ende"])
            if p.get("anzahl", 1) > 1:
                fund("ACHTUNG", f"{symbol}: {p['anzahl']} eigene Positionen im selben Symbol. Argos rechnet nur mit "
                     "einer. Bitte in MT5 ansehen und die ueberzaehlige selbst schliessen.", b["belege"]["ende"])
        if ende.get("positionen") is None and not ende.get("abgebrochen"):
            fund("ACHTUNG", "Der Endzustand ist nicht bestaetigt: Der Broker nannte die Positionen nicht.",
                 b["belege"]["ende"])
        if ende.get("notaus"):
            fund("ACHTUNG", f"NOTAUS ist aktiv: {ende.get('notaus_grund')}", b["belege"]["ende"])
        if ende.get("kaufsperre"):
            grund = ende.get("kaufsperre_grund") or (f"{ende['orderfehler_in_folge']} Orderfehler in Folge"
                                                      if ende.get("orderfehler_in_folge") else "Grund nicht vermerkt")
            if ende.get("notaus"):                   # beide zugleich: die Kaufsperre bleibt nach dem Notaus
                fund("ACHTUNG", f"Ausserdem ist die KAUFSPERRE aktiv: {grund}. Sie bleibt, wenn NOTAUS.txt geloescht "
                     "wird: Dann wird weiter nichts Neues gekauft, Schliessen und Stops gehen wieder.",
                     b["belege"]["ende"])
            else:
                fund("ACHTUNG", f"KAUFSPERRE ist aktiv: {grund}. Es wird nichts Neues gekauft, Schliessen und Stops "
                     "gehen weiter.", b["belege"]["ende"])
        if ende.get("kaufsperre_nicht_gespeichert"):
            fund("ACHTUNG", f"KAUFSPERRE.txt liess sich nicht schreiben ({ende['kaufsperre_nicht_gespeichert']}).",
                 b["belege"]["ende"])
        if ende.get("orderfehler_in_folge"):
            fund("HINWEIS", f"Orderfehler in Folge: {ende['orderfehler_in_folge']}. Die Serie endet erst mit einer "
                 "ausgefuehrten und bestaetigten Order.", b["belege"]["ende"])
        if ende.get("zustand_gespeichert") is False and b["modus"] == "handeln":
            fund("ACHTUNG", "paper_zustand.json liess sich nicht schreiben.", b["belege"]["ende"])
        if ende.get("auftragsbuch_luecken"):
            fund("ACHTUNG", f"{ende['auftragsbuch_luecken']} Eintrag/Eintraege liessen sich nicht ins Auftragsbuch "
                 "schreiben.", b["belege"]["ende"])
    for p in b.get("pruefungen") or []:
        if p["name"] != "verfall":
            continue
        if p["status"] == "abschalten":
            fund("ACHTUNG", f"Verfalls-Check: ABSCHALTEN ({p['text']}). Das hat die Kaufsperre ausgeloest: Es wird "
                 "nichts Neues gekauft, Schliessen und Stops gehen weiter.", p["beleg"])
        elif p["status"] == "fehler":
            fund("ACHTUNG", f"Verfalls-Check: Die Rechnung brach mit einem Fehler ab ({p['text']}). Der Lauf ging "
                 "weiter, geprueft wurde heute nichts.", p["beleg"])
        elif p["status"] in ("beobachten", "nicht_pruefbar"):
            fund("HINWEIS", f"Verfalls-Check: {p['status'].replace('_', ' ')} ({p['text']}).", p["beleg"])
    heute = b.get("regeln_heute")
    if heute is not None and not heute.get("entschieden") and b["modus"] != "probeorder":
        fund("HINWEIS", "Heute hat keine freigegebene Regel entschieden. Der Lauf kann deshalb nichts kaufen.",
             b["belege"]["regeln"])
    return funde


# ---- Als Text ---------------------------------------------------------------------
def _z(wert, stellen: int = 2) -> str:
    if wert is None:
        return "?"
    try:
        return f"{float(wert):.{stellen}f}"
    except (TypeError, ValueError):
        return str(wert)


def _ortszeit(zeit: str | None) -> str:
    """Die gespeicherte Zeit (UTC) in der Zeit dieses Rechners."""
    if not zeit:
        return "?"
    try:
        return dt.datetime.fromisoformat(zeit).astimezone().strftime("%d.%m.%Y %H:%M:%S")
    except ValueError:
        return zeit


def _tag(tag: str | None) -> str:
    try:
        return dt.date.fromisoformat(str(tag)[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return str(tag)


def _stand(p: dict | None) -> str:
    if not p or not p.get("menge"):
        return "keine Position"
    stop = f"Stop {_z(p.get('stop'))}" if p.get("stop") else "KEIN Stop"
    return f"{p['menge']} Lot, Einstieg {_z(p.get('einstieg'))}, {stop}"


def _satz(text) -> str:
    """Als eigener Satz: grosser Anfang."""
    text = str(text or "")
    return text[:1].upper() + text[1:]


def aegis_zeile(u: dict) -> str:
    """Eine Zeile zum Urteil von Aegis ueber einen Kauf. Im Modus 'beobachten' hat das Urteil nichts gesperrt."""
    frei = u.get("urteil") == "FREIGABE"
    if u.get("modus") == "beobachten":
        urteil = ("haette freigegeben" if frei
                  else "haette gesperrt" + (f" ({u['text']})" if u.get("text") else ""))
        return f"Aegis (beobachtet nur, sperrt nichts): {urteil}  [{u.get('beleg')}]"
    urteil = ("Freigabe" if frei else "GESPERRT") + (f" ({u['text']})" if u.get("text") else "")
    return f"Aegis: {urteil}  [{u.get('beleg')}]"


def als_text(b: dict) -> str:
    z = []
    z.append(f"ARGOS ABENDBERICHT   Lauf {b['lauf_id']}")
    z.append("=" * len(z[0]))
    if b["kuenstlich"]:
        z.append(KUENSTLICH_ZEILE)
    modus = {"handeln": "HANDELN (Demokonto)", "probeorder": "PROBEORDER (Demokonto, von Hand gestartet)"}.get(
        b["modus"], "TROCKENLAUF - es wurde nichts gesendet")
    z.append(f"Tag {_tag(b['tag'])}, Start {_ortszeit(b['zeit_start'])}, Ende {_ortszeit(b['zeit_ende'])} "
             "(Zeit dieses Rechners)")
    z.append(f"Modus: {modus}")
    f = b["fassungen"]
    parameter = ", ".join(f"{k}={w}" for k, w in sorted((f.get("risiko_parameter") or {}).items()))
    z.append(f'Risiko-Schicht: Fassung "{f.get("risiko_fassung")}"' + (f" ({parameter})" if parameter else ""))
    freigabe = f.get("freigabe") or {}
    if freigabe.get("fehlt"):
        z.append("Freigabe-Liste: fehlt (keine Regel ist freigegeben)")
    else:
        namen = freigabe.get("freigegeben") or []
        z.append(f"Freigabe-Liste vom {str(freigabe.get('geprueft_am', '?')).replace('T', ' ')}"
                 + (f" (Laufzettel {freigabe['laufzettel']})" if freigabe.get("laufzettel") else "")
                 + (" (aus einem --demo-Lauf, wird ignoriert)" if freigabe.get("kuenstlich") else "")
                 + f": {len(namen)} Regel(n) freigegeben" + (f" ({', '.join(namen)})" if namen else ""))
        frueher = freigabe.get("aus_frueheren_laeufen") or {}
        if frueher:
            z.append("  Diesmal nicht neu geprueft, Eintrag aus einem frueheren Prueflauf: "
                     + ", ".join(f"{n} (Laufzettel {k})" for n, k in sorted(frueher.items())))
    heute = b.get("regeln_heute")
    if heute is not None:
        z.append("Heute entschieden haben: " + (", ".join(heute["entschieden"]) if heute.get("entschieden")
                                                else "keine freigegebene Regel")
                 + f". Schattenregeln (handeln nicht): {heute.get('schatten', 0)}")
    if f.get("code"):
        z.append("Code: " + ", ".join(f"{name} {abdruck}" for name, abdruck in sorted(f["code"].items())))
    if f.get("umgebung"):
        z.append("Umgebung: " + ", ".join(f"{k} {w}" for k, w in sorted(f["umgebung"].items())))
    konto = b["konto"]
    if konto.get("equity") is not None:
        z.append(f"Konto (Demo): {_z(konto.get('equity'))} {konto.get('waehrung', '')} zu Beginn"
                 + (f", {_z(konto['equity_ende'])} am Ende" if konto.get("equity_ende") is not None else ""))

    for w in b["wiederanlauf"]:
        if w is b["wiederanlauf"][0]:
            z += ["", "Wiederanlauf (offene Auftraege frueherer Laeufe, zuerst geklaert):"]
        z.append(f"  {w['symbol']} {w['aktion']} aus Lauf {w['aus_lauf']}: {str(w['ergebnis']).replace('_', ' ')}. "
                 f"{w['hinweis']}.  "
                 f"[{w['beleg']}]")

    for s in b["symbole"]:
        z += ["", s["symbol"]]
        if s.get("letzte_kerze"):
            z.append(f"  Datenstand: letzte Tageskerze {_tag(s['letzte_kerze'])}, Schluss {_z(s.get('schluss'))}")
        if s.get("regeln"):
            z.append(f"  Regeln: {s['regeln']}")
        z.append(f"  Ergebnis: {s.get('status')}")
        for u in s.get("aegis") or []:
            z.append("  " + aegis_zeile(u))
        for a in s["auftraege"]:
            w = a["absicht"]
            menge = f" {w['menge']} Lot" if w.get("menge") else ""
            kurs = f" zu {_z(w['kurs'])}" if w.get("kurs") else ""
            stop = f", Stop {_z(w['stop'])}" if w.get("stop") else ""
            z.append(f"  Auftrag {a['auftrag_id']}: {a['aktion']}{menge}{kurs}{stop}"
                     + (f"   (Grund: {w['grund']})" if w.get("grund") else ""))
            antwort, abgleich = a["antwort"], a["abgleich"]
            if antwort is None:
                z.append("    Antwort:  " + ("keine, der Trockenlauf sendet nichts" if a["modus"] == ab.TROCKENLAUF
                                             else "FEHLT"))
            else:
                teile = [str(antwort["klasse"]).replace("_", " ")]
                if antwort.get("retcode") is not None:
                    teile.append(f"Code {antwort['retcode']} {antwort.get('kommentar') or ''}".rstrip())
                if antwort.get("kurs"):
                    teile.append(f"Kurs {_z(antwort['kurs'])}")
                if antwort.get("menge"):
                    teile.append(f"Menge {antwort['menge']}")
                if antwort.get("text") and antwort["klasse"] != ab.ABGELEHNT:
                    teile.append(antwort["text"])
                z.append("    Antwort:  " + ", ".join(teile))
            if abgleich is not None:
                unveraendert = (antwort is not None and antwort["klasse"] == ab.ABGELEHNT
                                and abgleich["ergebnis"] == ab.BESTAETIGT)
                z.append(f"    Abgleich: {str(abgleich['ergebnis']).replace('_', ' ')}"
                         + (" (die Ablehnung stimmt, beim Broker hat sich nichts geaendert)" if unveraendert else "")
                         + f". Beim Broker danach: {_stand(abgleich.get('nachher'))}"
                         + (f". {_satz(abgleich['hinweis'])}" if abgleich.get("hinweis") else ""))
            k = a["kosten"]
            if k.get("spanne") is not None and antwort is not None:
                teile = [f"Spanne {_z(k['spanne'])} ({_z(k.get('spanne_prozent'), 3)} %)"]
                if k.get("schlupf") is not None:
                    teile.append(f"Schlupf {_z(k['schlupf'])} ({_z(k.get('schlupf_prozent'), 3)} %)")
                teile += [f"{titel} {_z(k[name])}" for name, titel in (
                    ("kommission", "Kommission"), ("swap", "Finanzierung (Swap)"), ("gebuehr", "Gebuehr")) if name in k]
                z.append("    Kosten:   " + ", ".join(teile))

    z.append("")
    ende = b["endzustand"]
    if ende is None:
        z.append("Endzustand: unbekannt, der Lauf hat kein Ende geschrieben.")
    elif ende.get("positionen") is None:
        z.append("Endzustand beim Broker: NICHT bestaetigt (der Broker nannte die Positionen nicht).")
    else:
        z.append("Endzustand beim Broker (am Ende des Laufs nachgesehen):")
        for symbol, p in sorted(ende["positionen"].items()):
            z.append(f"  {symbol:<10} {_stand(p)}")
        if not ende["positionen"]:
            z.append("  keine offene Position von Argos")
    for p in b.get("pruefungen") or []:
        if p["name"] == "verfall":
            tage = (f", {p['paper_tage']} Paper-Tage gegen {p['vorlage_tage']} Tage Vorlage"
                    if p.get("vorlage_tage") else "")
            z += ["", f"Verfalls-Check: {str(p['status']).replace('_', ' ')} ({p['text']}){tage}  [{p['beleg']}]"]
    if b["risiko_zeilen"]:
        z += ["", "Zeilen der Risiko-Schicht:"] + [f"  {zeile}" for zeile in b["risiko_zeilen"]]
    z += ["", "Auffaelligkeiten:"]
    for fund in b["auffaelligkeiten"]:
        z.append(f"  {fund['stufe']}: {fund['text']}  [{', '.join(fund['belege'])}]")
    if not b["auffaelligkeiten"]:
        z.append("  keine")
    z += ["", "Die Angaben in eckigen Klammern sind Belege: Lauf-ID#Nummer des Eintrags in paper_auftraege.jsonl."]
    return "\n".join(z) + "\n"


# ---- Speichern --------------------------------------------------------------------
def speichern(bericht: dict, ordner: Path | None = None) -> None:
    """abendbericht.txt neu schreiben (der letzte Bericht) und den Bericht an abendberichte.jsonl haengen."""
    import validierung as v
    ordner = Path(ordner) if ordner is not None else ORDNER
    v.schreibe_sicher(ordner / TEXT_DATEI, als_text(bericht))
    with (ordner / SAMMEL_DATEI).open("a", encoding="utf-8") as f:
        f.write(json.dumps(bericht, ensure_ascii=False, default=str) + "\n")


def eine_zeile(b: dict) -> str:
    auftraege = [a for s in b["symbole"] for a in s["auftraege"]]
    achtung = sum(f["stufe"] == "ACHTUNG" for f in b["auffaelligkeiten"])
    return (f"{b['lauf_id']}  {_tag(b['tag'])}  {str(b['modus'])[:11]:<11} "
            f"{len(auftraege)} Auftrag/Auftraege, {achtung}x ACHTUNG" + ("  KUENSTLICH" if b["kuenstlich"] else ""))


def main(argumente: list[str]) -> None:
    if "--demo" in argumente:
        import abendbericht_demo
        abendbericht_demo.main()
        return
    eintraege, kaputt = ab.lese(ORDNER / ab.DATEI)
    if not laeufe(eintraege):
        raise SystemExit(f"{ab.DATEI} gibt es noch nicht oder es steht kein Lauf darin. Der Abendlauf schreibt die "
                         "Datei, auch im Trockenlauf:  python paper_trading_mt5.py\n"
                         "Ein Beispiel ohne MetaTrader:  python abendbericht.py --demo")
    if kaputt:
        print(f"HINWEIS: {kaputt} Zeile(n) von {ab.DATEI} lassen sich nicht lesen und zaehlen nicht mit.")
    if "--alle" in argumente:
        for nummer in laeufe(eintraege):
            print(eine_zeile(baue(eintraege, nummer)))
        return
    lauf_id = None
    if "--lauf" in argumente:
        i = argumente.index("--lauf")
        lauf_id = argumente[i + 1] if len(argumente) > i + 1 else None
    try:
        bericht = baue(eintraege, lauf_id)
    except ValueError as fehler:
        raise SystemExit(str(fehler)) from fehler
    print(als_text(bericht))


if __name__ == "__main__":
    main(sys.argv[1:])
