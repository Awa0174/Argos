"""
Studie: Oel-Angebotsschocks
===========================

Was die Studie fragt, wie sie misst und was sie entscheidet, steht in HYPOTHESEN.md unter
"Studie: Oel-Angebotsschocks". Dort stand es, bevor die Studie echte Kurse gesehen hat. Die Werte hier muessen
genau dazu passen (das prueft ein Test). Wer hier etwas aendert, macht einen neuen Versuch.

Start (aus trading_ki, mit aktivierter .venv):
  python -m ereignisse.oel_studie --nur-pruefen   Register pruefen und die Zeitpunkte zeigen, ohne einen Kurs
  python -m ereignisse.oel_studie --demo          Probelauf mit KUENSTLICHEN Kursen (zeigt nur, dass alles laeuft)
  python -m ereignisse.oel_studie                 mit echten Kursen aus echtdaten/ (vorher:
                                                  python -m echtdaten.starten --nur kurse)
  python -m ereignisse.oel_studie --kurse-von S...  noch einmal mit den eingefrorenen Kursen eines frueheren Laufs

Ergebnis: ereignisse/ergebnisse/oel_<Kennung>.md, dazu die Charts (.png) und die Zahlen (.json). Jeder Lauf mit
echten Kursen hat einen Laufzettel (laufzettel_studien.jsonl, Kennung S...) und friert seine Kurse in
kurse_archiv/ ein. Kurse ab dem 05.07.2022 (Holdout) werden gleich nach dem Laden abgeschnitten, bevor irgendetwas
mit ihnen gerechnet wird. Der Bericht nennt, der wievielte Versuch der Lauf ist und was sich an der Liste
gegenueber dem letzten Lauf geaendert hat.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

if __package__ in (None, ""):                       # auch als  python ereignisse/oel_studie.py  startbar
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import laufzettel  # noqa: E402
from ereignisse import auswertung, bericht, kalender, register  # noqa: E402

ORDNER = Path(__file__).resolve().parent
PROJEKT = ORDNER.parent
STUDIE = "Studie: \u00d6l-Angebotsschocks"          # Ueberschrift in HYPOTHESEN.md
REGISTER = ORDNER / "oel_register.csv"
VERWORFEN = ORDNER / "oel_verworfen.csv"
ERGEBNISSE = ORDNER / "ergebnisse"
LAUFZETTEL = PROJEKT / laufzettel.DATEI_STUDIEN
LAUFZETTEL_DEMO = PROJEKT / laufzettel.DATEI_STUDIEN_DEMO
ARCHIV = PROJEKT / laufzettel.ARCHIV

# ---- Festgelegt in HYPOTHESEN.md (vor dem ersten Kurs) ------------------------------------------------
FAMILIEN = {"A": "K\u00fcrzungen", "G": "Erh\u00f6hungen", "L": "Lieferausf\u00e4lle"}
FALL = "F"                                          # Fallbeispiel ohne Familie
FALL_ID = "RUSSLAND-2022-02-24"
FONDS = {"XLE": "\u00d6lproduzenten", "XOP": "F\u00f6rderer", "JETS": "Airlines"}
MARKT = "SPY"
# Wohin zeigt die Idee? +1: der Fonds soll steigen, -1: fallen (marktbereinigt)
RICHTUNG = {"A": {"XLE": 1, "XOP": 1, "JETS": -1},
            "G": {"XLE": -1, "XOP": -1, "JETS": 1},
            "L": {"XLE": 1, "XOP": 1, "JETS": -1}}
HOLDOUT_AB = "2022-07-05"
ABSTAND_TAGE = 20
MIN_N = 12
HAUPT = ("A", "XLE", 5)
ALPHA = 0.05
FENSTER = auswertung.Fenster(vorher=5, nachher=20, horizonte=(1, 5, 20), schaetz_tage=250, schaetz_min=120,
                             abstand=10)
# Pruefbare Teile der Auswahlregel: Familie A und G ab dem 01.01.2000, Menge in Millionen Barrel pro Tag
# (Kuerzung negativ): A hoechstens -0,1, G mindestens +0,1, L ein Ausfall von mindestens 1 (also hoechstens -1).
AB_DATUM = {"A": dt.date(2000, 1, 1), "G": dt.date(2000, 1, 1)}
MENGE = {"A": ("hoechstens", -0.1), "G": ("mindestens", 0.1), "L": ("hoechstens", -1.0)}
EINHEIT = "mb/d"
HAUPT_SCHLUESSEL = (HAUPT[0], HAUPT[1], f"handelbar_{HAUPT[2]}")


def kosten_rundreisen() -> float:
    """Zwei Rundreisen nach validierung.KostenModell() (die Position und die Absicherung gegen den Markt):
    vier Orders, je Prozentkosten plus feste Gebuehr bezogen auf das Konto. Standardwerte: 0,52 %."""
    from validierung import KostenModell
    k = KostenModell()
    return 4 * (k.satz() + k.gebuehr_fix / k.konto)


# ---------------------------------------------------------------------------
# Register
# ---------------------------------------------------------------------------
def regel_pruefen(reg: pd.DataFrame, name: str) -> list[str]:
    """Die Teile der Auswahlregel, die sich an einer Zeile pruefen lassen: Datum, Menge, Einheit, Vorzeichen.
    Rueckgabe: die Verstoesse, je mit Zeilennummer."""
    fehler = []
    for _, r in reg.iterrows():
        fam = r["familie"]
        if fam not in FAMILIEN:
            continue
        ort = f"{name}, Zeile {r['_zeile']}"
        if fam in AB_DATUM and r["bekannt_ab"].date() < AB_DATUM[fam]:
            fehler.append(f"{ort}: Familie {fam} z\u00e4hlt erst ab dem {AB_DATUM[fam]:%d.%m.%Y}")
        if pd.isna(r["menge"]):
            fehler.append(f"{ort}: Familie {fam} braucht eine Menge in {EINHEIT}")
            continue
        if r["einheit"] != EINHEIT:
            fehler.append(f"{ort}: einheit {r['einheit']!r}, erlaubt ist nur {EINHEIT}")
        wie, grenze = MENGE[fam]
        passt = r["menge"] <= grenze + 1e-9 if wie == "hoechstens" else r["menge"] >= grenze - 1e-9
        if not passt:
            fehler.append(f"{ort}: menge {r['menge']:g} passt nicht zu Familie {fam} ({wie} {grenze:g} {EINHEIT}; "
                          "eine K\u00fcrzung oder ein Ausfall ist negativ)")
    return fehler


def register_laden(datei: Path = REGISTER, verworfen_datei: Path = VERWORFEN) -> tuple[pd.DataFrame, pd.DataFrame]:
    reg = register.lade(datei, set(FAMILIEN) | {FALL})
    fehler = regel_pruefen(reg, Path(datei).name)
    if fehler:
        raise register.RegisterFehler("Das Register passt nicht zur Auswahlregel in HYPOTHESEN.md, gerechnet wird "
                                      "nicht:\n  " + "\n  ".join(fehler))
    verw = register.lade(verworfen_datei, set(FAMILIEN), verworfen=True) if Path(verworfen_datei).exists() else \
        pd.DataFrame(columns=list(register.SPALTEN_VERWORFEN) + ["_zeile"])
    return reg, verw


def _zeilen_abdruck(pfad: Path, spalten: tuple[str, ...]) -> dict[str, str]:
    """Kennung -> Fingerabdruck der Zeile. So steht spaeter fest, welche Ereignisse dazukamen, wegfielen oder
    sich geaendert haben. Leerzeichen am Rand und die Reihenfolge der Zeilen zaehlen nicht."""
    if not Path(pfad).is_file():
        return {}
    aus = {}
    for w in register._lesen(Path(pfad), spalten):
        text = "\x1f".join(w.get(s, "") for s in spalten)
        aus[w["id"]] = hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]
    return aus


def liste_stand(register_datei: Path, verworfen_datei: Path) -> dict:
    """Welche Liste hat dieser Lauf benutzt? Fingerabdruck je Datei und je Zeile."""
    aus = {}
    for teil, pfad, spalten in (("register", register_datei, register.SPALTEN),
                                ("verworfen", verworfen_datei, register.SPALTEN_VERWORFEN)):
        zeilen = _zeilen_abdruck(pfad, spalten)
        aus[teil] = hashlib.sha256(json.dumps(sorted(zeilen.items())).encode()).hexdigest()[:16] if zeilen \
            else "leer"
        aus[f"zeilen_{teil}"] = zeilen
        aus[f"datei_{teil}"] = Path(pfad).name
    return aus


def code_studie() -> str:
    """Fingerabdruck des Codes, der die Zahlen dieser Studie bestimmt: ereignisse/ und die Kosten (validierung.py)."""
    teile = sorted((k, v) for k, v in laufzettel.code_abdruck().items()
                   if k.startswith("ereignisse/") or k == "validierung.py")
    return hashlib.sha256(json.dumps(teile).encode()).hexdigest()[:16]


def _fassung(start: dict) -> tuple:
    return (start.get("register"), start.get("verworfen"), start.get("code_studie"), start.get("kosten"))


def versuche(frueher: dict, jetzt: dict, bezug: str | None = None) -> dict:
    """Der wievielte Versuch ist dieser Lauf, und was hat sich geaendert?
    frueher: laufzettel.lese(...) VOR diesem Lauf. jetzt: die Felder dieses Laufs (wie im Laufzettel).
    bezug: Kennung des Laufs, mit dem verglichen wird (bei --kurse-von der nachgerechnete Lauf), sonst der letzte.
    Ein Versuch ist eine Fassung aus Liste, verworfenen Kandidaten, Code der Studie und Kosten (HYPOTHESEN.md:
    'beide Fassungen zaehlen als Versuch'). Gezaehlt wird jeder begonnene Lauf, auch einer ohne Ergebnis-Eintrag:
    Sein Bericht kann trotzdem Zahlen zeigen."""
    begonnen = [(k, lauf) for k, lauf in frueher.items() if lauf["start"].get("studie") == STUDIE]
    fassungen = []
    for _, lauf in begonnen:
        if _fassung(lauf["start"]) not in fassungen:
            fassungen.append(_fassung(lauf["start"]))
    if _fassung(jetzt) not in fassungen:
        fassungen.append(_fassung(jetzt))
    aus = {"versuche": len(fassungen), "fassung_nr": fassungen.index(_fassung(jetzt)) + 1, "vorher": None,
           "aenderungen": []}
    vergleich = dict(begonnen).get(bezug) if bezug else (begonnen[-1][1] if begonnen else None)
    if vergleich is None:
        return aus
    s = vergleich["start"]
    aus["vorher"] = s.get("lauf_id", bezug)
    aus["vorher_zeit"] = str(s.get("zeit", ""))[:16].replace("T", " ")
    aus["vorher_fertig"] = vergleich["ende"] is not None
    if vergleich["ende"] is not None:
        aus["vorher_urteil"] = vergleich["ende"].get("urteil")
    for teil in ("register", "verworfen"):
        datei = jetzt.get(f"datei_{teil}", teil)
        if f"zeilen_{teil}" not in s:
            aus["aenderungen"].append(f"{datei}: Der Lauf {aus['vorher']} hat die Liste nicht zeilenweise "
                                      "aufgeschrieben, \u00c4nderungen lassen sich nicht nennen")
            continue
        alt, neu = s.get(f"zeilen_{teil}") or {}, jetzt.get(f"zeilen_{teil}") or {}
        dazu = sorted(set(neu) - set(alt))
        weg = sorted(set(alt) - set(neu))
        anders = sorted(k for k in set(alt) & set(neu) if alt[k] != neu[k])
        for wort, ids in (("neu", dazu), ("weggefallen", weg), ("ge\u00e4ndert", anders)):
            if ids:
                aus["aenderungen"].append(f"{datei}, {wort}: {', '.join(ids)}")
        if s.get(f"datei_{teil}") and s.get(f"datei_{teil}") != datei:
            aus["aenderungen"].append(f"andere Datei: damals {s[f'datei_{teil}']}, jetzt {datei}")
    for feld, text in (("code_studie", "Code der Studie (ereignisse/ oder validierung.py)"), ("kosten", "Kosten")):
        if feld not in s:
            aus["aenderungen"].append(f"{text}: beim Lauf {aus['vorher']} nicht aufgeschrieben")
        elif s[feld] != jetzt.get(feld):
            if feld == "kosten":
                aus["aenderungen"].append(f"Kosten ge\u00e4ndert: {bericht.pz(s[feld], vorzeichen=False)} -> "
                                          f"{bericht.pz(jetzt.get(feld), vorzeichen=False)}")
            else:
                aus["aenderungen"].append(f"{text} ge\u00e4ndert")
    return aus


def vorbereiten(reg: pd.DataFrame, verw: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Zeitpunkte und Abstandsregel. Rueckgabe:
      haupt      Ereignisse der Familien A, G, L mit 'zaehlt' und 'grund'
      kontrolle  dasselbe, aber mit den verworfenen Kandidaten, die eine Familie haben (nur Nebenzahl)
      fall       das Fallbeispiel (eine Zeile oder leer)"""
    reg = register.zeitpunkte(reg)
    familien = reg[reg["familie"].isin(list(FAMILIEN))]
    haupt = register.abstand_regel(familien, ABSTAND_TAGE)
    extra = verw[verw["familie_wenn_gezaehlt"].astype(str).isin(list(FAMILIEN))].copy() if len(verw) else verw
    if len(extra):
        extra["familie"] = extra["familie_wenn_gezaehlt"]
        extra = register.zeitpunkte(extra)[list(familien.columns)]
        kontrolle = register.abstand_regel(pd.concat([familien, extra], ignore_index=True), ABSTAND_TAGE)
    else:
        kontrolle = haupt.copy()
    fall = reg[reg["id"] == FALL_ID]
    return {"haupt": haupt, "kontrolle": kontrolle, "fall": fall}


