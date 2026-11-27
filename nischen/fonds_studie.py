"""
Studie: Abschlaege bei geschlossenen Fonds
==========================================

Die Regel, das Messfenster und das Urteil stehen in HYPOTHESEN.md unter derselben Ueberschrift und wurden
festgeschrieben, bevor dieses Programm entstand. Hier wird nichts davon eingestellt oder ausprobiert.

Kurz: Ein geschlossener Fonds wird gekauft, wenn sein Abschlag (Boersenkurs gegen Fondswert) mindestens
2 Streuungen unter seinem eigenen Mittel der letzten 252 Tage liegt. Kauf zum Schlusskurs des naechsten Tags,
63 Kurstage halten, 0,3 % Kosten je Seite. Vergleich: alle Fonds der Liste einfach halten.
Messfenster Januar 2007 bis Dezember 2022. Alles ab 2023 bleibt zu: Das Programm fragt solche Kurse nie ab.

Start (im Projektordner):
    python -m nischen.fonds_studie          der Lauf mit echten Daten von Yahoo, etwa 10 bis 20 Minuten
    python -m nischen.fonds_studie --demo   kuenstliche Daten, zeigt nur, dass alles laeuft

Der erste vollstaendige Lauf mit echten Daten zaehlt. Jeder spaetere Lauf entscheidet nichts.
Geladene Reihen bleiben in nischen/cache/ liegen. Bricht der Lauf ab (Netz weg), einfach neu starten.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ORDNER = Path(__file__).resolve().parent
PROJEKT = ORDNER.parent
if str(PROJEKT) not in sys.path:
    sys.path.insert(0, str(PROJEKT))

import laufzettel  # noqa: E402
from nischen import fonds_datencheck as fc  # noqa: E402  (feste Fondsliste, Kuerzel des Fondswerts)
from referenz import branchen_studie as bs  # noqa: E402  (Sharpe, Block-Bootstrap, Zahlenformat; unveraendert)
from unternehmen import insider_studie as st  # noqa: E402  (Monatsrechnung je Position, Urteil; unveraendert)

STUDIE = "Studie: Abschläge bei geschlossenen Fonds"                   # Ueberschrift in HYPOTHESEN.md
ERGEBNISSE = ORDNER / "ergebnisse"
LAUFZETTEL = PROJEKT / laufzettel.DATEI_STUDIEN
LAUFZETTEL_DEMO = PROJEKT / laufzettel.DATEI_STUDIEN_DEMO
ARCHIV = PROJEKT / laufzettel.ARCHIV
CACHE = ORDNER / "cache"

# ---- Die Regel (HYPOTHESEN.md). Nichts davon wird nach dem ersten Lauf geaendert. ----
VON, BIS = fc.VON, fc.BIS                        # Abfrage 2005-01-01 bis 2022-12-31, danach Holdout
FEHLER_AB = 0.50                                 # Abschlag oder Aufschlag darueber gilt als Datenfehler
FENSTER_TAGE, TAGE_MINDESTENS = 252, 200
Z_GRENZE = -2.0
SIGNAL_VON, SIGNAL_BIS = pd.Timestamp("2007-01-01"), pd.Timestamp("2022-09-30")
UMSATZ_TAGE, UMSATZ_MINDESTENS = 20, 100_000.0
KURS_MINDESTENS = 2.0
KAUF_SPAETESTENS = 7                             # Kalendertage zwischen Signal und Kauf
HALTEN = 63
KOSTEN_JE_SEITE = 0.003
FENSTER_VON, FENSTER_BIS = "2007-01", "2022-12"
VERGLEICH_FONDS_MINDESTENS = 30
POSITIONEN_MINDESTENS = 300
FEHLER_GRENZE = 0.05
GRUENDE = ("Sperre", "Umsatz zu klein", "Kurs unter 2 USD", "keine Kurse danach", "Kauf zu spät")
SPALTEN = ["Close", "Adj Close", "Volume"]

StudienAbbruch = bs.StudienAbbruch
zahl, pwert = bs.zahl, bs.pwert


# --------------------------------------------------------------------------------------------- Daten
def yahoo_laden(symbol: str, von: dt.date, bis: dt.date) -> pd.DataFrame:
    """Tagesdaten von Yahoo: Close und Volume unbereinigt, Adj Close mit Ausschuettungen. Leer, wenn unbekannt."""
    if bis > BIS:
        raise ValueError("Holdout: Nach dem 31.12.2022 wird nichts abgefragt.")
    import yfinance as yf
    roh = yf.download(symbol, start=str(von), end=str(bis + dt.timedelta(days=1)), auto_adjust=False,
                      progress=False, threads=False)
    if roh is None or roh.empty:
        return pd.DataFrame(columns=SPALTEN)
    if isinstance(roh.columns, pd.MultiIndex):
        roh.columns = roh.columns.get_level_values(0)
    return roh[SPALTEN].dropna(subset=["Close"])


def reihe(laden, symbol: str, cache: Path | None) -> pd.DataFrame:
    """Eine Reihe, wenn moeglich von der Platte. Leere Antworten werden nicht abgelegt (koennte das Netz sein)."""
    datei = Path(cache) / f"{symbol}.csv.gz" if cache is not None else None
    if datei is not None and datei.exists():
        import gzip
        t = laufzettel._lese_genau(gzip.decompress(datei.read_bytes()))     # jede Zahl genau wie beim Schreiben
        return t.set_axis(pd.to_datetime(t.index))
    t = laden(symbol, VON, BIS)
    if len(t):
        t = t[t.index <= pd.Timestamp(BIS)]
    if datei is not None and len(t):
        datei.parent.mkdir(parents=True, exist_ok=True)
        t.rename_axis("Date").to_csv(datei)
    return t


def bekannt_aus_datencheck(datei: Path | None = None) -> dict[str, tuple[bool, bool]]:
    """Was der Datencheck vom 26.11.2026 gezaehlt hat: Kuerzel -> (hatte Kurse, hatte Fondswert).
    Damit laesst sich eine leere Antwort von Yahoo (Netz, Drosselung) von einem unbekannten Kuerzel trennen."""
    datei = datei or ERGEBNISSE / "fonds_datencheck.md"
    bekannt = {}
    if datei.exists():
        for zeile in datei.read_text(encoding="utf-8").splitlines():
            teile = [t.strip() for t in zeile.split("|")]
            if len(teile) >= 5 and teile[1] in fc.KANDIDATEN and teile[2].isdigit() and teile[3].isdigit():
                bekannt[teile[1]] = (int(teile[2]) > 0, int(teile[3]) > 0)
    return bekannt


def alle_laden(laden, cache: Path | None = None, melden=print, bekannt: dict | None = None) -> tuple[dict, dict]:
    """{Kuerzel: {'kurs': Tabelle, 'nav': Reihe}} und die Zaehlung. Liefert Yahoo fuer einen Fonds nichts, fuer den
    der Datencheck Daten gezaehlt hat, ist das ein Abfragefehler und kein unbekanntes Kuerzel."""
    daten, z = {}, {"fonds": len(fc.KANDIDATEN), "mit_kurs": 0, "mit_nav": 0, "fehler": 0, "erster_fehler": ""}
    bekannt = bekannt or {}
    for nr, ticker in enumerate(fc.KANDIDATEN, 1):
        try:
            kurs = reihe(laden, ticker, cache)
            nav = reihe(laden, fc.nav_symbol(ticker), cache) if len(kurs) else pd.DataFrame(columns=SPALTEN)
            hatte_kurs, hatte_nav = bekannt.get(ticker, (False, False))
            if (hatte_kurs and not len(kurs)) or (len(kurs) and hatte_nav and not len(nav)):
                raise RuntimeError(f"{ticker}: Yahoo lieferte nichts, obwohl der Datencheck Daten gezählt hat")
        except ValueError:
            raise
        except Exception as fehler:                                   # noqa: BLE001 - jeder Fonds darf scheitern
            z["fehler"] += 1
            z["erster_fehler"] = z["erster_fehler"] or (str(fehler).splitlines() or [type(fehler).__name__])[0][:160]
            continue
        if len(kurs):
            z["mit_kurs"] += 1
            z["mit_nav"] += bool(len(nav))
            daten[ticker] = {"kurs": kurs.astype(float), "nav": nav["Close"].astype(float)}
        if nr % 20 == 0:
            melden(f"  {nr} von {len(fc.KANDIDATEN)} Fonds geladen")
    return daten, z


# ---------------------------------------------------------------------------------- Signale, Positionen
def abschlag(kurs: pd.DataFrame, nav: pd.Series) -> pd.Series:
    """Schlusskurs / Fondswert - 1 an gemeinsamen Tagen, ohne Datenfehler."""
    d = (kurs["Close"] / nav[nav > 0]).dropna() - 1.0
    return d[d.abs() <= FEHLER_AB]


def z_werte(d: pd.Series) -> pd.Series:
    """z gegen die 252 gueltigen Tage davor (ohne den Tag selbst), mindestens 200 davon vorhanden."""
    davor = d.shift(1).rolling(FENSTER_TAGE, min_periods=TAGE_MINDESTENS)
    streuung = davor.std()
    return ((d - davor.mean()) / streuung.where(streuung > 0)).dropna()


def fonds_positionen(ticker: str, kurs: pd.DataFrame, nav: pd.Series) -> tuple[list[dict], dict]:
    """Alle Positionen eines Fonds nach der Regel und die Zaehlung der Signale."""
    weg = dict.fromkeys(GRUENDE, 0)
    d = abschlag(kurs, nav)
    z = z_werte(d)
    kandidaten = z[(z <= Z_GRENZE) & (z.index >= SIGNAL_VON) & (z.index <= SIGNAL_BIS)]
    umsatz = (kurs["Close"] * kurs["Volume"]).rolling(UMSATZ_TAGE, min_periods=UMSATZ_TAGE).median()
    tage, gut, gesperrt_bis = kurs.index, [], pd.Timestamp.min
    for tag, wert in kandidaten.items():
        if tag <= gesperrt_bis:
            weg["Sperre"] += 1
            continue
        if not umsatz.get(tag, np.nan) >= UMSATZ_MINDESTENS:
            weg["Umsatz zu klein"] += 1
            continue
        if kurs["Close"].loc[tag] < KURS_MINDESTENS:
            weg["Kurs unter 2 USD"] += 1
            continue
        kauf = tage.searchsorted(tag, side="right")
        if kauf >= len(tage):
            weg["keine Kurse danach"] += 1
            continue
        if (tage[kauf] - tag).days > KAUF_SPAETESTENS:
            weg["Kauf zu spät"] += 1
            continue
        verkauf = min(kauf + HALTEN, len(tage) - 1)
        gesperrt_bis = tage[verkauf]
        ende = d[d.index <= tage[verkauf]]
        gut.append({"ticker": ticker, "tag": tag, "z": float(wert), "abschlag_signal": float(d.loc[tag]),
                    "abschlag_ende": float(ende.iloc[-1]), "kurse": kurs["Adj Close"].iloc[kauf:verkauf + 1],
                    "verschwunden": False, "abschlag": False})
    return gut, {"signale": int(len(kandidaten)), "weg": weg}


def positionen_bilden(daten: dict) -> tuple[list[dict], dict]:
    gut, z = [], {"signale": 0, "weg": dict.fromkeys(GRUENDE, 0), "fonds_mit_position": 0}
    for ticker, r in daten.items():
        if not len(r["nav"]):
            continue
        p, einzeln = fonds_positionen(ticker, r["kurs"], r["nav"])
        gut += p
        z["signale"] += einzeln["signale"]
        z["fonds_mit_position"] += bool(p)
        for grund, n in einzeln["weg"].items():
            z["weg"][grund] += n
    return sorted(gut, key=lambda p: (p["tag"], p["ticker"])), z


def vergleich_monate(daten: dict) -> tuple[pd.Series, pd.Series]:
    """Monatsrendite 'alle Fonds der Liste gleich gewichtet halten' und die Zahl der Fonds je Monat."""
    soll = pd.period_range(FENSTER_VON, FENSTER_BIS, freq="M")
    enden = pd.DataFrame({t: r["kurs"]["Adj Close"].groupby(r["kurs"].index.to_period("M")).last()
                          for t, r in daten.items()})
    enden = enden.reindex(pd.period_range(soll[0] - 1, soll[-1], freq="M"))
    rendite = (enden / enden.shift(1) - 1.0).reindex(soll)
    return rendite.mean(axis=1), rendite.notna().sum(axis=1).astype(int)


def regel_monate(positionen: list[dict], kosten: float) -> tuple[pd.Series, pd.Series]:
    soll = pd.period_range(FENSTER_VON, FENSTER_BIS, freq="M")
    if not positionen:
        return pd.Series(0.0, index=soll), pd.Series(0, index=soll)
    gruppe = pd.concat([st.position_monate(p, kosten) for p in positionen]).groupby(level=0)
    return gruppe.mean().reindex(soll).fillna(0.0), gruppe.size().reindex(soll).fillna(0).astype(int)


def pruefen(lade_zahl: dict, fonds_je_monat: pd.Series, positionen: list[dict],
            mindestens: int = POSITIONEN_MINDESTENS) -> None:
    """Die Abbruchgruende aus HYPOTHESEN.md. Keiner davon schaut auf eine Rendite."""
    if lade_zahl["fehler"] / lade_zahl["fonds"] > FEHLER_GRENZE:
        raise StudienAbbruch(f"Bei {lade_zahl['fehler']} von {lade_zahl['fonds']} Fonds scheiterte die Abfrage (erlaubt "
                             f"sind 5 %). Erster Fehler: {lade_zahl['erster_fehler']}. Einfach neu starten.")
    if int(fonds_je_monat.min()) < VERGLEICH_FONDS_MINDESTENS:
        monat = fonds_je_monat.idxmin()
        raise StudienAbbruch(f"Der Vergleich hat im Monat {monat} nur {int(fonds_je_monat.min())} Fonds (nötig sind "
                             f"{VERGLEICH_FONDS_MINDESTENS}). Vermutlich hat Yahoo nicht alles geliefert. Neu starten.")
    if len(positionen) < mindestens:
        raise StudienAbbruch(f"Nur {len(positionen)} Positionen, nötig sind {mindestens}.")


def rechnen(positionen: list[dict], vergleich: pd.Series) -> dict:
    regel, anzahl = regel_monate(positionen, KOSTEN_JE_SEITE)
    doppelt, _ = regel_monate(positionen, 2 * KOSTEN_JE_SEITE)
    b = st.BOOTSTRAP
    haupt = bs.vorteil(st._sim(regel), st._sim(vergleich), b["durchlaeufe"], b["block"], b["seed"])
    doppelt_unterschied = bs.sharpe(doppelt.to_numpy()) - bs.sharpe(vergleich.to_numpy())
    jahre = st.je_jahr(regel, vergleich)
    bedingungen = {"1_unterschied_belegt": bool(haupt["unterschied"] > 0 and haupt["p"] < st.ALPHA),
                   "2_doppelte_kosten": bool(doppelt_unterschied > 0),
                   "3_kein_jahr_ueber_der_haelfte": jahre["erfuellt"]}
    roh = [float(p["kurse"].iloc[-1] / p["kurse"].iloc[0] - 1.0) for p in positionen]
    return {"fenster": {"von": FENSTER_VON, "bis": FENSTER_BIS, "monate": int(len(regel))},
            "haupt": haupt, "doppelte_kosten": float(doppelt_unterschied), "jahre": jahre,
            "bedingungen": bedingungen, "urteil": st.urteil(haupt["unterschied"], bedingungen),
            "kennzahlen": {"regel": st.kennzahlen(regel), "vergleich": st.kennzahlen(vergleich)},
            "positionen": {"anzahl": len(positionen), "gleichzeitig_mittel": float(anzahl.mean()),
                           "monate_ohne": int((anzahl == 0).sum()),
                           "rendite_mittel_vor_kosten": float(np.mean(roh)) if roh else float("nan"),
                           "abschlag_signal_mittel": float(np.mean([p["abschlag_signal"] for p in positionen])),
                           "abschlag_ende_mittel": float(np.mean([p["abschlag_ende"] for p in positionen]))},
            "monate": {"regel": {str(m): float(w) for m, w in regel.items()},
                       "vergleich": {str(m): float(w) for m, w in vergleich.items()},
                       "anzahl": {str(m): int(w) for m, w in anzahl.items()}}}


# ------------------------------------------------------------------------------------- Lauf und Bericht
def code_studie() -> str:
    """Fingerabdruck aller Dateien, aus denen Regel und Rechnung kommen."""
    h = hashlib.sha256()
    for modul in (sys.modules[__name__], fc, st, bs):
        h.update(Path(modul.__file__).read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def fruehere_laeufe(datei: Path) -> list[dict]:
    treffer = []
    for kennung, lauf in laufzettel.lese(datei).items():
        s, e = lauf["start"], lauf["ende"]
        if s.get("studie") == STUDIE and not s.get("kuenstlich") and e:
            treffer.append({"kennung": kennung, "start": s, "ende": e})
    return treffer


def tabellen(positionen: list[dict], vergleich: pd.Series) -> dict:
    pos = pd.DataFrame([{"kauf": p["kurse"].index[0], "ticker": p["ticker"], "signal": p["tag"], "z": p["z"],
                         "abschlag_signal": p["abschlag_signal"], "kaufkurs": p["kurse"].iloc[0],
                         "ende": p["kurse"].index[-1], "endkurs": p["kurse"].iloc[-1], "kerzen": len(p["kurse"])}
                        for p in positionen],
                       columns=["kauf", "ticker", "signal", "z", "abschlag_signal", "kaufkurs", "ende", "endkurs",
                                "kerzen"]).set_index("kauf")
    return {"positionen": pos,
            "vergleich": vergleich.set_axis(vergleich.index.to_timestamp(how="end").normalize()).rename("vergleich")}


def bericht_text(e: dict) -> str:
    h, k, pos, z_, lz = e["haupt"], e["kennzahlen"], e["positionen"], e["zaehlung"], e["geladen"]
    z = [f"# {STUDIE}" + ("  (KÜNSTLICHE DATEN, kein Ergebnis)" if e["kuenstlich"] else ""), "",
         f"Lauf {e['lauf_id']}. Zählt dieser Lauf: {e['zaehlt']}.", "",
         f"Messfenster {e['fenster']['von']} bis {e['fenster']['bis']}, {e['fenster']['monate']} Monate. "
         "Kurse ab 2023 wurden nicht abgefragt.", "",
         f"## Urteil: {e['urteil']['text']}", "",
         f"Hauptzahl: Sharpe-Unterschied Regel minus Vergleich nach Kosten {zahl(h['unterschied'], 2, True)} "
         f"(Regel {zahl(h['sharpe_a'])}, Vergleich {zahl(h['sharpe_b'])}), p {pwert(h['p'])}.", "",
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
    for name, schluessel in (("Regel", "regel"), ("Vergleich (alle Fonds halten)", "vergleich")):
        w = k[schluessel]
        z.append(f"| {name} | {zahl(w['ertrag_jahr'], 2, True, True)} | {zahl(w['schwankung_jahr'], 2, False, True)} | "
                 f"{zahl(w['sharpe'])} | {zahl(w['rueckgang'], 1, False, True)} |")
    z += ["", f"Fonds: {lz['fonds']} in der Liste, {lz['mit_kurs']} mit Kursen, {lz['mit_nav']} mit Fondswert, "
          f"{lz['fehler']} mit Abfragefehler. Fonds mit mindestens einer Position: {z_['fonds_mit_position']}. "
          f"Im Vergleich je Monat {e['vergleich_fonds']['min']} bis {e['vergleich_fonds']['max']} Fonds.",
          f"Signale: {z_['signale']}. Positionen: {pos['anzahl']}. Im Mittel gleichzeitig gehalten: "
          f"{zahl(pos['gleichzeitig_mittel'], 1)}. Monate ohne Position: {pos['monate_ohne']}.",
          f"Mittlerer Abschlag am Signaltag {zahl(pos['abschlag_signal_mittel'], 1, True, True)}, am Verkaufstag "
          f"{zahl(pos['abschlag_ende_mittel'], 1, True, True)}.",
          f"Mittlere Rendite je Position vor Kosten: {zahl(pos['rendite_mittel_vor_kosten'], 2, True, True)}.", "",
          "Weggefallene Signale: " + ", ".join(f"{g}: {n}" for g, n in z_["weg"].items()) + ".", "",
          "| Jahr | Vorsprung (Summe der Monatsunterschiede) |", "|---|---:|"]
    z += [f"| {j} | {zahl(w, 1, True, True)} |" for j, w in e["jahre"]["jahre"].items()]
    z += ["", f"Code der Studie: {e['code_studie']}.", ""]
    return "\n".join(z)


# ---------------------------------------------------------------------------------------------- Demo
def demo_laden(vorteil: float = 0.0, luecke: bool = False):
    """Kuenstliche Fonds: Fondswert als Zufallsweg, Abschlag schwankt um -8 % und kehrt zurueck. Mit 'vorteil'
    folgt auf einen grossen Abschlag ein zusaetzlicher Kursanstieg. Jeder zehnte Fonds ist unbekannt."""
    def laden(symbol: str, von: dt.date, bis: dt.date) -> pd.DataFrame:
        if bis > BIS:
            raise ValueError("Holdout: Nach dem 31.12.2022 wird nichts abgefragt.")
        ist_nav = len(symbol) > 3 and symbol.startswith("X") and symbol.endswith("X")
        kern = symbol[1:-1] if ist_nav else symbol
        nr = sum((i + 1) * ord(c) for i, c in enumerate(kern))
        if nr % 10 == 0:
            return pd.DataFrame(columns=SPALTEN)
        if luecke and nr % 3 == 0:
            raise RuntimeError("Yahoo nicht erreichbar")
        tage = pd.bdate_range(von, bis)
        w = np.random.default_rng(nr)
        nav = 20.0 * np.exp(np.cumsum(0.0003 + 0.008 * w.standard_normal(len(tage))))
        d = np.empty(len(tage))
        d[0] = -0.08
        stoss = 0.006 * w.standard_normal(len(tage)) - np.where(w.random(len(tage)) < 0.004, 0.06, 0.0)
        for i in range(1, len(tage)):
            d[i] = -0.08 + 0.97 * (d[i - 1] + 0.08) + stoss[i]
        kurs = nav * (1.0 + d) * np.exp(np.cumsum(np.where(np.roll(d, 1) < -0.14, vorteil, 0.0)))
        werte = nav if ist_nav else kurs
        return pd.DataFrame({"Close": werte, "Adj Close": werte, "Volume": 40_000.0}, index=tage)
    return laden


# ---------------------------------------------------------------------------------------------- Start
def main(argv=None, datei: Path | None = None, tresor: Path | None = None, laden=None, cache: Path | None = None) -> int:
    ap = argparse.ArgumentParser(description=f"{STUDIE} (HYPOTHESEN.md)")
    ap.add_argument("--demo", action="store_true", help="künstliche Daten (zeigt nur, dass alles läuft)")
    ap.add_argument("--ausgabe", default=str(ERGEBNISSE))
    a = ap.parse_args(argv)
    ausgabe = Path(a.ausgabe)
    try:
        if a.demo:
            laden = laden or demo_laden(vorteil=0.004)
        elif laden is None:
            laden, cache = yahoo_laden, cache or CACHE
        print("Kurse und Fondswerte laden ...")
        daten, geladen = alle_laden(laden, cache, bekannt=None if a.demo or laden is not yahoo_laden
                                    else bekannt_aus_datencheck())
        vergleich, fonds_je_monat = vergleich_monate(daten)
        positionen, zaehlung = positionen_bilden(daten)
        pruefen(geladen, fonds_je_monat, positionen, mindestens=30 if a.demo else POSITIONEN_MINDESTENS)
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
              "bootstrap": st.BOOTSTRAP, "zaehlung": zaehlung, "geladen": geladen}
    eingefroren = laufzettel.einfrieren(tabellen(positionen, vergleich), None if a.demo else (tresor or ARCHIV))
    zettel = laufzettel.neu(datei, vorsatz="S", **felder, regeln={STUDIE: {"daten": eingefroren}})
    if zettel.nicht_geschrieben and not a.demo:
        print(f"Der Laufzettel ließ sich nicht schreiben ({zettel.nicht_geschrieben[0]}). Ohne ihn lässt sich nicht "
              "festhalten, welcher Lauf zuerst kam. Nichts gerechnet, kein Versuch.")
        return 2
    e = rechnen(positionen, vergleich)
    e.update({"lauf_id": zettel.lauf_id, "kuenstlich": bool(a.demo), "zaehlt": zaehlt, "zaehlung": zaehlung,
              "geladen": geladen, "code_studie": felder["code_studie"],
              "vergleich_fonds": {"min": int(fonds_je_monat.min()), "max": int(fonds_je_monat.max())}})
    name = "fonds_demo" if a.demo else f"fonds_{zettel.lauf_id}"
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
