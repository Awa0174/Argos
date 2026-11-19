"""
60  Geopolitical Scenario Engine
================================

Fuer ein Ereignis mehrere Zukunftsszenarien aufstellen - jedes mit KLAREN, UEBERPRUEFBAREN
Bedingungen und einer Frist. Spaeter laesst sich dann objektiv sagen, welches eingetreten ist,
und ueber viele Analysen messen, wie gut deine Wahrscheinlichkeiten waren (Kalibrierung).

Bausteine:
  Bedingung   indikator, operator, wert, frist   z. B. ("zoll_us_cn_prozent", ">=", 50, "2025-12-31")
              Ein Szenario ist EINGETRETEN, wenn alle Bedingungen bis zu ihrer Frist erfuellt wurden,
              und AUSGESCHLOSSEN, sobald eine Frist ohne Erfuellung abgelaufen ist.
  Szenario    name, wahrscheinlichkeit, bedingungen, wirkungen {"GLD": +3.0, "SPY": -5.0} (in % bis Frist)
              rest=True fuer das Auffang-Szenario "keines der anderen" (braucht keine Bedingungen).
  Hinweis     ein Fruehindikator (Signpost): wenn er eintritt, werden Szenarien mit Faktoren
              hoch- oder heruntergewichtet (Bayes: Faktor = wie viel wahrscheinlicher der Hinweis
              in diesem Szenario ist).
  Analyse     frage, erstellt, frist, szenarien, hinweise

Beobachtungen sind eine Tabelle datum, indikator, wert (Zahl oder Text). Nur Zeilen mit
datum <= Stichtag werden benutzt.

SzenarioBuch speichert Analysen in einer JSON-Datei. Gespeicherte Analysen sind mit einer
Pruefsumme versiegelt: Spaeteres Schoenrechnen faellt auf (pruefe_unveraendert()).
"""
from __future__ import annotations

import hashlib
import json
import math
import operator
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pandas as pd

OPERATOREN = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le,
              "==": operator.eq, "!=": operator.ne}


def _tag(wert) -> pd.Timestamp:
    t = pd.Timestamp(wert)
    return (t.tz_convert("UTC").tz_localize(None) if t.tzinfo else t).normalize()


def _gleich_typ(a, b):
    """Zahlen als Zahl vergleichen, sonst als Text."""
    try:
        return float(a), float(b)
    except (TypeError, ValueError):
        return str(a).strip().lower(), str(b).strip().lower()


@dataclass
class Bedingung:
    indikator: str
    operator: str
    wert: object
    frist: str
    beschreibung: str = ""

    def erfuellt_bis(self, beobachtungen: pd.DataFrame, am) -> bool:
        """Gab es bis min(am, frist) eine Beobachtung, die die Bedingung erfuellt?"""
        grenze = min(_tag(am), _tag(self.frist))
        b = beobachtungen[(beobachtungen["indikator"] == self.indikator) & (beobachtungen["datum"] <= grenze)]
        vergleich = OPERATOREN[self.operator]
        for w in b["wert"]:
            links, rechts = _gleich_typ(w, self.wert)
            if type(links) is type(rechts) and vergleich(links, rechts):
                return True
        return False

    def status(self, beobachtungen: pd.DataFrame, am) -> str:
        if self.erfuellt_bis(beobachtungen, am):
            return "erfuellt"
        return "verfehlt" if _tag(am) > _tag(self.frist) else "offen"

    def text(self) -> str:
        return self.beschreibung or f"{self.indikator} {self.operator} {self.wert} bis {self.frist}"


@dataclass
class Szenario:
    name: str
    wahrscheinlichkeit: float
    bedingungen: list[Bedingung] = field(default_factory=list)
    wirkungen: dict[str, float] = field(default_factory=dict)
    rest: bool = False
    beschreibung: str = ""


@dataclass
class Hinweis:
    indikator: str
    operator: str
    wert: object
    faktoren: dict[str, float]
    beschreibung: str = ""

    def eingetreten(self, beobachtungen: pd.DataFrame, am) -> bool:
        return Bedingung(self.indikator, self.operator, self.wert, str(_tag(am).date())).erfuellt_bis(beobachtungen, am)