# ---------------------------------------------------------------------------
# Kurse
# ---------------------------------------------------------------------------
def vor_dem_holdout(tab: pd.DataFrame) -> pd.DataFrame:
    """Alle Zeilen ab dem Holdout weg. Das passiert als Erstes mit jeder Kurstabelle, noch vor dem Bereinigen:
    Was im Holdout steht, darf nichts beeinflussen, auch nicht, ob gerechnet wird."""
    tage = pd.DatetimeIndex(pd.to_datetime(tab.index))
    if tage.tz is not None:
        tage = tage.tz_localize(None)
    return tab.loc[np.asarray(tage.normalize() < pd.Timestamp(HOLDOUT_AB))]


def kurse_echt() -> tuple[dict[str, pd.DataFrame], dict]:
    """Kurse aus dem Echtdaten-Archiv (echtdaten/), vor dem Holdout abgeschnitten und dann mit Dividenden bereinigt.
    Rueckgabe: (Kurse je Ticker, Herkunft je Ticker)."""
    try:
        from echtdaten import quellen
    except ModuleNotFoundError as fehler:
        if (fehler.name or "").split(".")[0] != "echtdaten":
            raise SystemExit(f"echtdaten/ ist da, braucht aber das Paket {fehler.name!r}. Bitte in der .venv: "
                             f"python -m pip install {fehler.name}") from fehler
        raise SystemExit("Der Ordner echtdaten/ fehlt. Er kommt mit dem Echtdaten-PR. Danach: "
                         "python -m echtdaten.starten --nur kurse") from None
    except ImportError as fehler:
        raise SystemExit(f"echtdaten/ l\u00e4sst sich nicht laden: {fehler}") from fehler
    kurse, herkunft = {}, {}
    for t in list(FONDS) + [MARKT]:
        try:
            tab, eintrag = quellen.kurse_aus_archiv(t)
        except FileNotFoundError as fehler:
            raise SystemExit(str(fehler)) from None
        kurse[t] = auswertung.bereinigt(vor_dem_holdout(tab))
        herkunft[t] = {k: eintrag.get(k) for k in ("abruf_utc", "sha256", "datei", "abdruck")}
    return kurse, herkunft


