"""
Handelsmassnahmen: Zoelle, Sanktionen, Exportkontrollen (Ideen 51, 52, 53)
=========================================================================

Alle drei Ideen arbeiten mit EINEM Register von Massnahmen (CSV, siehe beispieldaten/massnahmen.csv):

  id, titel, angekuendigt, wirksam_ab, aufgehoben_ab, art, von, gegen, produkt, satz, schaerfe,
  quelle, primaerquelle

  angekuendigt   Zeitpunkt der ERSTEN offiziellen Ankuendigung (UTC, mit Uhrzeit wenn bekannt).
                 Ab dann darf eine Strategie davon wissen. Markt reagiert oft hier, nicht erst bei wirksam_ab.
  wirksam_ab     Datum, ab dem die Massnahme gilt.   aufgehoben_ab: leer = gilt noch.
  art            zoll | sanktion | exportkontrolle
  von            wer die Massnahme verhaengt (US, EU, CN ...)
  gegen          Land oder Liste 'CN;MX'. '*' = alle Laender. Fuer Firmen 'unternehmen:Name'.
  produkt        Ware/Rohstoff (frei waehlbarer Name, muss zu deinen anderen Tabellen passen). '*' = alle.
  satz           nur Zoll: ZUSAETZLICHER Zoll in Prozentpunkten (25 = +25 %). Mehrere Zoelle addieren sich.
  schaerfe       nur Sanktion/Exportkontrolle: 0 bis 1 (0.3 = Genehmigungspflicht, 1.0 = komplettes Verbot)

Wird ein Zoll geaendert (z. B. 25 % -> 50 %), traegst du beim alten Eintrag aufgehoben_ab ein
und legst einen neuen an. So bleibt nachvollziehbar, was an welchem Tag galt.

  51 Tariff Intelligence        zoll_wirkung(), gewinner_verlierer()
  52 Sanctions Impact Analyzer  sanktions_betroffenheit(), lade_ofac_sdn(), sdn_aenderungen()
  53 Export Restriction Monitor angebotsrisiko(), hhi()
  fuer alle drei                lade_massnahmen(), gueltige_massnahmen(), neue_massnahmen(), als_ereignisse()
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from geopolitik.grundlagen import Ereignis, Verknuepfungen, nur_datum, zeitpunkt_utc

HANDELS_ARTEN = ("zoll", "sanktion", "exportkontrolle")
INLAND = "INLAND"
ROLLE_SCHWELLE = 0.5            # Prozentpunkte relativer Zollvorteil, ab dem jemand Gewinner/Verlierer heisst


# ===========================================================================
# Register laden und abfragen
# ===========================================================================
def _ja(wert) -> bool:
    return str(wert).strip().lower() in ("1", "ja", "true", "wahr", "x", "yes")


def _datum(wert):
    if wert is None or str(wert).strip() == "" or (isinstance(wert, float) and np.isnan(wert)):
        return pd.NaT
    return pd.Timestamp(wert).normalize()


def lade_massnahmen(pfad_oder_tabelle) -> pd.DataFrame:
    """CSV-Pfad oder DataFrame -> geprueftes Register. Fehler mit Zeilennummer."""
    if isinstance(pfad_oder_tabelle, pd.DataFrame):
        roh = pfad_oder_tabelle.astype(str).replace({"nan": "", "NaT": "", "None": ""})
    else:
        roh = pd.read_csv(pfad_oder_tabelle, dtype=str, keep_default_na=False, comment="#")
    pflicht = {"id", "angekuendigt", "art", "von", "gegen", "produkt"}
    fehlend = pflicht - set(roh.columns)
    if fehlend:
        raise ValueError(f"Massnahmen: Spalten fehlen: {', '.join(sorted(fehlend))}")
    zeilen, fehler = [], []
    for nr, z in enumerate(roh.to_dict("records"), start=2):
        try:
            art = z["art"].strip().lower()
            if art not in HANDELS_ARTEN:
                raise ValueError(f"art '{z['art']}' unbekannt (erlaubt: {', '.join(HANDELS_ARTEN)})")
            angekuendigt = zeitpunkt_utc(z["angekuendigt"])
            wirksam = _datum(z.get("wirksam_ab", "")) if z.get("wirksam_ab", "") else angekuendigt.tz_localize(None).normalize()
            aufgehoben = _datum(z.get("aufgehoben_ab", ""))
            if not pd.isna(aufgehoben) and aufgehoben <= wirksam:
                raise ValueError("aufgehoben_ab muss nach wirksam_ab liegen")
            satz = float(z.get("satz") or 0.0)
            schaerfe = float(z.get("schaerfe") or (1.0 if art != "zoll" else 0.0))
            if art == "zoll" and satz == 0.0:
                raise ValueError("Zoll ohne satz (zusaetzliche Prozentpunkte)")
            if not 0.0 <= schaerfe <= 1.0:
                raise ValueError(f"schaerfe {schaerfe} nicht zwischen 0 und 1")
            gegen = [g.strip() for g in z["gegen"].split(";") if g.strip()]
            if not gegen:
                raise ValueError("gegen ist leer ('*' fuer alle Laender)")
            zeilen.append({
                "id": z["id"].strip(), "titel": z.get("titel", ""), "angekuendigt": angekuendigt,
                "uhrzeit_bekannt": not nur_datum(z["angekuendigt"]), "wirksam_ab": wirksam,
                "aufgehoben_ab": aufgehoben, "art": art, "von": z["von"].strip(), "gegen": gegen,
                "produkt": z["produkt"].strip() or "*", "satz": satz, "schaerfe": schaerfe,
                "quelle": z.get("quelle", ""), "primaerquelle": _ja(z.get("primaerquelle", ""))})
        except (ValueError, TypeError) as e:
            fehler.append(f"Zeile {nr}: {e}")
    if fehler:
        raise ValueError("Massnahmen-Register hat Fehler:\n  " + "\n  ".join(fehler))
    tabelle = pd.DataFrame(zeilen)
    doppelt = tabelle["id"][tabelle["id"].duplicated()].tolist() if len(tabelle) else []
    if doppelt:
        raise ValueError(f"Massnahmen: doppelte id {', '.join(doppelt)}")
    return tabelle.sort_values("angekuendigt", ignore_index=True)


def gueltige_massnahmen(register: pd.DataFrame, am, nur_in_kraft: bool = True, art: str | None = None) -> pd.DataFrame:
    """Was war am Tag 'am' bekannt? nur_in_kraft=True: nur was an dem Tag auch galt.
    nur_in_kraft=False: auch Angekuendigtes, das erst spaeter gilt (wichtig fuer Maerkte!).
    Ankuendigungen zaehlen bis Tagesende UTC von 'am'."""
    if len(register) == 0:
        return register
    tag = pd.Timestamp(am).normalize()
    ende = zeitpunkt_utc(tag) + pd.Timedelta(days=1)
    r = register[register["angekuendigt"] < ende]
    if art:
        r = r[r["art"] == art]
    r = r[r["aufgehoben_ab"].isna() | (r["aufgehoben_ab"] > tag)]
    if nur_in_kraft:
        r = r[r["wirksam_ab"] <= tag]
    return r


def neue_massnahmen(register: pd.DataFrame, seit, bis=None, art: str | None = None) -> pd.DataFrame:
    """Monitor: alles, was zwischen seit und bis ANGEKUENDIGT wurde, mit Vorlaufzeit bis zur Wirkung."""
    von = zeitpunkt_utc(pd.Timestamp(seit).normalize())
    bis_t = zeitpunkt_utc(pd.Timestamp(bis).normalize()) + pd.Timedelta(days=1) if bis is not None else None
    r = register[register["angekuendigt"] >= von]
    if bis_t is not None:
        r = r[r["angekuendigt"] < bis_t]
    if art:
        r = r[r["art"] == art]
    r = r.copy()
    r["vorlauf_tage"] = [(w - a.tz_localize(None).normalize()).days for w, a in zip(r["wirksam_ab"], r["angekuendigt"])]
    return r


def als_ereignisse(register: pd.DataFrame, staerke_zoll_pro_10pp: float = 0.2) -> list[Ereignis]:
    """Register -> Ereignisse fuer Zeitachse und Indizes. Staerke Zoll: 0.2 je 10 Prozentpunkte (max 1)."""
    ergebnis = []
    for z in register.to_dict("records"):
        staerke = min(1.0, z["satz"] / 10 * staerke_zoll_pro_10pp) if z["art"] == "zoll" else z["schaerfe"]
        ergebnis.append(Ereignis(id=z["id"], zeitpunkt=z["angekuendigt"], art=z["art"],
                                 titel=z["titel"] or z["id"], akteur=z["von"], ziel=z["gegen"],
                                 rohstoffe=[] if z["produkt"] == "*" else [z["produkt"]],
                                 staerke=staerke, quelle=z["quelle"], primaerquelle=z["primaerquelle"],
                                 uhrzeit_bekannt=z["uhrzeit_bekannt"]))
    return ergebnis


def _trifft(gegen: list[str], land: str) -> bool:
    return "*" in gegen or land in gegen


# ===========================================================================
# 51  Tariff Intelligence
# ===========================================================================
def lade_importe(pfad_oder_tabelle) -> pd.DataFrame:
    """Importstruktur: importeur, produkt, lieferland, anteil (0 bis 1), optional wert (z. B. Mrd USD).
    Die Anteile je importeur+produkt sollen 1 ergeben; Inlandsproduktion als lieferland 'INLAND'.
    Kostenlose Quelle fuer echte Zahlen: UN Comtrade (comtradeplus.un.org) oder WITS (wits.worldbank.org)."""
    t = (pfad_oder_tabelle.copy() if isinstance(pfad_oder_tabelle, pd.DataFrame)
         else pd.read_csv(pfad_oder_tabelle, comment="#"))
    fehlend = {"importeur", "produkt", "lieferland", "anteil"} - set(t.columns)
    if fehlend:
        raise ValueError(f"Importe: Spalten fehlen: {', '.join(sorted(fehlend))}")
    t["anteil"] = t["anteil"].astype(float)
    summe = t.groupby(["importeur", "produkt"])["anteil"].sum()
    falsch = summe[(summe - 1.0).abs() > 0.02]
    if len(falsch):
        raise ValueError("Importe: Anteile ergeben nicht 1 bei " +
                         ", ".join(f"{i}/{p} ({s:.2f})" for (i, p), s in falsch.items()))
    return t


def zusatzzoll(register: pd.DataFrame, importeur: str, lieferland: str, produkt: str, am,
               nur_in_kraft: bool = True) -> float:
    """Summe aller Zusatzzoelle (Prozentpunkte), die 'importeur' am Tag 'am' auf 'produkt' aus 'lieferland' erhebt."""
    if lieferland == INLAND:
        return 0.0
    r = gueltige_massnahmen(register, am, nur_in_kraft, art="zoll")
    r = r[(r["von"] == importeur) & r["produkt"].isin([produkt, "*"])]
    return float(sum(z["satz"] for z in r.to_dict("records") if _trifft(z["gegen"], lieferland)))


def zoll_wirkung(importe: pd.DataFrame, register: pd.DataFrame, am, vorher=None,
                 nur_in_kraft: bool = True) -> pd.DataFrame:
    """Vergleicht die Zusatzzoelle am Tag 'vorher' (Standard: Tag vor der ersten Massnahme)
    mit dem Tag 'am'. Je Lieferland:
      aenderung            eigene Zollaenderung in Prozentpunkten
      konkurrenz_aenderung Durchschnitt der Konkurrenten (gewichtet mit Marktanteil, INLAND zaehlt mit 0)
      relativer_vorteil    konkurrenz_aenderung - aenderung  (> 0: Wettbewerbsvorteil = Gewinner)
    Plus je importeur+produkt die Zeile lieferland='GESAMT' mit der Kostensteigerung aller Importe.
    Achtung: Gewichte sind die Marktanteile VOR den Zoellen. Verschiebungen danach sind die Wirkung,
    nicht die Ursache, und werden hier nicht vorhergesagt."""
    if vorher is None:
        vorher = (register["wirksam_ab"].min() - pd.Timedelta(days=1)) if len(register) else am
    zeilen = []
    for (imp, prod), gruppe in importe.groupby(["importeur", "produkt"], sort=False):
        anteile = gruppe.set_index("lieferland")["anteil"]
        alt = {l: zusatzzoll(register, imp, l, prod, vorher, nur_in_kraft) for l in anteile.index}
        neu = {l: zusatzzoll(register, imp, l, prod, am, nur_in_kraft) for l in anteile.index}
        delta = pd.Series({l: neu[l] - alt[l] for l in anteile.index})
        for land, anteil in anteile.items():
            rest = anteile.drop(land)
            konkurrenz = float((rest * delta[rest.index]).sum() / rest.sum()) if rest.sum() > 0 else 0.0
            vorteil = konkurrenz - delta[land]
            rolle = "Gewinner" if vorteil > ROLLE_SCHWELLE else "Verlierer" if vorteil < -ROLLE_SCHWELLE else "neutral"
            zeilen.append({"importeur": imp, "produkt": prod, "lieferland": land, "anteil": anteil,
                           "zoll_vorher": alt[land], "zoll_nachher": neu[land], "aenderung": delta[land],
                           "konkurrenz_aenderung": konkurrenz, "relativer_vorteil": vorteil, "rolle": rolle})
        zeilen.append({"importeur": imp, "produkt": prod, "lieferland": "GESAMT", "anteil": float(anteile.sum()),
                       "zoll_vorher": float((anteile * pd.Series(alt)).sum()),
                       "zoll_nachher": float((anteile * pd.Series(neu)).sum()),
                       "aenderung": float((anteile * delta).sum()), "konkurrenz_aenderung": np.nan,
                       "relativer_vorteil": np.nan, "rolle": "Kostenanstieg"})
    return pd.DataFrame(zeilen)


def gewinner_verlierer(wirkung: pd.DataFrame, netz: Verknuepfungen | None = None) -> pd.DataFrame:
    """Fasst zoll_wirkung() je Land zusammen (gewichtet mit Marktanteil, bei Spalte 'wert' mit
    Handelswert) und verteilt es ueber Kanten land -> unternehmen (Anteil der Produktion des
    Unternehmens in diesem Land) auf Unternehmen. Rueckgabe: typ, name, vorteil, sortiert."""
    w = wirkung[wirkung["lieferland"] != "GESAMT"].copy()
    gewicht = w["anteil"] * w["wert"] if "wert" in w.columns else w["anteil"]
    w["gewicht"] = gewicht
    laender = (w.assign(x=w["relativer_vorteil"] * w["gewicht"]).groupby("lieferland")
               .agg(x=("x", "sum"), g=("gewicht", "sum")))
    laender = (laender["x"] / laender["g"]).rename("vorteil")
    zeilen = [{"typ": "land", "name": l, "vorteil": v} for l, v in laender.items()]
    if netz is not None and len(netz.kanten):
        k = netz.kanten
        k = k[(k["von_typ"] == "land") & (k["nach_typ"] == "unternehmen") & k["von"].isin(laender.index)]
        firmen = k.assign(x=k["gewicht"] * k["von"].map(laender)).groupby("nach")["x"].sum()
        zeilen += [{"typ": "unternehmen", "name": f, "vorteil": v} for f, v in firmen.items()]
    t = pd.DataFrame(zeilen, columns=["typ", "name", "vorteil"])
    return t.sort_values("vorteil", ascending=False, ignore_index=True)


# ===========================================================================
# 52  Sanctions Impact Analyzer
# ===========================================================================
def _start_knoten(register: pd.DataFrame) -> dict[tuple[str, str], float]:
    """Aus dem Register die Startpunkte fuer das Netz: gegen='RU' -> ('land','RU'),
    gegen='unternehmen:X' -> ('unternehmen','X'). Mehrere Massnahmen: staerkste zaehlt."""
    starts: dict[tuple[str, str], float] = {}
    for z in register.to_dict("records"):
        for g in z["gegen"]:
            if g == "*":
                continue
            typ, name = g.split(":", 1) if ":" in g else ("land", g)
            starts[(typ, name)] = max(starts.get((typ, name), 0.0), z["schaerfe"])
    return starts


def sanktions_betroffenheit(register: pd.DataFrame, netz: Verknuepfungen, am, nur_in_kraft: bool = True,
                            max_tiefe: int = 3) -> pd.DataFrame:
    """Welche Rohstoffe, Branchen und Unternehmen haengen an sanktionierten Laendern/Firmen?
    Betroffenheit = schaerfe * Produkt der Gewichte entlang des staerksten Pfades;
    mehrere Sanktionsziele addieren sich (gedeckelt bei 1).
    Bei Rohstoffen heisst das: Anteil des Weltangebots, der unter Sanktion steht."""
    r = gueltige_massnahmen(register, am, nur_in_kraft, art="sanktion")
    starts = _start_knoten(r)
    if not starts:
        return pd.DataFrame(columns=["typ", "name", "betroffenheit", "ausloeser"])
    return netz.betroffen_von_vielen(starts, max_tiefe)


# OFAC (US-Finanzministerium) veroeffentlicht die SDN-Liste kostenlos:
#   https://sanctionslist.ofac.treas.gov  ->  Datei sdn.csv (ohne Kopfzeile, '-0-' = leer)
OFAC_SPALTEN = ["ent_num", "name", "typ", "programm", "titel", "rufzeichen", "schiffstyp", "tonnage",
                "brt", "flagge", "eigner", "bemerkung"]
# Haeufige Programmkuerzel -> Land (Auswahl; vollstaendige Liste auf der OFAC-Seite)
OFAC_PROGRAMM_LAND = {"RUSSIA-EO14024": "RU", "UKRAINE-EO13660": "RU", "UKRAINE-EO13661": "RU",
                      "UKRAINE-EO13662": "RU", "IRAN": "IR", "IRAN-EO13846": "IR", "IRAN-EO13902": "IR",
                      "IRGC": "IR", "SYRIA": "SY", "VENEZUELA": "VE", "VENEZUELA-EO13850": "VE",
                      "VENEZUELA-EO13884": "VE", "DPRK": "KP", "DPRK2": "KP", "DPRK3": "KP", "DPRK4": "KP",
                      "CUBA": "CU", "BELARUS": "BY", "BELARUS-EO14038": "BY", "CMIC-EO13959": "CN",
                      "BURMA-EO14014": "MM"}


def lade_ofac_sdn(pfad: str | Path) -> pd.DataFrame:
    """Liest die OFAC-Datei sdn.csv. Ergebnis: ent_num, name, typ, programme (Liste), laender (Liste).
    Nicht live getestet (aus der Cloud nicht erreichbar); Format laut OFAC-Dokumentation."""
    t = pd.read_csv(pfad, header=None, names=OFAC_SPALTEN, dtype=str, na_values=["-0-", " -0-"],
                    keep_default_na=False, encoding="latin-1", on_bad_lines="warn")
    t = t[pd.to_numeric(t["ent_num"], errors="coerce").notna()].copy()     # Fusszeile entfernen
    t["ent_num"] = t["ent_num"].astype(int)
    t["typ"] = t["typ"].fillna("entity").str.strip().replace({"": "entity"})
    t["programme"] = t["programm"].fillna("").map(
        lambda p: [x.strip(" []") for x in p.replace(";", " ").split() if x.strip(" []")])
    t["laender"] = t["programme"].map(lambda ps: sorted({OFAC_PROGRAMM_LAND[p] for p in ps if p in OFAC_PROGRAMM_LAND}))
    return t[["ent_num", "name", "typ", "programme", "laender", "bemerkung"]].reset_index(drop=True)


def sdn_aenderungen(alt: pd.DataFrame, neu: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Vergleicht zwei Staende der SDN-Liste (z. B. gestern und heute heruntergeladen).
    Rueckgabe: {'neu': ..., 'entfernt': ..., 'je_land': Anzahl neuer Eintraege je Land}."""
    neu_eintraege = neu[~neu["ent_num"].isin(alt["ent_num"])]
    entfernt = alt[~alt["ent_num"].isin(neu["ent_num"])]
    je_land = neu_eintraege.explode("laender")["laender"].fillna("unbekannt").value_counts()
    return {"neu": neu_eintraege.reset_index(drop=True), "entfernt": entfernt.reset_index(drop=True),
            "je_land": je_land.rename("neue_eintraege")}