@dataclass
class Analyse:
    id: str
    frage: str
    erstellt: str
    frist: str
    szenarien: list[Szenario]
    hinweise: list[Hinweis] = field(default_factory=list)
    ereignis_id: str = ""

    # ---- Speichern / Laden -------------------------------------------------
    def als_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def aus_dict(cls, d: dict) -> "Analyse":
        szen = [Szenario(**{**s, "bedingungen": [Bedingung(**b) for b in s["bedingungen"]]}) for s in d["szenarien"]]
        hinw = [Hinweis(**h) for h in d.get("hinweise", [])]
        return cls(**{**d, "szenarien": szen, "hinweise": hinw})

    def pruefsumme(self) -> str:
        return hashlib.sha256(json.dumps(self.als_dict(), sort_keys=True, default=str).encode()).hexdigest()


def leere_beobachtungen() -> pd.DataFrame:
    return pd.DataFrame({"datum": pd.Series(dtype="datetime64[ns]"), "indikator": pd.Series(dtype=str),
                         "wert": pd.Series(dtype=object)})


def lade_beobachtungen(pfad_oder_tabelle) -> pd.DataFrame:
    t = (pfad_oder_tabelle.copy() if isinstance(pfad_oder_tabelle, pd.DataFrame)
         else pd.read_csv(pfad_oder_tabelle, dtype=str, keep_default_na=False, comment="#"))
    fehlend = {"datum", "indikator", "wert"} - set(t.columns)
    if fehlend:
        raise ValueError(f"Beobachtungen: Spalten fehlen: {', '.join(sorted(fehlend))}")
    t["datum"] = [_tag(d) for d in t["datum"]]
    return t


# ===========================================================================
# Pruefen
# ===========================================================================
def pruefe(analyse: Analyse) -> dict[str, list[str]]:
    """Rueckgabe {'fehler': [...], 'warnungen': [...]}. Mit Fehlern wird nicht gespeichert."""
    f, w = [], []
    s = analyse.szenarien
    if not 2 <= len(s) <= 8:
        f.append(f"{len(s)} Szenarien - sinnvoll sind 2 bis 8")
    namen = [x.name for x in s]
    if len(set(namen)) != len(namen):
        f.append("Szenario-Namen doppelt")
    summe = sum(x.wahrscheinlichkeit for x in s)
    if abs(summe - 1.0) > 0.001:
        f.append(f"Wahrscheinlichkeiten ergeben {summe:.3f} statt 1")
    for x in s:
        if not 0 < x.wahrscheinlichkeit < 1:
            f.append(f"'{x.name}': Wahrscheinlichkeit {x.wahrscheinlichkeit} - 0 und 1 sind keine Prognose")
        if not x.rest and not x.bedingungen:
            f.append(f"'{x.name}': keine Bedingung - nicht ueberpruefbar")
        for b in x.bedingungen:
            if b.operator not in OPERATOREN:
                f.append(f"'{x.name}': Operator '{b.operator}' unbekannt")
            if not str(b.indikator).strip():
                f.append(f"'{x.name}': Bedingung ohne Indikator")
            try:
                if _tag(b.frist) > _tag(analyse.frist):
                    f.append(f"'{x.name}': Frist {b.frist} liegt nach der Frist der Analyse")
                if _tag(b.frist) <= _tag(analyse.erstellt):
                    f.append(f"'{x.name}': Frist {b.frist} liegt nicht in der Zukunft")
            except (ValueError, TypeError):
                f.append(f"'{x.name}': Frist '{b.frist}' ist kein Datum")
    reste = [x for x in s if x.rest]
    if len(reste) > 1:
        f.append("Mehr als ein Rest-Szenario")
    if not reste:
        w.append("Kein Rest-Szenario ('keines der anderen'). Die Szenarien muessen dann ALLE Faelle abdecken.")
    assets = [set(x.wirkungen) for x in s]
    if assets and any(a != assets[0] for a in assets):
        w.append("Nicht jedes Szenario nennt Wirkungen fuer dieselben Werte")
    for h in analyse.hinweise:
        for name, faktor in h.faktoren.items():
            if name not in namen:
                f.append(f"Hinweis '{h.indikator}': Szenario '{name}' gibt es nicht")
            if faktor <= 0:
                f.append(f"Hinweis '{h.indikator}': Faktor muss > 0 sein")
    return {"fehler": f, "warnungen": w}


# ===========================================================================
# Auswerten
# ===========================================================================
def szenario_status(analyse: Analyse, beobachtungen: pd.DataFrame, am) -> pd.Series:
    """Je Szenario: eingetreten / ausgeschlossen / offen."""
    status = {}
    for s in analyse.szenarien:
        if s.rest:
            continue
        st = [b.status(beobachtungen, am) for b in s.bedingungen]
        status[s.name] = ("ausgeschlossen" if "verfehlt" in st
                          else "eingetreten" if all(x == "erfuellt" for x in st) else "offen")
    for s in analyse.szenarien:
        if s.rest:
            if "eingetreten" in status.values():
                status[s.name] = "ausgeschlossen"
            elif _tag(am) > _tag(analyse.frist):
                status[s.name] = "eingetreten"
            else:
                status[s.name] = "offen"
    return pd.Series(status)[[s.name for s in analyse.szenarien]]