def kurse_aus_lauf(kennung: str, datei: Path | None = None, archiv: Path | None = None) -> tuple[dict, dict]:
    """Die eingefrorenen Kurse eines frueheren Laufs (zum Nachrechnen). Fehlt etwas oder hat es sich veraendert:
    SystemExit mit dem Grund."""
    datei, archiv = datei or LAUFZETTEL, archiv or ARCHIV
    laeufe = laufzettel.lese(datei)
    if kennung not in laeufe:
        raise SystemExit(f"Den Laufzettel {kennung} gibt es in {Path(datei).name} nicht.")
    daten = ((laeufe[kennung]["start"].get("regeln") or {}).get(STUDIE) or {}).get("daten") or {}
    kurse, herkunft = {}, {}
    for t in list(FONDS) + [MARKT]:
        if t not in daten:
            raise SystemExit(f"Im Laufzettel {kennung} fehlen die Kurse von {t}.")
        try:
            tab = laufzettel.auftauen(t, daten[t], archiv)
        except laufzettel.ArchivFehler as fehler:
            raise SystemExit(f"Die Kurse von {t} aus {kennung} sind nicht mehr da: {fehler}") from None
        kurse[t] = auswertung.bereinigt(vor_dem_holdout(tab))
        herkunft[t] = {"aus_lauf": kennung}
    return kurse, herkunft


def kurse_kuenstlich(ereignisse: pd.DataFrame, saat: int = 7) -> dict[str, pd.DataFrame]:
    """Probelauf: In die Luecke gelegt ist eine Reaktion in Richtung der Idee, danach gibt es KEINE Nachbewegung.
    Ein richtiges Programm meldet also eine grosse Luecke und keinen handelbaren Vorteil."""
    from ereignisse import kuenstlich
    luecke = {"XLE": 0.03, "XOP": 0.045, "JETS": -0.035}
    fonds = {f: {"beta": b, "vola": v, "ab": ab, "schwankung_danach": 1.6,
                 "luecke": {fam: RICHTUNG[fam][f] * abs(luecke[f]) for fam in FAMILIEN}}
             for f, b, v, ab in (("XLE", 1.1, 0.013, "1998-12-22"), ("XOP", 1.3, 0.02, "2006-06-22"),
                                 ("JETS", 1.2, 0.017, "2015-04-30"))}
    k = kuenstlich.mehrere("1997-01-01", "2026-11-20", fonds, ereignisse=ereignisse, saat=saat)
    k[MARKT] = k.pop("MARKT")
    return {t: vor_dem_holdout(tab) for t, tab in k.items()}


