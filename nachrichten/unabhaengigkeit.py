"""
Wer hat von wem abgeschrieben? (Kategorie E, Idee 44: Source Independence Analyzer)
==================================================================================

Zwanzig Artikel ueber dasselbe Ereignis klingen nach zwanzig Bestaetigungen. Oft ist es aber
EINE Agenturmeldung, die 19-mal weitergereicht wurde. Fuer ein Handelssignal zaehlt, wie viele
UNABHAENGIGE Belegketten es gibt.

Schritt 1 - Geschichten: Meldungen ueber dasselbe Ereignis werden zu einer "Geschichte"
  zusammengefasst (lockerer als Dubletten: andere Worte, gleicher Inhalt). Gemessen mit
  TF-IDF-Kosinus der Wortstaemme - der hoehere Wert aus "ganzer Text" und "nur Titel", denn ein
  langer Artikel mit viel Hintergrund ist dem kurzen Original sonst zu unaehnlich. Jede Meldung wird NUR mit frueheren verglichen und die
  Wortgewichte stammen nur aus frueheren Meldungen - das Ergebnis fuer eine Meldung aendert
  sich also nie durch spaetere Meldungen (kein Blick in die Zukunft).

Schritt 2 - Abhaengigkeit innerhalb einer Geschichte, in zeitlicher Reihenfolge:
  erstmeldung     die frueheste Meldung der Geschichte
  kopie           der Text steckt zu >= 60 % in einer frueheren Meldung (Enthaltensein) und
                  bringt nichts Neues mit
  agentur         nennt eine Nachrichtenagentur als Quelle ("(Reuters)", "dpa", "AFP" ...)
                  und bringt nichts Neues mit -> haengt an dieser Agentur
  eigene_belege   bringt etwas mit, das in keiner frueheren Meldung der Geschichte stand:
                  neue Zahlen oder neue woertliche Zitate -> eigene Recherche, unabhaengig
  nacherzaehlung  andere Worte, aber nichts Neues -> haengt an der Erstmeldung

  Jede Meldung bekommt eine "wurzel": die Belegkette, an der sie haengt (eigene id, die id der
  kopierten Meldung oder "agentur:reuters"). Unabhaengige Quellen = Anzahl verschiedener Wurzeln.

Grenzen (ehrlich): Bei GDELT haben wir nur Titel, kaum Zahlen und keine Zitate - dann bleiben
fast alle Folgemeldungen "nacherzaehlung" und die Zahl unabhaengiger Quellen ist eher zu niedrig.
Das ist die vorsichtige Richtung.

Werkzeuge:
  finde_geschichten(meldungen) -> Tabelle id, geschichte
  analysiere_unabhaengigkeit(meldungen) -> Tabelle je Meldung (status, wurzel, neue_belege ...)
  geschichten_uebersicht(tabelle) -> je Geschichte: Meldungen, unabhaengige Quellen
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import timedelta

import pandas as pd

from nachrichten.meldung import Meldung, verfuegbar_ab
from nachrichten.textwerkzeuge import (enthaltensein, kosinus, normalisiere, tfidf, woerter, zahlen,
                                       zeichen_ngramme, zitate)

GESCHICHTE_SCHWELLE = 0.35
KOPIE_SCHWELLE = 0.6

AGENTUREN = {
    "reuters": (r"\breuters\b",),
    "ap": (r"\(ap\)", r"\bassociated press\b", r"^ap\b"),
    "afp": (r"\bafp\b", r"\bagence france presse\b"),
    "dpa": (r"\bdpa\b",),
    "dow jones": (r"\bdow jones newswires\b", r"\bdjn\b"),
    "bloomberg": (r"\bbloomberg news\b", r"\baccording to bloomberg\b", r"\bberichtete bloomberg\b",
                  r"\bbloomberg reported\b"),
    "xinhua": (r"\bxinhua\b",),
    "ansa": (r"\bansa\b",),
    "efe": (r"\befe\b",),
}
AGENTUR_DOMAINS = {"reuters.com": "reuters", "apnews.com": "ap", "afp.com": "afp", "dpa.com": "dpa",
                   "bloomberg.com": "bloomberg", "xinhuanet.com": "xinhua", "ansa.it": "ansa",
                   "efe.com": "efe", "dowjones.com": "dow jones"}
_AGENTUR_RX = {name: [re.compile(m, re.IGNORECASE) for m in muster] for name, muster in AGENTUREN.items()}


def zitierte_agenturen(m: Meldung) -> set[str]:
    """Welche Agenturen nennt die Meldung als Quelle? (Die eigene Agentur zaehlt nicht.)"""
    eigene = AGENTUR_DOMAINS.get(m.quelle)
    text = f"{m.titel}\n{m.text}"
    return {name for name, rxs in _AGENTUR_RX.items() if name != eigene and any(rx.search(text) for rx in rxs)}


def finde_geschichten(meldungen: list[Meldung], schwelle: float = GESCHICHTE_SCHWELLE,
                      zeitfenster: timedelta = timedelta(hours=48),
                      verzoegerung: timedelta = timedelta(0)) -> pd.DataFrame:
    """Ordnet jede Meldung einer Geschichte zu (Spalte 'geschichte' = id der ersten Meldung).
    Nur fruehere Meldungen im Zeitfenster werden verglichen; die Meldung kommt zur Geschichte der
    aehnlichsten frueheren Meldung, wenn die Aehnlichkeit >= schwelle ist, sonst beginnt sie eine neue.
    Rueckgabe in zeitlicher Reihenfolge: id, geschichte, aehnlichkeit."""
    reihenfolge = sorted(range(len(meldungen)), key=lambda i: (verfuegbar_ab(meldungen[i], verzoegerung), meldungen[i].id))
    df_zaehler: Counter = Counter()
    gesehen: list[tuple] = []                     # (zeit, woerter, geschichte)
    zeilen = []
    for i in reihenfolge:
        m = meldungen[i]
        t = verfuegbar_ab(m, verzoegerung)
        w = woerter(m.inhalt, staemme=True)
        w_titel = woerter(m.titel, staemme=True)
        n_vorher = len(gesehen)
        vek = tfidf(w, df_zaehler, n_vorher)
        vek_titel = tfidf(w_titel, df_zaehler, n_vorher)
        beste, beste_sim = None, 0.0
        for zeit, w_alt, wt_alt, geschichte in reversed(gesehen):
            if t - zeit > zeitfenster:
                break
            if zeit >= t:                         # gleichzeitig = nicht "frueher"
                continue
            sim = kosinus(vek, tfidf(w_alt, df_zaehler, n_vorher))
            if len(w_titel) >= 3 and len(wt_alt) >= 3:
                sim = max(sim, kosinus(vek_titel, tfidf(wt_alt, df_zaehler, n_vorher)))
            if sim > beste_sim:
                beste, beste_sim = geschichte, sim
        geschichte = beste if beste is not None and beste_sim >= schwelle else m.id
        zeilen.append({"id": m.id, "geschichte": geschichte, "aehnlichkeit": round(beste_sim, 3)})
        gesehen.append((t, w, w_titel, geschichte))
        df_zaehler.update(set(w))
    return pd.DataFrame(zeilen, columns=["id", "geschichte", "aehnlichkeit"])


def analysiere_unabhaengigkeit(meldungen: list[Meldung], geschichten: pd.DataFrame | None = None,
                               kopie_schwelle: float = KOPIE_SCHWELLE,
                               verzoegerung: timedelta = timedelta(0)) -> pd.DataFrame:
    """Je Meldung: geschichte, status, wurzel, kopiert_von, agenturen, neue_belege, unabhaengig.
    'unabhaengig' ist True fuer die ERSTE Meldung jeder Wurzel - die Summe je Geschichte ist die
    Zahl unabhaengiger Belegketten."""
    if geschichten is None:
        geschichten = finde_geschichten(meldungen, verzoegerung=verzoegerung)
    nach_id = {m.id: m for m in meldungen}
    zu_geschichte = dict(zip(geschichten["id"], geschichten["geschichte"]))
    reihenfolge = sorted(meldungen, key=lambda m: (verfuegbar_ab(m, verzoegerung), m.id))
    stand: dict[str, dict] = {}                   # je Geschichte: was schon bekannt ist
    zeilen = []
    for m in reihenfolge:
        g = zu_geschichte.get(m.id, m.id)
        s = stand.setdefault(g, {"meldungen": [], "zahlen": set(), "zitate": set(), "wurzeln": set()})
        bausteine = zeichen_ngramme(m.inhalt)
        eigene_zahlen = zahlen(m.inhalt, m.sprache or "en")
        eigene_zitate = zitate(m.inhalt)
        agenturen = zitierte_agenturen(m)
        eigene_agentur = AGENTUR_DOMAINS.get(m.quelle)

        kopiert_von, kopie_wert = None, 0.0
        for frueher_id, frueher_bausteine, _ in s["meldungen"]:
            wert = enthaltensein(bausteine, frueher_bausteine)
            if wert > kopie_wert:
                kopiert_von, kopie_wert = frueher_id, wert
        neue_zahlen = eigene_zahlen - s["zahlen"]
        neue_zitate = eigene_zitate - s["zitate"]
        neue_belege = len(neue_zahlen) + len(neue_zitate)
        erste = not s["meldungen"]

        if eigene_agentur:                        # die Agentur selbst: haengt an sich selbst
            status = "erstmeldung" if erste else ("eigene_belege" if neue_belege else "nacherzaehlung")
            wurzel = f"agentur:{eigene_agentur}"
        elif erste:
            status = "erstmeldung"
            wurzel = f"agentur:{sorted(agenturen)[0]}" if agenturen else m.id
        elif kopie_wert >= kopie_schwelle and not neue_belege:
            status, wurzel = "kopie", _wurzel_von(kopiert_von, zeilen)
        elif neue_belege:
            status, wurzel = "eigene_belege", m.id
        elif agenturen:
            status, wurzel = "agentur", f"agentur:{sorted(agenturen)[0]}"
        else:
            status, wurzel = "nacherzaehlung", s["meldungen"][0][2]

        unabhaengig = wurzel not in s["wurzeln"]
        s["wurzeln"].add(wurzel)
        s["meldungen"].append((m.id, bausteine, wurzel))
        s["zahlen"] |= eigene_zahlen
        s["zitate"] |= eigene_zitate
        zeilen.append({"id": m.id, "geschichte": g, "status": status, "wurzel": wurzel,
                       "kopiert_von": kopiert_von if status == "kopie" else None,
                       "kopie_anteil": round(kopie_wert, 3), "agenturen": ";".join(sorted(agenturen)),
                       "neue_belege": neue_belege, "unabhaengig": unabhaengig})
    return pd.DataFrame(zeilen, columns=["id", "geschichte", "status", "wurzel", "kopiert_von", "kopie_anteil",
                                         "agenturen", "neue_belege", "unabhaengig"])


def _wurzel_von(meldungs_id: str, zeilen: list[dict]) -> str:
    for z in reversed(zeilen):
        if z["id"] == meldungs_id:
            return z["wurzel"]
    return meldungs_id


def geschichten_uebersicht(tabelle: pd.DataFrame) -> pd.DataFrame:
    """Je Geschichte: Anzahl Meldungen, unabhaengige Belegketten und Anteil Kopien/Agentur."""
    if tabelle.empty:
        return pd.DataFrame(columns=["meldungen", "unabhaengige_quellen", "anteil_abhaengig"])
    g = tabelle.groupby("geschichte")
    erg = pd.DataFrame({
        "meldungen": g.size(),
        "unabhaengige_quellen": g["unabhaengig"].sum().astype(int),
    })
    erg["anteil_abhaengig"] = (1 - erg["unabhaengige_quellen"] / erg["meldungen"]).round(3)
    return erg.sort_values(["meldungen", "unabhaengige_quellen"], ascending=False)
