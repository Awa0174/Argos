"""
Mit der Primaerquelle abgleichen (Kategorie E, Idee 46: Primary Source Verification)
====================================================================================

Eine Zeitung schreibt "Fed erhoeht um 0,5 Prozentpunkte" - die Fed selbst hat 0,25 gesagt.
Solche Fehler (oder Geruechte, die nie bestaetigt werden) sind fuer ein Handelssystem gefaehrlich.
Dieses Modul prueft Meldungen gegen ORIGINALQUELLEN: Pressemitteilungen von Zentralbanken,
Behoerden, Regierungen und Boersen-Pflichtmeldungen.

1. PRIMAERQUELLEN: Verzeichnis amtlicher Domains (federalreserve.gov, ecb.europa.eu, sec.gov ...).
   Meldungen von dort sind selbst Primaerquellen. Diese Dokumente bekommst du ueber die RSS-Feeds
   in sammler.py (FREIE_FEEDS) oder als selbst abgelegte Texte.
2. pruefe_meldungen(): Fuer jede andere Meldung wird das passendste Primaerdokument gesucht
   (Wort-Ueberlappung, gleiches Zeitfenster). Dann werden die ZAHLEN verglichen:
     bestaetigt          passendes Dokument gefunden, Zahlen stimmen (oder Meldung hat keine)
     zahlen_abweichend   passendes Dokument gefunden, aber Zahlen der Meldung stehen dort nicht
                         -> von Hand pruefen! (Kann auch eine Umrechnung sein: "25 Basispunkte"
                         statt "0,25 Prozentpunkte". BASISPUNKTE werden darum mit umgerechnet.)
     unbestaetigt        kein passendes Primaerdokument (noch) - z. B. Geruecht oder Exklusivmeldung
     ist_primaerquelle   die Meldung stammt selbst von einer amtlichen Stelle

Zeit: nur_vergangenheit=True (Standard) nimmt nur Primaerdokumente, die zum Zeitpunkt der Meldung
schon verfuegbar waren - so darf das Ergebnis in Strategien. Mit False (Forschung) zaehlen auch
spaetere Bestaetigungen, z. B. "wurde das Geruecht innerhalb von 2 Tagen bestaetigt?".

Grenzen: Die Zuordnung ist wortbasiert und funktioniert am besten, wenn Meldung und Dokument
dieselbe Sprache haben. Unternehmensmeldungen bei der SEC (8-K) gehoeren zu Kategorie G.
"""
from __future__ import annotations

import re
from datetime import timedelta

import pandas as pd

from nachrichten.meldung import Meldung, verfuegbar_ab
from nachrichten.textwerkzeuge import normalisiere, woerter, zahlen

PRIMAERQUELLEN: dict[str, str] = {
    "federalreserve.gov": "US-Notenbank (Fed)", "ecb.europa.eu": "Europaeische Zentralbank",
    "bundesbank.de": "Deutsche Bundesbank", "bankofengland.co.uk": "Bank of England", "boj.or.jp": "Bank of Japan",
    "snb.ch": "Schweizerische Nationalbank", "sec.gov": "US-Boersenaufsicht (SEC)", "bls.gov": "US-Arbeitsmarktstatistik",
    "bea.gov": "US-Wirtschaftsstatistik", "treasury.gov": "US-Finanzministerium", "whitehouse.gov": "Weisses Haus",
    "ustr.gov": "US-Handelsbeauftragter", "commerce.gov": "US-Handelsministerium", "bis.doc.gov": "US-Exportkontrolle",
    "eia.gov": "US-Energiestatistik", "europa.eu": "Europaeische Union", "consilium.europa.eu": "Rat der EU",
    "destatis.de": "Statistisches Bundesamt", "bundesregierung.de": "Bundesregierung", "bafin.de": "BaFin",
    "opec.org": "OPEC", "imf.org": "Internationaler Waehrungsfonds", "worldbank.org": "Weltbank",
    "bis.org": "Bank fuer Internationalen Zahlungsausgleich", "un.org": "Vereinte Nationen",
}
BASISPUNKTE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:basispunkte?n?|basis points?|bp|bps|bpb)\b")
MIN_UEBERLAPPUNG = 0.3


def ist_primaerquelle(m: Meldung) -> bool:
    d = m.quelle.lower()
    return any(d == p or d.endswith("." + p) for p in PRIMAERQUELLEN)