# ---------------------------------------------------------------------------
# Rechnen
# ---------------------------------------------------------------------------
def rechnen(kurse: dict[str, pd.DataFrame], ereignisse: pd.DataFrame) -> dict:
    """Fonds -> (Tabelle je Ereignis, Pfade). Gerechnet werden nur Ereignisse, die nach der Abstandsregel zaehlen."""
    zaehlen = ereignisse[ereignisse["zaehlt"]]
    return {f: auswertung.ereignis_tabelle(kurse[f], kurse[MARKT], zaehlen, FENSTER, holdout_ab=HOLDOUT_AB)
            for f in FONDS if f in kurse}


def zahlen(je_fonds: dict, kosten: float) -> list[dict]:
    """Je Familie, Fonds und Groesse (Luecke, handelbar 1/5/20 Tage): Zusammenfassung der marktbereinigten Werte,
    dazu der Wert in Richtung der Idee nach Kosten ('netto'), sein Anteil ueber null, die p-Werte und die
    Gegenbeispiele (Ereignisse, bei denen netto nichts uebrig blieb). Die Luecke ist nicht handelbar: dort keine
    Kosten."""
    zeilen = []
    for f, (tab, _) in je_fonds.items():
        for fam in FAMILIEN:
            t = tab[(tab["familie"] == fam) & (tab["grund"] == "")] if len(tab) else tab
            r = RICHTUNG[fam][f]
            for groesse in ["luecke"] + [f"handelbar_{h}" for h in FENSTER.horizonte]:
                if groesse not in t.columns or t.empty:
                    zeilen.append({"familie": fam, "fonds": f, "groesse": groesse, "n": 0})
                    continue
                roh = t[groesse].astype(float)
                handelbar = groesse != "luecke"
                netto = r * roh - (kosten if handelbar else 0.0)
                z = {"familie": fam, "fonds": f, "groesse": groesse, **auswertung.zusammenfassung(roh)}
                z["richtung"] = r
                z["netto_mittel"] = float(netto.mean())
                z["netto_ueber_null"] = float((netto > 0).mean())
                z["p_tausch"] = auswertung.vorzeichen_tausch_p(netto)
                z["p_vorzeichen"] = auswertung.vorzeichentest_p(netto)
                z["gegenbeispiele"] = [str(i) for i, w in zip(t["id"], netto) if w <= 0]
                z["ids"] = sorted(str(i) for i in t["id"])
                zeilen.append(z)
    return zeilen


def vergleich_a_g(je_fonds: dict) -> list[dict]:
    """Familie A gegen Familie G: Unterschied der Mittelwerte (roh, marktbereinigt), Test durch Vertauschen."""
    zeilen = []
    for f, (tab, _) in je_fonds.items():
        if tab.empty or "luecke" not in tab.columns:
            continue
        ok = tab[tab["grund"] == ""]
        for groesse in ["luecke"] + [f"handelbar_{h}" for h in FENSTER.horizonte]:
            a = ok.loc[ok["familie"] == "A", groesse].astype(float)
            g = ok.loc[ok["familie"] == "G", groesse].astype(float)
            if len(a) and len(g):
                zeilen.append({"fonds": f, "groesse": groesse, "n_a": len(a), "n_g": len(g),
                               "mittel_a": float(a.mean()), "mittel_g": float(g.mean()),
                               "median_a": float(a.median()), "median_g": float(g.median()),
                               "unterschied": float(a.mean() - g.mean()), "p": auswertung.vertauschung_p(a, g)})
    return zeilen


def urteil(zeilen: list[dict]) -> dict:
    """Die Hauptzahl und was sie nach HYPOTHESEN.md bedeutet."""
    z = next((x for x in zeilen if (x["familie"], x["fonds"], x["groesse"]) == HAUPT_SCHLUESSEL), None)
    if z is None or z.get("n", 0) == 0:
        return {"text": "kein Urteil: keine Ereignisse in der Hauptfamilie gerechnet", "n": 0}
    aus = {"n": z["n"], "netto_mittel": z["netto_mittel"], "p": z["p_tausch"], "p_vorzeichen": z["p_vorzeichen"]}
    if z["n"] < MIN_N:
        aus["text"] = f"kein Urteil: nur {z['n']} Ereignisse in Familie A (mindestens {MIN_N}), nur Beschreibung"
    elif z["netto_mittel"] > 0 and z["p_tausch"] < ALPHA:
        aus["text"] = ("nicht widerlegt: nach dem ersten handelbaren Kurs bleibt nach Kosten im Mittel ein Plus, "
                       f"p = {bericht.pwert(z['p_tausch'], ALPHA)}. Eine Handelsregel entsteht daraus nicht von "
                       "selbst, erst muss der Holdout bestehen (nur mit Awas Ja)")
    else:
        grund = "im Mittel nicht ueber null" if z["netto_mittel"] <= 0 else \
            f"p = {bericht.pwert(z['p_tausch'], ALPHA)} ist nicht kleiner als {bericht.pwert(ALPHA, ALPHA)}"
        aus["text"] = (f"widerlegt: nach dem ersten handelbaren Kurs gibt es nach Kosten keinen belegten Vorteil "
                       f"({grund}). Aus dieser Studie wird keine Handelsregel gebaut")
    return aus


def nebenzahlen_holm(zeilen: list[dict], vergleich: list[dict], kontrolle: list[dict] | None = None) -> dict:
    """Holm-Korrektur ueber ALLE Nebenzahlen (HYPOTHESEN.md): jede Zeile ausser der Hauptzahl, der Vergleich
    A gegen G und alles mit den verworfenen Kandidaten. Schluessel: (Familie, Fonds, Groesse),
    ('A-G', Fonds, Groesse) und ('Kontrolle', Familie, Fonds, Groesse)."""
    p = {(z["familie"], z["fonds"], z["groesse"]): z.get("p_tausch") for z in zeilen
         if z.get("n", 0) and (z["familie"], z["fonds"], z["groesse"]) != HAUPT_SCHLUESSEL}
    p.update({("A-G", v["fonds"], v["groesse"]): v["p"] for v in vergleich})
    p.update({("Kontrolle", z["familie"], z["fonds"], z["groesse"]): z.get("p_tausch")
              for z in kontrolle_geaendert(zeilen, kontrolle or [])})
    return auswertung.holm(p)


