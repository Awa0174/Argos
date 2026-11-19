"""
54  Legislative Change Tracker
=============================

Verfolgt Gesetzesvorhaben und Regulierungen Schritt fuer Schritt und schaetzt, wie
wahrscheinlich sie in Kraft treten. Daraus entsteht je Branche ein Risikowert.

Eingabe ist ein PROTOKOLL (CSV, siehe beispieldaten/gesetze.csv): Jede Zeile ist ein
Statuswechsel eines Vorhabens. Zeilen werden nie geaendert, nur neue angehaengt. So weiss
das Programm fuer jeden vergangenen Tag, was damals bekannt war (kein Blick in die Zukunft).

  vorhaben, titel, region, stufe, zeitpunkt, branchen, quelle

  stufe     eingebracht -> ausschuss -> erste_kammer -> zweite_kammer -> einigung
            -> unterzeichnet -> in_kraft      oder jederzeit: gescheitert
  branchen  'Banken:-2;Energie:1'  Wirkung je Branche von -3 (stark belastend) bis +3 (stark beguenstigend)

Kostenlose Quellen fuer echte Daten:
  USA: api.congress.gov (kostenloser Schluessel), federalregister.gov (API ohne Schluessel)
  EU:  eur-lex.europa.eu, Legislative Observatory (oeil.secure.europarl.europa.eu)
  DE:  dip.bundestag.de (API mit oeffentlichem Schluessel)
"""
from __future__ import annotations

import pandas as pd

from geopolitik.grundlagen import nur_datum, zeitpunkt_utc, zustand_auf_handelstage

STUFEN = ["eingebracht", "ausschuss", "erste_kammer", "zweite_kammer", "einigung", "unterzeichnet", "in_kraft"]
ENDE = {"in_kraft", "gescheitert"}
RANG = {s: i for i, s in enumerate(STUFEN)}

# ANNAHMEN, wenn noch keine eigene Historie da ist: Wahrscheinlichkeit, dass ein Vorhaben auf
# dieser Stufe am Ende in Kraft tritt. Groessenordnung US-Kongress: nur wenige Prozent aller
# eingebrachten Vorlagen werden Gesetz. In parlamentarischen Systemen mit Regierungsmehrheit
# (z. B. Regierungsentwuerfe im Bundestag) ist das VIEL hoeher. Deshalb: eigene Historie
# sammeln und uebergangsraten() rechnen lassen.
STANDARD_RATEN = {"eingebracht": 0.05, "ausschuss": 0.15, "erste_kammer": 0.40, "zweite_kammer": 0.65,
                  "einigung": 0.85, "unterzeichnet": 0.99, "in_kraft": 1.0, "gescheitert": 0.0}


def _branchen(text) -> dict[str, float]:
    ergebnis = {}
    for teil in str(text or "").split(";"):
        if not teil.strip():
            continue
        name, _, wert = teil.partition(":")
        w = float(wert) if wert.strip() else -1.0
        if not -3 <= w <= 3:
            raise ValueError(f"Wirkung {w} fuer '{name}' nicht zwischen -3 und +3")
        ergebnis[name.strip()] = w
    return ergebnis


def lade_protokoll(pfad_oder_tabelle) -> pd.DataFrame:
    roh = (pfad_oder_tabelle.astype(str) if isinstance(pfad_oder_tabelle, pd.DataFrame)
           else pd.read_csv(pfad_oder_tabelle, dtype=str, keep_default_na=False, comment="#"))
    fehlend = {"vorhaben", "stufe", "zeitpunkt"} - set(roh.columns)
    if fehlend:
        raise ValueError(f"Gesetze: Spalten fehlen: {', '.join(sorted(fehlend))}")
    zeilen, fehler = [], []
    for nr, z in enumerate(roh.to_dict("records"), start=2):
        try:
            stufe = z["stufe"].strip().lower()
            if stufe not in RANG and stufe != "gescheitert":
                raise ValueError(f"stufe '{z['stufe']}' unbekannt")
            zeilen.append({"vorhaben": z["vorhaben"].strip(), "titel": z.get("titel", ""),
                           "region": z.get("region", ""), "stufe": stufe,
                           "zeitpunkt": zeitpunkt_utc(z["zeitpunkt"]),
                           "uhrzeit_bekannt": not nur_datum(z["zeitpunkt"]),
                           "branchen": _branchen(z.get("branchen", "")), "quelle": z.get("quelle", "")})
        except (ValueError, TypeError) as e:
            fehler.append(f"Zeile {nr}: {e}")
    if fehler:
        raise ValueError("Gesetzes-Protokoll hat Fehler:\n  " + "\n  ".join(fehler))
    t = pd.DataFrame(zeilen).sort_values("zeitpunkt", kind="stable", ignore_index=True)
    # Titel/Branchen muessen nicht in jeder Zeile stehen: letzte bekannte Angabe gilt weiter
    for spalte in ("titel", "region"):
        t[spalte] = t[spalte].replace("", pd.NA).groupby(t["vorhaben"]).ffill().fillna("")
    letzte: dict[str, dict] = {}
    branchen = []
    for v, b in zip(t["vorhaben"], t["branchen"]):
        letzte[v] = b or letzte.get(v, {})
        branchen.append(letzte[v])
    t["branchen"] = branchen
    return t


def stand_am(protokoll: pd.DataFrame, am) -> pd.DataFrame:
    """Letzter bekannter Status je Vorhaben bis Tagesende UTC von 'am'."""
    ende = zeitpunkt_utc(pd.Timestamp(am).normalize()) + pd.Timedelta(days=1)
    p = protokoll[protokoll["zeitpunkt"] < ende]
    return p.groupby("vorhaben", sort=False).tail(1).reset_index(drop=True)


