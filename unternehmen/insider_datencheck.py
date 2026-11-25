"""
Datencheck fuer die Nischen-Frage "gehaeufte Insiderkaeufe" (Schritt 0)
======================================================================

Dieses Programm schaut nur nach, OB es genug Daten fuer eine Studie gibt. Es beantwortet zwei Fragen:

  1. Wie viele Kaufgruppen gibt es pro Jahr?  Eine Kaufgruppe heisst hier: mehrere verschiedene
     Vorstaende oder Direktoren derselben Firma melden innerhalb von 30 Tagen einen Kauf an der
     Boerse (Form 4, Code P). Quelle: die Vierteljahres-Datensaetze der SEC ("Insider Transactions
     Data Sets"), kostenlos.
  2. Liefert Alpaca fuer solche Firmen Tageskurse, auch fuer Firmen, die es heute nicht mehr gibt?
     Dafuer wird eine feste Stichprobe gezogen (gleiche Saat, gleiche Stichprobe).

Es rechnet KEINE Renditen. Von den Kursen NACH dem Meldetag werden nur die Tage gezaehlt, kein
einziger Preis wird gelesen. Vor dem Meldetag werden Preis und Umsatz gelesen, um zu sehen, wie klein
und wie handelbar die Firmen sind. So bleibt die Studie ungesehen, bis die Regel in HYPOTHESEN.md steht.

Start (im Projektordner):
    python -m unternehmen.insider_datencheck             SEC-Datensaetze laden, zaehlen, Alpaca-Stichprobe
    python -m unternehmen.insider_datencheck --ohne-kurse   nur zaehlen, Alpaca nicht fragen
    python -m unternehmen.insider_datencheck --demo      kuenstliche Daten, nichts aus dem Netz

Ergebnis: unternehmen/ergebnisse/insider_datencheck.md
Die SEC-Dateien bleiben in unternehmen/sec_cache/ liegen, ein zweiter Start laedt nichts doppelt.
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import re
import sys
import time
import zipfile
from pathlib import Path
from urllib.parse import urlencode

import numpy as np
import pandas as pd

ORDNER = Path(__file__).resolve().parent
PROJEKT = ORDNER.parent
if str(PROJEKT) not in sys.path:
    sys.path.insert(0, str(PROJEKT))

ERGEBNISSE = ORDNER / "ergebnisse"
# Adresse und Spaltennamen stammen aus dem Gedaechtnis und sind nicht geprueft. Stimmt etwas nicht,
# steht es im Bericht (Spalte "Hinweis"), statt dass das Programm abbricht.
SEC_ADRESSE = "https://www.sec.gov/files/structureddata/data/insider-transactions-data-sets/{quartal}_form345.zip"
ALPACA_ADRESSE = "https://data.alpaca.markets/v2/stocks/{symbol}/bars"
ERSTES_JAHR = 2016                     # Alpaca liefert Kurse erst ab etwa 2016
FENSTER_TAGE = 30                      # so nah muessen die Kaeufe beieinander liegen
SPERRE_TAGE = 90                       # danach zaehlt dieselbe Firma so lange nicht noch einmal
STUFEN = (2, 3, 4)                     # gezaehlt wird fuer mindestens 2, 3 und 4 verschiedene Kaeufer
HAUPTSTUFE = 3
MINDESTWERT = 100_000.0                # zusaetzliche Zaehlung: Gruppe kauft zusammen fuer mindestens so viel USD
JE_JAHR = 8                            # Groesse der Alpaca-Stichprobe pro Jahr
SAAT = 0
TAGE_DAVOR, TAGE_DANACH = 45, 400
TABELLEN = {
    "SUBMISSION": ("ACCESSION_NUMBER", "FILING_DATE", "DOCUMENT_TYPE", "ISSUERCIK", "ISSUERTRADINGSYMBOL"),
    "REPORTINGOWNER": ("ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNER_RELATIONSHIP"),
    "NONDERIV_TRANS": ("ACCESSION_NUMBER", "TRANS_CODE", "TRANS_ACQUIRED_DISP_CD", "TRANS_SHARES",
                       "TRANS_PRICEPERSHARE"),
}
_TICKER = re.compile(r"^[A-Z]{1,5}([.\-][A-Z]{1,2})?$")
KAUF_SPALTEN = ["firma", "ticker", "gemeldet", "person", "insider", "wert"]


class Aufbaufehler(ValueError):
    """Die Datei der SEC sieht anders aus als erwartet. Der Text sagt, was gefunden wurde."""


# ---------------------------------------------------------------------------------------------- SEC
def quartale(von_jahr: int, heute: dt.date) -> list[str]:
    """'2016q1' ... bis zum laufenden Quartal. Die juengsten gibt es bei der SEC evtl. noch nicht."""
    return [f"{j}q{q}" for j in range(von_jahr, heute.year + 1) for q in range(1, 5)
            if (j, q) <= (heute.year, (heute.month - 1) // 3 + 1)]


def _tabelle(archiv: zipfile.ZipFile, name: str) -> pd.DataFrame:
    treffer = [n for n in archiv.namelist() if Path(n).name.upper() == name + ".TSV"]
    if not treffer:
        raise Aufbaufehler(f"{name}.tsv fehlt. Im Archiv liegen: {', '.join(archiv.namelist()[:12])}")
    t = pd.read_csv(io.BytesIO(archiv.read(treffer[0])), sep="\t", dtype=str, keep_default_na=False,
                    encoding="latin-1", on_bad_lines="skip", quoting=3)
    t.columns = [str(s).strip().upper() for s in t.columns]
    fehlen = [s for s in TABELLEN[name] if s not in t.columns]
    if fehlen:
        raise Aufbaufehler(f"{name}.tsv ohne Spalte {', '.join(fehlen)}. Vorhanden: {', '.join(t.columns[:25])}")
    return t


def _datum(spalte: pd.Series) -> pd.Series:
    d = pd.to_datetime(spalte, format="%d-%b-%Y", errors="coerce")
    if d.isna().all():                                              # anderes Format, z. B. 2023-03-31
        d = pd.to_datetime(spalte, errors="coerce")
    return d


def ticker_sauber(text) -> str:
    """Boersenkuerzel so, wie Alpaca es erwartet. Leer, wenn die Angabe kein Kuerzel ist (z. B. 'NONE')."""
    t = str(text).strip().upper().split(":")[-1].strip()            # 'NYSE: ABC' -> 'ABC'
    if t in ("", "NONE", "N/A", "NA", "NULL") or not _TICKER.match(t):
        return ""
    return t.replace("-", ".")


def kaeufe_aus_zip(inhalt: bytes) -> pd.DataFrame:
    """Alle Boersenkaeufe (Code P, erworben) aus Form 4 eines Quartals, je Meldung und Person eine Zeile."""
    with zipfile.ZipFile(io.BytesIO(inhalt)) as z:
        meldung, person, handel = (_tabelle(z, n) for n in TABELLEN)
    handel = handel[(handel["TRANS_CODE"].str.strip().str.upper() == "P")
                    & (handel["TRANS_ACQUIRED_DISP_CD"].str.strip().str.upper() == "A")]
    wert = (pd.to_numeric(handel["TRANS_SHARES"], errors="coerce")
            * pd.to_numeric(handel["TRANS_PRICEPERSHARE"], errors="coerce"))
    je_meldung = wert.groupby(handel["ACCESSION_NUMBER"]).sum(min_count=1).rename("wert").reset_index()
    meldung = meldung[meldung["DOCUMENT_TYPE"].str.strip() == "4"]          # Korrekturen (4/A) zaehlen nicht doppelt
    t = je_meldung.merge(meldung, on="ACCESSION_NUMBER").merge(
        person[["ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNER_RELATIONSHIP"]], on="ACCESSION_NUMBER")
    rolle = t["RPTOWNER_RELATIONSHIP"].str.lower()
    out = pd.DataFrame({
        "firma": t["ISSUERCIK"].str.strip().str.lstrip("0"),
        "ticker": t["ISSUERTRADINGSYMBOL"].map(ticker_sauber),
        "gemeldet": _datum(t["FILING_DATE"]),
        "person": t["RPTOWNERCIK"].str.strip().str.lstrip("0"),
        "insider": rolle.str.contains("director") | rolle.str.contains("officer"),
        "wert": t["wert"],
    }, columns=KAUF_SPALTEN)
    return out.dropna(subset=["gemeldet"]).reset_index(drop=True)


def kaufgruppen(kaeufe: pd.DataFrame, mindestens: int, mindestwert: float = 0.0) -> pd.DataFrame:
    """Tage, an denen eine Kaufgruppe erstmals bekannt war: mindestens so viele verschiedene Vorstaende oder
    Direktoren einer Firma haben in den letzten FENSTER_TAGE Tagen einen Kauf gemeldet. Danach ruht die Firma
    SPERRE_TAGE Tage, damit dieselbe Kaufwelle nicht mehrfach zaehlt."""
    k = kaeufe[kaeufe["insider"]]
    genug = k.groupby("firma")["person"].nunique()
    k = k[k["firma"].isin(genug[genug >= mindestens].index)]
    zeilen = []
    for firma, g in k.groupby("firma", sort=True):
        g = g.sort_values("gemeldet")
        frei_ab = None
        for tag in g["gemeldet"].drop_duplicates():
            if frei_ab is not None and tag < frei_ab:
                continue
            f = g[(g["gemeldet"] <= tag) & (g["gemeldet"] > tag - pd.Timedelta(days=FENSTER_TAGE))]
            summe = f["wert"].sum()
            if f["person"].nunique() >= mindestens and summe >= mindestwert:
                kuerzel = [t for t in f["ticker"] if t]
                zeilen.append({"firma": firma, "ticker": kuerzel[-1] if kuerzel else "", "tag": tag,
                               "kaeufer": int(f["person"].nunique()), "wert": float(summe)})
                frei_ab = tag + pd.Timedelta(days=SPERRE_TAGE)
    out = pd.DataFrame(zeilen, columns=["firma", "ticker", "tag", "kaeufer", "wert"])
    out["tag"] = pd.to_datetime(out["tag"])                         # auch die leere Tabelle traegt Datumswerte
    return out


def zaehlung(kaeufe: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Tabelle Jahr x Stufe und die Kaufgruppen der Hauptstufe (fuer die Stichprobe)."""
    spalten, haupt = {}, None
    for stufe in STUFEN:
        g = kaufgruppen(kaeufe, stufe)
        spalten[f"ab {stufe} Käufer"] = g["tag"].dt.year.value_counts()
        if stufe == HAUPTSTUFE:
            haupt = g
            spalten[f"ab {stufe}, mit Kürzel"] = g.loc[g["ticker"] != "", "tag"].dt.year.value_counts()
            spalten[f"ab {stufe} und ab {MINDESTWERT / 1000:.0f} Tsd. USD"] = (
                g.loc[g["wert"] >= MINDESTWERT, "tag"].dt.year.value_counts())
    return pd.DataFrame(spalten).fillna(0).astype(int).sort_index(), haupt