def kontrolle_geaendert(zeilen: list[dict], kontrolle: list[dict]) -> list[dict]:
    """Die Zeilen der Kontrolle, in denen die verworfenen Kandidaten etwas aendern (andere Ereignisse als ohne sie).
    Alle anderen sind genaue Kopien der Zeilen oben, darunter vielleicht die Hauptzahl, und zaehlen nicht doppelt."""
    oben = {(z["familie"], z["fonds"], z["groesse"]): z.get("ids") for z in zeilen if z.get("n", 0)}
    return [z for z in kontrolle
            if z.get("n", 0) and oben.get((z["familie"], z["fonds"], z["groesse"])) != z.get("ids")]


# ---------------------------------------------------------------------------
# Bericht
# ---------------------------------------------------------------------------
def teil_name(groesse: str) -> str:
    """'luecke' -> 'Luecke (nicht handelbar)', 'handelbar_5' -> 'handelbar, 5 Tage' (fuer den Bericht)."""
    if groesse == "luecke":
        return "L\u00fccke (nicht handelbar)"
    h = groesse.replace("handelbar_", "")
    return f"handelbar, {h} Tag" + ("" if h == "1" else "e")


def _pfade_je_familie(je_fonds: dict) -> dict:
    aus = {}
    for f, (tab, pfade) in je_fonds.items():
        aus[f] = {}
        for fam in FAMILIEN:
            ids = list(tab.loc[(tab["familie"] == fam) & (tab["grund"] == ""), "id"]) if len(tab) else []
            aus[f][fam] = pfade.loc[[i for i in ids if i in pfade.index]]
    return aus


def _zahlen_tabelle(zeilen: list[dict], holm: dict, vorsatz: tuple = (), hauptzahl: bool = True) -> str:
    tab = []
    for z in zeilen:
        if not z.get("n"):
            continue
        schluessel = (z["familie"], z["fonds"], z["groesse"])
        ist_haupt = hauptzahl and schluessel == HAUPT_SCHLUESSEL
        tab.append({"fam": f"{z['familie']} {FAMILIEN[z['familie']]}", "fonds": z["fonds"],
                    "was": teil_name(z["groesse"]), "n": z["n"], "mittel": bericht.pz(z["mittel"]),
                    "median": bericht.pz(z["median"]), "streuung": bericht.pz(z["streuung"], vorzeichen=False),
                    "ueber": f"{z['anteil_ueber_null'] * 100:.0f} %", "netto": bericht.pz(z["netto_mittel"]),
                    "netto_ueber": f"{z['netto_ueber_null'] * 100:.0f} %", "p": bericht.pwert(z["p_tausch"]),
                    "holm": "Hauptzahl" if ist_haupt else bericht.pwert(holm.get(vorsatz + schluessel))})
    return bericht.tabelle_md(tab, [("fam", "Familie"), ("fonds", "Fonds"), ("was", "Teil"), ("n", "n"),
                                    ("mittel", "Mittel"), ("median", "Median"), ("streuung", "Streuung"),
                                    ("ueber", "\u00fcber 0"), ("netto", "Netto"),
                                    ("netto_ueber", "netto \u00fcber 0"), ("p", "p"), ("holm", "p nach Holm")])


def _gegenbeispiele(zeilen: list[dict], hauptzahl: bool = True) -> list[str]:
    aus = []
    for z in zeilen:
        if not z.get("n"):
            continue
        name = f"{z['familie']} {FAMILIEN[z['familie']]}, {z['fonds']}, {teil_name(z['groesse'])}"
        if hauptzahl and (z["familie"], z["fonds"], z["groesse"]) == HAUPT_SCHLUESSEL:
            name = f"**{name} (Hauptzahl)**"
        ids = z.get("gegenbeispiele") or []
        aus.append(f"- {name}: {len(ids)} von {z['n']}" + (f": {', '.join(ids)}" if ids else ""))
    return aus


SPALTEN_TEXT = ("Mittel, Median, Streuung und \u201e\u00fcber 0\u201c: marktbereinigt (Fonds minus Beta mal SPY), "
                "ohne Kosten. \u201eNetto\u201c: Mittelwert in Richtung der Idee nach Kosten (bei der L\u00fccke ohne "
                "Kosten, sie war nicht handelbar). \u201enetto \u00fcber 0\u201c: Anteil der Ereignisse, bei denen "
                "danach etwas \u00fcbrig blieb. p: Vorzeichen-Tausch-Test des Netto-Werts. p nach Holm: korrigiert "
                "\u00fcber alle Nebenzahlen dieses Berichts.")