def aktuelle_wahrscheinlichkeiten(analyse: Analyse, beobachtungen: pd.DataFrame | None = None, am=None) -> pd.DataFrame:
    """Ausgangswahrscheinlichkeiten, angepasst an das, was bis 'am' passiert ist:
      ausgeschlossen -> 0;  eingetreten -> nur noch die eingetretenen;
      eingetretene Hinweise -> mal Faktor;  danach wieder auf Summe 1 gebracht.
    Rueckgabe: szenario, vorher, jetzt, status, hinweise."""
    beobachtungen = leere_beobachtungen() if beobachtungen is None else beobachtungen
    am = analyse.erstellt if am is None else am
    status = szenario_status(analyse, beobachtungen, am)
    vorher = pd.Series({s.name: s.wahrscheinlichkeit for s in analyse.szenarien})
    jetzt = vorher.copy()
    genutzt = {n: [] for n in jetzt.index}
    for h in analyse.hinweise:
        if h.eingetreten(beobachtungen, am):
            for name, faktor in h.faktoren.items():
                jetzt[name] *= faktor
                genutzt[name].append(f"{h.beschreibung or h.indikator} x{faktor:g}")
    if (status == "eingetreten").any():
        jetzt[status != "eingetreten"] = 0.0
    jetzt[status == "ausgeschlossen"] = 0.0
    if jetzt.sum() <= 0:
        raise ValueError(f"Analyse {analyse.id}: alle Szenarien ausgeschlossen - die Szenarien decken nicht "
                         f"alle Faelle ab (Rest-Szenario fehlt?)")
    jetzt = jetzt / jetzt.sum()
    return pd.DataFrame({"szenario": vorher.index, "vorher": vorher.values, "jetzt": jetzt.values,
                         "status": status.values, "hinweise": ["; ".join(genutzt[n]) for n in vorher.index]})


def erwartete_wirkung(analyse: Analyse, wahrscheinlichkeiten: pd.Series | None = None) -> pd.DataFrame:
    """Je Wert (z. B. GLD): erwartete Wirkung = Summe(p * Wirkung), dazu schlechtester und bester Fall.
    Fehlt bei einem Szenario eine Wirkung, zaehlt sie als 0."""
    p = (pd.Series({s.name: s.wahrscheinlichkeit for s in analyse.szenarien})
         if wahrscheinlichkeiten is None else wahrscheinlichkeiten)
    assets = sorted({a for s in analyse.szenarien for a in s.wirkungen})
    zeilen = []
    for a in assets:
        werte = pd.Series({s.name: s.wirkungen.get(a, 0.0) for s in analyse.szenarien})
        moeglich = werte[p.reindex(werte.index).fillna(0) > 0]
        zeilen.append({"wert": a, "erwartet": float((werte * p.reindex(werte.index).fillna(0)).sum()),
                       "schlechtester_fall": float(moeglich.min()), "bester_fall": float(moeglich.max())})
    return pd.DataFrame(zeilen, columns=["wert", "erwartet", "schlechtester_fall", "bester_fall"])