def sec_laden(heute: dt.date, client=None, melden=print) -> tuple[pd.DataFrame, list[dict]]:
    if client is None:
        from unternehmen.edgar import SecClient
        client = SecClient()
    teile, verlauf = [], []
    for q in quartale(ERSTES_JAHR, heute):
        eintrag = {"quartal": q, "kaeufe": 0, "hinweis": ""}
        try:
            k = kaeufe_aus_zip(client.hole(SEC_ADRESSE.format(quartal=q), unveraenderlich=True))
            eintrag["kaeufe"] = len(k)
            teile.append(k)
        except (RuntimeError, Aufbaufehler, zipfile.BadZipFile) as fehler:     # SecFehler ist ein RuntimeError
            eintrag["hinweis"] = str(fehler).splitlines()[0][:300]
        melden(f"  {q}: " + (eintrag["hinweis"] or f"{eintrag['kaeufe']} Kaufmeldungen"))
        verlauf.append(eintrag)
    alle = pd.concat(teile, ignore_index=True) if teile else pd.DataFrame(columns=KAUF_SPALTEN)
    return alle.drop_duplicates().reset_index(drop=True), verlauf


# ------------------------------------------------------------------------------------------- Alpaca
def stichprobe(gruppen: pd.DataFrame, je_jahr: int = JE_JAHR, saat: int = SAAT) -> pd.DataFrame:
    """Feste Zufallsauswahl je Jahr aus den Kaufgruppen mit brauchbarem Kuerzel."""
    g = gruppen[gruppen["ticker"] != ""].sort_values(["tag", "firma"]).reset_index(drop=True)
    wuerfel = np.random.default_rng(saat)
    teile = []
    for _, teil in g.groupby(g["tag"].dt.year, sort=True):
        wahl = wuerfel.choice(len(teil), size=min(je_jahr, len(teil)), replace=False)
        teile.append(teil.iloc[sorted(wahl)])
    return pd.concat(teile, ignore_index=True) if teile else g