def bericht_text(ergebnis: dict) -> str:
    k = ergebnis
    zeilen = []
    kopf = "# Studie: \u00d6l-Angebotsschocks"
    if k["kuenstlich"]:
        kopf += " (K\u00dcNSTLICHE KURSE, kein Ergebnis)"
    zeilen += [kopf, "", f"Lauf {k['kennung']} vom {k['zeit']}. Festgelegt in `HYPOTHESEN.md` unter "
               f"\u201e{STUDIE}\u201c. Holdout ab {HOLDOUT_AB}: abgeschnitten, bevor gerechnet wurde.", ""]
    if k["kuenstlich"]:
        zeilen += ["**Achtung: Diese Kurse sind erfunden.** In die L\u00fccke ist eine Reaktion gelegt, danach gibt "
                   "es keine Nachbewegung. Das Programm sollte also eine gro\u00dfe L\u00fccke und keinen handelbaren "
                   "Vorteil melden.", ""]
    if k.get("kurse_von"):
        zeilen += [f"Nachgerechnet mit den eingefrorenen Kursen aus Lauf {k['kurse_von']}.", ""]
    if k.get("hinweise"):
        zeilen += ["## Hinweise zu diesem Lauf", ""] + [f"- **{h}**" for h in k["hinweise"]] + [""]
    u = k["urteil"]
    zeilen += ["## Hauptzahl", "",
               f"Familie A, XLE, marktbereinigt vom ersten handelbaren Kurs bis zum 5. Schlusskurs danach, nach "
               f"Kosten ({bericht.pz(k['kosten'], vorzeichen=False)}): **{bericht.pz(u.get('netto_mittel'))}** im "
               f"Mittel, {u.get('n', 0)} Ereignisse, p = {bericht.pwert(u.get('p'), ALPHA)} (Vorzeichen-Tausch), "
               f"Vorzeichentest p = {bericht.pwert(u.get('p_vorzeichen'), ALPHA)}.", "",
               f"**Urteil:** {u['text']}.", ""]
    v = k.get("versuch") or {}
    if v:
        art = "Probel\u00e4ufe mit k\u00fcnstlichen Kursen" if k["kuenstlich"] else "L\u00e4ufe mit echten Kursen"
        zeilen += ["## Versuche und \u00c4nderungen an der Liste", "",
                   f"Fassung {v['fassung_nr']} von {v['versuche']} ({art}; jede andere Liste, jeder andere Code der "
                   "Studie und jede andere Kostenannahme ist ein eigener Versuch)."]
        if v.get("vorher") is None:
            zeilen += ["Es gibt keinen fr\u00fcheren Lauf dieser Studie.", ""]
        else:
            ohne = "" if v.get("vorher_fertig", True) else ", ohne Ergebnis-Eintrag im Laufzettel"
            if v["aenderungen"]:
                zeilen += [f"Gegen\u00fcber Lauf {v['vorher']} ({v['vorher_zeit']} UTC{ohne}) ge\u00e4ndert:", ""] \
                    + [f"- {a}" for a in v["aenderungen"]] + [""]
            else:
                zeilen += [f"Gegen\u00fcber Lauf {v['vorher']} ({v['vorher_zeit']} UTC{ohne}): Liste, Code der Studie "
                           "und Kosten unver\u00e4ndert.", ""]
        if k.get("kurse_von"):
            alt = v.get("vorher_urteil") or {}
            gleich = alt.get("n") == u.get("n") and alt.get("netto_mittel") is not None and \
                u.get("netto_mittel") is not None and abs(alt["netto_mittel"] - u["netto_mittel"]) < 1e-12
            zeilen += [f"Hauptzahl damals: {bericht.pz(alt.get('netto_mittel'))} bei {alt.get('n', '-')} Ereignissen, "
                       f"heute: {bericht.pz(u.get('netto_mittel'))} bei {u.get('n', 0)} Ereignissen. "
                       + ("**Gleich.**" if gleich else "**Nicht gleich.** Mit denselben Kursen kommt etwas anderes "
                          "heraus, weil sich Liste, Code oder Kosten ge\u00e4ndert haben (siehe oben)."), ""]
    zeilen += ["## Alle Zahlen", "", SPALTEN_TEXT, "", _zahlen_tabelle(k["zahlen"], k["holm"]), ""]
    if k["vergleich"]:
        zeilen += ["## Familie A gegen Familie G", "",
                   "Unterschied der Mittelwerte (marktbereinigt, ohne Kosten). Test: Die Ereignisse werden "
                   "zuf\u00e4llig auf die zwei Familien verteilt. Stichprobe, Streuung, Anteil \u00fcber 0 und "
                   "Gegenbeispiele je Familie stehen oben.", "",
                   bericht.tabelle_md([{"fonds": x["fonds"], "was": teil_name(x["groesse"]),
                                        "n": f"{x['n_a']} / {x['n_g']}",
                                        "a": f"{bericht.pz(x['mittel_a'])} / {bericht.pz(x['median_a'])}",
                                        "g": f"{bericht.pz(x['mittel_g'])} / {bericht.pz(x['median_g'])}",
                                        "u": bericht.pz(x["unterschied"]), "p": bericht.pwert(x["p"]),
                                        "holm": bericht.pwert(k["holm"].get(("A-G", x["fonds"], x["groesse"])))}
                                       for x in k["vergleich"]],
                                      [("fonds", "Fonds"), ("was", "Teil"), ("n", "n (A / G)"),
                                       ("a", "A: Mittel / Median"), ("g", "G: Mittel / Median"),
                                       ("u", "A minus G"), ("p", "p (Vertauschen)"), ("holm", "p nach Holm")]), ""]
    zeilen += ["## Gegenbeispiele", "", "Ereignisse, bei denen netto (in Richtung der Idee, nach Kosten) nichts "
               "\u00fcbrig blieb, je Zahl:", ""] + _gegenbeispiele(k["zahlen"]) + [""]
    zeilen += ["## Charts", ""] + [f"![{name}]({Path(p).name})" for name, p in k["charts"].items()] + [""]
    zeilen += ["## Ereignisse", ""]
    ev = []
    for e in k["ereignisse"]:
        ev.append({"id": e["id"], "fam": e["familie"], "bezug": e["bezugstag"], "einstieg":
                   f"{e['einstieg_tag']} {e['einstieg_art']}", "status": e["status"]})
    zeilen += [bericht.tabelle_md(ev, [("id", "Ereignis"), ("fam", "Familie"), ("bezug", "Bezugstag"),
                                       ("einstieg", "Erster handelbarer Kurs"), ("status", "gerechnet?")]), ""]
    if k.get("kontrolle"):
        kz = k["kontrolle"]
        zeilen += ["## Kontrolle mit den verworfenen Kandidaten (Nebenzahlen)", "",
                   f"Dieselbe Rechnung, aber mit den {kz['dazu']} verworfenen Kandidaten, die eine Familie h\u00e4tten "
                   f"(Spalte familie_wenn_gezaehlt): {', '.join(kz['ids']) or '-'}. Die Abstandsregel gilt neu "
                   "f\u00fcr alle zusammen. Diese Zahlen entscheiden nichts. Es stehen nur die Zeilen da, die sich "
                   "dadurch \u00e4ndern, alle anderen sind dieselben wie oben.", ""]
        geaendert = kontrolle_geaendert(k["zahlen"], kz["zahlen"])
        if geaendert:
            zeilen += [SPALTEN_TEXT, "", _zahlen_tabelle(geaendert, k["holm"], vorsatz=("Kontrolle",),
                                                         hauptzahl=False), "",
                       "Gegenbeispiele:", ""] + _gegenbeispiele(geaendert, hauptzahl=False) + [""]
        else:
            zeilen += ["Keine Zahl \u00e4ndert sich (die Kandidaten fallen unter die Abstandsregel oder haben keine "
                       "Kurse).", ""]
    zeilen += ["## Daten", ""]
    for t, s in k["stand"].items():
        zeilen.append(f"- {t}: {s.get('zeilen')} Tage, {s.get('von')} bis {s.get('bis')}, Abdruck {s.get('abdruck')}"
                      + (f", abgerufen {s['abruf_utc']}" if s.get("abruf_utc") else ""))
    li = k.get("liste") or {}
    zeilen += ["", f"Liste: {li.get('datei_register', REGISTER.name)} {li.get('register', '-')} "
               f"({len(li.get('zeilen_register') or {})} Zeilen), {li.get('datei_verworfen', VERWORFEN.name)} "
               f"{li.get('verworfen', '-')} ({len(li.get('zeilen_verworfen') or {})} Zeilen). Code und Pakete stehen "
               f"im Laufzettel {k['kennung']}.", ""]
    return "\n".join(zeilen)


