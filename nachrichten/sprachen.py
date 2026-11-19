"""
Meldungen ueber Sprachgrenzen vergleichen (Kategorie E, Idee 50: Cross-Language News Monitor)
=============================================================================================

Viele Ereignisse werden zuerst in der Landessprache gemeldet: ein Streik in einer chilenischen
Kupfermine auf Spanisch, eine Entscheidung in Peking auf Chinesisch. Wer nur englische Quellen
liest, erfaehrt es spaeter - oder gar nicht. Dieses Modul beantwortet:
  - Welche Meldungen in verschiedenen Sprachen gehoeren zum selben Ereignis?
  - Welche Sprache war zuerst dran, und mit wie viel Vorsprung vor der ersten englischen Meldung?
  - Wie viele Ereignisse tauchen in englischen Quellen gar nicht auf?

Wie, ohne Uebersetzungsdienst: Jede Meldung wird auf SPRACHNEUTRALE Merkmale reduziert
  - Konzepte aus einem kleinen mehrsprachigen Woerterbuch (KONZEPTE): "Zinserhoehung", "rate hike",
    "hausse des taux", "subida de tipos" -> alle "konzept:zinserhoehung"
  - Zahlen (0,25 und 0.25 sind dieselbe Zahl - die Sprache der Meldung entscheidet ueber Komma/Punkt)
  Zwei Meldungen gehoeren zusammen, wenn sie genug Merkmale teilen (Jaccard >= 0,4, mindestens 2).

Ehrlich: Das Woerterbuch deckt nur Deutsch, Englisch, Franzoesisch, Spanisch und Italienisch und
nur Wirtschafts- und Politikthemen ab. Chinesisch, Russisch, Arabisch usw. werden nicht verstanden
(GDELT liefert fuer diese Sprachen aber oft maschinell uebersetzte Titel - siehe ANLEITUNG).
Erweitere KONZEPTE fuer deine Themen.

Werkzeuge:
  erkenne_sprache(text)                 -> "de", "en", "fr", "es", "it" oder "" (unsicher)
  merkmale(meldung)                     -> Menge sprachneutraler Merkmale
  sprachuebergreifende_geschichten(ms)  -> Tabelle id, geschichte, aehnlichkeit
  sprachvergleich(ms, geschichten)      -> (je Geschichte, Zusammenfassung)
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import timedelta

import pandas as pd

from nachrichten.meldung import Meldung, verfuegbar_ab
from nachrichten.textwerkzeuge import jaccard, normalisiere, zahlen

KONZEPTE: dict[str, list[str]] = {
    # Ereignisse
    "zinserhoehung": ["*zinserhoeh*", "zinsen anheb*", "hebt * zins*", "rate hike*", "raises rates", "raise rates",
                      "hausse des taux", "relevement des taux", "subida de tipos", "sube los tipos", "rialzo dei tassi",
                      "alza i tassi"],
    "zinssenkung": ["*zinssenk*", "senkt * zins*", "rate cut*", "cuts rates", "cut rates", "baisse des taux",
                    "bajada de tipos", "baja los tipos", "taglio dei tassi", "taglia i tassi"],
    "zinsen": ["zins*", "leitzins*", "interest rate*", "taux", "tipos de interes", "tassi"],
    "inflation": ["inflation*", "teuerung*", "inflacion", "inflazione", "verbraucherpreis*", "consumer price*",
                  "prix a la consommation", "precios al consumo", "prezzi al consumo"],
    "rezession": ["rezession*", "recession*", "recesion", "recessione"],
    "streik": ["streik*", "strike*", "greve*", "huelga*", "sciopero", "scioperi"],
    "sanktionen": ["sanktion*", "sanction*", "sancion*", "sanzion*"],
    "zoelle": ["*zoelle", "*zoll", "zollerhoeh*", "tariff*", "droits de douane", "aranceles", "arancel", "dazi", "dazio"],
    "insolvenz": ["insolvenz*", "pleite*", "bankrupt*", "faillite*", "quiebra*", "bancarrota", "fallimento", "insolvency"],
    "uebernahme": ["uebernahme*", "uebernimmt", "takeover*", "acquisition*", "acquire*", "rachat", "acquisizione",
                   "adquisicion*", "opa"],
    "krieg": ["krieg*", "war", "guerre", "guerra"],
    "angriff": ["angriff*", "attack*", "attaque*", "ataque*", "attacco", "missile*", "rakete*", "misil*"],
    "waffenruhe": ["waffenruhe", "waffenstillstand", "ceasefire", "cessez le feu", "alto el fuego", "cessate il fuoco"],
    "erdbeben": ["erdbeben*", "earthquake*", "seisme", "tremblement de terre", "terremoto*", "sismo"],
    "foerderkuerzung": ["foerderkuerzung*", "foerdermenge*", "output cut*", "production cut*", "reduction de la production",
                        "recorte de produccion", "taglio della produzione"],
    "rekord": ["rekord*", "record*", "historico", "storico"],
    "steigt": ["steig*", "stieg*", "rise*", "rose", "jump*", "hausse", "sube", "subida", "sale", "aumenta*", "augment*"],
    "faellt": ["fall*", "fiel", "sink*", "drop*", "baisse", "chute*", "cae", "caida", "scende", "calo", "crolla*"],
    # Institutionen, Laender, Rohstoffe
    "fed": ["fed", "federal reserve", "us notenbank", "reserve federale", "reserva federal", "riserva federale"],
    "ezb": ["ezb", "ecb", "bce", "europaeische zentralbank", "european central bank", "banque centrale europeenne",
            "banco central europeo", "banca centrale europea"],
    "opec": ["opec*", "opep"],
    "usa": ["usa", "us", "vereinigte staaten", "united states", "etats unis", "estados unidos", "stati uniti", "washington"],
    "china": ["china", "chinas", "chines*", "cines*", "chine", "cina", "peking", "beijing", "pekin", "pechino"],
    "russland": ["russland", "russisch*", "russian", "russe", "ruso", "rusa", "russo", "russia", "russie", "rusia", "moskau", "moscow", "moscou", "moscu", "mosca", "kreml", "kremlin"],
    "ukraine": ["ukraine", "ucrania", "ucraina", "kiew", "kyiv", "kiev"],
    "iran": ["iran"], "israel": ["israel", "israele"],
    "deutschland": ["deutschland", "germany", "allemagne", "alemania", "germania", "berlin", "berlino"],
    "frankreich": ["frankreich", "france", "francia", "paris", "parigi"],
    "italien": ["italien", "italy", "italia", "italie", "rom", "rome", "roma", "mailand", "milan", "milano", "turin", "torino"],
    "chile": ["chile", "chilen*", "chili", "cile", "cilen*"],
    "gold": ["gold*", "oro", "lingot*"],
    "oel": ["oel", "rohoel*", "oelpreis*", "oil", "crude", "brent", "petrole", "petroleo", "petrolio", "greggio"],
    "kupfer": ["kupfer*", "copper", "cuivre", "cobre", "rame"],
    "gas": ["erdgas*", "gaspreis*", "natural gas", "gaz naturel", "gas natural", "gas naturale"],
    "mine": ["mine", "minen", "bergwerk*", "mina", "miniera", "mining"],
}

_STOPP = {
    "de": {"der", "die", "das", "und", "ist", "nicht", "mit", "auf", "fuer", "von", "dem", "den", "ein", "eine", "im", "zu", "sich", "auch"},
    "en": {"the", "and", "is", "of", "to", "in", "for", "on", "with", "that", "as", "at", "by", "it", "from", "after"},
    "fr": {"le", "la", "les", "et", "est", "des", "du", "un", "une", "dans", "pour", "sur", "au", "aux", "que", "qui", "pas"},
    "es": {"el", "la", "los", "las", "y", "es", "del", "un", "una", "en", "por", "para", "con", "que", "se", "al"},
    "it": {"il", "lo", "la", "gli", "e", "di", "del", "della", "un", "una", "per", "con", "che", "non", "sono", "nel"},
}


def _muster(begriff: str) -> re.Pattern:
    """'zins*' = beginnt mit zins, '*zoll' = endet auf zoll, 'hebt * zins*' = ein beliebiges Wort dazwischen."""
    teile = []
    for t in begriff.split():
        if t == "*":
            teile.append(r"\w+")
        else:
            teile.append(re.escape(t.strip("*")) + (r"\w*" if t.endswith("*") else ""))
    links = r"\w*" if begriff.startswith("*") and begriff != "*" else r"\b"
    return re.compile(links + r"\s+".join(teile) + r"\b")


_KOMPILIERT = {k: [_muster(b) for b in begriffe] for k, begriffe in KONZEPTE.items()}


def erkenne_sprache(text: str, mindest_treffer: int = 2) -> str:
    """Einfache Erkennung ueber haeufige Fuellwoerter. "" wenn unsicher (z. B. bei kurzen Titeln)."""
    w = normalisiere(text).split()
    zaehl = Counter({s: sum(1 for x in w if x in stopp) for s, stopp in _STOPP.items()})
    (beste, n), *rest = zaehl.most_common() or [("", 0)]
    if n < mindest_treffer or (rest and rest[0][1] == n):
        return ""
    return beste


def konzepte(text: str) -> set[str]:
    t = normalisiere(text)
    return {k for k, rxs in _KOMPILIERT.items() if any(rx.search(t) for rx in rxs)}


def merkmale(m: Meldung) -> set[str]:
    """Sprachneutrale Merkmale: Konzepte und Zahlen."""
    sprache = m.sprache or erkenne_sprache(m.inhalt) or "en"
    z = zahlen(m.inhalt, "de" if sprache in ("de", "fr", "es", "it") else "en")
    return {f"konzept:{k}" for k in konzepte(m.inhalt)} | {f"zahl:{x:g}" for x in z}


def sprachuebergreifende_geschichten(meldungen: list[Meldung], schwelle: float = 0.4, min_gemeinsam: int = 2,
                                     zeitfenster: timedelta = timedelta(hours=48),
                                     verzoegerung: timedelta = timedelta(0)) -> pd.DataFrame:
    """Wie unabhaengigkeit.finde_geschichten(), aber ueber sprachneutrale Merkmale.
    Nur fruehere Meldungen werden verglichen - kein Blick in die Zukunft."""
    reihenfolge = sorted(meldungen, key=lambda m: (verfuegbar_ab(m, verzoegerung), m.id))
    gesehen: list[tuple] = []
    zeilen = []
    for m in reihenfolge:
        t = verfuegbar_ab(m, verzoegerung)
        mm = merkmale(m)
        beste, beste_sim = None, 0.0
        for zeit, mm_alt, geschichte in reversed(gesehen):
            if t - zeit > zeitfenster:
                break
            if zeit >= t or len(mm & mm_alt) < min_gemeinsam:
                continue
            sim = jaccard(mm, mm_alt)
            if sim > beste_sim:
                beste, beste_sim = geschichte, sim
        g = beste if beste is not None and beste_sim >= schwelle else m.id
        zeilen.append({"id": m.id, "geschichte": g, "aehnlichkeit": round(beste_sim, 3)})
        gesehen.append((t, mm, g))
    return pd.DataFrame(zeilen, columns=["id", "geschichte", "aehnlichkeit"])


def sprachvergleich(meldungen: list[Meldung], geschichten: pd.DataFrame | None = None,
                    referenz: str = "en", verzoegerung: timedelta = timedelta(0)) -> tuple[pd.DataFrame, dict]:
    """Je Geschichte: sprachen, erste_sprache, erste_zeit, vorsprung_minuten (wie viel frueher als die
    erste Meldung in der Referenzsprache; NaN, wenn es keine gibt), ohne_referenz (True = Ereignis
    taucht in der Referenzsprache gar nicht auf).
    Zusammenfassung: Anteile ueber alle Geschichten mit mindestens 2 Meldungen."""
    if geschichten is None:
        geschichten = sprachuebergreifende_geschichten(meldungen, verzoegerung=verzoegerung)
    zu = dict(zip(geschichten["id"], geschichten["geschichte"]))
    zeilen = []
    for m in meldungen:
        zeilen.append({"geschichte": zu.get(m.id, m.id), "sprache": m.sprache or erkenne_sprache(m.inhalt) or "?",
                       "zeit": verfuegbar_ab(m, verzoegerung)})
    df = pd.DataFrame(zeilen, columns=["geschichte", "sprache", "zeit"])
    erg = []
    for g, teil in df.groupby("geschichte"):
        teil = teil.sort_values("zeit")
        erste = teil.iloc[0]
        ref = teil[teil["sprache"] == referenz]
        vorsprung = (ref["zeit"].iloc[0] - erste["zeit"]).total_seconds() / 60 if len(ref) else float("nan")
        erg.append({"geschichte": g, "meldungen": len(teil), "sprachen": ";".join(sorted(teil["sprache"].unique())),
                    "anzahl_sprachen": teil["sprache"].nunique(), "erste_sprache": erste["sprache"],
                    "erste_zeit": erste["zeit"], "vorsprung_minuten": vorsprung, "ohne_referenz": len(ref) == 0})
    tab = pd.DataFrame(erg).set_index("geschichte") if erg else pd.DataFrame()
    mehr = tab[tab["meldungen"] >= 2] if len(tab) else tab
    zusammenfassung = {
        "geschichten": int(len(tab)),
        "geschichten_mit_mehreren_meldungen": int(len(mehr)),
        "anteil_mehrsprachig": float((mehr["anzahl_sprachen"] > 1).mean()) if len(mehr) else float("nan"),
        "anteil_zuerst_nicht_referenz": float((mehr["erste_sprache"] != referenz).mean()) if len(mehr) else float("nan"),
        "anteil_ohne_referenz": float(mehr["ohne_referenz"].mean()) if len(mehr) else float("nan"),
        "mittlerer_vorsprung_minuten": float(mehr.loc[mehr["vorsprung_minuten"] > 0, "vorsprung_minuten"].median())
        if len(mehr) and (mehr["vorsprung_minuten"] > 0).any() else 0.0,
    }
    return tab, zusammenfassung
