"""
85  Source-Grounded Research AI - jede Aussage mit Primaerquelle
=============================================================

Ein Sprachmodell formuliert ueberzeugend - auch wenn es sich irrt. Hier gilt:
Eine Aussage zaehlt nur, wenn sie mit einem WOERTLICHEN Zitat aus einem gespeicherten
Dokument belegt ist, und das Dokument zum Stichtag schon existierte.

  QuellenArchiv     speichert Dokumente unveraenderlich (Pruefsumme), mit Veroeffentlichungs-
                    zeit und Art (primaer = Notenbank, Behoerde, Unternehmen selbst;
                    sekundaer = Presse, Blogs). Liegt im Ordner quellen_archiv/ (nicht im Repo).
  suche()           findet passende Absaetze (BM25, reines Python, keine Cloud noetig)
  pruefe()          prueft jede Behauptung: Zitat woertlich vorhanden? Dokument unveraendert?
                    Dokument vor dem Stichtag veroeffentlicht? Primaer- oder nur Sekundaerquelle?
  ClaudeRecherche   beantwortet eine Frage NUR aus gefundenen Absaetzen; jede Aussage muss
                    Belege liefern. Danach laeuft pruefe() - unbelegte Saetze werden entfernt
                    und im Bericht genannt.

Fuer Backtests wichtig: stichtag = Handelstag. Dann kann die Recherche keine Dokumente
benutzen, die es damals noch nicht gab.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from modelle import llm

ARTEN = ("primaer", "sekundaer")


@dataclass
class Dokument:
    id: str
    titel: str
    text: str
    art: str
    veroeffentlicht: pd.Timestamp
    url: str = ""
    herausgeber: str = ""
    pruefsumme: str = ""

    def absaetze(self) -> list[str]:
        teile = [a.strip() for a in re.split(r"\n\s*\n", self.text) if a.strip()]
        return teile or [self.text]


def _summe(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _zeit(t) -> pd.Timestamp:
    t = pd.Timestamp(t)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


class QuellenArchiv:
    """Ein Ordner mit einer JSON-Datei je Dokument. Gleicher Text = gleiche ID (keine Dubletten)."""

    def __init__(self, ordner: str | Path = "quellen_archiv"):
        self.ordner = Path(ordner)
        self.ordner.mkdir(parents=True, exist_ok=True)

    def speichern(self, text: str, titel: str, art: str, veroeffentlicht, url: str = "",
                  herausgeber: str = "") -> str:
        if art not in ARTEN:
            raise ValueError(f"art muss eins von {ARTEN} sein")
        summe = _summe(text)
        doc_id = "D" + summe[:12]
        datei = self.ordner / f"{doc_id}.json"
        if not datei.exists():
            datei.write_text(json.dumps({"id": doc_id, "titel": titel, "text": text, "art": art,
                                         "veroeffentlicht": _zeit(veroeffentlicht).isoformat(),
                                         "url": url, "herausgeber": herausgeber, "pruefsumme": summe},
                                        ensure_ascii=False, indent=1), encoding="utf-8")
        return doc_id

    def laden(self, doc_id: str) -> Dokument | None:
        datei = self.ordner / f"{doc_id}.json"
        if not datei.exists():
            return None
        d = json.loads(datei.read_text(encoding="utf-8"))
        d["veroeffentlicht"] = _zeit(d["veroeffentlicht"])
        return Dokument(**d)

    def alle(self, stichtag=None) -> list[Dokument]:
        docs = [self.laden(p.stem) for p in sorted(self.ordner.glob("D*.json"))]
        if stichtag is not None:
            grenze = _zeit(stichtag)
            docs = [d for d in docs if d.veroeffentlicht <= grenze]
        return docs

    def unveraendert(self, doc: Dokument) -> bool:
        return _summe(doc.text) == doc.pruefsumme


# ===========================================================================
# Suche: BM25 ueber Absaetze
# ===========================================================================
_WORT = re.compile(r"[a-zA-ZäöüÄÖÜß0-9]+")


def _woerter(text: str) -> list[str]:
    return [w.lower() for w in _WORT.findall(text) if len(w) > 1]


@dataclass
class Fundstelle:
    doc_id: str
    absatz: int
    text: str
    punkte: float
    art: str
    veroeffentlicht: pd.Timestamp


def suche(archiv: QuellenArchiv, frage: str, k: int = 8, stichtag=None, k1: float = 1.5,
          b: float = 0.75) -> list[Fundstelle]:
    """Die k passendsten Absaetze (BM25). Nur Dokumente bis zum Stichtag."""
    eintraege = [(d, i, a) for d in archiv.alle(stichtag) for i, a in enumerate(d.absaetze())]
    if not eintraege:
        return []
    tokens = [_woerter(a) for _, _, a in eintraege]
    n = len(tokens)
    avg = sum(len(t) for t in tokens) / n
    df = Counter(w for t in tokens for w in set(t))
    q = _woerter(frage)
    erg = []
    for (d, i, a), t in zip(eintraege, tokens):
        tf = Counter(t)
        s = 0.0
        for w in q:
            if w not in tf:
                continue
            idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
            s += idf * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(t) / avg))
        if s > 0:
            erg.append(Fundstelle(d.id, i, a, s, d.art, d.veroeffentlicht))
    return sorted(erg, key=lambda f: -f.punkte)[:k]


# ===========================================================================
# Pruefung von Behauptungen
# ===========================================================================
@dataclass
class Beleg:
    doc_id: str
    zitat: str


@dataclass
class Behauptung:
    satz: str
    belege: list[Beleg] = field(default_factory=list)


def pruefe(behauptungen: list[Behauptung], archiv: QuellenArchiv, stichtag=None,
           primaer_noetig: bool = False) -> pd.DataFrame:
    """Status je Behauptung:
      belegt              mind. ein gueltiger Beleg aus einer Primaerquelle
      nur sekundaer       gueltig belegt, aber nur durch Presse o. ae.
      unbelegt            keine Belege angegeben
      ungueltig           alle Belege scheitern (Grund in 'probleme')
    Mit primaer_noetig zaehlt 'nur sekundaer' als nicht belegt (Spalte 'ok')."""
    grenze = _zeit(stichtag) if stichtag is not None else None
    zeilen = []
    for b in behauptungen:
        gueltig, probleme = [], []
        for beleg in b.belege:
            doc = archiv.laden(beleg.doc_id)
            if doc is None:
                probleme.append(f"{beleg.doc_id}: Dokument unbekannt")
            elif not archiv.unveraendert(doc):
                probleme.append(f"{beleg.doc_id}: Dokument wurde veraendert (Pruefsumme)")
            elif grenze is not None and doc.veroeffentlicht > grenze:
                probleme.append(f"{beleg.doc_id}: erst {doc.veroeffentlicht.date()} veroeffentlicht (nach Stichtag)")
            elif not llm.zitat_vorhanden(beleg.zitat, doc.text):
                probleme.append(f"{beleg.doc_id}: Zitat steht nicht woertlich im Dokument")
            else:
                gueltig.append(doc)
        if not b.belege:
            status = "unbelegt"
        elif not gueltig:
            status = "ungueltig"
        elif any(d.art == "primaer" for d in gueltig):
            status = "belegt"
        else:
            status = "nur sekundaer"
        ok = status == "belegt" or (status == "nur sekundaer" and not primaer_noetig)
        zeilen.append({"satz": b.satz, "status": status, "ok": ok, "gueltige_belege": len(gueltig),
                       "quellen": ", ".join(sorted({d.id for d in gueltig})), "probleme": "; ".join(probleme)})
    return pd.DataFrame(zeilen, columns=["satz", "status", "ok", "gueltige_belege", "quellen", "probleme"])


# ===========================================================================
# Recherche mit Claude
# ===========================================================================
SCHEMA = {
    "type": "object",
    "properties": {
        "aussagen": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "satz": {"type": "string"},
                "belege": {"type": "array", "items": {
                    "type": "object",
                    "properties": {"doc_id": {"type": "string"}, "zitat": {"type": "string"}},
                    "required": ["doc_id", "zitat"], "additionalProperties": False}},
            },
            "required": ["satz", "belege"], "additionalProperties": False}},
        "offen": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["aussagen", "offen"],
    "additionalProperties": False,
}

SYSTEM = (
    "Du beantwortest Fragen ausschliesslich aus den mitgelieferten Auszuegen. Jede Aussage ist ein "
    "einzelner Satz und braucht mindestens einen Beleg: die doc_id des Auszugs und ein woertliches, "
    "zusammenhaengendes Zitat daraus (mindestens ein halber Satz). Benutze kein Hintergrundwissen. "
    "Was die Auszuege nicht beantworten, gehoert in 'offen' statt in eine Aussage. Primaerquellen "
    "(art=primaer) sind Sekundaerquellen vorzuziehen."
)


@dataclass
class RechercheErgebnis:
    frage: str
    aussagen: pd.DataFrame          # alle Aussagen mit Pruefstatus
    offen: list[str]
    fundstellen: list[Fundstelle]

    @property
    def belegte(self) -> list[str]:
        return list(self.aussagen.loc[self.aussagen["ok"], "satz"])

    def text(self) -> str:
        z = [f"Frage: {self.frage}", ""]
        for _, a in self.aussagen.iterrows():
            marke = "OK " if a["ok"] else "XX "
            z.append(f"{marke}{a['satz']}  [{a['status']}; {a['quellen'] or a['probleme']}]")
        if self.offen:
            z += ["", "Nicht aus den Quellen beantwortbar:"] + [f"  - {o}" for o in self.offen]
        return "\n".join(z)


class ClaudeRecherche:
    def __init__(self, archiv: QuellenArchiv, client=None, modell: str = llm.MODELL, effort: str = "medium",
                 cache=llm.CACHE_ORDNER):
        self.archiv = archiv
        self.client = client
        self.modell = modell
        self.effort = effort
        self.cache = cache

    def frage(self, frage: str, stichtag=None, k: int = 8, primaer_noetig: bool = False) -> RechercheErgebnis:
        funde = suche(self.archiv, frage, k, stichtag)
        if not funde:
            return RechercheErgebnis(frage, pruefe([], self.archiv), ["Keine passenden Dokumente im Archiv"], [])
        if self.client is None:
            self.client = llm.client_aus_umgebung()
        auszuege = "\n\n".join(f'<auszug doc_id="{f.doc_id}" art="{f.art}" '
                               f'veroeffentlicht="{f.veroeffentlicht.date()}">\n{f.text}\n</auszug>' for f in funde)
        daten = llm.json_anfrage(self.client, SYSTEM, f"{auszuege}\n\nFrage: {frage}", SCHEMA, self.modell,
                                 self.effort, cache=self.cache)
        erlaubt = {f.doc_id for f in funde}
        behauptungen = []
        for a in daten.get("aussagen", []):
            belege = [Beleg(b["doc_id"], b["zitat"]) for b in a.get("belege", [])]
            # Belege auf Dokumente ausserhalb der Auszuege gelten nicht (das Modell hat sie nie gesehen)
            belege = [b if b.doc_id in erlaubt else Beleg("UNBEKANNT:" + b.doc_id, b.zitat) for b in belege]
            behauptungen.append(Behauptung(a["satz"], belege))
        return RechercheErgebnis(frage, pruefe(behauptungen, self.archiv, stichtag, primaer_noetig),
                                 list(daten.get("offen", [])), funde)