def alpaca_kopf() -> dict:
    import schluessel
    schluessel.laden()
    kopf = {name: os.getenv(name.replace("-", "_"), "").strip() for name in ("APCA-API-KEY-ID", "APCA-API-SECRET-KEY")}
    if not all(kopf.values()):
        raise RuntimeError("Alpaca-Zugang fehlt: APCA_API_KEY_ID und APCA_API_SECRET_KEY stehen nicht in schluessel.env.")
    return kopf


def tageskurse(symbol: str, von: dt.date, bis: dt.date, stand: dt.date, kopf: dict, holer=None) -> list[dict]:
    """Tageskerzen von Alpaca (unbereinigt). 'stand' sagt Alpaca, an welchem Tag das Kuerzel gemeint ist,
    denn Kuerzel wechseln ueber die Jahre den Besitzer."""
    from echtdaten import quellen
    parameter = dict(timeframe="1Day", start=von.isoformat(), end=bis.isoformat(), adjustment="raw",
                     feed="sip", asof=stand.isoformat(), limit=1000)
    kerzen, gesehen = [], set()
    while True:
        roh = quellen.holen(ALPACA_ADRESSE.format(symbol=symbol) + "?" + urlencode(parameter), kopf=kopf,
                            holer=holer, geheim=tuple(kopf.values()))
        seite = json.loads(roh)
        kerzen += seite.get("bars") or []
        folge = seite.get("next_page_token")
        if not folge or folge in gesehen:
            return kerzen
        gesehen.add(folge)
        parameter["page_token"] = folge