# ===========================================================================
# 53  Export Restriction Monitor
# ===========================================================================
def hhi(anteile) -> float:
    """Herfindahl-Hirschman-Index (0 bis 10000). Ueber 2500 gilt ein Markt als hoch konzentriert.
    Anteile werden vorher auf Summe 1 gebracht."""
    a = np.asarray(list(anteile), dtype=float)
    if a.sum() <= 0:
        return float("nan")
    a = a / a.sum()
    return float((a ** 2).sum() * 10000)


def produktionsanteile(netz: Verknuepfungen, produkt: str) -> pd.Series:
    """Weltproduktions-Anteile je Land aus Kanten land -> rohstoff (bzw. -> produkt)."""
    k = netz.kanten
    k = k[(k["von_typ"] == "land") & (k["nach"] == produkt) & k["nach_typ"].isin(["rohstoff", "produkt"])]
    return k.groupby("von")["gewicht"].max()


def _gilt_fuer_kaeufer(z: dict, kaeufer: str | None) -> bool:
    if z["art"] == "exportkontrolle":
        return "*" in z["gegen"] or (kaeufer is not None and kaeufer in z["gegen"])
    return kaeufer is None or z["von"] == kaeufer          # Sanktion bindet die Kaeufer im verhaengenden Land


def angebotsrisiko(register: pd.DataFrame, netz: Verknuepfungen, am, kaeufer: str | None = None,
                   nur_in_kraft: bool = False, arten=("exportkontrolle", "sanktion")) -> pd.DataFrame:
    """Je betroffenem Produkt, aus Sicht eines Kaeuferlandes:
      betroffen        Anteil des Weltangebots, der fuer diesen Kaeufer beschraenkt ist
                       = Summe(Produktionsanteil Land * schaerfe), je Land die schaerfste Massnahme
      hhi_vorher       Konzentration des Angebots ohne Beschraenkung (0 bis 10000)
      hhi_rest         Konzentration des fuer diesen Kaeufer noch frei verfuegbaren Angebots
      groesster_rest   wer danach den groessten Anteil liefert
      stufe            hoch (>= 50 %), mittel (>= 20 %), niedrig

    kaeufer=None ("Weltmarkt"): Exportkontrollen gegen alle ('*') und alle Sanktionen.
    kaeufer='US': zusaetzlich Exportkontrollen, die sich gegen die USA richten; Sanktionen nur,
                  wenn die USA sie selbst verhaengt haben.
    Exportkontrolle wirkt, wenn das Land 'von' das Produkt herstellt; Sanktion, wenn das Land
    'gegen' es herstellt. Standard nur_in_kraft=False: Ankuendigungen zaehlen schon (Vorwarnung!).
    Die Rechnung ist bewusst grob: Lager, Recycling und Umwege ueber Drittlaender sind nicht drin."""
    r = gueltige_massnahmen(register, am, nur_in_kraft)
    r = r[r["art"].isin(arten)]
    beschraenkt: dict[str, dict[str, float]] = {}
    for z in r.to_dict("records"):
        if not _gilt_fuer_kaeufer(z, kaeufer):
            continue
        if z["art"] == "exportkontrolle":
            laender = [z["von"]]
        else:
            laender = [g for g in z["gegen"] if ":" not in g and g != "*"]
        produkte = [z["produkt"]] if z["produkt"] != "*" else sorted(set(netz.kanten["nach"]))
        for p in produkte:
            for land in laender:
                vorher = beschraenkt.setdefault(p, {}).get(land, 0.0)
                beschraenkt[p][land] = max(vorher, z["schaerfe"])
    zeilen = []
    for p, laender in beschraenkt.items():
        anteile = produktionsanteile(netz, p)
        if anteile.empty:
            continue
        frei = anteile.copy()
        for land, s in laender.items():
            if land in frei.index:
                frei[land] *= (1 - s)
        betroffen = float(anteile.sum() - frei.sum())
        if betroffen <= 0:
            continue
        zeilen.append({"produkt": p, "betroffen": betroffen, "hhi_vorher": hhi(anteile),
                       "hhi_rest": hhi(frei), "groesster_rest": frei.idxmax() if frei.sum() > 0 else "",
                       "stufe": "hoch" if betroffen >= 0.5 else "mittel" if betroffen >= 0.2 else "niedrig"})
    t = pd.DataFrame(zeilen, columns=["produkt", "betroffen", "hhi_vorher", "hhi_rest", "groesster_rest", "stufe"])
    return t.sort_values("betroffen", ascending=False, ignore_index=True)


def folgen_fuer_branchen(risiko: pd.DataFrame, netz: Verknuepfungen) -> pd.DataFrame:
    """Gibt das Angebotsrisiko je Produkt ueber das Netz an Branchen und Unternehmen weiter."""
    starts = {("rohstoff", p): b for p, b in zip(risiko["produkt"], risiko["betroffen"])}
    starts.update({("produkt", p): b for p, b in zip(risiko["produkt"], risiko["betroffen"])})
    t = netz.betroffen_von_vielen(starts, max_tiefe=3)
    return t[t["typ"].isin(["branche", "unternehmen"])].reset_index(drop=True)
