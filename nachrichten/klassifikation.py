"""
Ereignisse einordnen (Kategorie E, Idee 42: Event Classification)
=================================================================

Jede Meldung bekommt eine oder mehrere Ereignis-Kategorien (Zinspolitik, Uebernahme, Insolvenz,
Konflikt ...). Zwei Wege, beide ohne Zusatzpakete:

1. REGELN (sofort nutzbar, durchschaubar):
   Je Kategorie eine Liste deutscher und englischer Begriffe. 'stark' (Gewicht 2) sind eindeutige
   Begriffe wie "Leitzins" oder "Chapter 11", 'schwach' (Gewicht 1) mehrdeutige wie "Gericht".
   Treffer im TITEL zaehlen doppelt. Eine Kategorie gilt ab Punktzahl 2 (MINDESTPUNKTE) - ein
   einzelner schwacher Begriff im Text reicht also nicht.
   Schreibweise der Begriffe:  'zins*' = beginnt mit "zins",  '*zoll*' = enthaelt "zoll",
   'chapter 11' = genau diese Wortgruppe. Umlaute werden ausgeschrieben (ae, oe, ue, ss).
   Verneinung ("keine Zinserhoehung") aendert das THEMA nicht - es bleibt Zinspolitik.
   Die Richtung (gut/schlecht) kommt aus stimmung.py.

2. LERNEN (wenn du eigene Beispiele hast):
   LernenderKlassifikator ist ein Naive-Bayes-Modell - das klassische Lehrbuch-Verfahren fuer
   Textklassifikation. Es lernt aus Beispielen (Text, Kategorie), welche Woerter fuer welche
   Kategorie sprechen. bewerte() misst Genauigkeit, Trefferquote und F1 je Kategorie.
   Ehrlich: Mit weniger als ~50 Beispielen je Kategorie sind die Regeln meist besser.

Werkzeuge:
  klassifiziere(meldung)            -> Ergebnis(kategorien, haupt, punkte, sicherheit, treffer)
  klassifiziere_alle(meldungen)     -> Tabelle
  bewerte(vorhersage, wahrheit)     -> Genauigkeit/Trefferquote/F1 je Kategorie
  LernenderKlassifikator().lerne(texte, kategorien).vorhersage(texte)
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import pandas as pd

from nachrichten.meldung import Meldung
from nachrichten.textwerkzeuge import normalisiere, woerter

UNKLAR = "unklar"
MINDESTPUNKTE = 2.0
TITEL_GEWICHT = 2.0
MAX_TREFFER_JE_BEGRIFF = 3

KATEGORIEN: dict[str, dict[str, list[str]]] = {
    "zinspolitik": {
        "stark": ["leitzins*", "*zinserhoeh*", "*zinssenk*", "zinsentscheid*", "zinswende", "geldpolitik*",
                  "fomc", "federal reserve", "rate hike*", "rate cut*", "interest rate decision*",
                  "monetary policy", "basispunkt*", "basis points", "taux directeur*", "tipos de interes"],
        "schwach": ["notenbank*", "zentralbank*", "ezb", "fed", "central bank*", "interest rate*", "zinsen",
                    "lagarde", "powell", "bank of england", "bank of japan", "ecb", "rates"],
    },
    "inflation_konjunktur": {
        "stark": ["inflation*", "verbraucherpreis*", "consumer price*", "cpi", "nonfarm payroll*", "payrolls",
                  "arbeitslosenquote", "unemployment rate", "rezession*", "recession*", "bruttoinlandsprodukt",
                  "gdp", "einkaufsmanagerindex", "pmi", "ifo index", "ifo geschaeftsklima*"],
        "schwach": ["konjunktur*", "wirtschaftswachstum", "bip", "arbeitsmarkt*", "jobs report", "economic growth",
                    "economy"],
    },
    "uebernahme": {
        "stark": ["uebernahme*", "uebernimmt", "fusion*", "akquisition*", "takeover*", "acquisition*", "merger*",
                  "buyout*", "to acquire", "agreed to buy", "agrees to buy", "deal to buy", "kaufangebot*"],
        "schwach": ["acquire*", "bid for", "kauft", "zusammenschluss*", "stake in", "beteiligung*"],
    },
    "insolvenz": {
        "stark": ["insolvenz*", "pleite*", "zahlungsunfaehig*", "glaeubigerschutz", "bankrupt*", "chapter 11",
                  "insolvency", "insolvent", "creditor protection"],
        "schwach": ["restrukturierung*", "restructuring", "default*", "zahlungsausfall*", "schuldenkrise"],
    },
    "quartalszahlen": {
        "stark": ["quartalszahlen", "quartalsergebnis*", "quarterly results", "quarterly earnings", "earnings per share",
                  "ergebnis je aktie", "beat estimates", "missed estimates", "jahresbilanz", "geschaeftszahlen"],
        "schwach": ["earnings", "revenue*", "umsatz*", "net income", "nettogewinn", "quartal*", "quarter*", "profit*",
                    "gewinn", "verlust", "eps"],
    },
    "prognose": {
        "stark": ["gewinnwarnung*", "profit warning*", "guidance", "raises forecast", "cuts forecast",
                  "lowers forecast", "senkt prognose", "hebt prognose", "prognose gesenkt", "prognose angehoben",
                  "jahresprognose", "full year outlook", "outlook for the year"],
        "schwach": ["prognose*", "ausblick*", "outlook", "forecast*", "erwartet*"],
    },
    "konflikt": {
        "stark": ["krieg*", "luftangriff*", "invasion", "airstrike*", "militaeroffensive", "raketenangriff*",
                  "missile strike*", "ceasefire", "waffenruhe", "truppen", "troops", "war"],
        "schwach": ["angriff*", "attack*", "militaer*", "military", "rakete*", "missile*", "konflikt*", "conflict",
                    "drohne*", "drone*", "eskalation*", "escalat*", "spannungen", "tensions"],
    },
    "sanktionen_handel": {
        "stark": ["sanktion*", "sanction*", "strafzoll*", "strafzoel*", "*zoelle", "einfuhrzoll*", "tariff*", "exportkontroll*",
                  "export control*", "export ban*", "exportverbot*", "handelsstreit*", "trade war", "embargo*",
                  "import duties", "handelskrieg*"],
        "schwach": ["zoll", "*zoll*", "handelsabkommen*", "trade deal", "trade talks", "handelsgespraeche"],
    },
    "regulierung_recht": {
        "stark": ["kartellamt*", "kartellverfahren", "antitrust", "lawsuit*", "bussgeld*", "sec charges",
                  "class action", "sammelklage*", "regulierungsbehoerde*", "fined"],
        "schwach": ["klage*", "gericht*", "urteil*", "court", "ruling", "regulator*", "regulierung*", "aufsicht*",
                    "strafe", "penalty", "fine", "settlement", "vergleich", "gesetz*", "legislation", "verbot*"],
    },
    "rohstoffe_energie": {
        "stark": ["opec*", "rohoel*", "oelpreis*", "goldpreis*", "erdgas*", "gaspreis*", "crude", "brent", "wti",
                  "oil price*", "gold price*", "natural gas", "lng", "foerdermenge*", "output cut*", "feinunze*", "ounce"],
        "schwach": ["oel", "oil", "gold", "silber", "silver", "kupfer", "copper", "rohstoff*", "commodit*", "energie*",
                    "energy", "barrel*"],
    },
    "management": {
        "stark": ["vorstandschef*", "vorstandsvorsitzend*", "chief executive", "steps down", "tritt zurueck",
                  "ruecktritt*", "resign*", "finanzchef*", "neuer chef", "new ceo"],
        "schwach": ["ceo", "cfo", "appoint*", "ernenn*", "nachfolger*", "successor", "management"],
    },
    "katastrophe": {
        "stark": ["erdbeben*", "hurrikan*", "ueberschwemmung*", "hochwasser*", "waldbrand*", "pandemie*",
                  "earthquake*", "hurricane*", "flood*", "wildfire*", "pandemic*", "tsunami*", "unwetter*", "typhoon*"],
        "schwach": ["explosion*", "outbreak", "ausbruch", "stromausfall*", "blackout*", "power outage*", "sturm"],
    },
    "kapitalmassnahme": {
        "stark": ["aktienrueckkauf*", "kapitalerhoehung*", "buyback*", "share repurchase*", "stock split*",
                  "aktiensplit*", "boersengang*", "ipo", "dividendenerhoehung"],
        "schwach": ["dividende*", "dividend*", "anleihe*", "bond issue*", "platzierung*"],
    },
}


def _muster(begriff: str) -> re.Pattern:
    b = normalisiere(begriff.replace("*", " STERN ")).replace("stern", "*")
    b = " ".join(b.split()).replace(" *", "*").replace("* ", "*")
    if begriff.startswith("*"):
        b = "*" + b.lstrip("*")
    links = r"\w*" if b.startswith("*") else r"\b"
    rechts = r"\w*" if b.endswith("*") else r"\b"
    kern = r"\s+".join(re.escape(t) for t in b.strip("*").split())
    return re.compile(links + kern + rechts)


_KOMPILIERT = {kat: [(_muster(b), b, 2.0 if art == "stark" else 1.0)
                     for art in ("stark", "schwach") for b in begriffe[art]]
               for kat, begriffe in KATEGORIEN.items()}


@dataclass
class Ergebnis:
    kategorien: list[str]                         # alle ab MINDESTPUNKTE, beste zuerst
    haupt: str                                    # beste Kategorie oder "unklar"
    punkte: dict[str, float] = field(default_factory=dict)
    sicherheit: float = 0.0                       # Anteil der Hauptkategorie an allen Punkten (0-1)
    treffer: dict[str, list[str]] = field(default_factory=dict)   # welche Begriffe gefunden wurden


def klassifiziere_text(titel: str, text: str = "") -> Ergebnis:
    t_titel, t_text = normalisiere(titel), normalisiere(text)
    punkte: dict[str, float] = {}
    treffer: dict[str, list[str]] = defaultdict(list)
    for kat, muster in _KOMPILIERT.items():
        summe = 0.0
        for rx, begriff, gewicht in muster:
            n_titel = min(len(rx.findall(t_titel)), MAX_TREFFER_JE_BEGRIFF)
            n_text = min(len(rx.findall(t_text)), MAX_TREFFER_JE_BEGRIFF)
            if n_titel or n_text:
                summe += gewicht * (TITEL_GEWICHT * n_titel + n_text)
                treffer[kat].append(begriff)
        if summe:
            punkte[kat] = summe
    gueltig = sorted((k for k, p in punkte.items() if p >= MINDESTPUNKTE), key=lambda k: (-punkte[k], k))
    gesamt = sum(punkte.values())
    haupt = gueltig[0] if gueltig else UNKLAR
    return Ergebnis(gueltig, haupt, punkte, round(punkte[haupt] / gesamt, 3) if gueltig else 0.0, dict(treffer))


def klassifiziere(m: Meldung) -> Ergebnis:
    return klassifiziere_text(m.titel, m.text)


def klassifiziere_alle(meldungen: list[Meldung]) -> pd.DataFrame:
    """Tabelle: id, kategorie (Haupt), alle_kategorien (durch ';' getrennt), sicherheit."""
    zeilen = []
    for m in meldungen:
        e = klassifiziere(m)
        zeilen.append({"id": m.id, "kategorie": e.haupt, "alle_kategorien": ";".join(e.kategorien),
                       "sicherheit": e.sicherheit})
    return pd.DataFrame(zeilen, columns=["id", "kategorie", "alle_kategorien", "sicherheit"])


# ===========================================================================
# Bewerten
# ===========================================================================
def bewerte(vorhersage: list[str], wahrheit: list[str]) -> pd.DataFrame:
    """Je Kategorie: Genauigkeit (precision = wie oft stimmt die Vorhersage 'X'),
    Trefferquote (recall = wie viele echte 'X' wurden gefunden), F1 (Mittel aus beiden), Anzahl.
    Letzte Zeile 'gesamt': Anteil komplett richtiger Vorhersagen."""
    if len(vorhersage) != len(wahrheit):
        raise ValueError("vorhersage und wahrheit muessen gleich lang sein")
    zeilen = []
    for k in sorted(set(wahrheit) | set(vorhersage)):
        tp = sum(1 for v, w in zip(vorhersage, wahrheit) if v == k and w == k)
        fp = sum(1 for v, w in zip(vorhersage, wahrheit) if v == k and w != k)
        fn = sum(1 for v, w in zip(vorhersage, wahrheit) if v != k and w == k)
        p = tp / (tp + fp) if tp + fp else float("nan")
        r = tp / (tp + fn) if tp + fn else float("nan")
        f1 = 2 * p * r / (p + r) if tp else 0.0
        zeilen.append({"kategorie": k, "genauigkeit": p, "trefferquote": r, "f1": f1, "anzahl": tp + fn})
    richtig = sum(1 for v, w in zip(vorhersage, wahrheit) if v == w)
    zeilen.append({"kategorie": "gesamt", "genauigkeit": richtig / len(wahrheit) if wahrheit else float("nan"),
                   "trefferquote": float("nan"), "f1": float("nan"), "anzahl": len(wahrheit)})
    return pd.DataFrame(zeilen).set_index("kategorie").round(3)


# ===========================================================================
# Lernen: Naive Bayes
# ===========================================================================
class LernenderKlassifikator:
    """Multinomiales Naive Bayes mit Laplace-Glaettung.
    Idee: P(Kategorie | Woerter) ist proportional zu P(Kategorie) * Produkt P(Wort | Kategorie).
    Gerechnet wird mit Logarithmen, damit die kleinen Wahrscheinlichkeiten nicht auf 0 fallen."""

    def __init__(self, glaettung: float = 1.0):
        self.glaettung = glaettung
        self.log_prior: dict[str, float] = {}
        self.log_wort: dict[str, dict[str, float]] = {}
        self.log_unbekannt: dict[str, float] = {}

    def lerne(self, texte: list[str], kategorien: list[str]) -> "LernenderKlassifikator":
        if len(texte) != len(kategorien) or not texte:
            raise ValueError("texte und kategorien muessen gleich lang und nicht leer sein")
        zaehler: dict[str, Counter] = defaultdict(Counter)
        for t, k in zip(texte, kategorien):
            zaehler[k].update(woerter(t))
        vokabular = set().union(*zaehler.values())
        n = len(texte)
        haeufigkeit = Counter(kategorien)
        for k, c in zaehler.items():
            gesamt = sum(c.values()) + self.glaettung * (len(vokabular) + 1)
            self.log_prior[k] = math.log(haeufigkeit[k] / n)
            self.log_wort[k] = {w: math.log((c[w] + self.glaettung) / gesamt) for w in vokabular}
            self.log_unbekannt[k] = math.log(self.glaettung / gesamt)
        self.vokabular = vokabular
        return self

    def wahrscheinlichkeiten(self, text: str) -> dict[str, float]:
        if not self.log_prior:
            raise RuntimeError("Erst lerne() aufrufen")
        ws = [w for w in woerter(text) if w in self.vokabular]
        log_p = {k: self.log_prior[k] + sum(self.log_wort[k].get(w, self.log_unbekannt[k]) for w in ws)
                 for k in self.log_prior}
        hoechst = max(log_p.values())
        roh = {k: math.exp(v - hoechst) for k, v in log_p.items()}
        summe = sum(roh.values())
        return {k: v / summe for k, v in roh.items()}

    def vorhersage(self, texte: list[str]) -> list[str]:
        return [max(p.items(), key=lambda kv: (kv[1], kv[0]))[0]
                for p in (self.wahrscheinlichkeiten(t) for t in texte)]


def kreuzvalidierung(texte: list[str], kategorien: list[str], teile: int = 5, seed: int = 0) -> pd.DataFrame:
    """Ehrliche Messung des lernenden Modells: in 'teile' Stuecke teilen, jeweils auf den anderen
    lernen und auf dem zurueckgehaltenen Stueck pruefen. Ergebnis wie bewerte()."""
    import random
    idx = list(range(len(texte)))
    random.Random(seed).shuffle(idx)
    vorhersage = [None] * len(texte)
    for f in range(teile):
        test = idx[f::teile]
        train = [i for i in idx if i not in set(test)]
        modell = LernenderKlassifikator().lerne([texte[i] for i in train], [kategorien[i] for i in train])
        for i, v in zip(test, modell.vorhersage([texte[i] for i in test])):
            vorhersage[i] = v
    return bewerte(vorhersage, kategorien)
