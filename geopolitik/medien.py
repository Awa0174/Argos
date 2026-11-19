"""
59  Narrative Bias Comparison
=============================

Vergleicht, wie politisch unterschiedlich ausgerichtete Medien ueber DASSELBE Ereignis berichten,
und trennt berichtete Fakten von Deutungen.

Eingabe (CSV oder DataFrame, siehe beispieldaten/artikel.csv):
  ereignis, quelle, ausrichtung, text   (optional: zeitpunkt, titel)
  'ausrichtung' legst DU fest (z. B. links / mitte / rechts, oder staatsnah / unabhaengig).
  Eine Einordnung findest du z. B. bei AllSides oder Ad Fontes Media; sie ist selbst umstritten.

Was gerechnet wird:
  satz_typ()          ordnet jeden Satz ein: fakt / deutung / gemischt / sonstig
  quellen_profil()    je Quelle: Anteil Fakten- und Deutungssaetze, Wertungen je 100 Woerter, Tonfall
  vergleich()         je Ereignis: welche Zahlen (Faktenanker) berichten ALLE Lager, welche nur eines?
                      Wie weit liegt der Tonfall der Lager auseinander (Deutungsspanne)?

Regeln der Einordnung (bewusst einfach und nachpruefbar):
  Fakt-Signal:    Zahl, Datum, woertliches Zitat oder Quellenangabe ("laut", "sagte", "according to")
  Deutungs-Signal: wertende oder spekulierende Woerter ("offenbar", "dramatisch", "likely", "reckless")
  Woerter INNERHALB eines Zitats zaehlen nicht als Deutung des Mediums - dass jemand etwas sagt, ist ein Fakt.

Ehrlich: Das ist eine Woerterliste, kein Sprachverstaendnis. Ironie, Auswahl der Themen
(worueber NICHT berichtet wird) und Bildsprache erkennt sie nicht. Fuer Handelsentscheidungen
ist sie ein Hilfsmittel zum Lesen, kein Signal.
"""
from __future__ import annotations

import re

import pandas as pd

ZITAT = re.compile(r"[\"„“”«»‚‘’](.+?)[\"“”«»‘’]")
ZAHL = re.compile(r"(?<![\w.])(\d{1,3}(?:[.,]\d{3})+(?![\d])|\d+(?:[.,]\d+)?)\s*"
                  r"(%|prozent|percent|pct|mrd\.?|milliarden|billion|mio\.?|millionen|million|"
                  r"dollar|usd|euro|eur|barrel|tonnen|tons)?", re.IGNORECASE)
QUELLENANGABE = re.compile(
    r"\b(laut|zufolge|sagte|sagt|erkl[äa]rte|teilte .{0,20}mit|mitteilung|best[äa]tigte|ver[öo]ffentlichte|"
    r"according to|said|says|told|announced|confirmed|stated|published|statement)\b", re.IGNORECASE)
DEUTUNG = re.compile(
    r"\b(offenbar|offensichtlich|vermutlich|angeblich|wohl|k[öo]nnte|d[üu]rfte|scheint|sogenannte[nmrs]?|"
    r"dramatisch\w*|katastrophal\w*|skandal\w*|historisch\w*|chaos|chaotisch\w*|massiv\w*|brutal\w*|"
    r"r[üu]cksichtslos\w*|naiv\w*|fatal\w*|endlich|leider|zum gl[üu]ck|gef[äa]hrlich\w*|verheerend\w*|"
    r"beispiellos\w*|absurd\w*|peinlich\w*|mutig\w*|klug\w*|verantwortungslos\w*|"
    r"apparently|likely|could|might|seems?|so-called|clearly|obviously|dramatic\w*|disastrous|"
    r"catastrophic|historic|chaos|chaotic|massive|brutal|reckless|naive|fatal|finally|unfortunately|"
    r"dangerous|devastating|unprecedented|absurd|embarrassing|bold|wise|irresponsible|shocking|outrageous)\b",
    re.IGNORECASE)
POSITIV = re.compile(
    r"\b(erfolg\w*|gewinn\w*|st[äa]rk\w*|einigung|entspann\w*|wachstum|aufschwung|chance\w*|fortschritt\w*|"
    r"stabil\w*|sch[üu]tz\w*|mutig\w*|klug\w*|st[äa]rk\w*|sicher\w*|success\w*|gain\w*|strong\w*|agreement|"
    r"relief|growth|recovery|opportunit\w*|progress|stable|protect\w*|bold|wise|boost\w*)\b",
    re.IGNORECASE)
