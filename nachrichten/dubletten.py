"""
Doppelte Meldungen erkennen (Kategorie E, Idee 43: Duplicate News Detector)
==========================================================================

Eine Reuters-Meldung erscheint oft 50-mal: auf Yahoo, in Regionalzeitungen, bei Nachrichtenportalen.
Zaehlt man jede Kopie als eigenes Signal, sieht ein einziges Ereignis aus wie ein Sturm.
Dieses Modul fasst fast gleiche Meldungen zu GRUPPEN zusammen; pro Gruppe zaehlt nur das ORIGINAL
(die frueheste verfuegbare Fassung).

Wie "fast gleich" gemessen wird:
  1. Jeder Text wird in ueberlappende 5-Zeichen-Bausteine zerlegt (textwerkzeuge.zeichen_ngramme).
  2. Aehnlichkeit = Jaccard (gemeinsame / alle Bausteine) ODER Enthaltensein (der kuerzere Text
     steckt fast ganz im laengeren - typisch fuer "Agenturmeldung + eigener Absatz").
  3. Zahlen-Veto: Stehen im kuerzeren Text Zahlen, die im laengeren fehlen, ist es KEINE Dublette.
     "Fed erhoeht um 0,25" und "Fed erhoeht um 0,50" sind fast gleiche Saetze, aber verschiedene
     Nachrichten - genau so sehen auch taegliche Standardmeldungen ("Goldpreis heute: ...") aus.
  4. Nur Meldungen innerhalb eines Zeitfensters (Standard 72 Stunden) werden verglichen.

Bei vielen Meldungen (ueber 400) waere jeder-mit-jedem zu langsam. Dann sucht MinHash mit
LSH ("Locality Sensitive Hashing") zuerst Kandidatenpaare, die wahrscheinlich aehnlich sind,
und nur diese werden genau verglichen. Das ist das Standardverfahren fuer Dubletten in grossen
Textsammlungen. Es kann vereinzelt ein Paar uebersehen (bei Aehnlichkeit 0,8 praktisch nie).

Werkzeuge:
  finde_dubletten(meldungen) -> Tabelle: je Meldung Gruppe, Original ja/nein, Erstfassung ja/nein

Zwei Spalten, die wichtig zu unterscheiden sind:
  ist_original  frueheste Meldung der GANZEN Gruppe. Eine spaetere Meldung kann zwei Gruppen
                verbinden und dabei aendern, wer Original ist -> nur fuer Rueckblicke.
  erstfassung   "Es gab VORHER keine direkte Dublette." Haengt nur von frueheren Meldungen ab
                -> diese Spalte ist fuer Strategien und Backtests gedacht.
  nur_originale(meldungen)   -> die Meldungen ohne Kopien
  minhash_signaturen(), lsh_kandidaten()   die Bausteine fuer grosse Mengen
"""
from __future__ import annotations

import hashlib
from datetime import timedelta
from itertools import combinations

import numpy as np
import pandas as pd

from nachrichten.meldung import Meldung, verfuegbar_ab
from nachrichten.textwerkzeuge import Vereinigung, enthaltensein, jaccard, normalisiere, zahlen, zeichen_ngramme

STANDARD_SCHWELLE = 0.8
MIN_ZEICHEN = 20                 # kuerzere Texte ("Gold") werden nie als Dublette gewertet
_PRIMZAHL = np.uint64(4294967311)


# ===========================================================================
# MinHash + LSH
# ===========================================================================
def _baustein_hash(b: str) -> int:
    return int.from_bytes(hashlib.blake2b(b.encode("utf-8"), digest_size=4).digest(), "little")


def minhash_signaturen(mengen: list[set[str]], anzahl: int = 128, seed: int = 1) -> np.ndarray:
    """Je Menge eine Signatur aus 'anzahl' Zahlen. Die Wahrscheinlichkeit, dass zwei Signaturen an
    einer Stelle gleich sind, ist genau die Jaccard-Aehnlichkeit der Mengen."""
    rng = np.random.default_rng(seed)
    a = rng.integers(1, 2**31 - 1, size=anzahl, dtype=np.uint64)
    b = rng.integers(0, 2**31 - 1, size=anzahl, dtype=np.uint64)
    sig = np.full((len(mengen), anzahl), np.iinfo(np.uint64).max, dtype=np.uint64)
    for i, menge in enumerate(mengen):
        if not menge:
            continue
        h = np.fromiter((_baustein_hash(x) for x in menge), dtype=np.uint64, count=len(menge))
        sig[i] = ((np.outer(h, a) + b) % _PRIMZAHL).min(axis=0)
    return sig


