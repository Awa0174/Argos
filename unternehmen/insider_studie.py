"""
Studie: Gehaeufte Insiderkaeufe bei kleinen Firmen
==================================================

Die Regel, das Messfenster und das Urteil stehen in HYPOTHESEN.md unter derselben Ueberschrift und wurden
festgeschrieben, bevor dieses Programm entstand. Hier wird nichts davon eingestellt oder ausprobiert.

Kurz: Kaufen, wenn mindestens 3 verschiedene Vorstaende oder Direktoren einer kleinen Firma innerhalb von
30 Tagen fuer zusammen mindestens 100.000 USD an der Boerse gekauft haben. Kauf zum Schlusskurs des naechsten
Handelstags, 63 Handelstage halten, 0,5 % Kosten je Seite. Vergleich: der ETF IWM (kleine US-Firmen), gehalten.
Messfenster April 2016 bis Dezember 2022. Alles ab 2023 bleibt zu: Das Programm fragt solche Kurse nie ab.

Start (im Projektordner):
    python -m unternehmen.insider_studie          der Lauf mit echten Daten (SEC und Alpaca), dauert lange
    python -m unternehmen.insider_studie --demo   kuenstliche Daten, zeigt nur, dass alles laeuft

Der erste vollstaendige Lauf mit echten Daten zaehlt. Jeder spaetere Lauf entscheidet nichts.
Geladene Kurse bleiben in unternehmen/sec_cache/alpaca_tage/ liegen. Bricht der Lauf ab (Netz weg), einfach
neu starten: Was schon da ist, wird nicht noch einmal geladen.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
import time
import zlib
from pathlib import Path
from urllib.parse import urlencode

import numpy as np
import pandas as pd

ORDNER = Path(__file__).resolve().parent
PROJEKT = ORDNER.parent
if str(PROJEKT) not in sys.path:
    sys.path.insert(0, str(PROJEKT))

import laufzettel  # noqa: E402
from referenz import branchen_studie as bs  # noqa: E402  (Sharpe, Block-Bootstrap, Zahlenformat; unveraendert)
from unternehmen import insider_datencheck as ic  # noqa: E402  (SEC lesen, Kaufgruppen)

STUDIE = "Studie: Gehäufte Insiderkäufe bei kleinen Firmen"            # Ueberschrift in HYPOTHESEN.md
ERGEBNISSE = ORDNER / "ergebnisse"
LAUFZETTEL = PROJEKT / laufzettel.DATEI_STUDIEN
LAUFZETTEL_DEMO = PROJEKT / laufzettel.DATEI_STUDIEN_DEMO
ARCHIV = PROJEKT / laufzettel.ARCHIV
KURS_CACHE = ORDNER / "sec_cache" / "alpaca_tage"

# ---- Die Regel (HYPOTHESEN.md). Nichts davon wird nach dem ersten Lauf geaendert. ----
QUARTALE = [f"{j}q{q}" for j in range(2016, 2023) for q in range(1, 5) if (j, q) <= (2022, 3)]
KAEUFER = 3
KAUFSUMME = 100_000.0
SIGNAL_VON, SIGNAL_BIS = dt.date(2016, 4, 1), dt.date(2022, 9, 30)
KURSE_BIS = dt.date(2022, 12, 31)                # danach beginnt der Holdout
TAGE_DAVOR = 45
KERZEN_DAVOR = 15
UMSATZ_VON, UMSATZ_BIS = 100_000.0, 10_000_000.0
KURS_MINDESTENS = 2.0
KAUF_SPAETESTENS = 7                             # Kalendertage nach dem Signaltag
HALTEN = 63                                      # Kerzen nach der Kaufkerze
TAGE_DANACH = 100
ENDE_LUECKE = 10                                 # Kursreihe endet so viele Kalendertage zu frueh: Firma verschwunden
ABSCHLAG = 0.70
KOSTEN_JE_SEITE = 0.005
VERGLEICH = "IWM"
FENSTER_VON, FENSTER_BIS = "2016-04", "2022-12"
BOOTSTRAP = dict(bs.BOOTSTRAP)                   # 5000 Durchlaeufe, Bloecke von 12 Monaten, Startwert 0
ALPHA = 0.05
JAHR_GRENZE = 0.5
FEHLER_GRENZE = 0.05
POSITIONEN_MINDESTENS = 300
URTEILE = {"bestaetigt": "bestätigt", "offen": "offen", "nicht_bestaetigt": "nicht bestätigt"}
GRUENDE = ("kein Kürzel", "Fehler", "keine Kurse davor", "zu wenige Kerzen davor", "Umsatz außerhalb",
           "Kurs unter 2 USD", "keine Kurse danach", "Kauf zu spät")

StudienAbbruch = bs.StudienAbbruch
zahl, pwert = bs.zahl, bs.pwert


# ------------------------------------------------------------------------------------------- Signale
def kaeufe_laden(client=None, melden=print) -> pd.DataFrame:
    """Alle Kaufmeldungen der festgelegten Quartale. Fehlt eines, gibt es keine Studie."""
    if client is None:
        from unternehmen.edgar import SecClient
        client = SecClient()
    teile = []
    for q in QUARTALE:
        try:
            teile.append(ic.kaeufe_aus_zip(client.hole(ic.SEC_ADRESSE.format(quartal=q), unveraenderlich=True)))
        except Exception as fehler:                                   # noqa: BLE001 - jeder Grund heisst: Abbruch
            raise StudienAbbruch(f"SEC-Quartal {q} nicht lesbar: {str(fehler).splitlines()[0][:200]}") from None
        melden(f"  SEC {q}: {len(teile[-1])} Kaufmeldungen")
    return pd.concat(teile, ignore_index=True).drop_duplicates().reset_index(drop=True)


def signale(kaeufe: pd.DataFrame) -> pd.DataFrame:
    """Signaltage im festgelegten Zeitraum. Die Ruhezeit von 90 Tagen laeuft auch ueber die Raender hinweg."""
    g = ic.kaufgruppen(kaeufe, KAEUFER, KAUFSUMME)
    im_fenster = (g["tag"] >= pd.Timestamp(SIGNAL_VON)) & (g["tag"] <= pd.Timestamp(SIGNAL_BIS))
    return g[im_fenster].sort_values(["tag", "firma"]).reset_index(drop=True)


# --------------------------------------------------------------------------------------------- Kurse
def _tag(kerze: dict) -> dt.date:
    return dt.date.fromisoformat(str(kerze["t"])[:10])


def kerzen(symbol: str, von: dt.date, bis: dt.date, stand: dt.date, bereinigt: bool, kopf: dict, holer=None,
           cache: Path | None = None, pause: float = 0.3) -> list[dict]:
    """Tageskerzen von Alpaca, mit Ablage auf der Platte. Kurse aus dem Holdout werden nie abgefragt."""
    if bis > KURSE_BIS or stand > KURSE_BIS:
        raise ValueError(f"Holdout: Kurse nach {KURSE_BIS} werden nicht abgefragt ({symbol}, bis {bis}).")
    art = "all" if bereinigt else "raw"
    datei = None
    if cache is not None:
        datei = Path(cache) / f"{symbol.replace('.', '_')}_{von}_{bis}_{stand}_{art}.json.z"
        if datei.exists():
            return json.loads(zlib.decompress(datei.read_bytes()))
    from echtdaten import quellen
    parameter = dict(timeframe="1Day", start=von.isoformat(), end=bis.isoformat(), adjustment=art, feed="sip",
                     asof=stand.isoformat(), limit=1000)
    alle, gesehen = [], set()
    while True:
        roh = quellen.holen(ic.ALPACA_ADRESSE.format(symbol=symbol) + "?" + urlencode(parameter), kopf=kopf,
                            holer=holer, geheim=tuple(kopf.values()))
        seite = json.loads(roh)
        alle += [{"t": k["t"], "c": k["c"], "v": k["v"]} for k in seite.get("bars") or []]
        folge = seite.get("next_page_token")
        if not folge or folge in gesehen:
            break
        gesehen.add(folge)
        parameter["page_token"] = folge
    alle = [k for k in alle if von <= _tag(k) <= bis]                 # nie etwas ausserhalb der Anfrage behalten
    if datei is not None:
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_bytes(zlib.compress(json.dumps(alle).encode()))
    time.sleep(pause)
    return alle


def position(abrufen, ticker: str, tag: dt.date) -> dict:
    """Ein Signal -> eine Position oder der Grund, warum sie wegfaellt. abrufen(ticker, von, bis, stand, bereinigt)."""
    p = {"ticker": ticker, "tag": tag, "grund": ""}
    if not ticker:
        return dict(p, grund="kein Kürzel")
    try:
        davor = abrufen(ticker, tag - dt.timedelta(days=TAGE_DAVOR), tag - dt.timedelta(days=1), tag, False)
        if not davor:
            return dict(p, grund="keine Kurse davor")
        if len(davor) < KERZEN_DAVOR:
            return dict(p, grund="zu wenige Kerzen davor")
        umsatz = float(np.median([float(k["c"]) * float(k["v"]) for k in davor]))
        if not UMSATZ_VON <= umsatz <= UMSATZ_BIS:
            return dict(p, grund="Umsatz außerhalb")
        if float(davor[-1]["c"]) < KURS_MINDESTENS:
            return dict(p, grund="Kurs unter 2 USD")
        ende = min(tag + dt.timedelta(days=TAGE_DANACH), KURSE_BIS)
        danach = abrufen(ticker, tag + dt.timedelta(days=1), ende, tag, True)
    except (RuntimeError, ValueError, KeyError, TypeError) as fehler:
        if "Holdout" in str(fehler):
            raise
        return dict(p, grund="Fehler", fehler=str(fehler).splitlines()[0][:200])
    if not danach:
        return dict(p, grund="keine Kurse danach")
    if (_tag(danach[0]) - tag).days > KAUF_SPAETESTENS:
        return dict(p, grund="Kauf zu spät")
    gehalten = danach[:HALTEN + 1]
    verschwunden = len(danach) < HALTEN + 1 and (ende - _tag(danach[-1])).days > ENDE_LUECKE
    kurse = pd.Series([float(k["c"]) for k in gehalten], index=pd.DatetimeIndex([_tag(k) for k in gehalten]))
    return dict(p, umsatz=umsatz, kurse=kurse, verschwunden=bool(verschwunden),
                abschlag=bool(verschwunden and kurse.iloc[-1] < kurse.iloc[0]))


def positionen_bilden(sig: pd.DataFrame, abrufen, melden=print) -> tuple[list[dict], dict]:
    gut, weg = [], dict.fromkeys(GRUENDE, 0)
    erster_fehler = ""
    for nr, z in enumerate(sig.itertuples(), 1):
        p = position(abrufen, z.ticker, z.tag.date())
        if p["grund"]:
            weg[p["grund"]] += 1
            erster_fehler = erster_fehler or p.get("fehler", "")
        else:
            gut.append(p)
        if nr % 100 == 0:
            melden(f"  Kurse: {nr} von {len(sig)} Signalen, {len(gut)} Positionen")
    return gut, {"signale": int(len(sig)), "weg": weg, "erster_fehler": erster_fehler}


def vergleich_monate(abrufen) -> pd.Series:
    """Monatsrenditen des Vergleichs aus bereinigten Schlusskursen."""
    roh = abrufen(VERGLEICH, dt.date(2016, 3, 21), KURSE_BIS, KURSE_BIS, True)
    if not roh:
        raise StudienAbbruch(f"Keine Kurse für {VERGLEICH}.")
    kurs = pd.Series([float(k["c"]) for k in roh], index=pd.DatetimeIndex([_tag(k) for k in roh]))
    monat = kurs.groupby(kurs.index.to_period("M")).last()
    rendite = monat.pct_change().dropna()
    soll = pd.period_range(FENSTER_VON, FENSTER_BIS, freq="M")
    if not soll.isin(rendite.index).all():
        raise StudienAbbruch(f"{VERGLEICH} hat nicht für jeden Monat von {FENSTER_VON} bis {FENSTER_BIS} Kurse.")
    return rendite.reindex(soll)


# ------------------------------------------------------------------------------------------- Rechnen
def position_monate(p: dict, kosten: float) -> pd.Series:
    """Monatsrenditen einer Position nach Kosten. Kaufmonat und Verkaufsmonat tragen je einmal die Kosten,
    der letzte Monat bei einer verschwundenen Firma im Minus zusaetzlich den Abschlag."""
    kurse = p["kurse"]
    ende = kurse.groupby(kurse.index.to_period("M")).last()
    anfang = ende.shift(1)
    anfang.iloc[0] = kurse.iloc[0]
    faktor = ende / anfang
    faktor.iloc[0] *= 1.0 - kosten
    faktor.iloc[-1] *= 1.0 - kosten
    if p["abschlag"]:
        faktor.iloc[-1] *= ABSCHLAG
    return faktor - 1.0


def regel_monate(positionen: list[dict], kosten: float) -> tuple[pd.Series, pd.Series]:
    """Monatsrendite der Regel (Mittel ueber alle im Monat gehaltenen Positionen) und deren Anzahl."""
    soll = pd.period_range(FENSTER_VON, FENSTER_BIS, freq="M")
    if not positionen:
        return pd.Series(0.0, index=soll), pd.Series(0, index=soll)
    alle = pd.concat([position_monate(p, kosten) for p in positionen])
    gruppe = alle.groupby(level=0)
    return gruppe.mean().reindex(soll).fillna(0.0), gruppe.size().reindex(soll).fillna(0).astype(int)


def _sim(netto: pd.Series) -> pd.DataFrame:
    return pd.DataFrame({"netto": netto.to_numpy(), "rf": 0.0}, index=netto.index)


def kennzahlen(netto: pd.Series) -> dict:
    jahre = len(netto) / 12.0
    return {"ertrag_jahr": float((1.0 + netto).prod() ** (1.0 / jahre) - 1.0),
            "schwankung_jahr": float(netto.std() * np.sqrt(12)), "sharpe": bs.sharpe(netto.to_numpy()),
            "rueckgang": bs.groesster_rueckgang(netto)}


def je_jahr(regel: pd.Series, vergleich: pd.Series) -> dict:
    """Bedingung 3: Vorsprung je Kalenderjahr = Summe der monatlichen Unterschiede."""
    d = regel - vergleich
    jahre = {int(j): float(w) for j, w in d.groupby(d.index.year).sum().items()}
    summe = float(sum(jahre.values()))
    groesstes = max(jahre, key=jahre.get)
    anteil = jahre[groesstes] / summe if summe > 0 else float("nan")
    return {"jahre": jahre, "summe": summe, "groesstes_jahr": groesstes, "anteil": anteil,
            "erfuellt": bool(summe > 0 and jahre[groesstes] <= JAHR_GRENZE * summe)}


def urteil(unterschied: float, bedingungen: dict) -> dict:
    if not unterschied > 0:                                           # auch "nicht bestimmbar" ist kein Vorteil
        art = "nicht_bestaetigt"
    elif all(bedingungen.values()):
        art = "bestaetigt"
    else:
        art = "offen"
    return {"art": art, "text": URTEILE[art]}


def rechnen(positionen: list[dict], vergleich: pd.Series) -> dict:
    regel, anzahl = regel_monate(positionen, KOSTEN_JE_SEITE)
    doppelt, _ = regel_monate(positionen, 2 * KOSTEN_JE_SEITE)
    haupt = bs.vorteil(_sim(regel), _sim(vergleich), BOOTSTRAP["durchlaeufe"], BOOTSTRAP["block"], BOOTSTRAP["seed"])
    doppelt_unterschied = bs.sharpe(doppelt.to_numpy()) - bs.sharpe(vergleich.to_numpy())
    jahre = je_jahr(regel, vergleich)
    bedingungen = {"1_unterschied_belegt": bool(haupt["unterschied"] > 0 and haupt["p"] < ALPHA),
                   "2_doppelte_kosten": bool(doppelt_unterschied > 0),
                   "3_kein_jahr_ueber_der_haelfte": jahre["erfuellt"]}
    roh = [float(p["kurse"].iloc[-1] / p["kurse"].iloc[0] - 1.0) for p in positionen]
    return {"fenster": {"von": FENSTER_VON, "bis": FENSTER_BIS, "monate": int(len(regel))},
            "haupt": haupt, "doppelte_kosten": float(doppelt_unterschied), "jahre": jahre,
            "bedingungen": bedingungen, "urteil": urteil(haupt["unterschied"], bedingungen),
            "kennzahlen": {"regel": kennzahlen(regel), "vergleich": kennzahlen(vergleich)},
            "positionen": {"anzahl": len(positionen), "verschwunden": sum(p["verschwunden"] for p in positionen),
                           "abschlag": sum(p["abschlag"] for p in positionen),
                           "gleichzeitig_mittel": float(anzahl.mean()), "monate_ohne": int((anzahl == 0).sum()),
                           "rendite_mittel_vor_kosten": float(np.mean(roh)) if roh else float("nan")},
            "monate": {"regel": {str(m): float(w) for m, w in regel.items()},
                       "vergleich": {str(m): float(w) for m, w in vergleich.items()},
                       "anzahl": {str(m): int(w) for m, w in anzahl.items()}}}


def pruefen(positionen: list[dict], zaehlung: dict, mindestens: int = POSITIONEN_MINDESTENS) -> None:
    """Die Abbruchgruende aus HYPOTHESEN.md. Keiner davon schaut auf eine Rendite."""
    fehler = zaehlung["weg"]["Fehler"]
    if zaehlung["signale"] and fehler / zaehlung["signale"] > FEHLER_GRENZE:
        raise StudienAbbruch(f"{fehler} von {zaehlung['signale']} Kursabfragen endeten mit einem Fehler "
                             f"(erlaubt sind 5 %). Erster Fehler: {zaehlung['erster_fehler']}")
    if len(positionen) < mindestens:
        raise StudienAbbruch(f"Nur {len(positionen)} Positionen, nötig sind mindestens {mindestens}.")


# ------------------------------------------------------------------------------------- Lauf und Bericht
def code_studie() -> str:
    """Fingerabdruck dieser Datei, des Datenchecks (liest die SEC, bildet Kaufgruppen) und von branchen_studie.py."""
    h = hashlib.sha256()
    for datei in (Path(__file__), Path(ic.__file__), Path(bs.__file__)):
        h.update(datei.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def fruehere_laeufe(datei: Path) -> list[dict]:
    treffer = []
    for kennung, lauf in laufzettel.lese(datei).items():
        s, e = lauf["start"], lauf["ende"]
        if s.get("studie") == STUDIE and not s.get("kuenstlich") and e:
            treffer.append({"kennung": kennung, "start": s, "ende": e})
    return treffer


def tabellen(sig: pd.DataFrame, positionen: list[dict], vergleich: pd.Series) -> dict:
    """Was der Laufzettel einfriert: Signale, Positionen (ohne Monatsrechnung) und der Vergleich."""
    pos = pd.DataFrame([{"kauf": p["kurse"].index[0], "ticker": p["ticker"], "signal": pd.Timestamp(p["tag"]),
                         "kaufkurs": p["kurse"].iloc[0], "ende": p["kurse"].index[-1], "endkurs": p["kurse"].iloc[-1],
                         "kerzen": len(p["kurse"]), "verschwunden": p["verschwunden"], "abschlag": p["abschlag"]}
                        for p in positionen],
                       columns=["kauf", "ticker", "signal", "kaufkurs", "ende", "endkurs", "kerzen", "verschwunden",
                                "abschlag"]).set_index("kauf")
    return {"signale": sig.set_index("tag"), "positionen": pos,
            "vergleich": vergleich.set_axis(vergleich.index.to_timestamp(how="end").normalize()).rename(VERGLEICH)}


def bericht_text(e: dict) -> str:
    h, k, pos, z_ = e["haupt"], e["kennzahlen"], e["positionen"], e["zaehlung"]
    z = [f"# {STUDIE}" + ("  (KÜNSTLICHE DATEN, kein Ergebnis)" if e["kuenstlich"] else ""), "",
         f"Lauf {e['lauf_id']}. Zählt dieser Lauf: {e['zaehlt']}.", "",
         f"Messfenster {e['fenster']['von']} bis {e['fenster']['bis']}, {e['fenster']['monate']} Monate. "
         "Kurse ab 2023 wurden nicht abgefragt.", "",
         f"## Urteil: {e['urteil']['text']}", "",
         f"Hauptzahl: Sharpe-Unterschied Regel minus {VERGLEICH} nach Kosten {zahl(h['unterschied'], 2, True)} "
         f"(Regel {zahl(h['sharpe_a'])}, {VERGLEICH} {zahl(h['sharpe_b'])}), p {pwert(h['p'])}.", "",
         "| Bedingung | Wert | Erfüllt |", "|---|---|---|",
         f"| 1. Unterschied größer null und p unter 0,05 | {zahl(h['unterschied'], 2, True)}, p {pwert(h['p'])} | "
         f"{'ja' if e['bedingungen']['1_unterschied_belegt'] else 'nein'} |",
         f"| 2. Mit doppelten Kosten größer null | {zahl(e['doppelte_kosten'], 2, True)} | "
         f"{'ja' if e['bedingungen']['2_doppelte_kosten'] else 'nein'} |",
         f"| 3. Kein Jahr trägt mehr als die Hälfte | größtes Jahr {e['jahre']['groesstes_jahr']}: "
         f"{zahl(e['jahre']['anteil'], 0, False, True)} des Vorsprungs | "
         f"{'ja' if e['bedingungen']['3_kein_jahr_ueber_der_haelfte'] else 'nein'} |", "",
         "## Nebenzahlen (entscheiden nichts)", "",
         "| | Ertrag pro Jahr | Schwankung pro Jahr | Sharpe | Größter Rückgang |", "|---|---:|---:|---:|---:|"]
    for name, schluessel in (("Regel", "regel"), (VERGLEICH, "vergleich")):
        w = k[schluessel]
        z.append(f"| {name} | {zahl(w['ertrag_jahr'], 2, True, True)} | {zahl(w['schwankung_jahr'], 2, False, True)} | "
                 f"{zahl(w['sharpe'])} | {zahl(w['rueckgang'], 1, False, True)} |")
    z += ["", f"Signale: {z_['signale']}. Positionen: {pos['anzahl']}. Im Mittel gleichzeitig gehalten: "
          f"{zahl(pos['gleichzeitig_mittel'], 1)}. Monate ohne Position: {pos['monate_ohne']}.",
          f"Verschwundene Firmen: {pos['verschwunden']}, davon mit 30 % Abschlag: {pos['abschlag']}.",
          f"Mittlere Rendite je Position vor Kosten: {zahl(pos['rendite_mittel_vor_kosten'], 2, True, True)}.", "",
          "Weggefallene Signale: " + ", ".join(f"{g}: {n}" for g, n in z_["weg"].items()) + ".", "",
          "| Jahr | Vorsprung (Summe der Monatsunterschiede) |", "|---|---:|"]
    z += [f"| {j} | {zahl(w, 1, True, True)} |" for j, w in e["jahre"]["jahre"].items()]
    z += ["", f"Code der Studie: {e['code_studie']}.", ""]
    return "\n".join(z)


# ---------------------------------------------------------------------------------------------- Demo
def demo_kaeufe(firmen: int = 60) -> pd.DataFrame:
    """Kuenstliche Kaufmeldungen: jede Firma hat alle 200 Tage drei Kaeufer im Abstand von 4 Tagen."""
    zeilen = []
    for f in range(firmen):
        tag = pd.Timestamp("2016-02-01") + pd.Timedelta(days=3 * f)
        while tag <= pd.Timestamp("2022-09-30"):
            for p in range(3):
                zeilen.append({"firma": str(1000 + f), "ticker": f"D{chr(65 + f // 26)}{chr(65 + f % 26)}",
                               "gemeldet": tag + pd.Timedelta(days=4 * p), "person": f"{f}-{p}", "insider": True,
                               "wert": 40_000.0})
            tag += pd.Timedelta(days=200)
    return pd.DataFrame(zeilen, columns=ic.KAUF_SPALTEN)


def demo_abrufen(vorteil: float = 0.0):
    """Kuenstliche Kurse: jeder Titel ein eigener Zufallspfad, nach einem Signal um 'vorteil' je Tag besser."""
    def abrufen(ticker, von, bis, stand, bereinigt):
        tage = pd.bdate_range(von, bis)
        if not len(tage):
            return []
        w = np.random.default_rng(zlib.crc32(f"{ticker}{von}".encode()))
        drift = 0.0003 + (vorteil if bereinigt and ticker != VERGLEICH else 0.0)
        kurs = 20.0 * np.exp(np.cumsum(w.normal(drift, 0.02 if ticker != VERGLEICH else 0.01, len(tage))))
        if ticker.endswith("Z") and bereinigt:                         # eine Firma verschwindet unterwegs
            tage, kurs = tage[:20], kurs[:20]
        return [{"t": t.strftime("%Y-%m-%dT05:00:00Z"), "c": float(c), "v": 50_000.0} for t, c in zip(tage, kurs)]
    return abrufen


# ---------------------------------------------------------------------------------------------- Start
def main(argv=None, datei: Path | None = None, tresor: Path | None = None, client=None, abrufen=None) -> int:
    ap = argparse.ArgumentParser(description=f"{STUDIE} (HYPOTHESEN.md)")
    ap.add_argument("--demo", action="store_true", help="künstliche Daten (zeigt nur, dass alles läuft)")
    ap.add_argument("--ausgabe", default=str(ERGEBNISSE))
    a = ap.parse_args(argv)
    ausgabe = Path(a.ausgabe)
    try:
        if a.demo:
            kaeufe, abrufen = demo_kaeufe(), abrufen or demo_abrufen(vorteil=0.002)
        else:
            if abrufen is None:
                kopf = ic.alpaca_kopf()
                abrufen = lambda *x: kerzen(*x, kopf=kopf, cache=KURS_CACHE)      # noqa: E731
            print("SEC-Datensätze lesen ...")
            kaeufe = kaeufe_laden(client)
        sig = signale(kaeufe)
        print(f"{len(sig)} Signale. Kurse laden (beim ersten Mal dauert das lange) ...")
        vergleich = vergleich_monate(abrufen)
        positionen, zaehlung = positionen_bilden(sig, abrufen)
        pruefen(positionen, zaehlung, mindestens=30 if a.demo else POSITIONEN_MINDESTENS)
    except (StudienAbbruch, RuntimeError) as fehler:
        print(fehler)
        print("Nichts gerechnet, kein Laufzettel, kein Versuch.")
        return 2
    datei = datei or (LAUFZETTEL_DEMO if a.demo else LAUFZETTEL)
    vorher = [] if a.demo else fruehere_laeufe(datei)
    zaehlt = "nein, künstliche Daten" if a.demo else (
        "ja, das ist der erste vollständige Lauf" if not vorher else
        f"nein, entscheidend bleibt der erste Lauf {vorher[0]['kennung']} (dieser ist Lauf Nr. {len(vorher) + 1})")
    felder = {"studie": STUDIE, "lauf_art": "nische", "kuenstlich": bool(a.demo),
              "fenster": [FENSTER_VON, FENSTER_BIS], "code_studie": code_studie(), "kosten": KOSTEN_JE_SEITE,
              "bootstrap": BOOTSTRAP, "zaehlung": zaehlung}
    daten = laufzettel.einfrieren(tabellen(sig, positionen, vergleich), None if a.demo else (tresor or ARCHIV))
    zettel = laufzettel.neu(datei, vorsatz="S", **felder, regeln={STUDIE: {"daten": daten}})
    if zettel.nicht_geschrieben and not a.demo:
        print(f"Der Laufzettel ließ sich nicht schreiben ({zettel.nicht_geschrieben[0]}). Ohne ihn lässt sich nicht "
              "festhalten, welcher Lauf zuerst kam. Nichts gerechnet, kein Versuch.")
        return 2
    e = rechnen(positionen, vergleich)
    e.update({"lauf_id": zettel.lauf_id, "kuenstlich": bool(a.demo), "zaehlt": zaehlt, "zaehlung": zaehlung,
              "code_studie": felder["code_studie"]})
    name = "insider_demo" if a.demo else f"insider_{zettel.lauf_id}"
    ausgabe.mkdir(parents=True, exist_ok=True)
    e["datei"] = str(ausgabe / f"{name}.md")
    (ausgabe / f"{name}.json").write_text(json.dumps(bs._json(e), ensure_ascii=False, indent=1), encoding="utf-8")
    (ausgabe / f"{name}.md").write_text(bericht_text(e), encoding="utf-8")
    zettel.schreibe(laufzettel.ENDE, urteil=e["urteil"], haupt=e["haupt"], bedingungen=e["bedingungen"],
                    bericht=e["datei"])
    h = e["haupt"]
    print(f"\n{STUDIE}" + ("  (KÜNSTLICHE DATEN)" if a.demo else ""))
    print(f"Positionen: {e['positionen']['anzahl']} aus {zaehlung['signale']} Signalen")
    print(f"Hauptzahl: Sharpe-Unterschied {zahl(h['unterschied'], 2, True)}, p {pwert(h['p'])}")
    for bedingung, wert in e["bedingungen"].items():
        print(f"  Bedingung {bedingung}: {'erfüllt' if wert else 'NICHT erfüllt'}")
    print(f"Urteil: {e['urteil']['text']}")
    print(f"Zählt dieser Lauf: {zaehlt}")
    print(f"Bericht: {e['datei']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
