"""
84  LLM Event Extraction - aus Nachrichten werden strukturierte Ereignisse
=====================================================================

Eine Meldung ("Die Fed hebt den Leitzins um 0,25 Prozentpunkte an ...") wird zu
Datensaetzen: Typ, Akteure, Zahlen, woertliches Zitat, Zeitpunkt der Verfuegbarkeit.

Zwei austauschbare Extraktoren mit derselben Schnittstelle  extrahiere(meldung) -> [Ereignis]:
  RegelExtraktor   Schlagwoerter (deutsch + englisch), offline, kostenlos, nachvollziehbar.
                   Grob, aber als Vergleichsmassstab Pflicht: Ein LLM muss in der Ablation
                   (Idee 90) zeigen, dass es die Prognose UEBER die Regeln hinaus verbessert.
  ClaudeExtraktor  Claude mit festem JSON-Schema. Schutz gegen erfundene Fakten: Jedes
                   Ereignis braucht ein Zitat, das WOERTLICH in der Meldung steht - sonst
                   wird es verworfen und gezaehlt (extraktor.verworfen).

Zeitregel (wie bei Makrodaten): Massgeblich ist, wann die Meldung VERFUEGBAR war, nicht
wann das LLM sie gelesen hat. Den Zeitpunkt liefert die Quelle (Meldung.veroeffentlicht),
nie das LLM. Nach Handelsschluss erschienene Meldungen zaehlen fuer den naechsten Handelstag.

Andock-Stelle fuer Kategorie E (Nachrichten): Der Nachrichten-Aggregator liefert Meldung-Objekte,
ereignis_merkmale() macht daraus taegliche Merkmale, ereignis_quelle() meldet sie im
MerkmalsKatalog an (Gruppe "E Nachrichten").
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

from modelle import llm
from modelle.merkmale import MerkmalsQuelle

TYPEN = ["zinspolitik", "inflation", "arbeitsmarkt", "wachstum", "uebernahme", "insolvenz",
         "konflikt", "sanktion", "zoelle", "rohstoff_angebot", "unternehmenszahlen",
         "regulierung", "sonstiges"]

SCHLAGWOERTER = {
    "zinspolitik": ["leitzins", "zinserhöhung", "zinssenkung", "notenbank", "federal reserve", "fed ",
                    "ezb", "ecb", "rate hike", "rate cut", "interest rate", "fomc"],
    "inflation": ["inflation", "verbraucherpreise", "consumer price", "cpi", "teuerung"],
    "arbeitsmarkt": ["arbeitslos", "payrolls", "jobs report", "unemployment", "beschäftigung"],
    "wachstum": ["bip", "gdp", "rezession", "recession", "konjunktur"],
    "uebernahme": ["übernahme", "takeover", "acquisition", "acquire", "fusion", "merger"],
    "insolvenz": ["insolvenz", "bankrott", "bankruptcy", "chapter 11", "zahlungsunfähig"],
    "konflikt": ["angriff", "krieg", "militär", "attack", "warfare", "at war", "missile", "rakete", "invasion"],
    "sanktion": ["sanktion", "sanction", "embargo"],
    "zoelle": ["zoll", "zölle", "tariff", "importabgabe"],
    "rohstoff_angebot": ["förderung", "opec", "produktionskürzung", "output cut", "pipeline", "mine "],
    "unternehmenszahlen": ["quartalszahlen", "umsatz", "gewinn je aktie", "earnings", "revenue", "guidance"],
    "regulierung": ["gesetz", "regulierung", "regulation", "verordnung", "aufsicht", "sec "],
}


@dataclass
class Meldung:
    id: str
    text: str
    veroeffentlicht: pd.Timestamp          # wann die Meldung oeffentlich war (UTC)
    titel: str = ""
    quelle: str = ""                       # z. B. "Reuters", "federalreserve.gov"
    sprache: str = ""

    def __post_init__(self):
        t = pd.Timestamp(self.veroeffentlicht)
        self.veroeffentlicht = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


@dataclass
class Ereignis:
    typ: str
    beschreibung: str
    zitat: str                             # woertlich aus der Meldung
    meldung_id: str
    verfuegbar: pd.Timestamp               # = Meldung.veroeffentlicht, nie vom LLM
    akteure: list[str] = field(default_factory=list)
    zahlen: list[dict] = field(default_factory=list)   # {"groesse", "wert", "einheit"}
    tendenz: int = 0                       # +1 straffer/positiver, -1 lockerer/negativer, 0 unklar
    sicherheit: float = 0.5                # wie eindeutig die Meldung ist (nicht: wie wichtig)
    extraktor: str = ""


# ===========================================================================
# Regel-Extraktor
# ===========================================================================
_SATZ = re.compile(r"(?<=[.!?])\s+")
_ZAHL = re.compile(r"(-?\d+(?:[.,]\d+)?)\s*(%|prozent|percent|basispunkte|basis points|bp|prozentpunkte)",
                   re.IGNORECASE)
_POSITIV = ["anheb", "angehoben", "erhöh", "hike", "raise", "steig", "gestiegen", "rise", "stärker", "higher"]
_NEGATIV = ["senk", "gesenkt", "cut", "lower", "fall", "gefallen", "sink", "gesunken", "schwächer",
            "weaker", "kürz", "gekürzt"]


class RegelExtraktor:
    name = "regeln"

    def extrahiere(self, m: Meldung) -> list[Ereignis]:
        aus, gesehen = [], set()
        for satz in _SATZ.split(m.text):
            klein = f" {satz.lower()} "
            for typ, woerter in SCHLAGWOERTER.items():
                if typ in gesehen or not any(w in klein for w in woerter):
                    continue
                gesehen.add(typ)
                zahlen = [{"groesse": typ, "wert": float(z.replace(",", ".")), "einheit": e.lower()}
                          for z, e in _ZAHL.findall(satz)]
                pos = any(w in klein for w in _POSITIV)
                neg = any(w in klein for w in _NEGATIV)
                aus.append(Ereignis(typ, satz.strip()[:200], satz.strip(), m.id, m.veroeffentlicht,
                                    zahlen=zahlen, tendenz=int(pos) - int(neg), sicherheit=0.3,
                                    extraktor=self.name))
        return aus


# ===========================================================================
# Claude-Extraktor
# ===========================================================================
SCHEMA = {
    "type": "object",
    "properties": {
        "ereignisse": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "typ": {"type": "string", "enum": TYPEN},
                    "beschreibung": {"type": "string"},
                    "zitat": {"type": "string"},
                    "akteure": {"type": "array", "items": {"type": "string"}},
                    "zahlen": {"type": "array", "items": {
                        "type": "object",
                        "properties": {"groesse": {"type": "string"}, "wert": {"type": "number"},
                                       "einheit": {"type": "string"}},
                        "required": ["groesse", "wert", "einheit"], "additionalProperties": False}},
                    "tendenz": {"type": "integer", "enum": [-1, 0, 1]},
                    "sicherheit": {"type": "number"},
                },
                "required": ["typ", "beschreibung", "zitat", "akteure", "zahlen", "tendenz", "sicherheit"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["ereignisse"],
    "additionalProperties": False,
}

SYSTEM = (
    "Du extrahierst wirtschaftlich relevante Ereignisse aus genau einer Nachrichtenmeldung. "
    "Nimm nur auf, was die Meldung selbst als Tatsache berichtet; keine Prognosen, keine eigenen "
    "Schlussfolgerungen, kein Hintergrundwissen. Fuer jedes Ereignis: 'zitat' ist ein woertlicher, "
    "zusammenhaengender Ausschnitt aus der Meldung (mindestens ein halber Satz), der das Ereignis belegt. "
    "'tendenz': +1 = straffere Geldpolitik, hoehere Preise, staerkere Daten oder Eskalation; -1 = das "
    "Gegenteil; 0 = unklar. 'sicherheit' zwischen 0 und 1: wie eindeutig die Meldung das Ereignis "
    "bestaetigt (Geruecht 0.2, offizielle Bekanntgabe 0.9). Gibt es nichts Relevantes, liefere eine leere Liste."
)


class ClaudeExtraktor:
    """client: anthropic.Anthropic() oder ein Ersatz fuer Tests. Ohne Angabe aus der Umgebung."""
    name = "claude"

    def __init__(self, client=None, modell: str = llm.MODELL, effort: str = "medium", cache=llm.CACHE_ORDNER):
        self.client = client
        self.modell = modell
        self.effort = effort
        self.cache = cache
        self.verworfen: list[dict] = []

    def extrahiere(self, m: Meldung) -> list[Ereignis]:
        if self.client is None:
            self.client = llm.client_aus_umgebung()
        inhalt = f"Titel: {m.titel}\nQuelle: {m.quelle}\n\nMeldung:\n{m.text}"
        daten = llm.json_anfrage(self.client, SYSTEM, inhalt, SCHEMA, self.modell, self.effort,
                                 max_tokens=8000, cache=self.cache)
        aus = []
        for e in daten.get("ereignisse", []):
            if e.get("typ") not in TYPEN or not llm.zitat_vorhanden(e.get("zitat", ""), m.text):
                self.verworfen.append({"meldung": m.id, **e})
                continue
            aus.append(Ereignis(e["typ"], e["beschreibung"], e["zitat"], m.id, m.veroeffentlicht,
                                list(e.get("akteure", [])), list(e.get("zahlen", [])),
                                int(e.get("tendenz", 0)), float(np.clip(e.get("sicherheit", 0.5), 0, 1)),
                                extraktor=f"{self.name}:{self.modell}"))
        return aus


def extrahiere_alle(meldungen: list[Meldung], extraktor) -> pd.DataFrame:
    """Alle Meldungen -> Tabelle (eine Zeile je Ereignis)."""
    zeilen = [asdict(e) for m in meldungen for e in extraktor.extrahiere(m)]
    spalten = list(Ereignis.__dataclass_fields__)
    return pd.DataFrame(zeilen, columns=spalten)


# ===========================================================================
# Ereignisse -> taegliche Merkmale (ohne Blick in die Zukunft)
# ===========================================================================
def handelstag_fuer(zeitpunkte: pd.Series, handelstage: pd.DatetimeIndex,
                    schluss_utc: str = "20:00") -> pd.Series:
    """Erster Handelstag, an dessen Schluss die Meldung schon bekannt war.
    Vor 'schluss_utc' (US-Schluss 16:00 New York ~ 20:00/21:00 UTC) -> derselbe Tag, sonst der naechste.
    Vorsichtshalber Standard 20:00 UTC (Sommerzeit-Schluss)."""
    t = pd.to_datetime(zeitpunkte, utc=True)
    stunde, minute = map(int, schluss_utc.split(":"))
    grenze = t.dt.normalize() + pd.Timedelta(hours=stunde, minutes=minute)
    tag = t.dt.normalize().dt.tz_localize(None)
    tag = tag.where(t < grenze, tag + pd.Timedelta(days=1))
    pos = handelstage.searchsorted(tag.values, side="left")
    return pd.Series([handelstage[p] if p < len(handelstage) else pd.NaT for p in pos], index=zeitpunkte.index)


def ereignis_merkmale(tabelle: pd.DataFrame, handelstage: pd.DatetimeIndex, fenster: int = 5,
                      typen: list[str] | None = None, schluss_utc: str = "20:00") -> pd.DataFrame:
    """Je Typ: Anzahl Ereignisse und Summe (tendenz * sicherheit) der letzten 'fenster' Handelstage.
    Dubletten (gleiche Meldung, gleicher Typ) zaehlen einmal - echte Dubletten-Erkennung ueber
    Agenturen hinweg ist Aufgabe von Kategorie E (Idee 43)."""
    typen = typen or TYPEN
    m = pd.DataFrame(0.0, index=handelstage, columns=[f"{t}_anzahl" for t in typen] +
                     [f"{t}_tendenz" for t in typen])
    if tabelle.empty:
        return m
    t = tabelle.drop_duplicates(["meldung_id", "typ"]).copy()
    t["tag"] = handelstag_fuer(t["verfuegbar"], handelstage, schluss_utc).values
    t = t.dropna(subset=["tag"])
    t["gewicht"] = t["tendenz"] * t["sicherheit"]
    for typ in typen:
        teil = t[t["typ"] == typ]
        if teil.empty:
            continue
        m[f"{typ}_anzahl"] = teil.groupby("tag").size().reindex(handelstage, fill_value=0)
        m[f"{typ}_tendenz"] = teil.groupby("tag")["gewicht"].sum().reindex(handelstage, fill_value=0.0)
    return m.rolling(fenster, min_periods=1).sum()


def ereignis_quelle(tabelle: pd.DataFrame, name: str = "news", gruppe: str = "E Nachrichten",
                    **kw) -> MerkmalsQuelle:
    """Fuer den MerkmalsKatalog. Zeilen, deren Meldung erst nach dem Handelstag verfuegbar war,
    tauchen dort nicht auf - die Zuordnung uebernimmt ereignis_merkmale()."""
    return MerkmalsQuelle(name, lambda tage, daten: ereignis_merkmale(tabelle, tage, **kw), gruppe=gruppe,
                          beschreibung="Ereignisse aus Nachrichten (Idee 84)")
