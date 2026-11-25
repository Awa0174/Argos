"""
Studie: Trendfilter allein auf den Branchen ab 2006
===================================================

Die Zeile "nur Trendfilter" der Branchen-Studie als eigene Frage, auf Monaten, die Argos noch nie gesehen hat:
Januar 2006 bis September 2026. Das ist der Holdout der Branchen-Studie. Awa hat am 25.11.2026 entschieden,
ihn fuer diese eine Frage zu oeffnen. Regel, Vergleiche, Messfenster und die drei moeglichen Urteile stehen in
HYPOTHESEN.md unter "Studie: Trendfilter allein auf den Branchen ab 2006", festgelegt VOR der ersten Rechnung.

Start (im Projektordner):
    python -m referenz.trend_studie --demo     kuenstliche Daten, zeigt nur, dass alles laeuft
    python -m referenz.trend_studie            der Lauf mit echten Daten aus dem Archiv

Es zaehlt der erste vollstaendige Lauf mit echten Daten. Die Daten liegen schon im Archiv (Abruf der
Branchen-Studie). Regel, Simulation, Kosten, Sharpe und Block-Bootstrap kommen unveraendert aus
branchen_studie.py. Neu ist hier nur der zweite Vergleich: das verduennte Halten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

ORDNER = Path(__file__).resolve().parent
PROJEKT = ORDNER.parent
if str(PROJEKT) not in sys.path:
    sys.path.insert(0, str(PROJEKT))
import laufzettel  # noqa: E402
from referenz import branchen_studie as bs  # noqa: E402
from referenz.branchen_studie import StudienAbbruch, zahl, pwert  # noqa: E402

STUDIE = "Studie: Trendfilter allein auf den Branchen ab 2006"           # Ueberschrift in HYPOTHESEN.md
ERGEBNISSE = ORDNER / "ergebnisse"
LAUFZETTEL = PROJEKT / laufzettel.DATEI_STUDIEN
LAUFZETTEL_DEMO = PROJEKT / laufzettel.DATEI_STUDIEN_DEMO
ARCHIV = PROJEKT / laufzettel.ARCHIV

# ---- Festgelegt in HYPOTHESEN.md (vor der ersten Rechnung) ---------------------------------------------
FENSTER_VON, FENSTER_BIS = "2006-01", "2026-09"            # 249 Monate
KOSTEN_JE_SEITE = bs.KOSTEN_JE_SEITE                       # 0,12 %
BOOTSTRAP = dict(bs.BOOTSTRAP)                             # 5000 Durchlaeufe, Bloecke von 12 Monaten, Startwert 0
ALPHA = 0.05
ABSCHNITTE = (("2006 bis 2009", 2006, 2009), ("2010 bis 2019", 2010, 2019), ("2020 bis 2026", 2020, 2026))
NAMEN = {"trend": "Trendfilter allein", "halten": "Alle zwölf halten", "verduennt": "Verdünntes Halten"}
URTEILE = {"bestaetigt": "bestätigt", "offen": "offen", "nicht_bestaetigt": "nicht bestätigt"}


# ---------------------------------------------------------------------------
# Daten
# ---------------------------------------------------------------------------
def bis_fensterende(tab):
    """Alles nach dem festgelegten letzten Monat weg (ein spaeterer Abruf aendert das Fenster nicht)."""
    return tab.loc[tab.index <= pd.Period(FENSTER_BIS, freq="M")]


def daten_echt(ordner=None) -> tuple[dict[str, pd.DataFrame], dict]:
    """Der neueste Abruf im Archiv, MIT den Monaten ab 2006 (das ist hier das Messfenster)."""
    roh, herkunft = bs.daten_echt(ordner, holdout=True)
    return {n: bis_fensterende(t) for n, t in roh.items()}, herkunft


def daten_kuenstlich(saat: int = 13, vorteil: float = 0.0) -> dict[str, pd.DataFrame]:
    return {n: bis_fensterende(t) for n, t in bs.daten_kuenstlich(saat=saat, vorteil=vorteil, bis=FENSTER_BIS).items()}


def pruefen(roh: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.Series]:
    """Die Abbruchregeln der Branchen-Studie, hier bis zum Ende des Messfensters."""
    return bs.pruefen(roh, bis=FENSTER_BIS)


# ---------------------------------------------------------------------------
# Rechnung
# ---------------------------------------------------------------------------
def _ueber(sim: pd.DataFrame):
    return (sim["netto"] - sim["rf"]).to_numpy()


def verduenntes_halten(renditen: pd.DataFrame, anteil: float) -> pd.DataFrame:
    """Zielanteile des zweiten Vergleichs: jeden Monat derselbe feste Anteil, gleich verteilt, der Rest im Zins."""
    return bs.zielgewichte(renditen, "halten") * anteil


def je_abschnitt(a: pd.DataFrame, b: pd.DataFrame) -> list[dict]:
    zeilen = []
    for name, von, bis in ABSCHNITTE:
        maske = (a.index.year >= von) & (a.index.year <= bis)
        if maske.any():
            zeilen.append({"abschnitt": name, "monate": int(maske.sum()),
                           "sharpe_unterschied": bs.sharpe(_ueber(a[maske])) - bs.sharpe(_ueber(b[maske]))})
    return zeilen


def urteil(unterschied: float, bedingungen: dict) -> dict:
    """Drei Urteile, vorab festgelegt."""
    if not unterschied > 0:
        art = "nicht_bestaetigt"
    elif all(bedingungen.values()):
        art = "bestaetigt"
    else:
        art = "offen"
    return {"art": art, "bestanden": art == "bestaetigt", "text": URTEILE[art]}


def rechnen(renditen: pd.DataFrame, rf: pd.Series, von: str = FENSTER_VON, bis: str = FENSTER_BIS) -> dict:
    def lauf(gewichte, satz=KOSTEN_JE_SEITE):
        return bs.simuliere(renditen, rf, gewichte, satz, von, bis)
    g_trend, g_halten = bs.zielgewichte(renditen, "trend"), bs.zielgewichte(renditen, "halten")
    sims = {"trend": lauf(g_trend), "halten": lauf(g_halten)}
    anteil = float(sims["trend"]["anteil"].mean())                      # so viel war die Regel im Mittel investiert
    sims["verduennt"] = lauf(verduenntes_halten(renditen, anteil))
    haupt = bs.vorteil(sims["trend"], sims["halten"], **BOOTSTRAP)
    diff_doppelt = bs.sharpe(_ueber(lauf(g_trend, 2 * KOSTEN_JE_SEITE))) - \
        bs.sharpe(_ueber(lauf(g_halten, 2 * KOSTEN_JE_SEITE)))
    kz = {m: bs.kennzahlen(s) for m, s in sims.items()}
    bedingungen = {"1_unterschied_belegt": bool(haupt["unterschied"] > 0 and haupt["p"] < ALPHA),
                   "2_doppelte_kosten": bool(diff_doppelt > 0),
                   # Rueckgaenge sind negative Zahlen: kleiner Rueckgang heisst naeher an null
                   "3_rueckgang_kleiner_als_verduennt": bool(kz["trend"]["rueckgang"] > kz["verduennt"]["rueckgang"])}
    return {"fenster": {"von": str(sims["halten"].index[0]), "bis": str(sims["halten"].index[-1]),
                        "monate": int(len(sims["halten"]))},
            "haupt": haupt, "doppelte_kosten": float(diff_doppelt), "anteil_verduennt": anteil,
            "bedingungen": bedingungen, "urteil": urteil(haupt["unterschied"], bedingungen), "kennzahlen": kz,
            "abschnitte": je_abschnitt(sims["trend"], sims["halten"]),
            "kurven": {m: (1.0 + s["netto"]).cumprod() for m, s in sims.items()}}


# ---------------------------------------------------------------------------
# Laufzettel und Bericht
# ---------------------------------------------------------------------------
def code_studie() -> str:
    """Fingerabdruck dieser Datei UND von branchen_studie.py (von dort kommen Regel, Simulation und Bootstrap)."""
    h = hashlib.sha256()
    for datei in (Path(__file__), Path(bs.__file__)):
        h.update(datei.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def fruehere_laeufe(datei: Path) -> list[dict]:
    treffer = []
    for kennung, lauf in laufzettel.lese(datei).items():
        s, e = lauf["start"], lauf["ende"]
        if s.get("studie") == STUDIE and not s.get("kuenstlich") and e:
            treffer.append({"kennung": kennung, "start": s, "ende": e})
    return treffer


def bericht_text(e: dict) -> str:
    h, f, b, k = e["haupt"], e["fenster"], e["bedingungen"], e["kennzahlen"]
    ja = lambda x: "erfüllt" if x else "NICHT erfüllt"                              # noqa: E731
    z = [f"# {STUDIE}", ""]
    if e.get("kuenstlich"):
        z += ["**KÜNSTLICHE DATEN. Das ist kein Ergebnis, nur ein Probelauf.**", ""]
    z += [f"- Lauf: {e['lauf_id']}", f"- Messfenster: {f['von']} bis {f['bis']}, {f['monate']} Monate",
          f"- Zählt dieser Lauf: {e['zaehlt']}", "",
          "## Urteil", "", f"**{e['urteil']['text']}.**", "",
          "Mögliche Urteile: bestätigt (alle drei Bedingungen erfüllt), offen (Unterschied über null, aber nicht "
          "alle Bedingungen erfüllt), nicht bestätigt (Unterschied null oder negativ).", "",
          "## Hauptzahl", "",
          f"Sharpe-Unterschied nach Kosten: **{zahl(h['unterschied'], 2, True)}** "
          f"(Trendfilter {zahl(h['sharpe_a'])}, Halten {zahl(h['sharpe_b'])}), p = {pwert(h['p'])}.", "",
          "## Die drei Bedingungen", "",
          f"1. Unterschied größer als null und p unter {zahl(ALPHA)}: **{ja(b['1_unterschied_belegt'])}**",
          f"2. Mit doppelten Kosten bleibt der Unterschied über null "
          f"({zahl(e['doppelte_kosten'], 2, True)}): **{ja(b['2_doppelte_kosten'])}**",
          f"3. Größter Rückgang kleiner als beim verdünnten Halten "
          f"({zahl(k['trend']['rueckgang'], 1, False, True)} gegen {zahl(k['verduennt']['rueckgang'], 1, False, True)}): "
          f"**{ja(b['3_rueckgang_kleiner_als_verduennt'])}**", "",
          f"Verdünntes Halten heißt: dauerhaft {zahl(e['anteil_verduennt'], 0, False, True)} in allen zwölf Branchen, "
          "der Rest im Zins. Das ist der Anteil, zu dem der Trendfilter im Mittel investiert war.", "",
          "## Kennzahlen (Nebenzahlen, entscheiden nichts)", "",
          "| | Ertrag pro Jahr | Schwankung | Sharpe | Größter Rückgang | Kosten pro Jahr | In Branchen |",
          "|---|---|---|---|---|---|---|"]
    for m, w in k.items():
        z.append(f"| {NAMEN[m]} | {zahl(w['ertrag_jahr'], 2, True, True)} | {zahl(w['schwankung_jahr'], 2, False, True)} "
                 f"| {zahl(w['sharpe'])} | {zahl(w['rueckgang'], 1, False, True)} "
                 f"| {zahl(w['kosten_jahr'], 2, False, True)} | {zahl(w['anteil'], 0, False, True)} |")
    z += ["", "## Je Zeitabschnitt (gegen Halten)", "", "| Abschnitt | Monate | Sharpe-Unterschied |", "|---|---|---|"]
    z += [f"| {r['abschnitt']} | {r['monate']} | {zahl(r['sharpe_unterschied'], 2, True)} |" for r in e["abschnitte"]]
    z += ["", "## Woher die Daten kommen", ""]
    for name, hk in (e.get("herkunft") or {}).items():
        z.append(f"- {name}: Abruf {hk['abruf_utc']}, SHA-256 {hk['sha256'][:16]}…, {hk['adresse']}")
    if not e.get("herkunft"):
        z.append("- künstlich erzeugt")
    z += ["", f"Code der Studie: {e['code_studie']}. Datenstand: {e['datenstand']}.",
          "Dieser Lauf hat den Holdout der Branchen-Studie (ab Januar 2006) geöffnet. Er ist damit verbraucht.", ""]
    return "\n".join(z)


def _ablegen(e: dict, ausgabe: Path, name: str, hinweis: str) -> None:
    ausgabe.mkdir(parents=True, exist_ok=True)
    e["datei"] = str(ausgabe / f"{name}.md")
    zahlen = {x: w for x, w in e.items() if x != "kurven"}
    (ausgabe / f"{name}.json").write_text(json.dumps(bs._json(zahlen), ensure_ascii=False, indent=1),
                                          encoding="utf-8")
    # bs.chart kennt nur seine eigenen Linien. Hier bekommen drei davon fuer das Bild andere Namen.
    plaetze = {"kombination": "trend", "halten": "halten", "momentum": "verduennt"}
    alt = bs.NAMEN
    bs.NAMEN = {platz: NAMEN[m] for platz, m in plaetze.items()}
    try:
        bs.chart({platz: e["kurven"][m] for platz, m in plaetze.items()}, ausgabe / f"{name}.png",
                 "Trendfilter allein und Halten nach Kosten", hinweis)
    finally:
        bs.NAMEN = alt
    (ausgabe / f"{name}.md").write_text(bericht_text(e), encoding="utf-8")


def main(argv=None, datei: Path | None = None, ordner=None, tresor: Path | None = None) -> int:
    ap = argparse.ArgumentParser(description=f"{STUDIE} (HYPOTHESEN.md)")
    ap.add_argument("--demo", action="store_true", help="künstliche Daten (zeigt nur, dass alles läuft)")
    ap.add_argument("--ausgabe", default=str(ERGEBNISSE))
    a = ap.parse_args(argv)
    ausgabe = Path(a.ausgabe)
    try:
        roh, herkunft = (daten_kuenstlich(vorteil=1.2), None) if a.demo else daten_echt(ordner)
        renditen, rf = pruefen(roh)
    except StudienAbbruch as fehler:
        print(fehler)
        print("Nichts gerechnet, kein Laufzettel, kein Versuch.")
        return 2
    datei = datei or (LAUFZETTEL_DEMO if a.demo else LAUFZETTEL)
    vorher = [] if a.demo else fruehere_laeufe(datei)
    zaehlt = "nein, künstliche Daten" if a.demo else (
        "ja, das ist der erste vollständige Lauf" if not vorher else
        f"nein, entscheidend bleibt der erste Lauf {vorher[0]['kennung']} (dieser ist Lauf Nr. {len(vorher) + 1})")
    felder = {"studie": STUDIE, "lauf_art": "holdout_neue_frage", "kuenstlich": bool(a.demo),
              "fenster": [FENSTER_VON, FENSTER_BIS], "datenstand": bs.datenstand(roh), "herkunft": herkunft or {},
              "code_studie": code_studie(), "kosten": KOSTEN_JE_SEITE, "bootstrap": BOOTSTRAP}
    daten = laufzettel.einfrieren(bs._fuer_zettel(roh), None if a.demo else (tresor or ARCHIV))
    zettel = laufzettel.neu(datei, vorsatz="S", **felder, regeln={STUDIE: {"daten": daten}})
    if zettel.nicht_geschrieben and not a.demo:
        print(f"Der Laufzettel ließ sich nicht schreiben ({zettel.nicht_geschrieben[0]}). Ohne ihn lässt sich nicht "
              "festhalten, welcher Lauf zuerst kam. Nichts gerechnet, kein Versuch.")
        return 2
    e = rechnen(renditen, rf)
    e.update({"lauf_id": zettel.lauf_id, "lauf_art": felder["lauf_art"], "kuenstlich": bool(a.demo),
              "herkunft": herkunft, "zaehlt": zaehlt, "code_studie": felder["code_studie"],
              "datenstand": felder["datenstand"]})
    _ablegen(e, ausgabe, "trend_demo" if a.demo else f"trend_{zettel.lauf_id}",
             "KÜNSTLICHE DATEN, kein Ergebnis." if a.demo else f"Lauf {zettel.lauf_id}. Branchen ab Januar 2006.")
    zettel.schreibe(laufzettel.ENDE, urteil=e["urteil"], haupt=e["haupt"], bedingungen=e["bedingungen"],
                    bericht=e["datei"])
    h = e["haupt"]
    print(f"\n{STUDIE}" + ("  (KÜNSTLICHE DATEN)" if a.demo else ""))
    print(f"Hauptzahl: Sharpe-Unterschied {zahl(h['unterschied'], 2, True)}, p {pwert(h['p'])}")
    for name, wert in e["bedingungen"].items():
        print(f"  Bedingung {name}: {'erfüllt' if wert else 'NICHT erfüllt'}")
    print(f"Urteil: {e['urteil']['text']}")
    print(f"Zählt dieser Lauf: {zaehlt}")
    print(f"Bericht: {e['datei']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
