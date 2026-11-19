"""
Grundlagen fuer das Geopolitik-Modul
====================================

Drei Dinge, die alle Ideen 51 bis 60 brauchen:

1. Zeitlogik: Ab welchem Handelstag darf eine politische Meldung in einer Entscheidung
   stecken? Gleiche Regel wie in makro_daten.verfuegbar_ab():
     - Meldung mit bekannter Uhrzeit VOR 16:00 New York an einem Handelstag -> derselbe Tag
       (Entscheidung zum Schlusskurs, gehandelt wird am naechsten Morgen).
     - Danach, am Wochenende/Feiertag oder Uhrzeit unbekannt -> naechster Handelstag.
   Uhrzeiten werden immer als UTC gespeichert. Ohne Zeitzone gilt eine Angabe als UTC.

2. Ereignisse: ein einheitliches Format (Klasse Ereignis) fuer alles, was politisch passiert,
   eingelesen aus einer eigenen CSV (lade_ereignisse) oder aus Meldungen des Nachrichtenmotors
   (aus_nachrichten, Kategorie E). Es gibt KEINE Abhaengigkeit vom Ordner nachrichten/.

3. Verknuepfungen: ein kleines Netz "Land -> Rohstoff -> Branche -> Unternehmen" mit
   Gewichten (z. B. Anteil an der Weltproduktion, Umsatzanteil). Damit beantworten 51, 52, 53
   und 58 die Frage "Wer ist betroffen und wie stark?".
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

BOERSENSCHLUSS = "16:00"
BOERSEN_ZONE = "America/New_York"

ARTEN = ("zoll", "sanktion", "exportkontrolle", "gesetz", "wahl", "konflikt",
         "diplomatie", "engpass", "sonstiges")


# ===========================================================================
# 1  Zeitlogik
# ===========================================================================
def nur_datum(text: str) -> bool:
    """'2025-04-02' -> True, '2025-04-02 20:00' -> False."""
    return bool(re.fullmatch(r"\s*\d{4}-\d{2}-\d{2}\s*", str(text)))


def zeitpunkt_utc(wert) -> pd.Timestamp:
    """Text oder Timestamp -> Zeitpunkt in UTC. Ohne Zeitzone gilt die Angabe als UTC."""
    t = pd.Timestamp(wert)
    if pd.isna(t):
        raise ValueError(f"Kein gueltiger Zeitpunkt: {wert!r}")
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def handelstag_fuer(zeitpunkte, handelstage: pd.DatetimeIndex, uhrzeit_bekannt=True) -> pd.DatetimeIndex:
    """Fuer jeden Zeitpunkt (UTC) den ersten Handelstag, an dessen Schlusskurs die Meldung
    schon bekannt war. uhrzeit_bekannt: ein Wert fuer alle oder eine Liste je Zeitpunkt.
    Nach dem letzten Handelstag der Liste oder vor ihrem Beginn: NaT."""
    handelstage = pd.DatetimeIndex(handelstage).normalize()
    zp = pd.DatetimeIndex([zeitpunkt_utc(z) for z in zeitpunkte])
    if isinstance(uhrzeit_bekannt, bool):
        uhrzeit_bekannt = [uhrzeit_bekannt] * len(zp)
    ny = zp.tz_convert(BOERSEN_ZONE)
    # Ereignisse, die zu einem Werktag VOR der Liste gehoeren, fallen weg, statt faelschlich
    # am ersten Tag der Liste zu landen (Feiertage sind hier unbekannt -> Werktage Mo-Fr).
    schluss = pd.Timestamp(BOERSENSCHLUSS).time()
    ergebnis = []
    for t_utc, t_ny, bekannt in zip(zp, ny, uhrzeit_bekannt):
        if bekannt:
            tag, gleicher_tag = pd.Timestamp(t_ny.date()), t_ny.time() < schluss
        else:
            # Nur ein Datum: Das Ereignis kann irgendwann an diesem Tag passiert sein
            # -> erst der Handelstag NACH diesem Kalendertag.
            tag, gleicher_tag = pd.Timestamp(t_utc.date()), False
        pos = handelstage.searchsorted(tag, side="left" if gleicher_tag else "right")
        naechster_werktag = pd.offsets.BDay(0).rollforward(tag if gleicher_tag else tag + pd.Timedelta(days=1))
        if pos == 0 and len(handelstage) and naechster_werktag < handelstage[0]:
            ergebnis.append(pd.NaT)          # gehoert zu einem Handelstag VOR der Liste
        else:
            ergebnis.append(handelstage[pos] if pos < len(handelstage) else pd.NaT)
    return pd.DatetimeIndex(ergebnis)


def auf_handelstage(werte: pd.Series, handelstage: pd.DatetimeIndex, uhrzeit_bekannt=True,
                    zusammenfassen: str = "sum", fuellen: float | None = 0.0) -> pd.Series:
    """Werte mit Zeitpunkt als Index (z. B. Staerke je Ereignis) -> eine Zahl je Handelstag.
    Mehrere Ereignisse, die am selben Handelstag verfuegbar werden, werden zusammengefasst
    (sum, max, mean ...). Tage ohne Ereignis bekommen 'fuellen' (None = NaN lassen)."""
    if len(werte) == 0:
        return pd.Series(fuellen, index=pd.DatetimeIndex(handelstage), dtype=float)
    tage = handelstag_fuer(werte.index, handelstage, uhrzeit_bekannt)
    s = pd.Series(werte.values, index=tage, dtype=float)
    s = s[s.index.notna()]
    s = s.groupby(level=0).agg(zusammenfassen)
    s = s.reindex(pd.DatetimeIndex(handelstage).normalize())
    return s if fuellen is None else s.fillna(fuellen)


def zustand_auf_handelstage(werte: pd.Series, handelstage: pd.DatetimeIndex, uhrzeit_bekannt=True) -> pd.Series:
    """Fuer ZUSTAENDE (z. B. 'Risiko nach dem letzten Statuswechsel'), nicht fuer einzelne Ereignisse:
    Je Handelstag gilt der letzte Wert, der bis dahin bekannt war - auch wenn er VOR Beginn der
    Liste entstanden ist. Vor dem allerersten Wert: NaN."""
    handelstage = pd.DatetimeIndex(handelstage).normalize()
    if len(werte) == 0 or len(handelstage) == 0:
        return pd.Series(float("nan"), index=handelstage)
    erster = min(zeitpunkt_utc(z) for z in werte.index).tz_localize(None).normalize()
    davor = pd.bdate_range(min(erster, handelstage[0]) - pd.Timedelta(days=7), handelstage[0], inclusive="left")
    erweitert = davor.append(handelstage)
    s = auf_handelstage(werte, erweitert, uhrzeit_bekannt, zusammenfassen="last", fuellen=None)
    return s.ffill().reindex(handelstage)


# ===========================================================================
# 2  Ereignisse
# ===========================================================================
def _liste(wert) -> list[str]:
    if wert is None or (isinstance(wert, float) and pd.isna(wert)):
        return []
    if isinstance(wert, (list, tuple, set)):
        return [str(w).strip() for w in wert if str(w).strip()]
    return [w.strip() for w in str(wert).split(";") if w.strip()]


@dataclass
class Ereignis:
    """Ein politisches Ereignis. Laender als ISO-Kuerzel (US, CN, RU, DE, EU ...).
    staerke: 0 bis 1 (eigene Einschaetzung: 0.2 klein, 0.5 deutlich, 1.0 extrem)."""
    id: str
    zeitpunkt: pd.Timestamp                  # erste Veroeffentlichung, UTC
    art: str
    titel: str
    akteur: str = ""                         # wer handelt (z. B. US)
    ziel: list[str] = field(default_factory=list)       # gegen wen (z. B. CN)
    rohstoffe: list[str] = field(default_factory=list)
    branchen: list[str] = field(default_factory=list)
    unternehmen: list[str] = field(default_factory=list)
    staerke: float = 0.5
    quelle: str = ""
    primaerquelle: bool = False              # Regierungsdokument, Amtsblatt, Gesetzestext ...
    url: str = ""
    uhrzeit_bekannt: bool = True

    def __post_init__(self):
        self.zeitpunkt = zeitpunkt_utc(self.zeitpunkt)
        if self.art not in ARTEN:
            raise ValueError(f"Ereignis {self.id}: unbekannte Art '{self.art}'. Erlaubt: {', '.join(ARTEN)}")
        if not 0.0 <= float(self.staerke) <= 1.0:
            raise ValueError(f"Ereignis {self.id}: staerke muss zwischen 0 und 1 liegen, ist {self.staerke}")
        self.staerke = float(self.staerke)
        self.ziel, self.rohstoffe = _liste(self.ziel), _liste(self.rohstoffe)
        self.branchen, self.unternehmen = _liste(self.branchen), _liste(self.unternehmen)


EREIGNIS_SPALTEN = ["id", "zeitpunkt", "art", "titel", "akteur", "ziel", "rohstoffe", "branchen",
                    "unternehmen", "staerke", "quelle", "primaerquelle", "url"]


def _ja(wert) -> bool:
    return str(wert).strip().lower() in ("1", "ja", "true", "wahr", "x", "yes")


def lade_ereignisse(pfad: str | Path) -> list[Ereignis]:
    """Liest eine Ereignis-CSV (Trennzeichen Komma, Listen in einer Zelle mit ';' trennen).
    Pflichtspalten: id, zeitpunkt, art, titel. Fehler werden mit Zeilennummer gemeldet."""
    tabelle = pd.read_csv(pfad, dtype=str, keep_default_na=False, comment="#")
    fehlend = {"id", "zeitpunkt", "art", "titel"} - set(tabelle.columns)
    if fehlend:
        raise ValueError(f"{pfad}: Spalten fehlen: {', '.join(sorted(fehlend))}")
    ereignisse, fehler, ids = [], [], set()
    for nr, zeile in enumerate(tabelle.to_dict("records"), start=2):     # Zeile 1 = Kopf
        try:
            if zeile["id"] in ids:
                raise ValueError(f"id '{zeile['id']}' doppelt")
            ids.add(zeile["id"])
            ereignisse.append(Ereignis(
                id=zeile["id"], zeitpunkt=zeile["zeitpunkt"], art=zeile["art"].strip().lower(),
                titel=zeile["titel"], akteur=zeile.get("akteur", ""), ziel=zeile.get("ziel", ""),
                rohstoffe=zeile.get("rohstoffe", ""), branchen=zeile.get("branchen", ""),
                unternehmen=zeile.get("unternehmen", ""),
                staerke=float(zeile.get("staerke") or 0.5), quelle=zeile.get("quelle", ""),
                primaerquelle=_ja(zeile.get("primaerquelle", "")), url=zeile.get("url", ""),
                uhrzeit_bekannt=not nur_datum(zeile["zeitpunkt"])))
        except (ValueError, TypeError) as e:
            fehler.append(f"Zeile {nr}: {e}")
    if fehler:
        raise ValueError(f"{pfad} hat Fehler:\n  " + "\n  ".join(fehler))
    return sorted(ereignisse, key=lambda e: e.zeitpunkt)


def ereignisse_tabelle(ereignisse: list[Ereignis]) -> pd.DataFrame:
    zeilen = [{**e.__dict__, "ziel": ";".join(e.ziel), "rohstoffe": ";".join(e.rohstoffe),
               "branchen": ";".join(e.branchen), "unternehmen": ";".join(e.unternehmen)}
              for e in ereignisse]
    return pd.DataFrame(zeilen)


def ereignis_reihe(ereignisse: list[Ereignis], handelstage: pd.DatetimeIndex, art: str | None = None,
                   zusammenfassen: str = "sum") -> pd.Series:
    """Summe (oder max ...) der Staerke je Handelstag, nur Ereignisse, die da schon bekannt waren."""
    auswahl = [e for e in ereignisse if art is None or e.art == art]
    if not auswahl:
        return pd.Series(0.0, index=pd.DatetimeIndex(handelstage))
    werte = pd.Series([e.staerke for e in auswahl], index=[e.zeitpunkt for e in auswahl])
    return auf_handelstage(werte, handelstage, [e.uhrzeit_bekannt for e in auswahl], zusammenfassen)


# Muster, um Meldungen aus dem Nachrichtenmotor einer Art zuzuordnen (Deutsch und Englisch).
# Es sind regulaere Ausdruecke: \b = Wortgrenze (damit "war" nicht in "warning" gefunden wird).
# Deutsche Woerter ohne \b am Anfang, weil sie oft in Zusammensetzungen stecken ("Importzoelle").
# Reihenfolge = Vorrang: "Sanktionen gegen Chipexporte" ist eine Sanktion, keine Exportkontrolle.
SCHLUESSELWOERTER = {
    "sanktion": [r"sanktion", r"\bsanction", r"embargo", r"\bsdn\b", r"\basset freeze",
                 r"eingefroren", r"einreiseverbot", r"\bblacklist"],
    "exportkontrolle": [r"exportkontroll", r"exportverbot", r"exportbeschr[äa]nk", r"ausfuhrbeschr[äa]nk",
                        r"ausfuhrkontroll", r"\bexport controls?\b", r"\bexport ban", r"\bexport restriction",
                        r"\bentity list"],
    "zoll": [r"z[öo]ll(e|en|s)?(?!\w)", r"z[öo]lle", r"zollsatz", r"zollerh[öo]h", r"\btariffs?\b",
             r"\bdut(y|ies)\b", r"anti-?dumping", r"\bcountervailing", r"\bsection (301|232)\b"],
    "gesetz": [r"gesetz", r"bundestag", r"bundesrat", r"verordnung", r"richtlinie", r"\bsenat",
               r"\bcongress\b", r"\bbill\b", r"\blegislation", r"\bregulation", r"parlament"],
    "wahl": [r"\b(bundestags|landtags|pr[äa]sidentschafts|kommunal|europa|parlaments|kongress|zwischen|"
             r"kanzler|neu|stich|vor)?wahl(en|kampf|sieg|ergebnis|umfrage|lokal)?\b", r"w[äa]hler", r"\belection", r"\bpolls?\b",
             r"umfrage", r"referendum", r"kandidat", r"\bcandidate"],
    "engpass": [r"suez", r"hormu[sz]", r"malakka", r"malacca", r"bab.el.mandeb", r"panama.?kanal",
                r"panama canal", r"rote[sn]? meer", r"\bred sea", r"meerenge", r"\bstrait",
                r"bosporus", r"bosphorus", r"taiwanstra[sß]e", r"taiwan strait"],
    "konflikt": [r"angriff", r"\battack", r"rakete", r"\bmissile", r"krieg", r"\bwar\b", r"milit[äa]r",
                 r"invasion", r"drohne", r"\bdrone", r"\bbombard", r"gefecht", r"\bclash", r"truppen",
                 r"\btroops", r"\bairstrike", r"luftschlag"],
    "diplomatie": [r"botschafter", r"\bambassador", r"au[ßs]enminister", r"foreign minister", r"gipfel",
                   r"\bsummit", r"verhandlung", r"\bnegotiat", r"verurteil", r"\bcondemn", r"protestnote",
                   r"einbestellt"],
}
_MUSTER = {art: re.compile("|".join(m), re.IGNORECASE) for art, m in SCHLUESSELWOERTER.items()}


def art_erkennen(text: str) -> str:
    """Grobe Zuordnung per Schluesselwort. Bewusst einfach und nachvollziehbar;
    eine bessere Klassifikation (Idee 42) liefert spaeter der Nachrichtenmotor."""
    for art, muster in _MUSTER.items():
        if muster.search(str(text)):
            return art
    return "sonstiges"


def aus_nachrichten(meldungen: pd.DataFrame, staerke: float = 0.3, art_spalte: str | None = None,
                    nur_bekannte_arten: bool = True) -> list[Ereignis]:
    """Schnittstelle zum Nachrichtenmotor (Kategorie E) oder zu jeder anderen Meldungsliste.
    Erwartete Spalten: zeitpunkt, titel. Optional: id, text, quelle, url, art (wenn der
    Nachrichtenmotor schon klassifiziert hat), staerke, primaerquelle.
    Gibt es eine Spalte 'erstveroeffentlichung', wird sie statt 'zeitpunkt' genommen
    (Idee 45: entscheidend ist, wann die Nachricht ZUERST da war)."""
    zeit_spalte = "erstveroeffentlichung" if "erstveroeffentlichung" in meldungen.columns else "zeitpunkt"
    if zeit_spalte not in meldungen.columns or "titel" not in meldungen.columns:
        raise ValueError("Meldungen brauchen die Spalten 'zeitpunkt' und 'titel'")
    ergebnis = []
    for i, m in enumerate(meldungen.to_dict("records")):
        art = None
        if art_spalte and art_spalte in m and str(m[art_spalte]).lower() in ARTEN:
            art = str(m[art_spalte]).lower()
        if art is None:
            art = art_erkennen(f"{m['titel']} {m.get('text', '')}")
        if nur_bekannte_arten and art == "sonstiges":
            continue
        s = m.get("staerke", staerke)
        ergebnis.append(Ereignis(
            id=str(m.get("id", f"n{i}")), zeitpunkt=m[zeit_spalte], art=art, titel=str(m["titel"]),
            staerke=float(staerke if s is None or pd.isna(s) else s), quelle=str(m.get("quelle", "")),
            primaerquelle=_ja(m.get("primaerquelle", "")), url=str(m.get("url", "")),
            uhrzeit_bekannt=not nur_datum(m[zeit_spalte])))
    return sorted(ergebnis, key=lambda e: e.zeitpunkt)


# ===========================================================================
# 3  Verknuepfungen (Land -> Rohstoff -> Branche -> Unternehmen)
# ===========================================================================
class Verknuepfungen:
    """Gerichtetes Netz mit Gewichten zwischen 0 und 1.
    Beispiel-Zeilen (CSV-Spalten von_typ, von, nach_typ, nach, gewicht, quelle):
        land, CN, rohstoff, Gallium, 0.98, USGS 2024   (China = 98 % der Weltproduktion)
        rohstoff, Gallium, branche, Halbleiter, 0.6     (wie stark die Branche davon abhaengt)
        branche, Halbleiter, unternehmen, FirmaX, 0.8
    Betroffenheit entlang eines Pfades = Produkt der Gewichte (0.98 * 0.6 * 0.8).
    Gibt es mehrere Pfade, zaehlt der staerkste (keine Doppelzaehlung)."""

    def __init__(self, kanten: pd.DataFrame | None = None):
        self.kanten = pd.DataFrame(columns=["von_typ", "von", "nach_typ", "nach", "gewicht", "quelle"])
        if kanten is not None and len(kanten):
            self.hinzufuegen(kanten)

    @classmethod
    def lade(cls, pfad: str | Path) -> "Verknuepfungen":
        return cls(pd.read_csv(pfad, dtype={"von": str, "nach": str}, comment="#"))

    def hinzufuegen(self, kanten: pd.DataFrame):
        k = kanten.copy()
        if "quelle" not in k.columns:
            k["quelle"] = ""
        fehlend = {"von_typ", "von", "nach_typ", "nach", "gewicht"} - set(k.columns)
        if fehlend:
            raise ValueError(f"Verknuepfungen: Spalten fehlen: {', '.join(sorted(fehlend))}")
        k["gewicht"] = k["gewicht"].astype(float)
        if ((k["gewicht"] < 0) | (k["gewicht"] > 1)).any():
            raise ValueError("Verknuepfungen: gewicht muss zwischen 0 und 1 liegen")
        for spalte in ("von_typ", "von", "nach_typ", "nach"):
            k[spalte] = k[spalte].astype(str).str.strip()
        teile = [t for t in (self.kanten, k[self.kanten.columns]) if len(t)]
        self.kanten = pd.concat(teile, ignore_index=True) if len(teile) > 1 else teile[0].reset_index(drop=True)

    def nachfolger(self, typ: str, name: str) -> pd.DataFrame:
        k = self.kanten
        return k[(k["von_typ"] == typ) & (k["von"] == name)]

    def betroffen(self, typ: str, name: str, start_gewicht: float = 1.0, max_tiefe: int = 4) -> pd.DataFrame:
        """Alle Knoten, die von (typ, name) aus erreichbar sind, mit staerkstem Pfad.
        Rueckgabe: Spalten typ, name, betroffenheit, pfad. Sortiert, staerkste zuerst."""
        beste: dict[tuple[str, str], tuple[float, str]] = {}
        stapel = [(typ, name, float(start_gewicht), f"{typ}:{name}", 0, {(typ, name)})]
        while stapel:
            t, n, g, pfad, tiefe, besucht = stapel.pop()
            if tiefe >= max_tiefe:
                continue
            for k in self.nachfolger(t, n).itertuples():
                ziel = (k.nach_typ, k.nach)
                if ziel in besucht:                       # Kreise im Netz nicht endlos ablaufen
                    continue
                g2 = g * k.gewicht
                p2 = f"{pfad} -> {k.nach_typ}:{k.nach} ({k.gewicht:g})"
                if g2 > beste.get(ziel, (-1.0, ""))[0]:
                    beste[ziel] = (g2, p2)
                stapel.append((k.nach_typ, k.nach, g2, p2, tiefe + 1, besucht | {ziel}))
        zeilen = [{"typ": t, "name": n, "betroffenheit": g, "pfad": p} for (t, n), (g, p) in beste.items()]
        tabelle = pd.DataFrame(zeilen, columns=["typ", "name", "betroffenheit", "pfad"])
        return tabelle.sort_values("betroffenheit", ascending=False, ignore_index=True)

    def betroffen_von_vielen(self, starts: dict[tuple[str, str], float], max_tiefe: int = 4) -> pd.DataFrame:
        """Mehrere Ausloeser gleichzeitig, z. B. {('land','RU'): 0.8, ('land','IR'): 0.5}.
        Hier wird ADDIERT (zwei Sanktionen treffen eine Firma doppelt), gedeckelt bei 1."""
        teile = []
        for (typ, name), gewicht in starts.items():
            b = self.betroffen(typ, name, gewicht, max_tiefe)
            b["ausloeser"] = f"{typ}:{name}"
            teile.append(b)
        if not teile or all(len(t) == 0 for t in teile):
            return pd.DataFrame(columns=["typ", "name", "betroffenheit", "ausloeser"])
        alle = pd.concat(teile, ignore_index=True)
        summe = alle.groupby(["typ", "name"]).agg(
            betroffenheit=("betroffenheit", "sum"),
            ausloeser=("ausloeser", lambda s: ";".join(sorted(set(s))))).reset_index()
        summe["betroffenheit"] = summe["betroffenheit"].clip(upper=1.0)
        return summe.sort_values("betroffenheit", ascending=False, ignore_index=True)


def schreibe_csv(tabelle: pd.DataFrame, pfad: str | Path):
    """CSV so schreiben, dass Excel (deutsch) sie mit Umlauten oeffnet."""
    tabelle.to_csv(pfad, index=False, encoding="utf-8-sig", quoting=csv.QUOTE_MINIMAL)