def lsh_kandidaten(sig: np.ndarray, baender: int = 32) -> set[tuple[int, int]]:
    """Teilt jede Signatur in 'baender' Stuecke. Zwei Texte werden Kandidaten, wenn sie in
    MINDESTENS einem Stueck komplett uebereinstimmen. 32 Baender x 4 Zeilen: Paare mit Jaccard 0,8
    werden praktisch immer gefunden, mit 0,5 zu ~87 %, mit 0,2 kaum."""
    zeilen = sig.shape[1] // baender
    paare: set[tuple[int, int]] = set()
    for band in range(baender):
        eimer: dict[bytes, list[int]] = {}
        stueck = sig[:, band * zeilen:(band + 1) * zeilen]
        for i in range(sig.shape[0]):
            if stueck[i, 0] == np.iinfo(np.uint64).max:
                continue                                      # leerer Text
            eimer.setdefault(stueck[i].tobytes(), []).append(i)
        for liste in eimer.values():
            if 1 < len(liste) <= 500:                         # riesige Eimer = Standardfloskeln
                paare.update(combinations(liste, 2))
    return paare


# ===========================================================================
# Vergleich
# ===========================================================================
def aehnlichkeit(a: set[str], b: set[str], min_laengenverhaeltnis: float = 0.5) -> float:
    """max(Jaccard, Enthaltensein des kuerzeren im laengeren). Enthaltensein zaehlt nur, wenn der
    kuerzere Text mindestens halb so lang ist - sonst waere ein einzelner Satz 'Dublette' eines
    ganzen Artikels."""
    if not a or not b:
        return 0.0
    klein, gross = (a, b) if len(a) <= len(b) else (b, a)
    j = jaccard(a, b)
    if len(klein) / len(gross) >= min_laengenverhaeltnis:
        return max(j, enthaltensein(klein, gross))
    return j


def zahlen_passen(za: set[float], zb: set[float], la: int, lb: int) -> bool:
    """Zahlen-Veto: Die Zahlen des KUERZEREN Textes muessen alle im laengeren vorkommen."""
    klein, gross = (za, zb) if la <= lb else (zb, za)
    return klein <= gross


def finde_dubletten(meldungen: list[Meldung], schwelle: float = STANDARD_SCHWELLE,
                    zeitfenster: timedelta = timedelta(hours=72), verzoegerung: timedelta = timedelta(0),
                    exakt_bis: int = 400) -> pd.DataFrame:
    """Gruppiert fast gleiche Meldungen.
    Rueckgabe-Tabelle (gleiche Reihenfolge wie 'meldungen'):
      id, gruppe (= id des Originals), ist_original, erstfassung, aehnlichkeit_zum_original, gruppengroesse"""
    n = len(meldungen)
    spalten = ["id", "gruppe", "ist_original", "erstfassung", "aehnlichkeit_zum_original", "gruppengroesse"]
    if n == 0:
        return pd.DataFrame(columns=spalten)
    texte = [normalisiere(m.inhalt) for m in meldungen]
    mengen = [zeichen_ngramme(t) if len(t) >= MIN_ZEICHEN else set() for t in texte]
    zahlen_je = [zahlen(m.inhalt, m.sprache or "en") for m in meldungen]
    zeiten = [verfuegbar_ab(m, verzoegerung) for m in meldungen]

    if n <= exakt_bis:
        kandidaten = combinations(range(n), 2)
    else:
        kandidaten = lsh_kandidaten(minhash_signaturen(mengen))

    v = Vereinigung(range(n))
    hat_frueheres = [False] * n
    for i, j in kandidaten:
        if not mengen[i] or not mengen[j] or abs(zeiten[i] - zeiten[j]) > zeitfenster:
            continue
        if not zahlen_passen(zahlen_je[i], zahlen_je[j], len(texte[i]), len(texte[j])):
            continue
        if aehnlichkeit(mengen[i], mengen[j]) >= schwelle:
            v.verbinde(i, j)
            if zeiten[i] != zeiten[j]:
                hat_frueheres[i if zeiten[i] > zeiten[j] else j] = True

    gruppen: dict[int, list[int]] = {}
    for i, w in v.gruppen().items():
        gruppen.setdefault(w, []).append(i)
    zeilen = [None] * n
    for mitglieder in gruppen.values():
        original = min(mitglieder, key=lambda k: (zeiten[k], meldungen[k].id))
        for k in mitglieder:
            zeilen[k] = {
                "id": meldungen[k].id, "gruppe": meldungen[original].id, "ist_original": k == original,
                "erstfassung": not hat_frueheres[k],
                "aehnlichkeit_zum_original": 1.0 if k == original else round(aehnlichkeit(mengen[k], mengen[original]), 3),
                "gruppengroesse": len(mitglieder)}
    return pd.DataFrame(zeilen, columns=spalten)


def nur_originale(meldungen: list[Meldung], **kw) -> list[Meldung]:
    """Die Meldungen ohne Kopien (je Gruppe nur die frueheste)."""
    tab = finde_dubletten(meldungen, **kw)
    behalten = set(tab.loc[tab["ist_original"], "id"])
    return [m for m in meldungen if m.id in behalten]