NEGATIV = re.compile(
    r"\b(krise\w*|verlust\w*|schw[äa]ch\w*|eskal\w*|angst|[äa]ngste|einbruch|absturz|gefahr\w*|"
    r"bedroh\w*|schaden|sch[äa]den|chaos|crisis|loss\w*|weak\w*|escalat\w*|fear\w*|slump|crash\w*|danger\w*|"
    r"threat\w*|damage\w*|chaos|turmoil|gef[äa]hr\w*|verheerend\w*|r[üu]cksichtslos\w*|katastroph\w*|"
    r"desaster\w*|schock\w*|ausbrems\w*|bremst|disastrous|devastat\w*|reckless|harm\w*|hurt\w*|shock\w*)\b",
    re.IGNORECASE)

EINHEIT_NORMAL = {"prozent": "%", "percent": "%", "pct": "%", "mrd.": "mrd", "mrd": "mrd", "milliarden": "mrd",
                  "billion": "mrd", "mio.": "mio", "mio": "mio", "millionen": "mio", "million": "mio",
                  "dollar": "usd", "usd": "usd", "euro": "eur", "eur": "eur", "barrel": "barrel",
                  "tonnen": "t", "tons": "t"}


def saetze(text: str) -> list[str]:
    """Teilt einen Text in Saetze (Punkt/Ausrufe-/Fragezeichen, danach Leerzeichen und Grossbuchstabe
    oder Anfuehrungszeichen). Zahlen wie '2.5' oder Abkuerzungen mit Kleinbuchstaben danach bleiben ganz."""
    teile = re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ\"„“])", str(text).strip())
    return [t.strip() for t in teile if t.strip()]


def _ohne_zitate(satz: str) -> str:
    return ZITAT.sub(" ", satz)


def satz_typ(satz: str) -> dict:
    """Einordnung eines Satzes mit den gefundenen Signalen."""
    ohne = _ohne_zitate(satz)
    fakt = []
    if ZITAT.search(satz):
        fakt.append("zitat")
    if QUELLENANGABE.search(satz):
        fakt.append("quellenangabe")
    if any(m.group(1) for m in ZAHL.finditer(ohne)):
        fakt.append("zahl")
    deutung = [m.group(0).lower() for m in DEUTUNG.finditer(ohne)]
    if fakt and deutung:
        typ = "gemischt"
    elif deutung:
        typ = "deutung"
    elif fakt:
        typ = "fakt"
    else:
        typ = "sonstig"
    return {"typ": typ, "fakt_signale": fakt, "deutung_woerter": deutung}


def tonfall(text: str) -> float:
    """-1 (nur negative Woerter) bis +1 (nur positive). 0 = ausgeglichen oder keine. Ohne Zitate."""
    t = _ohne_zitate(text)
    pos, neg = len(POSITIV.findall(t)), len(NEGATIV.findall(t))
    return 0.0 if pos + neg == 0 else (pos - neg) / (pos + neg)


def faktenanker(text: str) -> set[str]:
    """Zahlen mit Einheit, vereinheitlicht ('25 Prozent' = '25 percent' = '25%'). Jahreszahlen
    ohne Einheit werden mitgenommen, weil auch sie pruefbar sind."""
    anker = set()
    for m in ZAHL.finditer(str(text)):
        zahl, einheit = m.group(1), (m.group(2) or "").lower()
        if not zahl:
            continue
        z = zahl.replace(" ", "")
        if re.fullmatch(r"\d{1,3}([.,]\d{3})+", z):          # Tausenderpunkte: 1.000 / 1,000
            z = re.sub(r"[.,]", "", z)
        z = z.replace(",", ".")
        try:
            wert = float(z)
        except ValueError:
            continue
        z = f"{wert:g}"
        einheit = EINHEIT_NORMAL.get(einheit, einheit)
        if not einheit and not (1900 <= wert <= 2100):       # nackte Zahlen ausser Jahren sind zu unklar
            continue
        anker.add(f"{z}{einheit}")
    return anker