def kursprobe(abrufen, ticker: str, tag: dt.date, heute: dt.date) -> dict:
    """Eine Kaufgruppe: Gibt es Kurse davor (mit Preis und Umsatz) und danach (nur gezaehlt)?"""
    e = {"ticker": ticker, "tag": tag.isoformat(), "jahr": tag.year, "davor": 0, "preis": float("nan"),
         "umsatz": float("nan"), "danach": 0, "erwartet": 0, "lage": "", "fehler": ""}
    try:
        davor = abrufen(ticker, tag - dt.timedelta(days=TAGE_DAVOR), tag - dt.timedelta(days=1), tag)
        e["davor"] = len(davor)
        if davor:
            e["preis"] = float(davor[-1]["c"])
            e["umsatz"] = float(np.median([float(k["c"]) * float(k["v"]) for k in davor]))
        ende = min(tag + dt.timedelta(days=TAGE_DANACH), heute - dt.timedelta(days=2))
        if ende > tag:
            e["erwartet"] = int(np.busday_count(tag + dt.timedelta(days=1), ende + dt.timedelta(days=1)))
            e["danach"] = len(abrufen(ticker, tag + dt.timedelta(days=1), ende, tag))      # nur die Anzahl
    except (RuntimeError, ValueError, KeyError, TypeError) as fehler:
        e["fehler"] = str(fehler).splitlines()[0][:200]
    if e["fehler"]:
        e["lage"] = "Fehler"
    elif not e["davor"] and not e["danach"]:
        e["lage"] = "keine Kurse"
    elif e["erwartet"] and e["danach"] < 0.9 * e["erwartet"]:
        e["lage"] = "endet früher"                    # vermutlich uebernommen, umbenannt oder von der Boerse genommen
    else:
        e["lage"] = "vollständig"
    return e


def kurse_pruefen(auswahl: pd.DataFrame, abrufen, heute: dt.date, pause: float = 0.35, melden=print) -> list[dict]:
    proben = []
    for nr, z in enumerate(auswahl.itertuples(), 1):
        proben.append(kursprobe(abrufen, z.ticker, z.tag.date(), heute))
        if nr % 10 == 0:
            melden(f"  Alpaca: {nr} von {len(auswahl)} geprüft")
        time.sleep(pause)
    return proben


# ------------------------------------------------------------------------------------------- Bericht
def _stufen(werte, grenzen, namen) -> dict:
    werte = [w for w in werte if w == w]
    zaehler = dict.fromkeys(namen, 0)
    for w in werte:
        zaehler[namen[int(np.searchsorted(grenzen, w, side="right"))]] += 1
    return zaehler


