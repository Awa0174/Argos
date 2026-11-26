"""
Studie: Gewinnueberraschungen bei kleinen Firmen
================================================

Die Regel, das Messfenster und das Urteil stehen in HYPOTHESEN.md unter derselben Ueberschrift und wurden
festgeschrieben, bevor dieses Programm entstand. Hier wird nichts davon eingestellt oder ausprobiert.

Kurz: Aus 2.000 fest gezogenen Firmen werden die gekauft, deren Quartalsgewinn je Aktie deutlich ueber dem
Ueblichen lag (SUE mindestens 2). Kauf zum Schlusskurs des Tages, an dem die Zahl bekannt war, 63 Handelstage
halten, 0,5 % Kosten je Seite. Vergleich: der ETF IWM, gehalten. Messfenster April 2016 bis Dezember 2022.
Alles ab 2023 bleibt zu: Das Programm fragt solche Kurse nie ab.

Start (im Projektordner):
    python -m unternehmen.ueberraschung_studie          der Lauf mit echten Daten, dauert zwei bis drei Stunden
    python -m unternehmen.ueberraschung_studie --demo   kuenstliche Daten, zeigt nur, dass alles laeuft

Der erste vollstaendige Lauf mit echten Daten zaehlt. Bricht der Lauf ab (Netz weg), einfach neu starten:
Fertige Firmen liegen in unternehmen/sec_cache/ueberraschung_firmen/, geladene Kurse in
unternehmen/sec_cache/alpaca_tage/. Nichts davon wird noch einmal geladen.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import sys
import zipfile
import zlib
from pathlib import Path

import numpy as np
import pandas as pd

ORDNER = Path(__file__).resolve().parent
PROJEKT = ORDNER.parent
if str(PROJEKT) not in sys.path:
    sys.path.insert(0, str(PROJEKT))

import laufzettel  # noqa: E402
from referenz import branchen_studie as bs  # noqa: E402
from unternehmen import fundamentaldaten as fd  # noqa: E402
from unternehmen import insider_datencheck as ic  # noqa: E402
from unternehmen import insider_studie as st  # noqa: E402  (Kurse, Monatsrechnung, Urteil; unveraendert)
from unternehmen import meldungen as ml  # noqa: E402
from unternehmen import ueberraschung as ue  # noqa: E402
from unternehmen import ueberraschung_datencheck as uc  # noqa: E402  (Firmenliste, Stichprobe)

STUDIE = "Studie: Gewinnüberraschungen bei kleinen Firmen"            # Ueberschrift in HYPOTHESEN.md
ERGEBNISSE = ORDNER / "ergebnisse"
LAUFZETTEL = PROJEKT / laufzettel.DATEI_STUDIEN
LAUFZETTEL_DEMO = PROJEKT / laufzettel.DATEI_STUDIEN_DEMO
ARCHIV = PROJEKT / laufzettel.ARCHIV
FIRMEN_CACHE = ORDNER / "sec_cache" / "ueberraschung_firmen"

# ---- Die Regel (HYPOTHESEN.md). Nichts davon wird nach dem ersten Lauf geaendert. ----
FIRMEN = 2000
SAAT = 0
SUE_AB = 2.0
SIGNAL_VON, SIGNAL_BIS = pd.Timestamp("2016-04-01"), pd.Timestamp("2022-09-30")
FEHLER_GRENZE = 0.05
# Nur diese Zahlen braucht die Rechnung. Alles andere in den Firmenzahlen wird nicht angefasst, das spart Zeit
# und aendert weder den Gewinn je Aktie noch den Tag, an dem er bekannt war.
KONZEPTE = {k for name in ("eps_verwaessert", "aktien_verwaessert", "nettogewinn", "umsatz", "operatives_ergebnis")
            for k in fd.ZEITRAUM_KONZEPTE[name]}
GRUENDE = tuple(g for g in st.GRUENDE if g != "kein Kürzel")

StudienAbbruch = bs.StudienAbbruch
zahl, pwert = bs.zahl, bs.pwert


# ------------------------------------------------------------------------------------------- Signale
def nur_noetiges(companyfacts: dict) -> dict:
    return {"facts": {taxonomie: {k: v for k, v in konzepte.items() if k in KONZEPTE}
                      for taxonomie, konzepte in companyfacts.get("facts", {}).items()}}


def signale_aus(companyfacts: dict, submissions: dict) -> list[dict]:
    """Alle Signale einer Firma im festgelegten Zeitraum: [{tag, sue, presse}]."""
    liste = ml.meldungsliste(submissions)
    fakten = fd.fakten_tabelle(nur_noetiges(companyfacts), ml.zeitpunkte_je_accession(liste))
    tabelle = fd.quartalstabelle(fakten, fassung="erst")
    if tabelle.empty or "eps_verwaessert" not in tabelle:
        return []
    u = ue.ueberraschungen(tabelle, liste)
    tag = pd.to_datetime(u["bekanntgabe"])
    u = u[(u["sue_eps"] >= SUE_AB) & (tag >= SIGNAL_VON) & (tag <= SIGNAL_BIS)]
    return [{"tag": pd.Timestamp(z["bekanntgabe"]).strftime("%Y-%m-%d"), "sue": float(z["sue_eps"]),
             "presse": bool(pd.Timestamp(z["bekanntgabe"]) < pd.Timestamp(z["verfuegbar_ab"]))}
            for _, z in u.sort_values("bekanntgabe").iterrows()]


def firma(client, cik: str, cache: Path | None = None) -> dict:
    """{'status': ok | keine_zahlen | fehler, 'signale': [...]}. Fertige Firmen liegen auf der Platte,
    Fehler (Netz) nicht: Die werden beim naechsten Start noch einmal versucht."""
    datei = Path(cache) / f"{cik}.json" if cache is not None else None
    if datei is not None and datei.exists():
        return json.loads(datei.read_text(encoding="utf-8"))
    try:
        e = {"status": "ok", "signale": signale_aus(client.companyfacts(cik), client.submissions(cik))}
    except Exception as fehler:                                       # noqa: BLE001 - jede Firma darf scheitern
        text = str(fehler).splitlines()[0][:160] or type(fehler).__name__
        if "404" not in text:
            return {"status": "fehler", "signale": [], "fehler": text}
        e = {"status": "keine_zahlen", "signale": []}
    if datei is not None:
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_text(json.dumps(e), encoding="utf-8")
    return e


def signale(client, firmen: dict, auswahl: list[str], cache: Path | None = None, melden=print) -> tuple[pd.DataFrame, dict]:
    zeilen, z = [], {"firmen": len(auswahl), "ok": 0, "keine_zahlen": 0, "fehler": 0, "mit_signal": 0, "erster_fehler": ""}
    for nr, cik in enumerate(auswahl, 1):
        e = firma(client, cik, cache)
        z[e["status"]] += 1
        z["erster_fehler"] = z["erster_fehler"] or e.get("fehler", "")
        z["mit_signal"] += bool(e["signale"])
        for s in e["signale"]:
            tag = pd.Timestamp(s["tag"])
            zeilen.append({"tag": tag, "firma": cik, "ticker": uc.ticker_am(firmen[cik], tag), "sue": s["sue"],
                           "presse": s["presse"]})
        if nr % 100 == 0:
            melden(f"  SEC: {nr} von {len(auswahl)} Firmen, {len(zeilen)} Signale")
    t = pd.DataFrame(zeilen, columns=["tag", "firma", "ticker", "sue", "presse"])
    t["tag"] = pd.to_datetime(t["tag"])
    return t.sort_values(["tag", "firma"]).reset_index(drop=True), z


# ------------------------------------------------------------------------------------------ Positionen
def position(abrufen, ticker: str, tag: dt.date) -> dict:
    """Wie in der Insider-Studie, mit einem Unterschied: Gekauft wird zur ersten Kerze AM oder nach dem Signaltag,
    denn der Signaltag ist hier schon der Tag, an dessen Abend die Zahl bekannt war."""
    p = {"ticker": ticker, "tag": tag, "grund": ""}
    try:
        davor = abrufen(ticker, tag - dt.timedelta(days=st.TAGE_DAVOR), tag - dt.timedelta(days=1), tag, False)
        if not davor:
            return dict(p, grund="keine Kurse davor")
        if len(davor) < st.KERZEN_DAVOR:
            return dict(p, grund="zu wenige Kerzen davor")
        umsatz = float(np.median([float(k["c"]) * float(k["v"]) for k in davor]))
        if not st.UMSATZ_VON <= umsatz <= st.UMSATZ_BIS:
            return dict(p, grund="Umsatz außerhalb")
        if float(davor[-1]["c"]) < st.KURS_MINDESTENS:
            return dict(p, grund="Kurs unter 2 USD")
        ende = min(tag + dt.timedelta(days=st.TAGE_DANACH), st.KURSE_BIS)
        danach = abrufen(ticker, tag, ende, tag, True)
    except (RuntimeError, ValueError, KeyError, TypeError) as fehler:
        if "Holdout" in str(fehler):
            raise
        return dict(p, grund="Fehler", fehler=str(fehler).splitlines()[0][:200])
    if not danach:
        return dict(p, grund="keine Kurse danach")
    if (st._tag(danach[0]) - tag).days > st.KAUF_SPAETESTENS:
        return dict(p, grund="Kauf zu spät")
    gehalten = danach[:st.HALTEN + 1]
    verschwunden = len(danach) < st.HALTEN + 1 and (ende - st._tag(danach[-1])).days > st.ENDE_LUECKE
    kurse = pd.Series([float(k["c"]) for k in gehalten], index=pd.DatetimeIndex([st._tag(k) for k in gehalten]))
    return dict(p, umsatz=umsatz, kurse=kurse, verschwunden=bool(verschwunden),
                abschlag=bool(verschwunden and kurse.iloc[-1] < kurse.iloc[0]))


def positionen_bilden(sig: pd.DataFrame, abrufen, melden=print) -> tuple[list[dict], dict]:
    gut, weg, erster = [], dict.fromkeys(GRUENDE, 0), ""
    for nr, z in enumerate(sig.itertuples(), 1):
        p = position(abrufen, z.ticker, z.tag.date())
        if p["grund"]:
            weg[p["grund"]] += 1
            erster = erster or p.get("fehler", "")
        else:
            gut.append(p)
        if nr % 100 == 0:
            melden(f"  Kurse: {nr} von {len(sig)} Signalen, {len(gut)} Positionen")
    return gut, {"signale": int(len(sig)), "weg": weg, "erster_fehler": erster}


def pruefen(firmen_zahl: dict, positionen: list[dict], zaehlung: dict, mindestens: int = st.POSITIONEN_MINDESTENS) -> None:
    """Die Abbruchgruende aus HYPOTHESEN.md. Keiner davon schaut auf eine Rendite."""
    if firmen_zahl["firmen"] and firmen_zahl["fehler"] / firmen_zahl["firmen"] > FEHLER_GRENZE:
        raise StudienAbbruch(f"Bei {firmen_zahl['fehler']} von {firmen_zahl['firmen']} Firmen scheiterte die SEC-Abfrage "
                             f"(erlaubt sind 5 %). Erster Fehler: {firmen_zahl['erster_fehler']}. Einfach neu starten: "
                             "Fertige Firmen werden nicht noch einmal geladen.")
    st.pruefen(positionen, zaehlung, mindestens)


# ------------------------------------------------------------------------------------- Lauf und Bericht
def code_studie() -> str:
    """Fingerabdruck aller Dateien, aus denen Regel und Rechnung kommen."""
    h = hashlib.sha256()
    for modul in (sys.modules[__name__], uc, ic, st, bs, ue, fd, ml):
        h.update(Path(modul.__file__).read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def fruehere_laeufe(datei: Path) -> list[dict]:
    treffer = []
    for kennung, lauf in laufzettel.lese(datei).items():
        s, e = lauf["start"], lauf["ende"]
        if s.get("studie") == STUDIE and not s.get("kuenstlich") and e:
            treffer.append({"kennung": kennung, "start": s, "ende": e})
    return treffer


def bericht_text(e: dict) -> str:
    h, k, pos, z_, f = e["haupt"], e["kennzahlen"], e["positionen"], e["zaehlung"], e["firmen"]
    z = [f"# {STUDIE}" + ("  (KÜNSTLICHE DATEN, kein Ergebnis)" if e["kuenstlich"] else ""), "",
         f"Lauf {e['lauf_id']}. Zählt dieser Lauf: {e['zaehlt']}.", "",
         f"Messfenster {e['fenster']['von']} bis {e['fenster']['bis']}, {e['fenster']['monate']} Monate. "
         "Kurse ab 2023 wurden nicht abgefragt.", "",
         f"## Urteil: {e['urteil']['text']}", "",
         f"Hauptzahl: Sharpe-Unterschied Regel minus {st.VERGLEICH} nach Kosten {zahl(h['unterschied'], 2, True)} "
         f"(Regel {zahl(h['sharpe_a'])}, {st.VERGLEICH} {zahl(h['sharpe_b'])}), p {pwert(h['p'])}.", "",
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
    for name, schluessel in (("Regel", "regel"), (st.VERGLEICH, "vergleich")):
        w = k[schluessel]
        z.append(f"| {name} | {zahl(w['ertrag_jahr'], 2, True, True)} | {zahl(w['schwankung_jahr'], 2, False, True)} | "
                 f"{zahl(w['sharpe'])} | {zahl(w['rueckgang'], 1, False, True)} |")
    z += ["", f"Firmen: {f['firmen']} gezogen, {f['ok']} mit Zahlen der SEC, {f['keine_zahlen']} ohne, "
          f"{f['fehler']} mit Abfragefehler. Firmen mit mindestens einem Signal: {f['mit_signal']}.",
          f"Signale: {z_['signale']}, davon mit Pressemitteilung vor dem Quartalsbericht: {e['signale_mit_presse']}.",
          f"Positionen: {pos['anzahl']}. Im Mittel gleichzeitig gehalten: {zahl(pos['gleichzeitig_mittel'], 1)}. "
          f"Monate ohne Position: {pos['monate_ohne']}.",
          f"Verschwundene Firmen: {pos['verschwunden']}, davon mit 30 % Abschlag: {pos['abschlag']}.",
          f"Mittlere Rendite je Position vor Kosten: {zahl(pos['rendite_mittel_vor_kosten'], 2, True, True)}.", "",
          "Weggefallene Signale: " + ", ".join(f"{g}: {n}" for g, n in z_["weg"].items()) + ".", "",
          "| Jahr | Vorsprung (Summe der Monatsunterschiede) |", "|---|---:|"]
    z += [f"| {j} | {zahl(w, 1, True, True)} |" for j, w in e["jahre"]["jahre"].items()]
    z += ["", f"Code der Studie: {e['code_studie']}.", ""]
    return "\n".join(z)


# ---------------------------------------------------------------------------------------------- Demo
class DemoSec:
    """Kuenstliche SEC: 'firmen' Firmen, jede mit Quartalsgewinnen 2012 bis 2022 und gelegentlichen Spruengen."""

    def __init__(self, firmen: int = 150, luecke: bool = False):
        self.firmen, self.luecke = firmen, luecke

    def hole(self, adresse, unveraenderlich=False):
        sub = [ic.TABELLEN["SUBMISSION"]] + [
            (f"A{i}", "05-JAN-2020", "4", f"{1000 + i:010d}", f"D{chr(65 + i // 26 % 26)}{chr(65 + i % 26)}{'X' if i >= 676 else ''}")
            for i in range(self.firmen)]
        puffer = io.BytesIO()
        with zipfile.ZipFile(puffer, "w") as z:
            z.writestr("SUBMISSION.tsv", "\n".join("\t".join(zeile) for zeile in sub))
        return puffer.getvalue()

    def _quartale(self, cik):
        w = np.random.default_rng(int(cik))
        enden = pd.date_range("2012-03-31", "2022-09-30", freq="QE")
        gewinn = 1.0 + 0.04 * w.standard_normal(len(enden)) + np.cumsum(np.where(w.random(len(enden)) < 0.12, 0.4, 0.0))
        return enden, gewinn

    def companyfacts(self, cik):
        if int(cik) % 10 == 0:
            raise RuntimeError(f"Nicht gefunden (404): Demo-Firma {cik} ohne Zahlen")
        if self.luecke and int(cik) % 3 == 1:
            raise RuntimeError("SEC nicht erreichbar")
        enden, gewinn = self._quartale(cik)
        eps, netto = [], []
        for i, (ende, g) in enumerate(zip(enden, gewinn)):
            kopf = dict(start=(ende - pd.offsets.QuarterEnd(1) + pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
                        end=ende.strftime("%Y-%m-%d"), accn=f"{int(cik):010d}-Q-{i:03d}", form="10-Q",
                        filed=(ende + pd.Timedelta(days=36)).strftime("%Y-%m-%d"))
            eps.append(dict(kopf, val=round(float(g), 4)))
            netto.append(dict(kopf, val=round(float(g) * 1e6)))
        return {"facts": {"us-gaap": {"EarningsPerShareDiluted": {"units": {"USD/shares": eps}},
                                      "NetIncomeLoss": {"units": {"USD": netto}},
                                      "Assets": {"units": {"USD": []}}}}}

    def submissions(self, cik):
        enden, _ = self._quartale(cik)
        spalten = {k: [] for k in ("accessionNumber", "filingDate", "reportDate", "acceptanceDateTime", "form", "items",
                                   "primaryDocument", "primaryDocDescription")}

        def zeile(nummer, tag, ende, form, punkte):
            for k, wert in zip(spalten, (nummer, tag.strftime("%Y-%m-%d"), ende.strftime("%Y-%m-%d"),
                                         tag.strftime("%Y-%m-%dT21:30:00.000Z"), form, punkte, "x.htm", form)):
                spalten[k].append(wert)
        for i, ende in enumerate(enden):
            bericht = ende + pd.Timedelta(days=36)
            zeile(f"{int(cik):010d}-Q-{i:03d}", bericht + pd.offsets.BDay(0), ende, "10-Q", "")
            if int(cik) % 2 == 0:                                      # jede zweite Firma meldet vorab per 8-K
                zeile(f"{int(cik):010d}-K-{i:03d}", ende + pd.Timedelta(days=25) + pd.offsets.BDay(0), ende, "8-K", "2.02,9.01")
        return {"filings": {"recent": spalten, "files": []}}


# ---------------------------------------------------------------------------------------------- Start
def main(argv=None, datei: Path | None = None, tresor: Path | None = None, client=None, abrufen=None,
         firmen_cache: Path | None = None) -> int:
    ap = argparse.ArgumentParser(description=f"{STUDIE} (HYPOTHESEN.md)")
    ap.add_argument("--demo", action="store_true", help="künstliche Daten (zeigt nur, dass alles läuft)")
    ap.add_argument("--ausgabe", default=str(ERGEBNISSE))
    a = ap.parse_args(argv)
    ausgabe = Path(a.ausgabe)
    try:
        if a.demo:
            client, abrufen = client or DemoSec(), abrufen or st.demo_abrufen(vorteil=0.002)
        else:
            if client is None:
                from unternehmen import edgar
                edgar.user_agent()                                    # ohne Kontaktangabe lehnt die SEC alles ab
                client = uc._Zahlen()
                firmen_cache = firmen_cache or FIRMEN_CACHE
            if abrufen is None:
                kopf = ic.alpaca_kopf()
                abrufen = lambda *x: st.kerzen(*x, kopf=kopf, cache=st.KURS_CACHE)      # noqa: E731
        print("Firmenliste aus den SEC-Datensätzen lesen ...")
        firmen, verlauf = uc.universum(client, melden=lambda t: None)
        schlecht = [v for v in verlauf if v["hinweis"]]
        if schlecht:
            raise StudienAbbruch(f"SEC-Quartal {schlecht[0]['quartal']} nicht lesbar: {schlecht[0]['hinweis']}")
        auswahl = uc.stichprobe(firmen, FIRMEN, SAAT)
        print(f"{len(auswahl)} Firmen gezogen. Gewinnzahlen laden (beim ersten Mal dauert das lange) ...")
        sig, firmen_zahl = signale(client, firmen, auswahl, firmen_cache)
        print(f"{len(sig)} Signale. Kurse laden ...")
        vergleich = st.vergleich_monate(abrufen)
        positionen, zaehlung = positionen_bilden(sig, abrufen)
        pruefen(firmen_zahl, positionen, zaehlung, mindestens=30 if a.demo else st.POSITIONEN_MINDESTENS)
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
              "fenster": [st.FENSTER_VON, st.FENSTER_BIS], "code_studie": code_studie(), "kosten": st.KOSTEN_JE_SEITE,
              "bootstrap": st.BOOTSTRAP, "zaehlung": zaehlung, "firmen": firmen_zahl}
    tabellen = st.tabellen(sig.assign(kaeufer=0, wert=sig["sue"])[["firma", "ticker", "tag", "kaeufer", "wert"]],
                           positionen, vergleich)
    tabellen["signale"] = sig.set_index("tag")
    daten = laufzettel.einfrieren(tabellen, None if a.demo else (tresor or ARCHIV))
    zettel = laufzettel.neu(datei, vorsatz="S", **felder, regeln={STUDIE: {"daten": daten}})
    if zettel.nicht_geschrieben and not a.demo:
        print(f"Der Laufzettel ließ sich nicht schreiben ({zettel.nicht_geschrieben[0]}). Ohne ihn lässt sich nicht "
              "festhalten, welcher Lauf zuerst kam. Nichts gerechnet, kein Versuch.")
        return 2
    e = st.rechnen(positionen, vergleich)
    e.update({"lauf_id": zettel.lauf_id, "kuenstlich": bool(a.demo), "zaehlt": zaehlt, "zaehlung": zaehlung,
              "firmen": firmen_zahl, "signale_mit_presse": int(sig["presse"].sum()), "code_studie": felder["code_studie"]})
    name = "ueberraschung_demo" if a.demo else f"ueberraschung_{zettel.lauf_id}"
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