def lade_artikel(pfad_oder_tabelle) -> pd.DataFrame:
    t = (pfad_oder_tabelle.copy() if isinstance(pfad_oder_tabelle, pd.DataFrame)
         else pd.read_csv(pfad_oder_tabelle, dtype=str, keep_default_na=False, comment="#"))
    fehlend = {"ereignis", "quelle", "ausrichtung", "text"} - set(t.columns)
    if fehlend:
        raise ValueError(f"Artikel: Spalten fehlen: {', '.join(sorted(fehlend))}")
    return t


def satz_tabelle(artikel: pd.DataFrame) -> pd.DataFrame:
    zeilen = []
    for i, a in enumerate(artikel.to_dict("records")):
        for s in saetze(a["text"]):
            info = satz_typ(s)
            zeilen.append({"artikel": i, "ereignis": a["ereignis"], "quelle": a["quelle"],
                           "ausrichtung": a["ausrichtung"], "satz": s, "typ": info["typ"],
                           "fakt_signale": ",".join(info["fakt_signale"]),
                           "deutung_woerter": ",".join(info["deutung_woerter"]),
                           "woerter": len(s.split())})
    return pd.DataFrame(zeilen)


def quellen_profil(artikel: pd.DataFrame) -> pd.DataFrame:
    """Je Quelle: saetze, faktenanteil, deutungsanteil (inkl. gemischt), wertungen_je_100_woerter, tonfall."""
    st = satz_tabelle(artikel)
    if st.empty:
        return pd.DataFrame()
    st["ist_fakt"] = st["typ"] == "fakt"
    st["hat_deutung"] = st["typ"].isin(["deutung", "gemischt"])
    st["wertungen"] = st["deutung_woerter"].map(lambda s: len([w for w in s.split(",") if w]))
    p = st.groupby(["quelle", "ausrichtung"]).agg(saetze=("satz", "size"), faktenanteil=("ist_fakt", "mean"),
                                                  deutungsanteil=("hat_deutung", "mean"),
                                                  wertungen=("wertungen", "sum"), woerter=("woerter", "sum"))
    p["wertungen_je_100_woerter"] = 100 * p["wertungen"] / p["woerter"]
    ton = artikel.groupby("quelle")["text"].apply(lambda texte: tonfall(" ".join(texte)))
    p = p.reset_index()
    p["tonfall"] = p["quelle"].map(ton)
    return p.drop(columns=["wertungen", "woerter"]).sort_values("deutungsanteil", ignore_index=True)


def vergleich(artikel: pd.DataFrame, ereignis: str | None = None) -> dict:
    """Je Ereignis (oder nur eines):
      'anker'    Tabelle: anker, lager (welche Ausrichtungen nennen ihn), anzahl_lager, einordnung
                 einordnung = 'alle Lager' (Kernfakt) / 'mehrere Lager' / 'nur <lager>'
      'ton'      Tonfall je Ausrichtung
      'spanne'   groesster Tonfall-Unterschied zwischen zwei Lagern (0 bis 2)
    Ein Fakt, den nur ein Lager berichtet, ist nicht falsch - aber pruefen (Idee 46, Primaerquelle)."""
    a = artikel if ereignis is None else artikel[artikel["ereignis"] == ereignis]
    lager = sorted(a["ausrichtung"].unique())
    funde: dict[str, set] = {}
    for z in a.to_dict("records"):
        for anker in faktenanker(z["text"]):
            funde.setdefault(anker, set()).add(z["ausrichtung"])
    zeilen = []
    for anker, wer in funde.items():
        if len(wer) == len(lager):
            einordnung = "alle Lager"
        elif len(wer) == 1:
            einordnung = f"nur {next(iter(wer))}"
        else:
            einordnung = "mehrere Lager"
        zeilen.append({"anker": anker, "lager": ";".join(sorted(wer)), "anzahl_lager": len(wer),
                       "einordnung": einordnung})
    anker_t = pd.DataFrame(zeilen, columns=["anker", "lager", "anzahl_lager", "einordnung"])
    anker_t = anker_t.sort_values(["anzahl_lager", "anker"], ascending=[False, True], ignore_index=True)
    ton = a.groupby("ausrichtung")["text"].apply(lambda texte: tonfall(" ".join(texte)))
    return {"anker": anker_t, "ton": ton, "spanne": float(ton.max() - ton.min()) if len(ton) > 1 else 0.0,
            "lager": lager}