def aenderungen(protokoll: pd.DataFrame, seit, bis=None) -> pd.DataFrame:
    """Alle Statuswechsel im Zeitraum, mit vorheriger Stufe. 'sprung' > 1 heisst: Stufen
    uebersprungen (oft ein Eilverfahren, besonders beachten)."""
    p = protokoll.copy()
    p["vorher"] = p.groupby("vorhaben")["stufe"].shift(1).fillna("neu")
    p["sprung"] = [RANG.get(s, -1) - RANG.get(v, -1) if s != "gescheitert" else 0
                   for s, v in zip(p["stufe"], p["vorher"])]
    von = zeitpunkt_utc(pd.Timestamp(seit).normalize())
    p = p[p["zeitpunkt"] >= von]
    if bis is not None:
        p = p[p["zeitpunkt"] < zeitpunkt_utc(pd.Timestamp(bis).normalize()) + pd.Timedelta(days=1)]
    return p[["zeitpunkt", "vorhaben", "titel", "vorher", "stufe", "sprung", "quelle"]].reset_index(drop=True)


def uebergangsraten(protokoll: pd.DataFrame, region: str | None = None, prior_staerke: float = 5.0,
                    bis=None) -> pd.Series:
    """Schaetzt aus abgeschlossenen Vorhaben: P(am Ende in Kraft | Stufe erreicht).
    Mit wenig Daten wird zur Annahme (STANDARD_RATEN) hin gezogen (Bayes mit Beta-Prior, so viel
    Gewicht wie 'prior_staerke' Vorhaben). bis: nur was bis zu diesem Tag abgeschlossen war."""
    p = protokoll if bis is None else stand_bis(protokoll, bis)
    if region:
        p = p[p["region"] == region]
    raten = {}
    letzte = p.groupby("vorhaben")["stufe"].last()
    fertig = letzte[letzte.isin(ENDE)]
    erreicht = p[p["vorhaben"].isin(fertig.index)].groupby("vorhaben")["stufe"].apply(
        lambda s: max((RANG[x] for x in s if x in RANG), default=-1))
    for stufe in STUFEN:
        n = int((erreicht >= RANG[stufe]).sum())
        k = int(((erreicht >= RANG[stufe]) & (fertig[erreicht.index] == "in_kraft")).sum())
        prior = STANDARD_RATEN[stufe]
        raten[stufe] = (k + prior * prior_staerke) / (n + prior_staerke)
    raten["in_kraft"], raten["gescheitert"] = 1.0, 0.0
    return pd.Series(raten)


def stand_bis(protokoll: pd.DataFrame, am) -> pd.DataFrame:
    ende = zeitpunkt_utc(pd.Timestamp(am).normalize()) + pd.Timedelta(days=1)
    return protokoll[protokoll["zeitpunkt"] < ende]


def branchen_risiko(protokoll: pd.DataFrame, am, raten: pd.Series | dict | None = None) -> pd.DataFrame:
    """Je Branche: erwartete Wirkung = Summe(P(in Kraft) * Wirkung) ueber alle laufenden Vorhaben,
    getrennt von dem, was schon in Kraft ist. Negativ = Belastung erwartet.
    Rueckgabe: branche, erwartet_offen, beschlossen, groesster_treiber, anzahl."""
    raten = pd.Series(STANDARD_RATEN) if raten is None else pd.Series(raten)
    zeilen = []
    for z in stand_am(protokoll, am).to_dict("records"):
        p = float(raten.get(z["stufe"], 0.0))
        for branche, wirkung in z["branchen"].items():
            zeilen.append({"branche": branche, "vorhaben": z["vorhaben"], "stufe": z["stufe"],
                           "offen": 0.0 if z["stufe"] in ENDE else p * wirkung,
                           "beschlossen": wirkung if z["stufe"] == "in_kraft" else 0.0})
    if not zeilen:
        return pd.DataFrame(columns=["branche", "erwartet_offen", "beschlossen", "groesster_treiber", "anzahl"])
    t = pd.DataFrame(zeilen)
    ergebnis = t.groupby("branche").agg(erwartet_offen=("offen", "sum"), beschlossen=("beschlossen", "sum"),
                                        anzahl=("vorhaben", "nunique"))
    treiber = t.loc[t["offen"].abs().groupby(t["branche"]).idxmax()].set_index("branche")
    ergebnis["groesster_treiber"] = treiber["vorhaben"] + " (" + treiber["stufe"] + ")"
    return ergebnis.reset_index().sort_values("erwartet_offen", ignore_index=True)


def risiko_reihe(protokoll: pd.DataFrame, branche: str, handelstage: pd.DatetimeIndex,
                 raten: pd.Series | dict | None = None) -> pd.Series:
    """Erwartete offene Wirkung fuer eine Branche je Handelstag, so wie sie damals bekannt war.
    Fuer Strategien geeignet (geht nur in die Vergangenheit)."""
    raten = pd.Series(STANDARD_RATEN) if raten is None else pd.Series(raten)
    stand: dict[str, tuple[str, dict]] = {}
    werte, zeiten, bekannt = [], [], []
    for z in protokoll.to_dict("records"):
        stand[z["vorhaben"]] = (z["stufe"], z["branchen"])
        summe = sum(float(raten.get(s, 0.0)) * b.get(branche, 0.0) for s, b in stand.values() if s not in ENDE)
        werte.append(summe)
        zeiten.append(z["zeitpunkt"])
        bekannt.append(z["uhrzeit_bekannt"])
    if not werte:
        return pd.Series(0.0, index=pd.DatetimeIndex(handelstage))
    return zustand_auf_handelstage(pd.Series(werte, index=zeiten), handelstage, bekannt).fillna(0.0)