# ===========================================================================
# Gedaechtnis und Kalibrierung
# ===========================================================================
class SzenarioBuch:
    """Speichert Analysen versiegelt in einer JSON-Datei (Standard: szenarien_buch.json).
    Einmal gespeichert, wird eine Analyse nie mehr veraendert; aufgeloest wird in einem
    eigenen Eintrag. So bleibt ehrlich, was du VORHER gedacht hast."""

    def __init__(self, pfad: str | Path = "szenarien_buch.json"):
        self.pfad = Path(pfad)
        self.daten = (json.loads(self.pfad.read_text(encoding="utf-8")) if self.pfad.exists()
                      else {"analysen": {}, "aufloesungen": {}})

    def _schreiben(self):
        tmp = self.pfad.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.daten, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        tmp.replace(self.pfad)

    def speichern(self, analyse: Analyse) -> list[str]:
        """Prueft und speichert. Gibt Warnungen zurueck; bei Fehlern ValueError."""
        if analyse.id in self.daten["analysen"]:
            raise ValueError(f"Analyse '{analyse.id}' gibt es schon. Neue Einschaetzung = neue id "
                             f"(z. B. '{analyse.id}_v2'), die alte bleibt stehen.")
        ergebnis = pruefe(analyse)
        if ergebnis["fehler"]:
            raise ValueError("Analyse hat Fehler:\n  " + "\n  ".join(ergebnis["fehler"]))
        self.daten["analysen"][analyse.id] = {"analyse": analyse.als_dict(), "pruefsumme": analyse.pruefsumme(),
                                              "gespeichert": pd.Timestamp.now(tz="UTC").isoformat()}
        self._schreiben()
        return ergebnis["warnungen"]

    def analyse(self, id: str) -> Analyse:
        return Analyse.aus_dict(self.daten["analysen"][id]["analyse"])

    def alle(self) -> list[Analyse]:
        return [Analyse.aus_dict(e["analyse"]) for e in self.daten["analysen"].values()]

    def pruefe_unveraendert(self) -> list[str]:
        """Liste der Analysen, deren Inhalt nicht mehr zur Pruefsumme passt (nachtraeglich geaendert)."""
        return [i for i, e in self.daten["analysen"].items()
                if Analyse.aus_dict(e["analyse"]).pruefsumme() != e["pruefsumme"]]

    def aufloesen(self, id: str, szenario: str, am, notiz: str = ""):
        if id in self.daten["aufloesungen"]:
            raise ValueError(f"Analyse '{id}' ist schon aufgeloest")
        a = self.analyse(id)
        if szenario not in [s.name for s in a.szenarien]:
            raise ValueError(f"Szenario '{szenario}' gibt es in '{id}' nicht")
        self.daten["aufloesungen"][id] = {"szenario": szenario, "am": str(_tag(am).date()), "notiz": notiz}
        self._schreiben()

    def automatisch_aufloesen(self, beobachtungen: pd.DataFrame, am) -> list[str]:
        """Loest alle offenen Analysen auf, bei denen genau ein Szenario eingetreten ist."""
        erledigt = []
        for a in self.alle():
            if a.id in self.daten["aufloesungen"]:
                continue
            st = szenario_status(a, beobachtungen, am)
            eingetreten = st[st == "eingetreten"].index.tolist()
            if len(eingetreten) == 1:
                self.aufloesen(a.id, eingetreten[0], am, "automatisch aus Beobachtungen")
                erledigt.append(a.id)
        return erledigt

    def kalibrierung(self) -> dict:
        """Wie gut waren die URSPRUENGLICHEN Wahrscheinlichkeiten?
          brier       Mittel ueber Analysen von Summe((p - eingetreten)^2); 0 = perfekt
          brier_naiv  dasselbe fuer 'alle Szenarien gleich wahrscheinlich' (Vergleich!)
          skill       1 - brier/brier_naiv  (> 0: besser als naiv)
          log_score   Mittel von -ln(p des eingetretenen Szenarios); kleiner = besser
          tabelle     Zuverlaessigkeit: in Gruppen nach Wahrscheinlichkeit, wie oft trat es ein?
        Mit wenigen (< 20) aufgeloesten Analysen sind diese Zahlen Zufall - weiter sammeln."""
        zeilen, brier, naiv, logs = [], [], [], []
        for id, auf in self.daten["aufloesungen"].items():
            a = self.analyse(id)
            n = len(a.szenarien)
            b = sum((s.wahrscheinlichkeit - (s.name == auf["szenario"])) ** 2 for s in a.szenarien)
            brier.append(b)
            naiv.append(sum((1 / n - (s.name == auf["szenario"])) ** 2 for s in a.szenarien))
            p_wahr = next(s.wahrscheinlichkeit for s in a.szenarien if s.name == auf["szenario"])
            logs.append(-math.log(max(p_wahr, 1e-6)))
            zeilen += [{"p": s.wahrscheinlichkeit, "eingetreten": float(s.name == auf["szenario"])}
                       for s in a.szenarien]
        if not brier:
            return {"anzahl": 0}
        t = pd.DataFrame(zeilen)
        t["gruppe"] = pd.cut(t["p"], [0, 0.1, 0.25, 0.4, 0.6, 0.75, 0.9, 1.0], include_lowest=True)
        tabelle = t.groupby("gruppe", observed=True).agg(szenarien=("p", "size"), mittel_p=("p", "mean"),
                                                         trefferquote=("eingetreten", "mean")).reset_index()
        bm, nm = sum(brier) / len(brier), sum(naiv) / len(naiv)
        return {"anzahl": len(brier), "brier": bm, "brier_naiv": nm, "skill": 1 - bm / nm if nm > 0 else float("nan"),
                "log_score": sum(logs) / len(logs), "tabelle": tabelle}