def _status(e: dict, je_fonds: dict) -> str:
    if not e["zaehlt"]:
        return f"nein: {e['grund']}"
    teile = []
    for f, (tab, _) in je_fonds.items():
        zeile = tab[tab["id"] == e["id"]] if len(tab) else tab
        if zeile.empty:
            continue
        g = zeile["grund"].iloc[0]
        teile.append(f"{f} ja" if not g else f"{f} nein ({g})")
    return ", ".join(teile)


def studie(kurse: dict, vorbereitet: dict, kuenstlich: bool, kennung: str, stand: dict, liste: dict,
           ausgabe: Path, versuch: dict | None = None, hinweise: list[str] | None = None,
           kurse_von: str | None = None) -> dict:
    """Rechnet alles und schreibt Bericht, Charts und Zahlen. Rueckgabe: das Ergebnis (wie in der .json-Datei)."""
    kosten = kosten_rundreisen()
    je_fonds = rechnen(kurse, vorbereitet["haupt"])
    z = zahlen(je_fonds, kosten)
    vergleich = vergleich_a_g(je_fonds)
    ergebnis = {"kennung": kennung, "zeit": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                "kuenstlich": kuenstlich, "kosten": kosten, "zahlen": z, "urteil": urteil(z), "vergleich": vergleich,
                "stand": stand, "liste": liste, "versuch": versuch or {}, "hinweise": list(hinweise or []),
                "kurse_von": kurse_von}
    kontrolle = vorbereitet["kontrolle"]
    kontroll_zahlen = None
    if len(kontrolle) != len(vorbereitet["haupt"]):
        kontroll_zahlen = zahlen(rechnen(kurse, kontrolle), kosten)
        dazu = sorted(set(kontrolle["id"]) - set(vorbereitet["haupt"]["id"]))
        ergebnis["kontrolle"] = {"zahlen": kontroll_zahlen, "dazu": len(dazu), "ids": dazu}
    ergebnis["holm"] = nebenzahlen_holm(z, vergleich, kontroll_zahlen)
    ergebnis["ereignisse"] = [{"id": r["id"], "familie": r["familie"], "bezugstag": str(r["bezugstag"].date()),
                               "einstieg_tag": str(r["einstieg_tag"].date()), "einstieg_art": r["einstieg_art"],
                               "zaehlt": bool(r["zaehlt"]), "grund": r["grund"]}
                              for _, r in vorbereitet["haupt"].iterrows()]
    for e in ergebnis["ereignisse"]:
        e["status"] = _status(e, je_fonds)
    ausgabe.mkdir(parents=True, exist_ok=True)
    name = "oel_demo" if kuenstlich else f"oel_{kennung}"       # jeder echte Lauf hat seinen eigenen Bericht
    hinweis = "K\u00dcNSTLICHE KURSE, kein Ergebnis." if kuenstlich else \
        f"Lauf {kennung}, Holdout ab {HOLDOUT_AB} abgeschnitten."
    charts = {"Familien": bericht.chart(_pfade_je_familie(je_fonds), FAMILIEN, ausgabe / f"{name}.png",
                                        "\u00d6l-Angebotsschocks: marktbereinigte Bewegung, Tag -5 bis +20", hinweis)}
    fall = vorbereitet["fall"]
    if len(fall):
        fz = register.zeitpunkte(fall).assign(zaehlt=True, grund="")
        pfade = {}
        for f in FONDS:
            if f in kurse:
                tab, pf = auswertung.ereignis_tabelle(kurse[f], kurse[MARKT], fz, FENSTER, holdout_ab=HOLDOUT_AB)
                pfade[f] = pf.loc[FALL_ID] if FALL_ID in pf.index else None
        if any(p is not None for p in pfade.values()):
            charts["Fallbeispiel 24.02.2022"] = bericht.fall_chart(
                pfade, ausgabe / f"{name}_fall.png", "Fallbeispiel 24.02.2022: Russland greift die Ukraine an", hinweis)
    ergebnis["charts"] = {k: str(v) for k, v in charts.items()}
    (ausgabe / f"{name}.md").write_text(bericht_text(ergebnis), encoding="utf-8")
    (ausgabe / f"{name}.json").write_text(json.dumps(_json(ergebnis), ensure_ascii=False, indent=1), encoding="utf-8")
    ergebnis["datei"] = str(ausgabe / f"{name}.md")
    return ergebnis


def _json(x):
    if isinstance(x, dict):
        return {str(k) if not isinstance(k, tuple) else "|".join(map(str, k)): _json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_json(v) for v in x]
    if isinstance(x, (np.floating, float)):
        return None if math.isnan(float(x)) else float(x)
    if isinstance(x, np.integer):
        return int(x)
    return x


def _stand(kurse: dict, herkunft: dict | None = None) -> dict:
    aus = {}
    for t, tab in kurse.items():
        aus[t] = {"zeilen": len(tab), "von": str(tab.index.min().date()) if len(tab) else "",
                  "bis": str(tab.index.max().date()) if len(tab) else "", "abdruck": laufzettel.abdruck(tab)}
        if herkunft and t in herkunft:
            aus[t].update({k: v for k, v in herkunft[t].items() if v and k != "abdruck"})
    return aus


def _kalender_pruefen(kurse: dict) -> list[str]:
    """Passen die Kurstage zum Boersenkalender? Abweichungen sind Datenfehler oder Kalenderfehler."""
    hinweise = []
    for t, tab in kurse.items():
        if tab.empty:
            continue
        soll = kalender.handelstage(max(tab.index.min(), pd.Timestamp(f"{kalender.ERSTES_JAHR}-01-01")),
                                    tab.index.max())
        fehlen = soll.difference(tab.index)
        zu_viel = tab.index.difference(soll)
        if len(fehlen) or len(zu_viel):
            beispiele = ", ".join(str(d.date()) for d in list(fehlen[:3]) + list(zu_viel[:3]))
            hinweise.append(f"{t}: {len(fehlen)} Handelstage ohne Kurs, {len(zu_viel)} Kurse an Tagen ohne Handel "
                            f"(zum Beispiel {beispiele})")
    return hinweise