def bericht_text(verlauf: list[dict], tabelle: pd.DataFrame, proben: list[dict] | None, kurs_hinweis: str = "",
                 kuenstlich: bool = False) -> str:
    z = ["# Datencheck: gehäufte Insiderkäufe" + ("  (KÜNSTLICHE DATEN)" if kuenstlich else ""), "",
         "Dieser Bericht zählt nur. Es wurden keine Renditen gerechnet und keine Kurse nach dem Meldetag gelesen.", "",
         f"Kaufgruppe: mindestens so viele verschiedene Vorstände oder Direktoren einer Firma melden innerhalb von "
         f"{FENSTER_TAGE} Tagen einen Börsenkauf (Form 4, Code P). Danach ruht die Firma {SPERRE_TAGE} Tage.", "",
         "## Kaufgruppen pro Jahr", ""]
    if tabelle.empty:
        z.append("Keine gefunden.")
    else:
        z += ["| Jahr | " + " | ".join(tabelle.columns) + " |", "|---|" + "---:|" * len(tabelle.columns)]
        z += [f"| {jahr} | " + " | ".join(str(v) for v in zeile) + " |" for jahr, zeile in
              zip(tabelle.index, tabelle.to_numpy())]
        z.append("| Summe | " + " | ".join(str(v) for v in tabelle.sum().to_numpy()) + " |")
    z += ["", "## Kurse bei Alpaca (Stichprobe)", ""]
    if proben is None:
        z.append(kurs_hinweis or "Nicht geprüft.")
    else:
        t = pd.DataFrame(proben)
        lagen = ("vollständig", "endet früher", "keine Kurse", "Fehler")
        z += [f"Je Jahr bis zu {JE_JAHR} zufällig gezogene Kaufgruppen ab {HAUPTSTUFE} Käufern (Saat {SAAT}).", "",
              "| Jahr | geprüft | Kurse davor | " + " | ".join(lagen) + " |", "|---|" + "---:|" * (2 + len(lagen))]
        for jahr, g in t.groupby("jahr"):
            z.append(f"| {jahr} | {len(g)} | {int((g['davor'] > 0).sum())} | "
                     + " | ".join(str(int((g["lage"] == lage).sum())) for lage in lagen) + " |")
        z.append(f"| Summe | {len(t)} | {int((t['davor'] > 0).sum())} | "
                 + " | ".join(str(int((t["lage"] == lage).sum())) for lage in lagen) + " |")
        umsatz = _stufen(t["umsatz"], [1e5, 1e6, 1e7], ["unter 100 Tsd.", "100 Tsd. bis 1 Mio.", "1 bis 10 Mio.", "über 10 Mio."])
        preis = _stufen(t["preis"], [1.0, 5.0], ["unter 1 USD", "1 bis 5 USD", "über 5 USD"])
        z += ["", "Täglicher Umsatz in USD vor dem Meldetag (Median): " + ", ".join(f"{k}: {v}" for k, v in umsatz.items()),
              "", "Letzter Kurs vor dem Meldetag: " + ", ".join(f"{k}: {v}" for k, v in preis.items())]
        fehler = sorted({p["fehler"] for p in proben if p["fehler"]})
        if fehler:
            z += ["", "Fehlermeldungen (erste drei):"] + [f"- {f}" for f in fehler[:3]]
        z += ["", "\"Endet früher\" heißt: Die Kurse hören vor dem Ende des Prüfzeitraums auf. Das sind meist Firmen, "
              "die übernommen wurden oder von der Börse verschwanden. Genau diese Fälle braucht eine ehrliche Studie."]
    z += ["", "## SEC-Dateien", "", "| Quartal | Kaufmeldungen | Hinweis |", "|---|---:|---|"]
    z += [f"| {v['quartal']} | {v['kaeufe']} | {v['hinweis']} |" for v in verlauf]
    z += ["", "## Was dieser Check nicht zeigt", "",
          "- Den Börsenwert der Firmen. \"Klein\" lässt sich hier nur am Umsatz ablesen.",
          "- Ob Alpacas bereinigte Kurse (Splits, Dividenden) stimmen.",
          "- Was bei einem Börsenabgang mit dem Geld passiert wäre (letzter Kurs, Übernahmepreis).", ""]
    return "\n".join(z)