def zahlen_mit_umrechnung(text: str, sprache: str = "en") -> set[float]:
    """Zahlen im Text plus Basispunkte als Prozentpunkte: '25 basis points' -> {25.0, 0.25}."""
    z = zahlen(text, sprache)
    for treffer in BASISPUNKTE.findall(normalisiere(text)):
        try:
            z.add(round(float(treffer.replace(",", ".")) / 100, 6))
        except ValueError:
            pass
    return z


def _bruchzahlen(text: str) -> set[float]:
    """'1/4 percentage point' -> 0.25 und '5-1/2 percent' -> 5.5 (die Fed schreibt Zinsen gern als Bruch)."""
    erg = set()
    rest = text or ""
    for ganz, a, b in re.findall(r"\b(\d+)-(\d)/(\d)\b", rest):     # '5-1/4' = 5,25
        if int(b):
            erg.add(round(int(ganz) + int(a) / int(b), 6))
    rest = re.sub(r"\b\d+-\d/\d\b", " ", rest)
    for a, b in re.findall(r"\b(\d)\s*/\s*(\d)\b", rest):
        if int(b):
            erg.add(round(int(a) / int(b), 6))
    return erg


def ueberlappung(meldung_woerter: set[str], dokument_woerter: set[str]) -> float:
    """Anteil der Woerter der Meldung, die im Dokument vorkommen (Meldungen sind kuerzer als
    Pressemitteilungen, darum nicht Jaccard)."""
    return len(meldung_woerter & dokument_woerter) / len(meldung_woerter) if meldung_woerter else 0.0


def pruefe_meldungen(meldungen: list[Meldung], primaer: list[Meldung] | None = None,
                     vorher: timedelta = timedelta(days=3), nachher: timedelta = timedelta(days=2),
                     nur_vergangenheit: bool = True, min_ueberlappung: float = MIN_UEBERLAPPUNG,
                     verzoegerung: timedelta = timedelta(0)) -> pd.DataFrame:
    """Prueft jede Meldung gegen die Primaerdokumente.
    primaer=None: die Primaerquellen werden aus 'meldungen' selbst genommen (ist_primaerquelle).
    Rueckgabe: id, status, primaer_id, ueberlappung, zahlen_gefunden, zahlen_fehlend."""
    if primaer is None:
        primaer = [m for m in meldungen if ist_primaerquelle(m)]
    dok = [(p, verfuegbar_ab(p, verzoegerung), set(woerter(p.inhalt, staemme=True)),
            zahlen_mit_umrechnung(p.inhalt, p.sprache or "en") | _bruchzahlen(p.inhalt)) for p in primaer]
    zeilen = []
    for m in meldungen:
        if ist_primaerquelle(m):
            zeilen.append({"id": m.id, "status": "ist_primaerquelle", "primaer_id": m.id, "ueberlappung": 1.0,
                           "zahlen_gefunden": "", "zahlen_fehlend": ""})
            continue
        t = verfuegbar_ab(m, verzoegerung)
        w = set(woerter(m.inhalt, staemme=True))
        z = zahlen_mit_umrechnung(m.inhalt, m.sprache or "en")
        beste, beste_wert = None, 0.0
        for p, tp, wp, zp in dok:
            grenze_nachher = t if nur_vergangenheit else t + nachher
            if not (t - vorher <= tp <= grenze_nachher):
                continue
            u = ueberlappung(w, wp)
            if u > beste_wert:
                beste, beste_wert = (p, zp), u
        if beste is None or beste_wert < min_ueberlappung:
            status, pid, gefunden, fehlend = "unbestaetigt", None, set(), set()
        else:
            p, zp = beste
            gefunden = {x for x in z if x in zp}
            fehlend = z - zp
            # Eine Basispunkt-Angabe liefert zwei Zahlen (25 und 0,25) - eine passende reicht
            for x in list(fehlend):
                if round(x / 100, 6) in gefunden or round(x * 100, 6) in gefunden:
                    fehlend.discard(x)
            status, pid = ("zahlen_abweichend" if fehlend else "bestaetigt"), p.id
        zeilen.append({"id": m.id, "status": status, "primaer_id": pid, "ueberlappung": round(beste_wert, 3),
                       "zahlen_gefunden": ";".join(f"{x:g}" for x in sorted(gefunden)),
                       "zahlen_fehlend": ";".join(f"{x:g}" for x in sorted(fehlend))})
    return pd.DataFrame(zeilen, columns=["id", "status", "primaer_id", "ueberlappung", "zahlen_gefunden", "zahlen_fehlend"])
