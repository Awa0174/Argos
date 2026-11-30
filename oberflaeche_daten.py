"""
Datenbruecke fuer die Oberflaeche: sammelt alles, was die Oberflaeche anzeigen soll, in EINE Datei: daten.json.

Die Oberflaeche (Ordner oberflaeche/, TypeScript) rechnet selbst nichts. Sie liest nur
diese Datei und malt daraus fuenf Seiten:

  Heute            Lief der Abendlauf? Notaus, Kaufsperre, Konto, was die Regeln heute sagen
  Kern             Schattenbetrieb von Trend-Korb und SMA 200 gegen einfaches Halten
  Paper & Risiko   Demokonto, Auftraege, Einstellungen der Risiko-Schicht
  Studien          alle gezaehlten Studien mit Urteil und Bericht
  Ideen            der Ideenkatalog (ideen/IDEENKATALOG.md)

Normalerweise startest du das nicht direkt, sondern ueber oberflaeche_starten.py.
Direkt geht auch:
  python oberflaeche_daten.py --demo     kuenstliche Kurse fuer die Seite Kern (ohne Internet)
  python oberflaeche_daten.py            echte Yahoo-Tagesdaten fuer die Seite Kern
Der Abendlauf (taeglich.ps1) ruft es nach dem Paper Trading auf. Dann ist die Seite morgens aktuell.

Jeder Abschnitt laeuft fuer sich. Geht einer schief, steht der Fehler in daten.json und
die Oberflaeche zeigt ihn an. Die anderen Abschnitte kommen trotzdem.

Sicherheit: Hier wird NICHT mit MetaTrader verbunden und nichts gehandelt. Gelesen werden nur die
Dateien, die paper_trading_mt5.py ohnehin schreibt, und davon nur ausgewaehlte Felder (Liste ERLAUBT_...).
Kontonummern, Login, Server, Order- und Dealnummern und Schluessel (schluessel.env) kommen nie in daten.json.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
import time
import traceback
from pathlib import Path

import pandas as pd

ORDNER = Path(__file__).parent
ZIELE = [ORDNER / "oberflaeche" / "public" / "daten.json",     # fuer "npm run dev"
         ORDNER / "oberflaeche" / "fertig" / "daten.json"]     # fuer oberflaeche_starten.py
MAX_PUNKTE = 600            # so viele Punkte je Linie reichen fuer ein scharfes Diagramm
MAX_TEXT = 60_000           # laengere Berichte werden am Anfang gekuerzt

# Der Kern (Awa, 26.11.2026): breit halten mit Trendfilter. Diese Regeln zeigt die Seite Kern oben.
# Alle anderen Schattenregeln stehen darunter, eingeklappt.
KERN_REGELN = ["Trend-Korb (10 Maerkte)", "SMA 200 (SPY)"]

# Abendlauf: aelter als so viele Stunden -> gelbe Ampel ("Abendlauf fehlt")
MAX_STUNDEN_OHNE_LAUF = 36

# Nur diese Felder aus paper_zustand.json und paper_auftraege.jsonl kommen in daten.json
ERLAUBT_ZUSTAND = ["hoechststand", "letzter_kontostand", "letztes_datum", "dd_gesperrt", "orderfehler_in_folge",
                   "tagesverlust_sperre_bis", "offen", "ausgestoppt", "gestoppt_am"]
ERLAUBT_AUFTRAG = ["zeit", "lauf_id", "auftrag_id", "symbol", "aktion", "menge", "kurs", "stop", "grund"]
ERLAUBT_ANTWORT = ["klasse", "text", "retcode", "kommentar"]


# ---------------------------------------------------------------------------
# Kleine Helfer
# ---------------------------------------------------------------------------
def zahl(x):
    """NaN und Unendlich gibt es in JSON nicht -> None (in TypeScript: null)."""
    if x is None or isinstance(x, bool):
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else round(x, 6)


def ausduennen(df: pd.DataFrame | pd.Series) -> pd.DataFrame | pd.Series:
    """Bei 5000 Tagen nur jeden n-ten Tag behalten (der letzte Tag bleibt immer drin)."""
    if len(df) <= MAX_PUNKTE:
        return df
    schritt = math.ceil(len(df) / MAX_PUNKTE)
    auswahl = list(range(0, len(df), schritt))
    if auswahl[-1] != len(df) - 1:
        auswahl.append(len(df) - 1)
    return df.iloc[auswahl]


def kurve(spalten: dict[str, pd.Series]) -> list[dict]:
    """Mehrere Zeitreihen -> [{"datum": "2020-01-02", "A": 1.0, "B": 1.1}, ...]"""
    df = ausduennen(pd.DataFrame(spalten).dropna(how="all"))
    zeilen = []
    for datum, werte in df.iterrows():
        zeile = {"datum": str(pd.Timestamp(datum).date())}
        zeile.update({k: zahl(w) for k, w in werte.items()})
        zeilen.append(zeile)
    return zeilen


def drawdown(werte: pd.Series) -> pd.Series:
    return werte / werte.cummax() - 1


def geaendert(datei: Path) -> str:
    return dt.datetime.fromtimestamp(datei.stat().st_mtime).strftime("%Y-%m-%d %H:%M")


def text_lesen(datei: Path) -> str:
    text = datei.read_text(encoding="utf-8", errors="replace")
    return text if len(text) <= MAX_TEXT else "[... gekuerzt ...]\n" + text[-MAX_TEXT:]


def jsonl_lesen(datei: Path) -> list[dict]:
    """Eine .jsonl-Datei lesen. Kaputte Zeilen (z. B. Abbruch mitten im Schreiben) werden uebersprungen."""
    if not datei.exists():
        return []
    zeilen = []
    for zeile in datei.read_text(encoding="utf-8", errors="replace").splitlines():
        if zeile.strip():
            try:
                wert = json.loads(zeile)
            except json.JSONDecodeError:
                continue
            if isinstance(wert, dict):
                zeilen.append(wert)
    return zeilen


def auswahl(d: dict, felder: list[str]) -> dict:
    return {k: d[k] for k in felder if k in d}


def abendberichte() -> list[dict]:
    """Alle echten Abendberichte (ohne kuenstliche), aelteste zuerst."""
    return [b for b in jsonl_lesen(ORDNER / "abendberichte.jsonl") if not b.get("kuenstlich")]


# ---------------------------------------------------------------------------
# Seite "Heute"
# ---------------------------------------------------------------------------
def _schatten_heute() -> dict | None:
    """Was hat jede Regel beim letzten Lauf gesagt? Aus regeln_stimmen.csv (nur lesen)."""
    if not (ORDNER / "regeln_stimmen.csv").exists():
        return None
    import schatten_auswerten as sa
    stimmen = sa.stimmen_lesen()
    if stimmen.empty or stimmen["lauf"].isna().all():
        return None
    letzter = stimmen["lauf"].max()
    heute = stimmen[stimmen["lauf"] == letzter]
    regeln = []
    for regel, teil in heute.groupby("regel", sort=False):
        regeln.append({"regel": regel, "kern": regel in KERN_REGELN,
                       "freigegeben": bool(teil["freigegeben"].max()), "uebung": bool(teil["uebung"].max()),
                       "investiert": bool((teil["gewicht"] > 0).any()),
                       "maerkte": int(len(teil)), "maerkte_investiert": int((teil["gewicht"] > 0).sum()),
                       "datenstand": str(teil["datum"].max().date())})
    regeln.sort(key=lambda r: (not r["kern"], r["regel"]))
    return {"lauf": str(letzter), "regeln": regeln}


def ampel(bericht: dict | None, notaus: bool, kaufsperre: bool, jetzt: dt.datetime | None = None) -> dict:
    """Rot / Gelb / Gruen fuer die Startseite, mit den Gruenden in einfachen Worten."""
    rot, gelb = [], []
    if notaus:
        rot.append("NOTAUS.txt liegt im Ordner: Paper Trading sendet nichts mehr an den Broker.")
    if bericht is None:
        rot.append("Es gibt noch keinen Abendbericht (abendberichte.jsonl fehlt oder ist leer).")
    else:
        achtung = [f["text"] for f in bericht.get("auffaelligkeiten", []) if f.get("stufe") == "ACHTUNG"]
        rot += [f"Letzter Lauf meldet: {t}" for t in achtung]
        if (bericht.get("endzustand") or {}).get("abgebrochen"):
            rot.append(f"Letzter Lauf wurde abgebrochen: {bericht['endzustand']['abgebrochen']}")
        try:
            ende = dt.datetime.fromisoformat(bericht["zeit_ende"])
            jetzt = jetzt or dt.datetime.now(ende.tzinfo)
            stunden = (jetzt - ende).total_seconds() / 3600
            if stunden > MAX_STUNDEN_OHNE_LAUF:
                gelb.append(f"Der letzte Abendlauf ist {stunden / 24:.1f} Tage her. War der Laptop aus?")
        except (KeyError, TypeError, ValueError):
            gelb.append("Beim letzten Abendbericht fehlt die Endzeit.")
    if kaufsperre:
        gelb.append("KAUFSPERRE.txt liegt im Ordner: Es wird nichts Neues gekauft. Schliessen und Stops gehen weiter.")
    farbe = "rot" if rot else "gelb" if gelb else "gruen"
    return {"farbe": farbe, "gruende": rot + gelb}


def abschnitt_heute() -> dict:
    notaus = (ORDNER / "NOTAUS.txt").exists()
    kaufsperre = (ORDNER / "KAUFSPERRE.txt").exists()
    berichte = abendberichte()
    letzter = berichte[-1] if berichte else None
    lauf = None
    if letzter:
        ende = letzter.get("endzustand") or {}
        konto = letzter.get("konto") or {}
        lauf = {
            "lauf_id": letzter.get("lauf_id"), "tag": letzter.get("tag"), "modus": letzter.get("modus"),
            "zeit_start": letzter.get("zeit_start"), "zeit_ende": letzter.get("zeit_ende"),
            "konto": {"demo": konto.get("demo"), "waehrung": konto.get("waehrung"),
                      "equity": zahl(konto.get("equity_ende", konto.get("equity")))},
            "regeln_heute": letzter.get("regeln_heute") or {},
            "symbole": [{"symbol": s.get("symbol"), "letzte_kerze": s.get("letzte_kerze"), "schluss": zahl(s.get("schluss")),
                         "investiert": s.get("investiert"), "status": s.get("status")}
                        for s in letzter.get("symbole", [])],
            "positionen": len(ende.get("positionen") or {}),
            "kaufsperre_grund": ende.get("kaufsperre_grund") or "", "notaus_grund": ende.get("notaus_grund") or "",
            "auffaelligkeiten": [auswahl(f, ["stufe", "text"]) for f in letzter.get("auffaelligkeiten", [])],
        }
    verlauf = [{"tag": b.get("tag"), "lauf_id": b.get("lauf_id"), "modus": b.get("modus"),
                "achtung": sum(f.get("stufe") == "ACHTUNG" for f in b.get("auffaelligkeiten", [])),
                "hinweise": sum(f.get("stufe") != "ACHTUNG" for f in b.get("auffaelligkeiten", [])),
                "equity": zahl((b.get("konto") or {}).get("equity_ende"))} for b in berichte[-10:]][::-1]
    return {"ampel": ampel(letzter, notaus, kaufsperre), "notaus": notaus, "kaufsperre": kaufsperre,
            "lauf": lauf, "verlauf": verlauf, "schatten": _schatten_heute()}


# ---------------------------------------------------------------------------
# Seite "Kern" (Schattenbetrieb)
# ---------------------------------------------------------------------------
def abschnitt_kern(demo: bool) -> dict:
    """Wie waeren die Regeln seit Beginn des Mitschreibens gelaufen? Rechnet mit schatten_auswerten.py.
    Mit echten Kursen braucht das Internet (Yahoo). Ein Fehler hier betrifft nur diese Seite."""
    import schatten_auswerten as sa
    if demo:
        stimmen, kurse = sa.demo()
    else:
        if not sa.STIMMEN_DATEI.exists():
            return {"regeln": [], "hinweise": [f"{sa.STIMMEN_DATEI.name} gibt es noch nicht. Sie entsteht beim "
                                               "ersten Abendlauf."], "min_tage": sa.MIN_TAGE_FUER_AUSSAGE}
        stimmen = sa.stimmen_lesen()
        if stimmen.empty:
            return {"regeln": [], "hinweise": ["Noch keine verwertbaren Stimmen."], "min_tage": sa.MIN_TAGE_FUER_AUSSAGE}
        from alternativ.basis import lade_kurse
        start = (stimmen["datum"].min() - pd.Timedelta(days=7)).strftime("%Y-%m-%d")
        kurse = lade_kurse(sorted(stimmen["ziel"].unique()), start=start)
    tabelle = sa.auswerten(stimmen, kurse)
    regeln = []
    for _, z in tabelle.iterrows():
        def wert(name):
            return z[name] if name in z and not (isinstance(z[name], float) and math.isnan(z[name])) else None
        von, bis = wert("von"), wert("bis")
        regeln.append({
            "regel": z["Regel"], "kern": z["Regel"] in KERN_REGELN, "freigegeben": wert("freigegeben"),
            "tage": int(z["Tage"]) if wert("Tage") is not None else None,
            "rendite": zahl(wert("Rendite")), "halten": zahl(wert("Halten")),
            "sharpe": zahl(wert("Sharpe")), "sharpe_halten": zahl(wert("Sharpe Halten")),
            "unsicherheit": zahl(wert("Unsicherheit")), "maerkte": int(z["Maerkte"]) if wert("Maerkte") else None,
            "von": str(pd.Timestamp(von).date()) if von is not None else None,
            "bis": str(pd.Timestamp(bis).date()) if bis is not None else None,
            "hinweis": wert("Hinweis") or ""})
    regeln.sort(key=lambda r: (not r["kern"], r["regel"]))
    return {"regeln": regeln, "hinweise": list(stimmen.attrs.get("hinweise", [])),
            "min_tage": sa.MIN_TAGE_FUER_AUSSAGE, "kern_namen": KERN_REGELN}


# ---------------------------------------------------------------------------
# Seite "Paper & Risiko"
# ---------------------------------------------------------------------------
def _auftraege(eintraege: list[dict], anzahl: int = 30) -> list[dict]:
    """Absicht + Antwort des Brokers je Auftrag, neueste zuerst. Ohne Order-/Dealnummern."""
    auftraege: dict[str, dict] = {}
    for e in eintraege:
        kennung = e.get("auftrag_id")
        if not kennung:
            continue
        if e.get("art") == "ABSICHT":
            auftraege[kennung] = auswahl(e, ERLAUBT_AUFTRAG)
        elif e.get("art") == "ANTWORT" and kennung in auftraege:
            auftraege[kennung].update(auswahl(e, ERLAUBT_ANTWORT))
        elif e.get("art") == "ABGLEICH" and kennung in auftraege:
            auftraege[kennung]["abgleich"] = e.get("ergebnis")
    return list(auftraege.values())[::-1][:anzahl]


def abschnitt_paper() -> dict:
    """Paper Trading: liest nur die Dateien, die paper_trading_mt5.py schreibt. Verbindet NICHT mit MT5."""
    ergebnis = {"notaus": (ORDNER / "NOTAUS.txt").exists(), "kaufsperre": (ORDNER / "KAUFSPERRE.txt").exists(),
                "konto": [], "auftraege": [], "zustand": None, "risiko": None}
    konto = ORDNER / "paper_konto.csv"
    if konto.exists():
        from paper_trading_mt5 import konto_lesen    # feste Datumsformate, vertraegt eine in Excel gespeicherte Datei
        df = konto_lesen(konto)
        if len(df):
            ergebnis["konto"] = kurve({"Equity": df, "Drawdown": drawdown(df)})
    datei = ORDNER / "paper_auftraege.jsonl"
    if datei.exists():
        import auftragsbuch as ab
        ergebnis["auftraege"] = _auftraege(ab.lese(datei)[0])
    zustand = ORDNER / "paper_zustand.json"
    if zustand.exists():
        ergebnis["zustand"] = auswahl(json.loads(zustand.read_text(encoding="utf-8")), ERLAUBT_ZUSTAND)
    berichte = abendberichte()
    if berichte:
        fassungen = berichte[-1].get("fassungen") or {}
        ende = berichte[-1].get("endzustand") or {}
        ergebnis["risiko"] = {"fassung": fassungen.get("risiko_fassung"),
                              "parameter": fassungen.get("risiko_parameter") or {},
                              "kaufsperre_grund": ende.get("kaufsperre_grund") or "",
                              "notaus_grund": ende.get("notaus_grund") or "",
                              "orderfehler_in_folge": ende.get("orderfehler_in_folge"),
                              "lauf_id": berichte[-1].get("lauf_id")}
    return ergebnis


# ---------------------------------------------------------------------------
# Seite "Studien"
# ---------------------------------------------------------------------------
def _relativ(pfad: str | None) -> Path | None:
    """Der Laufzettel speichert den Bericht mit vollem Windows-Pfad. Hier: Pfad im Ordner trading_ki."""
    if not pfad:
        return None
    teile = str(pfad).replace("\\", "/").split("/")
    for ordner in ("ereignisse", "referenz", "unternehmen", "nischen"):
        if ordner in teile:
            return ORDNER.joinpath(*teile[teile.index(ordner):])
    return None


def _kennzahlen(ende: dict) -> dict:
    """Die Hauptzahlen eines Ergebnisses: Sharpe-Unterschied, p usw. (je Studie etwas anders benannt)."""
    zahlen = {}
    for quelle in (ende.get("urteil"), ende.get("haupt")):
        if isinstance(quelle, dict):
            zahlen.update({k: zahl(w) for k, w in quelle.items() if zahl(w) is not None})
    return zahlen


def _de(x: float, stellen: int = 2, plus: bool = True) -> str:
    return (f"{x:+.{stellen}f}" if plus else f"{x:.{stellen}f}").replace(".", ",")


def haupt_text(k: dict) -> str:
    """Die Hauptzahl einer Studie in einem Satz, z. B. "Sharpe-Unterschied +0,13, p 0,219"."""
    teile = []
    if k.get("unterschied") is not None:
        teile.append(f"Sharpe-Unterschied {_de(k['unterschied'])}")
    elif k.get("netto_mittel") is not None:
        teile.append(f"netto {_de(k['netto_mittel'] * 100)} % je Ereignis")
    if k.get("p") is not None:
        teile.append(f"p {_de(k['p'], 3, plus=False)}")
    return ", ".join(teile)


def _lauf(laeufe: dict, kennung: str | None) -> dict | None:
    if not kennung or kennung not in laeufe or not laeufe[kennung]["ende"]:
        return None
    start, ende = laeufe[kennung]["start"], laeufe[kennung]["ende"]
    if start.get("kuenstlich"):
        return None
    bericht = _relativ(ende.get("bericht"))
    kennzahlen = _kennzahlen(ende)
    return {"lauf_id": kennung, "zeit": ende.get("zeit"), "studie": start.get("studie"),
            "kennzahlen": kennzahlen, "haupt": haupt_text(kennzahlen),
            "bericht_datei": str(bericht.relative_to(ORDNER)).replace("\\", "/") if bericht else None,
            "bericht": text_lesen(bericht) if bericht and bericht.exists() else None}


def abschnitt_studien() -> dict:
    """status/studien.json (von Hand gepflegt: welcher Lauf zaehlt, Urteil, Notiz) + Zahlen und Bericht aus dem
    Laufzettel laufzettel_studien.jsonl. Fehlt ein Lauf auf diesem Rechner, steht die Studie trotzdem da."""
    liste = json.loads((ORDNER / "status" / "studien.json").read_text(encoding="utf-8"))
    laeufe = {}
    zettel = ORDNER / "laufzettel_studien.jsonl"
    if zettel.exists():
        import laufzettel as lz
        laeufe = lz.lese(zettel)
    studien = []
    for s in liste["studien"]:
        eintrag = dict(s)
        eintrag["lauf"] = _lauf(laeufe, s.get("lauf_id"))
        eintrag["weitere"] = [l for l in (_lauf(laeufe, k) for k in s.get("weitere_laeufe", [])) if l]
        studien.append(eintrag)
    return {"stand": liste.get("stand"), "urteile": liste.get("urteile", {}), "studien": studien,
            "laufzettel_da": zettel.exists()}


# ---------------------------------------------------------------------------
# Seite "Ideen"
# ---------------------------------------------------------------------------
def abschnitt_ideen() -> dict:
    """ideen/IDEENKATALOG.md in Abschnitte (## ...) zerlegen. Die Seite zeigt den Text, sie aendert nichts."""
    datei = ORDNER / "ideen" / "IDEENKATALOG.md"
    if not datei.exists():
        return {"da": False, "abschnitte": []}
    abschnitte, titel, zeilen = [], None, []
    for zeile in datei.read_text(encoding="utf-8").splitlines():
        if zeile.startswith("## "):
            if titel is not None:
                abschnitte.append({"titel": titel, "text": "\n".join(zeilen).strip()})
            titel, zeilen = zeile[3:].strip(), []
        elif titel is not None:
            zeilen.append(zeile)
    if titel is not None:
        abschnitte.append({"titel": titel, "text": "\n".join(zeilen).strip()})
    return {"da": True, "geaendert": geaendert(datei), "abschnitte": abschnitte}


# ---------------------------------------------------------------------------
# Alles zusammen
# ---------------------------------------------------------------------------
# Abschnitte, die nur lokale Dateien lesen (schnell, ohne Internet). oberflaeche_starten.py frischt sie
# bei jedem Start auf. "kern" braucht Yahoo und wird nur mit --neu, --demo oder im Abendlauf neu gerechnet.
LOKAL = {"heute": abschnitt_heute, "paper": abschnitt_paper, "studien": abschnitt_studien, "ideen": abschnitt_ideen}


def ein_abschnitt(name: str, funktion) -> dict:
    start = time.time()
    print(f"  {name:<12}", end=" ", flush=True)
    try:
        inhalt = {"ok": True, "daten": funktion()}
        print(f"ok ({time.time() - start:.1f} s)")
    except BaseException as fehler:          # auch SystemExit (z. B. "Keine Daten erhalten")
        if isinstance(fehler, KeyboardInterrupt):
            raise
        inhalt = {"ok": False, "fehler": f"{type(fehler).__name__}: {fehler}",
                  "details": traceback.format_exc()[-3000:]}
        print(f"FEHLER: {fehler}")
    inhalt["sekunden"] = round(time.time() - start, 1)
    return inhalt


def erzeugen(demo: bool) -> dict:
    ergebnis = {"erzeugt": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "demo": demo, "abschnitte": {}}
    for name, funktion in [*LOKAL.items(), ("kern", lambda: abschnitt_kern(demo))]:
        ergebnis["abschnitte"][name] = ein_abschnitt(name, funktion)
    return ergebnis


def lokal_auffrischen(ergebnis: dict) -> dict:
    """Nur die schnellen, lokalen Abschnitte neu lesen. "kern" bleibt wie in der gespeicherten daten.json."""
    for name, funktion in LOKAL.items():
        ergebnis.setdefault("abschnitte", {})[name] = ein_abschnitt(name, funktion)
    ergebnis["lokal_aufgefrischt"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    return ergebnis


def schreiben(ergebnis: dict) -> list[Path]:
    text = json.dumps(ergebnis, ensure_ascii=False, allow_nan=False, default=str)
    geschrieben = []
    for ziel in ZIELE:
        if ziel.parent.exists():
            from validierung import schreibe_sicher
            schreibe_sicher(ziel, text)
            geschrieben.append(ziel)
    return geschrieben


if __name__ == "__main__":
    demo = "--demo" in sys.argv
    print(f"Rechne Daten fuer die Oberflaeche ({'KUENSTLICHE Kurse' if demo else 'echte Yahoo-Daten'}) ...")
    pfade = schreiben(erzeugen(demo))
    for p in pfade:
        print(f"geschrieben: {p.relative_to(ORDNER)}")
