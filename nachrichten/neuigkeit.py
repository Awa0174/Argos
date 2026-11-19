"""
Ist das wirklich neu? (Kategorie E, Idee 48: News Novelty Scoring)
=================================================================

Maerkte reagieren auf NEUE Information. Eine Meldung, die nur wiederholt, was seit Tagen bekannt
ist ("Fed koennte Zinsen erhoehen" zum zehnten Mal), sollte kaum zaehlen. Dieses Modul gibt jeder
Meldung einen Neuigkeitswert zwischen 0 (nichts Neues) und 1 (voellig neu).

Wie:
  inhalt_neu          = 1 - groesste Aehnlichkeit (TF-IDF-Kosinus der Wortstaemme) zu irgendeiner
                        FRUEHEREN Meldung im Rueckblick-Fenster (Standard 7 Tage)
  anteil_neue_zahlen  = Anteil der Zahlen in der Meldung, die im Fenster noch nirgends standen
                        (neue Zahlen = neue Fakten: "Inflation 3,2 %" nach "Inflation erwartet")
  neuigkeit           = 0,7 * inhalt_neu + 0,3 * anteil_neue_zahlen
                        (ohne Zahlen in der Meldung: nur inhalt_neu)

Kein Blick in die Zukunft: Verglichen wird nur mit Meldungen, die VORHER verfuegbar waren, und
auch die Wortgewichte (IDF) stammen nur aus frueheren Meldungen. Gleichzeitige Meldungen gelten
nicht als "frueher" - zwei Agenturen, die in derselben Minute melden, sind beide neu.

Grenzen: Eine Meldung, die Bekanntes mit ganz anderen Worten sagt, wirkt "neu". Und was NICHT in
deinen gesammelten Meldungen steht (z. B. weil die Quelle fehlt), gilt ebenfalls als neu.

Werkzeuge:
  bewerte_neuigkeit(meldungen) -> Tabelle id, neuigkeit, inhalt_neu, anteil_neue_zahlen, aehnlichste_id
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta

import pandas as pd

from nachrichten.meldung import Meldung, verfuegbar_ab
from nachrichten.textwerkzeuge import kosinus, tfidf, woerter, zahlen

GEWICHT_INHALT = 0.7


def bewerte_neuigkeit(meldungen: list[Meldung], fenster: timedelta = timedelta(days=7),
                      verzoegerung: timedelta = timedelta(0)) -> pd.DataFrame:
    spalten = ["id", "neuigkeit", "inhalt_neu", "anteil_neue_zahlen", "aehnlichste_id"]
    reihenfolge = sorted(meldungen, key=lambda m: (verfuegbar_ab(m, verzoegerung), m.id))
    df_zaehler: Counter = Counter()
    archiv: list[dict] = []                       # fruehere Meldungen: zeit, woerter, zahlen, id
    index: dict[str, list[int]] = defaultdict(list)   # Wort -> Positionen im Archiv (schnelle Suche)
    zeilen = []
    for m in reihenfolge:
        t = verfuegbar_ab(m, verzoegerung)
        w = woerter(m.inhalt, staemme=True)
        z = zahlen(m.inhalt, m.sprache or "en")
        n = len(archiv)
        vek = tfidf(w, df_zaehler, n)

        kandidaten = {k for wort in set(w) for k in index.get(wort, ())}
        beste_sim, beste_id = 0.0, None
        bekannte_zahlen: set[float] = set()
        for k in kandidaten:
            alt = archiv[k]
            if not (t - fenster <= alt["zeit"] < t):
                continue
            sim = kosinus(vek, tfidf(alt["woerter"], df_zaehler, n))
            if sim > beste_sim:
                beste_sim, beste_id = sim, alt["id"]
        if z:                                     # Zahlen auch in Meldungen ohne gemeinsames Wort suchen
            for alt in reversed(archiv):
                if alt["zeit"] < t - fenster:
                    break
                if alt["zeit"] < t:
                    bekannte_zahlen |= alt["zahlen"]
        inhalt_neu = 1.0 - min(1.0, beste_sim)
        if z:
            anteil = len(z - bekannte_zahlen) / len(z)
            wert = GEWICHT_INHALT * inhalt_neu + (1 - GEWICHT_INHALT) * anteil
        else:
            anteil, wert = float("nan"), inhalt_neu
        zeilen.append({"id": m.id, "neuigkeit": round(wert, 3), "inhalt_neu": round(inhalt_neu, 3),
                       "anteil_neue_zahlen": round(anteil, 3) if z else float("nan"), "aehnlichste_id": beste_id})
        for wort in set(w):
            index[wort].append(n)
        archiv.append({"zeit": t, "woerter": w, "zahlen": z, "id": m.id})
        df_zaehler.update(set(w))
    return pd.DataFrame(zeilen, columns=spalten)
