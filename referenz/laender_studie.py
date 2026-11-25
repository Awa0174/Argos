"""
Studie: Wiederholung der Branchen-Regel auf Laendern
====================================================

Dieselbe Regel wie in referenz/branchen_studie.py, unveraendert, auf 14 Laenderindizes von Kenneth French
(in US-Dollar, ohne USA). Die Frage: Zeigt sich der Vorsprung der Regel auch auf Maerkten, die sie nie
gesehen hat? Regel, Daten, Messfenster, Holdout und die drei moeglichen Urteile stehen in HYPOTHESEN.md
unter "Studie: Wiederholung der Branchen-Regel auf Laendern" und sind dort VOR der ersten Rechnung festgelegt.

Start (im Projektordner):
    python -m referenz.laender_studie --demo     kuenstliche Daten, zeigt nur, dass alles laeuft
    python -m referenz.laender_studie            der Lauf mit echten Daten aus dem Archiv

Es zaehlt der erste vollstaendige Lauf mit echten Daten. Die Daten liegen schon im Archiv (Laender vom
Datencheck, Zins vom Abruf der Branchen-Studie). Alle Monate ab Januar 2016 (Holdout) schneidet das
Programm ab, bevor es etwas prueft oder rechnet. Eine Tuer zum Holdout gibt es in diesem Programm nicht.

Simulation, Kosten, Sharpe und Block-Bootstrap kommen unveraendert aus branchen_studie.py. Die Auswahl
(bestes Drittel, Trendfilter) ist hier fuer eine beliebige Zahl von Maerkten geschrieben. Ein Test zeigt,
dass sie fuer zwoelf Maerkte genau die Anteile der Branchen-Studie liefert.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ORDNER = Path(__file__).resolve().parent
PROJEKT = ORDNER.parent
if str(PROJEKT) not in sys.path:
    sys.path.insert(0, str(PROJEKT))
import laufzettel  # noqa: E402
from referenz import branchen_studie as bs  # noqa: E402
from referenz.branchen_studie import StudienAbbruch, zahl, pwert  # noqa: E402

STUDIE = "Studie: Wiederholung der Branchen-Regel auf Ländern"          # Ueberschrift in HYPOTHESEN.md
ERGEBNISSE = ORDNER / "ergebnisse"
LAUFZETTEL = PROJEKT / laufzettel.DATEI_STUDIEN
LAUFZETTEL_DEMO = PROJEKT / laufzettel.DATEI_STUDIEN_DEMO
ARCHIV = PROJEKT / laufzettel.ARCHIV

# ---- Festgelegt in HYPOTHESEN.md (vor der ersten Rechnung) ---------------------------------------------
QUELLE = "french"
ARCHIV_LAENDER = "laender_f_f_international_countries"     # so legt der Datencheck die Datei ab
ARCHIV_ZINS = "faktoren"                                   # F-F_Research_Data_Factors_CSV.zip, Spalte RF
TABELLE = ("value-weight dollar returns", "not reqd")      # die erste Tabelle jeder Laenderdatei
SPALTE = "Mkt"
LAENDER = {"UK.Dat": "Großbritannien", "Austrlia.Dat": "Australien", "Belgium.Dat": "Belgien",
           "France.Dat": "Frankreich", "Germany.Dat": "Deutschland", "HongKong.Dat": "Hongkong",
           "Italy.Dat": "Italien", "Japan.Dat": "Japan", "Nethrlnd.Dat": "Niederlande", "Norway.Dat": "Norwegen",
           "Singapor.Dat": "Singapur", "Spain.Dat": "Spanien", "Sweden.Dat": "Schweden", "Swtzrlnd.Dat": "Schweiz"}
DATEN_AB = "1975-01"
FENSTER_VON, FENSTER_BIS = "1976-01", "2015-12"            # 480 Monate
HOLDOUT_AB = "2016-01"
KOSTEN_JE_SEITE = bs.KOSTEN_JE_SEITE                       # 0,12 %, wie bei den Branchen
BOOTSTRAP = dict(bs.BOOTSTRAP)                             # 5000 Durchlaeufe, Bloecke von 12 Monaten, Startwert 0
ALPHA = 0.05                                               # eine einzelne, vorab festgelegte Wiederholung
ANTEIL_GRENZE = 0.5
ABSCHNITTE = (("1976 bis 1979", 1976, 1979), ("1980er", 1980, 1989), ("1990er", 1990, 1999),
              ("2000er", 2000, 2009), ("2010 bis 2015", 2010, 2015))
NAMEN = {"kombination": "Kombination (Momentum + Trendfilter)", "halten": "Alle 14 halten",
         "momentum": "Nur Momentum", "trend": "Nur Trendfilter"}
URTEILE = {"bestaetigt": "bestätigt", "offen": "offen", "nicht_bestaetigt": "nicht bestätigt"}

_ZEILE = re.compile(r"^\s*(\d{6})\s+(\S+)")


# ---------------------------------------------------------------------------
# Daten
# ---------------------------------------------------------------------------
def lese_land(text: str, name: str = "") -> pd.Series:
    """Spalte Mkt der ersten Tabelle einer Laenderdatei, in Prozent. Monate ab dem Holdout werden gar nicht erst
    gelesen. Die Tabelle endet an der ersten Zeile, die nicht mit JJJJMM beginnt."""
    zeilen = text.splitlines()
    erste = next((i for i, z in enumerate(zeilen) if _ZEILE.match(z)), None)
    if erste is None:
        raise StudienAbbruch(f"{name}: keine Monatszeilen gefunden.")
    kopf = [z for z in zeilen[:erste] if z.strip()]
    titel = " ".join(" ".join(kopf[:-1]).lower().split())
    if not all(t in titel for t in TABELLE):
        raise StudienAbbruch(f"{name}: Die erste Tabelle ist nicht „Value-Weight Dollar Returns, Not Reqd“.")
    if not kopf or kopf[-1].split()[:1] != [SPALTE]:
        raise StudienAbbruch(f"{name}: Die erste Wertespalte heißt nicht {SPALTE}.")
    grenze = HOLDOUT_AB.replace("-", "")
    monate, werte = [], []
    for z in zeilen[erste:]:
        m = _ZEILE.match(z)
        if not m:
            break
        if m.group(1) >= grenze:
            break
        monate.append(f"{m.group(1)[:4]}-{m.group(1)[4:]}")
        werte.append(float(m.group(2)))
    return pd.Series(werte, index=pd.PeriodIndex(monate, freq="M"), name=name, dtype="float64")


def lese_laender(inhalt: bytes) -> pd.DataFrame:
    """Die 14 festgelegten Laender aus dem Archiv von French, Rohwerte in Prozent, vor dem Holdout abgeschnitten."""
    with zipfile.ZipFile(io.BytesIO(inhalt)) as z:
        vorhanden = {Path(n).name: n for n in z.namelist()}
        fehlen = [d for d in LAENDER if d not in vorhanden]
        if fehlen:
            raise StudienAbbruch(f"Im Archiv fehlen Länderdateien: {', '.join(fehlen)}")
        reihen = {land: lese_land(z.read(vorhanden[datei]).decode("latin-1"), land)
                  for datei, land in LAENDER.items()}
    return pd.DataFrame(reihen)


def vor_dem_holdout(tab):
    return tab.loc[tab.index < pd.Period(HOLDOUT_AB, freq="M")]


def daten_echt(ordner=None) -> tuple[dict[str, pd.DataFrame], dict]:
    """Der neueste Abruf beider Dateien im Archiv, sofort vor 2016 abgeschnitten."""
    archiv, _ = bs._echtdaten()
    roh, herkunft = {}, {}
    for name, schluessel in (("laender", ARCHIV_LAENDER), ("faktoren", ARCHIV_ZINS)):
        eintrag = archiv.stand_bis(QUELLE, schluessel, None, ordner)
        if eintrag is None:
            befehl = "python -m referenz.laender_datencheck" if name == "laender" else \
                "python -m referenz.branchen_studie --abrufen"
            raise StudienAbbruch(f"Im Archiv fehlt die Datei „{schluessel}“. Bitte zuerst:\n    {befehl}")
        inhalt = archiv.lesen(eintrag, ordner)
        try:
            tab = lese_laender(inhalt) if name == "laender" else bs.lese_zip(inhalt, "faktoren")
        except (ValueError, zipfile.BadZipFile) as fehler:
            raise StudienAbbruch(f"Abruf {eintrag['datei']} ist nicht lesbar: {fehler}") from fehler
        roh[name] = vor_dem_holdout(tab)
        herkunft[name] = {x: eintrag[x] for x in ("abruf_utc", "sha256", "datei", "adresse")}
    return roh, herkunft


def daten_kuenstlich(saat: int = 11, vorteil: float = 0.0, bis: str = "2025-12") -> dict[str, pd.DataFrame]:
    """Kuenstliche Monatsrenditen in Prozent in der Form der echten Daten."""
    rng = np.random.default_rng(saat)
    index = pd.period_range(DATEN_AB, bis, freq="M")
    n, k = len(index), len(LAENDER)
    welt = rng.normal(0.9, 4.5, n)
    eigen = rng.normal(0.0, 4.0, (n, k))
    if vorteil:
        eigen = eigen + np.repeat(rng.normal(0.0, vorteil, (-(-n // 18), k)), 18, axis=0)[:n]
    laender = pd.DataFrame(welt[:, None] + eigen, index=index, columns=list(LAENDER.values())).round(2)
    faktoren = pd.DataFrame({"Mkt-RF": welt.round(2), "SMB": 0.0, "HML": 0.0, "RF": np.full(n, 0.35)}, index=index)
    return {"laender": laender, "faktoren": faktoren}


def pruefen(roh: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.Series]:
    """Die Abbruchregeln aus HYPOTHESEN.md. Rueckgabe: (Laenderrenditen, risikofreier Zins) als Dezimalzahlen
    von DATEN_AB bis FENSTER_BIS."""
    b, f = roh["laender"], roh["faktoren"]
    if list(b.columns) != list(LAENDER.values()):
        raise StudienAbbruch(f"Erwartet sind genau die {len(LAENDER)} festgelegten Länder in fester Reihenfolge.")
    if "RF" not in f.columns:
        raise StudienAbbruch("In der Faktoren-Datei fehlt die Spalte RF.")
    soll = pd.period_range(DATEN_AB, FENSTER_BIS, freq="M")
    for name, tab in (("Länder", b), ("Faktoren", f)):
        if tab.index.has_duplicates:
            raise StudienAbbruch(f"{name}: ein Monat steht doppelt in der Datei.")
        fehlen = soll.difference(tab.index)
        if len(fehlen):
            raise StudienAbbruch(f"{name}: {len(fehlen)} Monate fehlen zwischen {DATEN_AB} und {FENSTER_BIS}, "
                                 f"zuerst {fehlen[0]}.")
    b, rf = b.loc[soll], f.loc[soll, "RF"]
    schlecht = (b <= bs.FEHLT) | b.isna()
    if schlecht.any().any():
        land = schlecht.any().idxmax()
        raise StudienAbbruch(f"Länder: Wert als fehlend markiert, zuerst bei {land} im Monat "
                             f"{schlecht[land].idxmax()}.")
    if ((rf <= bs.FEHLT) | rf.isna()).any():
        raise StudienAbbruch("Faktoren: RF ist in mindestens einem Monat als fehlend markiert.")
    return b / 100.0, rf / 100.0


# ---------------------------------------------------------------------------
# Die Regel (wie bei den Branchen, fuer n Maerkte: bestes Drittel abgerundet)
# ---------------------------------------------------------------------------
def zielgewichte(renditen: pd.DataFrame, modus: str = "kombination") -> pd.DataFrame:
    n = renditen.shape[1]
    beste = n // 3
    idx = bs._index_mit_start(renditen)
    mom = (idx.shift(bs.MOM_BIS) / idx.shift(bs.MOM_VON + 1) - 1.0).loc[renditen.index]
    schnitt = idx.rolling(bs.TREND_MONATE).mean().shift(1)
    oben = (idx.shift(1) > schnitt).loc[renditen.index]
    bereit = mom.notna().all(axis=1) & schnitt.loc[renditen.index].notna().all(axis=1)
    if modus == "halten":
        return pd.DataFrame(1.0 / n, index=renditen.index, columns=renditen.columns).where(bereit, np.nan)
    if modus == "trend":
        return (oben.astype(float) / n).where(bereit, np.nan)
    if modus not in ("kombination", "momentum"):
        raise ValueError(f"unbekannter Modus: {modus}")
    werte = mom.to_numpy()
    wahl = np.zeros_like(werte, dtype=bool)
    for i in range(len(werte)):
        if bereit.iloc[i]:
            wahl[i, np.argsort(-werte[i], kind="stable")[:beste]] = True      # Gleichstand: Reihenfolge der Spalten
    g = pd.DataFrame(wahl, index=renditen.index, columns=renditen.columns).astype(float) / beste
    if modus == "kombination":
        g = g * oben.astype(float)
    return g.where(bereit, np.nan)


def zeitabschnitte(a: pd.DataFrame, b: pd.DataFrame, abschnitte=ABSCHNITTE) -> dict:
    """Wie bs.zeitabschnitte, mit den Abschnitten dieser Studie."""
    x, y = a["netto"] - a["rf"], b["netto"] - b["rf"]
    d = x / x.std() - y / y.std()
    gesamt = float(d.sum())
    zeilen = []
    for name, von, bis in abschnitte:
        maske = (d.index.year >= von) & (d.index.year <= bis)
        if not maske.any():
            continue
        summe = float(d[maske].sum())
        zeilen.append({"abschnitt": name, "monate": int(maske.sum()), "summe": summe,
                       "anteil": summe / gesamt if gesamt > 0 else float("nan"),
                       "sharpe_unterschied": bs.sharpe(x[maske].to_numpy()) - bs.sharpe(y[maske].to_numpy())})
    groesster = max(zeilen, key=lambda z: z["summe"])
    erfuellt = gesamt > 0 and groesster["summe"] <= ANTEIL_GRENZE * gesamt
    return {"gesamt": gesamt, "zeilen": zeilen, "groesster": groesster["abschnitt"],
            "groesster_anteil": groesster["anteil"], "erfuellt": bool(erfuellt)}


def urteil(unterschied: float, bedingungen: dict) -> dict:
    """Drei Urteile, vorab festgelegt."""
    if not unterschied > 0:
        art = "nicht_bestaetigt"
    elif all(bedingungen.values()):
        art = "bestaetigt"
    else:
        art = "offen"
    return {"art": art, "bestanden": art == "bestaetigt", "text": URTEILE[art]}


def rechnen(renditen: pd.DataFrame, rf: pd.Series, von: str = FENSTER_VON, bis: str = FENSTER_BIS) -> dict:
    ueber = lambda s: (s["netto"] - s["rf"]).to_numpy()                              # noqa: E731
    sims = {m: bs.simuliere(renditen, rf, zielgewichte(renditen, m), KOSTEN_JE_SEITE, von, bis) for m in NAMEN}
    haupt = bs.vorteil(sims["kombination"], sims["halten"], **BOOTSTRAP)
    doppelt = {m: bs.simuliere(renditen, rf, zielgewichte(renditen, m), 2 * KOSTEN_JE_SEITE, von, bis)
               for m in ("kombination", "halten")}
    diff_doppelt = bs.sharpe(ueber(doppelt["kombination"])) - bs.sharpe(ueber(doppelt["halten"]))
    teile = zeitabschnitte(sims["kombination"], sims["halten"])
    bedingungen = {"1_unterschied_belegt": bool(haupt["unterschied"] > 0 and haupt["p"] < ALPHA),
                   "2_doppelte_kosten": bool(diff_doppelt > 0),
                   "3_kein_abschnitt_ueber_haelfte": teile["erfuellt"]}
    neben = {m: bs.sharpe(ueber(sims[m])) - bs.sharpe(ueber(sims["halten"])) for m in ("momentum", "trend")}
    return {"fenster": {"von": str(sims["halten"].index[0]), "bis": str(sims["halten"].index[-1]),
                        "monate": int(len(sims["halten"]))},
            "haupt": haupt, "doppelte_kosten": float(diff_doppelt), "abschnitte": teile,
            "bedingungen": bedingungen, "urteil": urteil(haupt["unterschied"], bedingungen),
            "kennzahlen": {m: bs.kennzahlen(s) for m, s in sims.items()}, "neben_sharpe_unterschied": neben,
            "kurven": {m: (1.0 + s["netto"]).cumprod() for m, s in sims.items()}}


# ---------------------------------------------------------------------------
# Laufzettel und Bericht
# ---------------------------------------------------------------------------
def code_studie() -> str:
    """Fingerabdruck dieser Datei UND von branchen_studie.py (von dort kommen Simulation und Bootstrap)."""
    h = hashlib.sha256()
    for datei in (Path(__file__), Path(bs.__file__)):
        h.update(datei.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def fruehere_laeufe(datei: Path) -> list[dict]:
    treffer = []
    for kennung, lauf in laufzettel.lese(datei).items():
        s, e = lauf["start"], lauf["ende"]
        if s.get("studie") == STUDIE and not s.get("kuenstlich") and e:
            treffer.append({"kennung": kennung, "start": s, "ende": e})
    return treffer


def bericht_text(e: dict) -> str:
    h, f, b, t = e["haupt"], e["fenster"], e["bedingungen"], e["abschnitte"]
    ja = lambda x: "erfüllt" if x else "NICHT erfüllt"                              # noqa: E731
    z = [f"# {STUDIE}", ""]
    if e.get("kuenstlich"):
        z += ["**KÜNSTLICHE DATEN. Das ist kein Ergebnis, nur ein Probelauf.**", ""]
    z += [f"- Lauf: {e['lauf_id']}", f"- Messfenster: {f['von']} bis {f['bis']}, {f['monate']} Monate",
          f"- Märkte: {len(LAENDER)} Länder, gehalten werden höchstens {len(LAENDER) // 3}",
          f"- Zählt dieser Lauf: {e['zaehlt']}", "",
          "## Urteil", "", f"**{e['urteil']['text']}.**", "",
          "Mögliche Urteile: bestätigt (alle drei Bedingungen erfüllt), offen (Unterschied über null, aber nicht "
          "alle Bedingungen erfüllt), nicht bestätigt (Unterschied null oder negativ).", "",
          "## Hauptzahl", "",
          f"Sharpe-Unterschied nach Kosten: **{zahl(h['unterschied'], 2, True)}** "
          f"(Kombination {zahl(h['sharpe_a'])}, Halten {zahl(h['sharpe_b'])}), p = {pwert(h['p'])}.", "",
          "## Die drei Bedingungen", "",
          f"1. Unterschied größer als null und p unter {zahl(ALPHA)}: **{ja(b['1_unterschied_belegt'])}**",
          f"2. Mit doppelten Kosten bleibt der Unterschied über null "
          f"({zahl(e['doppelte_kosten'], 2, True)}): **{ja(b['2_doppelte_kosten'])}**",
          f"3. Kein Zeitabschnitt liefert mehr als die Hälfte des Vorsprungs (größter: {t['groesster']} mit "
          f"{zahl(t['groesster_anteil'], 0, False, True)}): **{ja(b['3_kein_abschnitt_ueber_haelfte'])}**", "",
          "## Kennzahlen (Nebenzahlen, entscheiden nichts)", "",
          "| | Ertrag pro Jahr | Schwankung | Sharpe | Größter Rückgang | Kosten pro Jahr | In Ländern |",
          "|---|---|---|---|---|---|---|"]
    for m, k in e["kennzahlen"].items():
        z.append(f"| {NAMEN[m]} | {zahl(k['ertrag_jahr'], 2, True, True)} | {zahl(k['schwankung_jahr'], 2, False, True)} "
                 f"| {zahl(k['sharpe'])} | {zahl(k['rueckgang'], 1, False, True)} "
                 f"| {zahl(k['kosten_jahr'], 2, False, True)} | {zahl(k['anteil'], 0, False, True)} |")
    n = e["neben_sharpe_unterschied"]
    z += ["", f"Sharpe-Unterschied gegen Halten: nur Momentum {zahl(n['momentum'], 2, True)}, "
          f"nur Trendfilter {zahl(n['trend'], 2, True)}.", "",
          "## Je Zeitabschnitt", "", "| Abschnitt | Monate | Sharpe-Unterschied | Anteil am Vorsprung |",
          "|---|---|---|---|"]
    z += [f"| {r['abschnitt']} | {r['monate']} | {zahl(r['sharpe_unterschied'], 2, True)} "
          f"| {zahl(r['anteil'], 0, False, True)} |" for r in t["zeilen"]]
    z += ["", "## Woher die Daten kommen", ""]
    for name, hk in (e.get("herkunft") or {}).items():
        z.append(f"- {name}: Abruf {hk['abruf_utc']}, SHA-256 {hk['sha256'][:16]}…, {hk['adresse']}")
    if not e.get("herkunft"):
        z.append("- künstlich erzeugt")
    z += ["", f"Code der Studie: {e['code_studie']}. Datenstand: {e['datenstand']}.",
          "Alle Monate ab Januar 2016 (Holdout) wurden vor der Rechnung abgeschnitten.", ""]
    return "\n".join(z)


def _ablegen(e: dict, ausgabe: Path, name: str, hinweis: str) -> None:
    ausgabe.mkdir(parents=True, exist_ok=True)
    e["datei"] = str(ausgabe / f"{name}.md")
    zahlen = {x: w for x, w in e.items() if x != "kurven"}
    (ausgabe / f"{name}.json").write_text(json.dumps(bs._json(zahlen), ensure_ascii=False, indent=1),
                                          encoding="utf-8")
    alt = bs.NAMEN
    bs.NAMEN = NAMEN                                           # nur fuer die Beschriftung des Charts
    try:
        bs.chart(e["kurven"], ausgabe / f"{name}.png", "Länder-Kombination und Halten nach Kosten", hinweis)
    finally:
        bs.NAMEN = alt
    (ausgabe / f"{name}.md").write_text(bericht_text(e), encoding="utf-8")


def main(argv=None, datei: Path | None = None, ordner=None, tresor: Path | None = None) -> int:
    ap = argparse.ArgumentParser(description=f"{STUDIE} (HYPOTHESEN.md)")
    ap.add_argument("--demo", action="store_true", help="künstliche Daten (zeigt nur, dass alles läuft)")
    ap.add_argument("--ausgabe", default=str(ERGEBNISSE))
    a = ap.parse_args(argv)
    ausgabe = Path(a.ausgabe)
    try:
        if a.demo:
            roh, herkunft = {n: vor_dem_holdout(t) for n, t in daten_kuenstlich(vorteil=1.2).items()}, None
        else:
            roh, herkunft = daten_echt(ordner)
        renditen, rf = pruefen(roh)
    except StudienAbbruch as fehler:
        print(fehler)
        print("Nichts gerechnet, kein Laufzettel, kein Versuch.")
        return 2
    datei = datei or (LAUFZETTEL_DEMO if a.demo else LAUFZETTEL)
    vorher = [] if a.demo else fruehere_laeufe(datei)
    zaehlt = "nein, künstliche Daten" if a.demo else (
        "ja, das ist der erste vollständige Lauf" if not vorher else
        f"nein, entscheidend bleibt der erste Lauf {vorher[0]['kennung']} (dieser ist Lauf Nr. {len(vorher) + 1})")
    felder = {"studie": STUDIE, "lauf_art": "wiederholung", "kuenstlich": bool(a.demo), "holdout_ab": HOLDOUT_AB,
              "datenstand": bs.datenstand(roh), "herkunft": herkunft or {}, "code_studie": code_studie(),
              "kosten": KOSTEN_JE_SEITE, "bootstrap": BOOTSTRAP}
    daten = laufzettel.einfrieren(bs._fuer_zettel(roh), None if a.demo else (tresor or ARCHIV))
    zettel = laufzettel.neu(datei, vorsatz="S", **felder, regeln={STUDIE: {"daten": daten}})
    if zettel.nicht_geschrieben and not a.demo:
        print(f"Der Laufzettel ließ sich nicht schreiben ({zettel.nicht_geschrieben[0]}). Ohne ihn lässt sich nicht "
              "festhalten, welcher Lauf zuerst kam. Nichts gerechnet, kein Versuch.")
        return 2
    e = rechnen(renditen, rf)
    e.update({"lauf_id": zettel.lauf_id, "lauf_art": "wiederholung", "kuenstlich": bool(a.demo),
              "herkunft": herkunft, "zaehlt": zaehlt, "code_studie": felder["code_studie"],
              "datenstand": felder["datenstand"]})
    _ablegen(e, ausgabe, "laender_demo" if a.demo else f"laender_{zettel.lauf_id}",
             ("KÜNSTLICHE DATEN, kein Ergebnis. " if a.demo else f"Lauf {zettel.lauf_id}. ")
             + "Monate ab Januar 2016 (Holdout) abgeschnitten.")
    zettel.schreibe(laufzettel.ENDE, urteil=e["urteil"], haupt=e["haupt"], bedingungen=e["bedingungen"],
                    bericht=e["datei"])
    h = e["haupt"]
    print(f"\n{STUDIE}" + ("  (KÜNSTLICHE DATEN)" if a.demo else ""))
    print(f"Hauptzahl: Sharpe-Unterschied {zahl(h['unterschied'], 2, True)}, p {pwert(h['p'])}")
    for name, wert in e["bedingungen"].items():
        print(f"  Bedingung {name}: {'erfüllt' if wert else 'NICHT erfüllt'}")
    print(f"Urteil: {e['urteil']['text']}")
    print(f"Zählt dieser Lauf: {zaehlt}")
    print(f"Bericht: {e['datei']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
