"""
Datencheck fuer die Nischen-Frage "Gewinnueberraschungen" (Schritt 0)
====================================================================

Dieses Programm schaut nur nach, OB es genug Daten fuer eine Studie gibt. Es beantwortet drei Fragen:

  1. Wie viele Firmen gibt es pro Jahr?  Die Liste kommt aus den Insider-Datensaetzen der SEC: Dort steht
     jede Firma, fuer die irgendeine Insider-Meldung kam, mit ihrem damaligen Boersenkuerzel. So sind auch
     Firmen dabei, die es heute nicht mehr gibt.
  2. Hat die SEC fuer diese Firmen Quartalsgewinne je Aktie, und laesst sich daraus die Ueberraschung (SUE)
     rechnen?  Und gibt es den Tag der Pressemitteilung (8-K, Punkt 2.02)?  Geprueft an einer festen Stichprobe.
  3. Liefert Alpaca fuer diese Firmen Tageskurse rund um einen solchen Tag?

Es rechnet KEINE Renditen. Von den Kursen nach dem Meldetag werden nur die Tage gezaehlt. Es wird nichts
abgefragt, was nach dem 31.12.2022 liegt (dort beginnt der Holdout der Insider-Studie und wohl auch dieser).

Start (im Projektordner):
    python -m unternehmen.ueberraschung_datencheck          echte Daten (SEC und Alpaca), einige Minuten
    python -m unternehmen.ueberraschung_datencheck --demo   kuenstliche Daten, nichts aus dem Netz

Ergebnis: unternehmen/ergebnisse/ueberraschung_datencheck.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ORDNER = Path(__file__).resolve().parent
PROJEKT = ORDNER.parent
if str(PROJEKT) not in sys.path:
    sys.path.insert(0, str(PROJEKT))

from unternehmen import fundamentaldaten as fd  # noqa: E402
from unternehmen import insider_datencheck as ic  # noqa: E402
from unternehmen import meldungen as ml  # noqa: E402
from unternehmen import ueberraschung as ue  # noqa: E402

ERGEBNISSE = ORDNER / "ergebnisse"
QUARTALE = [f"{j}q{q}" for j in range(2016, 2023) for q in range(1, 5) if (j, q) <= (2022, 3)]
VON, BIS = pd.Timestamp("2016-04-01"), pd.Timestamp("2022-09-30")
KURSE_HEUTE = dt.date(2023, 1, 2)             # so fragt die Kursprobe nichts nach dem 31.12.2022 ab
STICHPROBE = 120
SAAT = 0
QUARTALE_MINDESTENS = 4                       # so oft muss eine Firma mit Kuerzel vorkommen
SUE_STUFEN = (1.0, 2.0)                       # gezaehlt wird, wie oft die Ueberraschung so gross war


# ----------------------------------------------------------------------------------------- Universum
def firmen_aus_zip(inhalt: bytes) -> dict[str, str]:
    """{CIK: Kuerzel} aller Firmen eines Quartals, fuer die eine Insider-Meldung kam (nur brauchbare Kuerzel)."""
    with zipfile.ZipFile(io.BytesIO(inhalt)) as z:
        t = ic._tabelle(z, "SUBMISSION")
    t = pd.DataFrame({"cik": t["ISSUERCIK"].str.strip().str.lstrip("0"), "ticker": t["ISSUERTRADINGSYMBOL"].map(ic.ticker_sauber)})
    t = t[(t["cik"] != "") & (t["ticker"] != "")]
    return dict(t.groupby("cik")["ticker"].agg(lambda s: s.value_counts().index[0]))


def universum(client, melden=print) -> tuple[dict[str, dict[str, str]], list[dict]]:
    """{CIK: {Quartal: Kuerzel}} ueber alle Quartale, dazu der Verlauf fuer den Bericht."""
    firmen, verlauf = {}, []
    for q in QUARTALE:
        eintrag = {"quartal": q, "firmen": 0, "hinweis": ""}
        try:
            je = firmen_aus_zip(client.hole(ic.SEC_ADRESSE.format(quartal=q), unveraenderlich=True))
            eintrag["firmen"] = len(je)
            for cik, ticker in je.items():
                firmen.setdefault(cik, {})[q] = ticker
        except (RuntimeError, ic.Aufbaufehler, zipfile.BadZipFile) as fehler:
            eintrag["hinweis"] = str(fehler).splitlines()[0][:200]
        melden(f"  {q}: " + (eintrag["hinweis"] or f"{eintrag['firmen']} Firmen"))
        verlauf.append(eintrag)
    return firmen, verlauf


def je_jahr(firmen: dict[str, dict[str, str]]) -> dict[int, int]:
    jahre: dict[int, set] = {}
    for cik, quartale in firmen.items():
        for q in quartale:
            jahre.setdefault(int(q[:4]), set()).add(cik)
    return {j: len(s) for j, s in sorted(jahre.items())}


def stichprobe(firmen: dict[str, dict[str, str]], anzahl: int = STICHPROBE, saat: int = SAAT) -> list[str]:
    """Feste Zufallsauswahl unter den Firmen, die in mindestens vier Quartalen vorkommen."""
    kandidaten = sorted(c for c, q in firmen.items() if len(q) >= QUARTALE_MINDESTENS)
    wahl = np.random.default_rng(saat).choice(len(kandidaten), size=min(anzahl, len(kandidaten)), replace=False)
    return [kandidaten[i] for i in sorted(wahl)]


def ticker_am(quartale: dict[str, str], tag: pd.Timestamp) -> str:
    """Das Kuerzel, das zum Tag passt: aus dem letzten Quartal bis dahin, sonst aus dem ersten bekannten."""
    q = f"{tag.year}q{(tag.month - 1) // 3 + 1}"
    frueher = [x for x in sorted(quartale) if x <= q]
    return quartale[frueher[-1]] if frueher else quartale[min(quartale)]


# -------------------------------------------------------------------------------------------- Firmen
def firma_pruefen(client, cik: str, von: pd.Timestamp = VON, bis: pd.Timestamp = BIS) -> dict:
    """Eine Firma: Wie viele Quartale mit Gewinn je Aktie, wie viele Ueberraschungen im Zeitraum, wie viele
    davon mit Pressemitteilung vor dem Quartalsbericht. Liest keine Kurse."""
    e = {"cik": cik, "fehler": "", "quartale": 0, "ereignisse": 0, "mit_pressetag": 0, "tage": [],
         **{f"ab_{s:g}": 0 for s in SUE_STUFEN}}
    try:
        liste = ml.meldungsliste(client.submissions(cik))
        fakten = fd.fakten_tabelle(client.companyfacts(cik), ml.zeitpunkte_je_accession(liste))
        tabelle = fd.quartalstabelle(fakten, fassung="erst")
    except Exception as fehler:                                       # noqa: BLE001 - jede Firma darf scheitern
        return dict(e, fehler=str(fehler).splitlines()[0][:160] or type(fehler).__name__)
    if tabelle.empty or "eps_verwaessert" not in tabelle:
        return dict(e, fehler="kein Gewinn je Aktie in den SEC-Zahlen")
    u = ue.ueberraschungen(tabelle, liste)
    e["quartale"] = int(u["eps"].notna().sum())
    tag = pd.to_datetime(u["bekanntgabe"])
    im = u[u["sue_eps"].notna() & (tag >= von) & (tag <= bis)]
    e["ereignisse"] = int(len(im))
    e["mit_pressetag"] = int((pd.to_datetime(im["bekanntgabe"]) < pd.to_datetime(im["verfuegbar_ab"])).sum())
    for s in SUE_STUFEN:
        e[f"ab_{s:g}"] = int((im["sue_eps"] >= s).sum())
    e["tage"] = [pd.Timestamp(t) for t in sorted(pd.to_datetime(im["bekanntgabe"]))]
    return e


def firmen_pruefen(client, firmen: dict, auswahl: list[str], abrufen=None, melden=print) -> list[dict]:
    """Die Stichprobe. Mit 'abrufen' kommt je Firma eine Kursprobe am mittleren Meldetag dazu."""
    ergebnisse = []
    for nr, cik in enumerate(auswahl, 1):
        e = firma_pruefen(client, cik)
        if abrufen is not None and e["tage"]:
            tag = e["tage"][len(e["tage"]) // 2]
            e["kurs"] = ic.kursprobe(abrufen, ticker_am(firmen[cik], tag), tag.date(), KURSE_HEUTE)
        ergebnisse.append(e)
        if nr % 20 == 0:
            melden(f"  {nr} von {len(auswahl)} Firmen geprüft")
    return ergebnisse


# ------------------------------------------------------------------------------------------- Bericht
def bericht_text(verlauf: list[dict], jahre: dict[int, int], kandidaten: int, proben: list[dict],
                 kurs_hinweis: str = "", kuenstlich: bool = False) -> str:
    n = len(proben)
    mit_zahlen = [p for p in proben if not p["fehler"]]
    mit_ereignis = [p for p in proben if p["ereignisse"]]
    ereignisse = sum(p["ereignisse"] for p in proben)
    z = ["# Datencheck: Gewinnüberraschungen" + ("  (KÜNSTLICHE DATEN)" if kuenstlich else ""), "",
         "Dieser Bericht zählt nur. Es wurden keine Renditen gerechnet und keine Kurse nach dem Meldetag gelesen.", "",
         "## Firmen pro Jahr (aus den Insider-Datensätzen der SEC, mit brauchbarem Kürzel)", "",
         "| Jahr | Firmen |", "|---|---:|"]
    z += [f"| {j} | {a} |" for j, a in jahre.items()]
    z += ["", f"Firmen, die in mindestens {QUARTALE_MINDESTENS} Quartalen vorkommen: {kandidaten}.", "",
          f"## Stichprobe: {n} Firmen (Saat {SAAT})", "",
          "| | Anzahl |", "|---|---:|",
          f"| Firmen mit Gewinn je Aktie bei der SEC | {len(mit_zahlen)} |",
          f"| Firmen mit mindestens einer berechenbaren Überraschung im Zeitraum | {len(mit_ereignis)} |",
          f"| Überraschungen im Zeitraum (April 2016 bis September 2022) | {ereignisse} |",
          f"| davon mit Pressemitteilung vor dem Quartalsbericht | {sum(p['mit_pressetag'] for p in proben)} |"]
    z += [f"| davon Überraschung mindestens {s:g} | {sum(p[f'ab_{s:g}'] for p in proben)} |" for s in SUE_STUFEN]
    if n and kandidaten:
        faktor = kandidaten / n
        z += ["", "Hochgerechnet auf alle Firmen (grobe Schätzung): rund "
              f"{round(ereignisse * faktor / 6.5 / 100) * 100} Überraschungen pro Jahr, davon rund "
              f"{round(sum(p[f'ab_{SUE_STUFEN[-1]:g}'] for p in proben) * faktor / 6.5 / 10) * 10} mit mindestens "
              f"{SUE_STUFEN[-1]:g}."]
    gruende = pd.Series([p["fehler"] for p in proben if p["fehler"]]).value_counts()
    if len(gruende):
        z += ["", "Firmen ohne Zahlen, nach Grund:"] + [f"- {g}: {a}" for g, a in gruende.head(5).items()]
    z += ["", "## Kurse bei Alpaca (je Firma ein Meldetag)", ""]
    kurse = [p["kurs"] for p in proben if "kurs" in p]
    if not kurse:
        z.append(kurs_hinweis or "Nicht geprüft.")
    else:
        t = pd.DataFrame(kurse)
        lagen = t["lage"].value_counts()
        z += [f"Geprüft: {len(t)}. " + ", ".join(f"{k}: {v}" for k, v in lagen.items()) + ".", ""]
        umsatz = ic._stufen(t["umsatz"], [1e5, 1e6, 1e7], ["unter 100 Tsd.", "100 Tsd. bis 1 Mio.", "1 bis 10 Mio.", "über 10 Mio."])
        z += ["Täglicher Umsatz in USD vor dem Meldetag (Median): " + ", ".join(f"{k}: {v}" for k, v in umsatz.items())]
        fehler = sorted({k["fehler"] for k in kurse if k["fehler"]})
        if fehler:
            z += ["", "Fehlermeldungen (erste drei):"] + [f"- {f}" for f in fehler[:3]]
    schlecht = [v for v in verlauf if v["hinweis"]]
    z += ["", f"## SEC-Dateien: {len(verlauf) - len(schlecht)} von {len(verlauf)} Quartalen gelesen", ""]
    z += [f"- {v['quartal']}: {v['hinweis']}" for v in schlecht]
    z += ["", "## Was dieser Check nicht zeigt", "",
          "- Ob die Zahlen der SEC dem entsprechen, was die Firma am Meldetag genannt hat (GAAP gegen bereinigt).",
          "- Was Analysten erwartet haben. Die Überraschung hier misst nur gegen das Vorjahresquartal.",
          "- Ob Alpaca verschwundene Firmen vollständig führt (bei der Insider-Studie sah es nicht danach aus).", ""]
    return "\n".join(z)


# ---------------------------------------------------------------------------------------------- Demo
class _DemoSec:
    """Kuenstliche SEC: zehn Firmen in jedem Quartal, alle mit denselben Demo-Zahlen."""

    def hole(self, adresse, unveraenderlich=False):
        sub = [ic.TABELLEN["SUBMISSION"]] + [(f"A{i}", "05-JAN-2020", "4", f"{1000 + i:010d}", f"DM{chr(65 + i)}")
                                             for i in range(10)]
        puffer = io.BytesIO()
        with zipfile.ZipFile(puffer, "w") as z:
            z.writestr("SUBMISSION.tsv", "\n".join("\t".join(zeile) for zeile in sub))
        return puffer.getvalue()

    def submissions(self, cik):
        from unternehmen import demo_daten
        return demo_daten.demo_submissions_und_dokumente()[0]

    def companyfacts(self, cik):
        from unternehmen import demo_daten
        if int(cik) % 5 == 0:
            raise RuntimeError("Nicht gefunden (404): Demo-Firma ohne Zahlen")
        return demo_daten.demo_companyfacts()


class _Zahlen:
    """Im echten Lauf: Meldungslisten mit Ablage, Firmenzahlen ohne (die Dateien sind mehrere MB gross)."""

    def __init__(self):
        from unternehmen.edgar import SecClient
        self.mit, self.ohne = SecClient(), SecClient(cache_ordner=None)
        self.hole, self.submissions, self.companyfacts = self.mit.hole, self.mit.submissions, self.ohne.companyfacts


# ---------------------------------------------------------------------------------------------- Start
def main(argv=None, client=None, abrufen=None) -> int:
    global VON, BIS
    p = argparse.ArgumentParser(description="Datencheck Gewinnüberraschungen (rechnet keine Renditen)")
    p.add_argument("--demo", action="store_true", help="künstliche Daten, nichts aus dem Netz")
    p.add_argument("--ohne-kurse", action="store_true", help="Alpaca nicht fragen")
    p.add_argument("--ausgabe", default=None, help="Ordner für den Bericht")
    a = p.parse_args(argv)
    ausgabe = Path(a.ausgabe) if a.ausgabe else ERGEBNISSE
    ausgabe.mkdir(parents=True, exist_ok=True)
    kurs_hinweis, alt = "", (VON, BIS)
    try:
        if a.demo:
            client = client or _DemoSec()
            abrufen = abrufen or ic._demo_kurse
            VON, BIS = pd.Timestamp("2023-01-01"), pd.Timestamp("2026-12-31")     # die Demo-Firma meldet ab 2023
        elif client is None:
            from unternehmen import edgar
            try:
                edgar.user_agent()
            except edgar.SecFehler as fehler:
                print(fehler)
                return 2
            client = _Zahlen()
        if a.ohne_kurse:
            abrufen, kurs_hinweis = None, "Nicht geprüft (Start mit --ohne-kurse)."
        elif abrufen is None:
            try:
                kopf = ic.alpaca_kopf()
                abrufen = lambda *x: ic.tageskurse(*x, kopf=kopf)                 # noqa: E731
            except RuntimeError as fehler:
                kurs_hinweis = f"Nicht geprüft: {fehler}"
        print("Firmenliste aus den SEC-Datensätzen lesen ...")
        firmen, verlauf = universum(client)
        auswahl = stichprobe(firmen)
        print(f"{len(firmen)} Firmen. Stichprobe von {len(auswahl)} Firmen prüfen (einige Minuten) ...")
        if a.demo:
            proben = [firma_pruefen(client, c, VON, BIS) for c in auswahl]
            for e, c in zip(proben, auswahl):
                if abrufen is not None and e["tage"]:
                    e["kurs"] = ic.kursprobe(abrufen, ticker_am(firmen[c], e["tage"][0]), dt.date(2020, 3, 2), KURSE_HEUTE)
        else:
            proben = firmen_pruefen(client, firmen, auswahl, abrufen)
        kandidaten = sum(len(q) >= QUARTALE_MINDESTENS for q in firmen.values())
        ziel = ausgabe / ("ueberraschung_datencheck_demo.md" if a.demo else "ueberraschung_datencheck.md")
        ziel.write_text(bericht_text(verlauf, je_jahr(firmen), kandidaten, proben, kurs_hinweis, kuenstlich=a.demo),
                        encoding="utf-8")
    finally:
        VON, BIS = alt
    print(f"Firmen mit Zahlen: {sum(1 for x in proben if not x['fehler'])} von {len(proben)}, "
          f"Überraschungen im Zeitraum: {sum(x['ereignisse'] for x in proben)}")
    print(f"Bericht: {ziel}")
    print("Es wurden keine Renditen gerechnet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