# ---------------------------------------------------------------------------------------------- Demo
def demo_zip(jahr: int, quartal: int, firmen: int = 6) -> bytes:
    """Kuenstliches SEC-Archiv: je Firma drei Direktoren, die im Abstand von 5 Tagen kaufen."""
    monat = 3 * quartal - 2
    sub, own, tra = [TABELLEN["SUBMISSION"]], [TABELLEN["REPORTINGOWNER"]], [TABELLEN["NONDERIV_TRANS"]]
    for f in range(firmen):
        for p in range(3):
            nummer = f"{jahr}{quartal}-{f:03d}-{p}"
            tag = dt.date(jahr, monat, 3 + 5 * p).strftime("%d-%b-%Y").upper()
            sub.append((nummer, tag, "4", f"{1000 + f:010d}", f"DM{chr(65 + f)}" if f else "NONE"))
            own.append((nummer, f"{9000 + 10 * f + p}", "Director" if p else "Director,Officer"))
            tra.append((nummer, "P", "A", "1000", "25.5"))
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        for name, zeilen in zip(TABELLEN, (sub, own, tra)):
            z.writestr(name + ".tsv", "\n".join("\t".join(zeile) for zeile in zeilen))
    return puffer.getvalue()


class _DemoSec:
    def hole(self, adresse, unveraenderlich=False):
        jahr, quartal = map(int, re.search(r"(\d{4})q(\d)_form345", adresse).groups())
        if jahr > 2017:
            raise RuntimeError("Nicht gefunden (404): Demo liefert nur 2016 und 2017")
        return demo_zip(jahr, quartal)


def _demo_kurse(ticker, von, bis, stand):
    if ticker == "DMB":
        return []
    tage = pd.bdate_range(von, bis)
    return [{"t": t.isoformat(), "c": 4.0, "v": 50_000} for t in (tage[: len(tage) // 2] if ticker == "DMC" else tage)]


# ---------------------------------------------------------------------------------------------- Start
def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Datencheck Insiderkäufe (rechnet keine Renditen)")
    p.add_argument("--demo", action="store_true", help="künstliche Daten, nichts aus dem Netz")
    p.add_argument("--ohne-kurse", action="store_true", help="Alpaca nicht fragen")
    p.add_argument("--ausgabe", default=None, help="Ordner für den Bericht")
    a = p.parse_args(argv)
    ausgabe = Path(a.ausgabe) if a.ausgabe else ERGEBNISSE
    ausgabe.mkdir(parents=True, exist_ok=True)
    heute = dt.date(2018, 6, 30) if a.demo else dt.date.today()

    if not a.demo:
        from unternehmen import edgar
        try:
            edgar.user_agent()                         # ohne Kontaktangabe lehnt die SEC jede Anfrage ab
        except edgar.SecFehler as fehler:
            print(fehler)
            return 2
    print("SEC-Datensätze laden (beim ersten Mal dauert das einige Minuten) ...")
    kaeufe, verlauf = sec_laden(heute, client=_DemoSec() if a.demo else None)
    tabelle, haupt = zaehlung(kaeufe)
    proben, kurs_hinweis = None, ""
    if a.ohne_kurse:
        kurs_hinweis = "Nicht geprüft (Start mit --ohne-kurse)."
    elif haupt is None or haupt.empty:
        kurs_hinweis = "Nicht geprüft, weil keine Kaufgruppen gefunden wurden."
    else:
        auswahl = stichprobe(haupt)
        try:
            if a.demo:
                abrufen, pause = _demo_kurse, 0.0
            else:
                kopf = alpaca_kopf()
                abrufen, pause = (lambda *x: tageskurse(*x, kopf=kopf)), 0.35
            print(f"Alpaca-Stichprobe: {len(auswahl)} Kaufgruppen ...")
            proben = kurse_pruefen(auswahl, abrufen, heute, pause=pause)
        except RuntimeError as fehler:
            kurs_hinweis = f"Nicht geprüft: {fehler}"
    ziel = ausgabe / ("insider_datencheck_demo.md" if a.demo else "insider_datencheck.md")
    ziel.write_text(bericht_text(verlauf, tabelle, proben, kurs_hinweis, kuenstlich=a.demo), encoding="utf-8")

    geladen = sum(1 for v in verlauf if not v["hinweis"])
    print(f"SEC: {geladen} von {len(verlauf)} Quartalen gelesen, {len(kaeufe)} Kaufmeldungen.")
    if not tabelle.empty:
        print(f"Kaufgruppen ab {HAUPTSTUFE} Käufern: {int(tabelle[f'ab {HAUPTSTUFE} Käufer'].sum())} insgesamt.")
    if proben is not None:
        lagen = pd.Series([x["lage"] for x in proben]).value_counts()
        print("Alpaca: " + ", ".join(f"{k} {v}" for k, v in lagen.items()))
    elif kurs_hinweis:
        print("Alpaca: " + kurs_hinweis)
    print(f"Bericht: {ziel}")
    print("Es wurden keine Renditen gerechnet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