def _ablage_hinweise(zettel, daten: dict, demo: bool) -> list[str]:
    """Liess sich der Laufzettel schreiben, und liegen die Kurse eingefroren im Archiv? Sonst laesst sich der Lauf
    spaeter nicht nachpruefen. Das muss im Bericht stehen, nicht nur auf dem Bildschirm."""
    aus = []
    if zettel.nicht_geschrieben:
        aus.append(f"Der Laufzettel lie\u00df sich nicht schreiben ({zettel.nicht_geschrieben[0]}). Dieser Lauf ist "
                   "nicht abgelegt und l\u00e4sst sich sp\u00e4ter nicht nachpr\u00fcfen.")
    ohne = sorted(n for n, e in daten.items() if e.get("nicht_abgelegt"))
    if ohne and not demo:
        aus.append(f"Diese Kurse lie\u00dfen sich nicht in {ARCHIV.name}/ einfrieren: {', '.join(ohne)} "
                   f"({daten[ohne[0]]['nicht_abgelegt']}). Mit --kurse-von l\u00e4sst sich der Lauf nicht nachrechnen.")
    return aus


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Studie: Oel-Angebotsschocks (HYPOTHESEN.md)")
    ap.add_argument("--demo", action="store_true", help="kuenstliche Kurse (zeigt nur, dass alles laeuft)")
    ap.add_argument("--nur-pruefen", action="store_true", help="Register pruefen und Zeitpunkte zeigen, ohne Kurse")
    ap.add_argument("--kurse-von", metavar="KENNUNG", help="mit den eingefrorenen Kursen eines frueheren Laufs "
                                                           "nachrechnen (Kennung S... aus dem Laufzettel)")
    ap.add_argument("--register", default=str(REGISTER))
    ap.add_argument("--verworfen", default=str(VERWORFEN))
    ap.add_argument("--ausgabe", default=str(ERGEBNISSE))
    a = ap.parse_args(argv)
    if a.demo and a.kurse_von:
        print("--demo und --kurse-von gehen nicht zusammen.")
        return 2
    try:
        reg, verw = register_laden(Path(a.register), Path(a.verworfen))
    except register.RegisterFehler as fehler:
        print(fehler)
        return 2
    vorbereitet = vorbereiten(reg, verw)
    haupt = vorbereitet["haupt"]
    print(f"Register: {len(reg)} Eintraege, {len(verw)} verworfene Kandidaten.")
    for fam, name in FAMILIEN.items():
        t = haupt[haupt["familie"] == fam]
        print(f"  Familie {fam} ({name}): {len(t)} Ereignisse, davon {int(t['zaehlt'].sum())} nach der Abstandsregel,"
              f" {int((t['zaehlt'] & (t['einstieg_tag'] < pd.Timestamp(HOLDOUT_AB))).sum())} vor dem Holdout")
    if a.nur_pruefen:
        for _, r in haupt.iterrows():
            print(f"  {r['id']:<24} {r['familie']}  Bezug {r['bezugstag'].date()}  erster Kurs "
                  f"{r['einstieg_tag'].date()} {r['einstieg_art']:<10} "
                  f"{'' if r['zaehlt'] else 'zaehlt nicht: ' + r['grund']}")
        return 0
    if haupt.empty:
        print("Im Register steht noch kein Ereignis der Familien A, G oder L. Gerechnet wird nicht.")
        return 2
    liste = liste_stand(Path(a.register), Path(a.verworfen))
    if a.demo:
        kurse, herkunft = kurse_kuenstlich(haupt), None
    elif a.kurse_von:
        kurse, herkunft = kurse_aus_lauf(a.kurse_von)
    else:
        kurse, herkunft = kurse_echt()
    for h in _kalender_pruefen(kurse):
        print("  HINWEIS Kalender:", h)
    stand = _stand(kurse, herkunft)
    datei = LAUFZETTEL_DEMO if a.demo else LAUFZETTEL
    felder = {"studie": STUDIE, "kuenstlich": bool(a.demo), "holdout_ab": HOLDOUT_AB, **liste,
              "code_studie": code_studie(), "kosten": kosten_rundreisen(), "kurse_von": a.kurse_von}
    versuch = versuche(laufzettel.lese(datei), felder, bezug=a.kurse_von)     # vor dem eigenen Eintrag lesen
    daten = laufzettel.einfrieren(kurse, None if a.demo else ARCHIV)
    zettel = laufzettel.neu(datei, vorsatz="S", **felder, regeln={STUDIE: {"daten": daten}})
    hinweise = _ablage_hinweise(zettel, daten, bool(a.demo))
    for h in hinweise:
        print("  HINWEIS:", h)
    ergebnis = studie(kurse, vorbereitet, bool(a.demo), zettel.lauf_id, stand, liste, Path(a.ausgabe),
                      versuch=versuch, hinweise=hinweise, kurse_von=a.kurse_von)
    vorher = len(zettel.nicht_geschrieben)
    zettel.schreibe(laufzettel.ENDE, urteil=ergebnis["urteil"], bericht=ergebnis["datei"])
    if len(zettel.nicht_geschrieben) > vorher:
        text = (f"Das Ergebnis lie\u00df sich nicht in den Laufzettel schreiben ({zettel.nicht_geschrieben[-1]}). "
                "Der Lauf steht dort ohne Ergebnis, z\u00e4hlt aber als Versuch.")
        print("  HINWEIS:", text)
        with open(ergebnis["datei"], "a", encoding="utf-8") as f:
            f.write(f"\n## Hinweis nach dem Lauf\n\n- **{text}**\n")
    print(f"\nHauptzahl: {ergebnis['urteil']['text']}.")
    print(f"Versuch: Fassung {versuch['fassung_nr']} von {versuch['versuche']}"
          + (f", ge\u00e4ndert gegen\u00fcber {versuch['vorher']}: {'; '.join(versuch['aenderungen'])}"
             if versuch["aenderungen"] else ""))
    print(f"Bericht: {ergebnis['datei']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
