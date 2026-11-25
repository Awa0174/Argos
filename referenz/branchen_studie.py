"""
Studie: Branchen-Kombination aus Momentum und Trendfilter
=========================================================

Die Hauptfrage nach der Neuausrichtung vom 25.11.2026. Alles, was hier fest ist, steht vorher in
HYPOTHESEN.md unter "## Studie: Branchen-Kombination aus Momentum und Trendfilter".

Die Frage: Bringt eine feste Kombination aus Momentum und Trendfilter ueber zwoelf US-Branchen nach
Kosten mehr Ertrag pro Schwankung, als dieselben zwoelf Branchen zu gleichen Teilen zu halten?

So wird gestartet (im Projektordner, .venv aktiv):

    python -m referenz.branchen_studie --demo       kuenstliche Daten, zeigt nur, dass alles laeuft
    python -m referenz.branchen_studie --abrufen    holt die zwei Dateien von Kenneth French ins Archiv
    python -m referenz.branchen_studie              der Lauf, der zaehlt (Monate ab 2006 bleiben zu)

Die Holdout-Pruefung (--holdout) gibt es nur nach einem bestandenen Lauf, nur einmal und nur mit Awas Ja.

Zeitlogik: Die Entscheidung faellt am Ende von Monat t-1 und gilt fuer Monat t. Sie benutzt nur Renditen
bis einschliesslich t-1. Dafuer gibt es einen eigenen Test (kein Blick in die Zukunft).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ORDNER = Path(__file__).resolve().parent
PROJEKT = ORDNER.parent
sys.path.insert(0, str(PROJEKT))
import laufzettel  # noqa: E402

STUDIE = "Studie: Branchen-Kombination aus Momentum und Trendfilter"     # Ueberschrift in HYPOTHESEN.md
ERGEBNISSE = ORDNER / "ergebnisse"
LAUFZETTEL = PROJEKT / laufzettel.DATEI_STUDIEN
LAUFZETTEL_DEMO = PROJEKT / laufzettel.DATEI_STUDIEN_DEMO
ARCHIV = PROJEKT / laufzettel.ARCHIV
HOLDOUT_DATEI = ERGEBNISSE / "branchen_holdout.json"

# ---- Festgelegt in HYPOTHESEN.md (vor den ersten echten Daten) ----------------------------------------
QUELLE = "french"
BASIS = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
DATEIEN = {"branchen": "12_Industry_Portfolios_CSV.zip", "faktoren": "F-F_Research_Data_Factors_CSV.zip"}
ABSCHNITT = "Average Value Weighted Returns -- Monthly"
BRANCHEN = 12
BESTE = 4                                   # oberes Drittel
MOM_VON, MOM_BIS = 12, 2                    # Momentum ueber die Monate t-12 bis t-2 (elf Monate)
TREND_MONATE = 10                           # Index ueber dem Mittel der zehn Monatsenden t-10 bis t-1
KOSTEN_JE_SEITE = 0.0012                    # 0,12 % des gehandelten Anteils
DATEN_AB = "1926-07"
FENSTER_VON, FENSTER_BIS = "1927-07", "2005-12"       # 942 Monate
HOLDOUT_AB = "2006-01"
BOOTSTRAP = {"durchlaeufe": 5000, "block": 12, "seed": 0}
ALPHA = 0.01
ANTEIL_GRENZE = 0.5                         # kein Zeitabschnitt liefert mehr als die Haelfte des Vorsprungs
ABSCHNITTE = (("1927 bis 1929", 1927, 1929), ("1930er", 1930, 1939), ("1940er", 1940, 1949),
              ("1950er", 1950, 1959), ("1960er", 1960, 1969), ("1970er", 1970, 1979),
              ("1980er", 1980, 1989), ("1990er", 1990, 1999), ("2000 bis 2005", 2000, 2005))
FEHLT = -99.0                               # French markiert fehlende Werte mit -99.99 oder -999
NAMEN = {"kombination": "Kombination (Momentum + Trendfilter)", "halten": "Alle zwölf halten",
         "momentum": "Nur Momentum", "trend": "Nur Trendfilter"}


class StudienAbbruch(Exception):
    """Die Daten passen nicht zu den Regeln der Studie. Gerechnet wird nicht (Text auf Deutsch)."""


# ---------------------------------------------------------------------------
# Daten: abrufen, lesen, pruefen
# ---------------------------------------------------------------------------
def _echtdaten():
    try:
        from echtdaten import archiv, quellen
    except ImportError as fehler:
        raise StudienAbbruch(f"Der Ordner echtdaten/ lässt sich nicht laden: {fehler}") from fehler
    return archiv, quellen


def abrufen(ordner=None, holer=None) -> list[dict]:
    """Beide Dateien holen und im Archiv ablegen (neue Datei je Abruf, Abrufzeit und Pruefsumme im Verzeichnis)."""
    archiv, quellen = _echtdaten()
    fertig = []
    for name, datei in DATEIEN.items():
        adresse = BASIS + datei
        inhalt = quellen.holen(adresse, holer=holer)
        lese_zip(inhalt, name)                                 # lesbar? Sonst lieber jetzt scheitern
        pfad = archiv.ablegen(QUELLE, name, inhalt, "zip", adresse=adresse,
                              hinweis="Kenneth R. French Data Library", ordner=ordner)
        fertig.append({"name": name, "datei": str(pfad), "bytes": len(inhalt)})
    return fertig


def _zip_text(inhalt: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(inhalt)) as z:
        namen = [n for n in z.namelist() if n.lower().endswith((".csv", ".txt"))]
        if len(namen) != 1:
            raise StudienAbbruch(f"Im Archiv von French liegt nicht genau eine Datei: {z.namelist()}")
        return z.read(namen[0]).decode("latin-1").lstrip("\ufeff\xef\xbb\xbf")


_MONAT = re.compile(r"^\s*(\d{6})\s*,")


def lese_tabelle(text: str, abschnitt: str | None) -> pd.DataFrame:
    """Eine Monatstabelle aus einer French-Datei. abschnitt: Ueberschrift, nach der die Tabelle beginnt
    (None = die erste Tabelle der Datei). Gelesen wird ab der Kopfzeile (beginnt mit einem Komma) bis zur
    ersten Zeile, die nicht mit JJJJMM beginnt. Werte in Prozent werden zu Dezimalzahlen."""
    zeilen = text.splitlines()
    start = 0
    if abschnitt is not None:
        gleich = lambda t: " ".join(t.split()).lower()                          # noqa: E731
        treffer = [i for i, z in enumerate(zeilen) if gleich(z) == gleich(abschnitt)]
        if not treffer:
            raise StudienAbbruch(f"Abschnitt „{abschnitt}“ fehlt in der Datei von French.")
        start = treffer[0] + 1
    kopf = next((i for i in range(start, len(zeilen)) if zeilen[i].lstrip().startswith(",")), None)
    if kopf is None:
        raise StudienAbbruch("Kopfzeile der Tabelle nicht gefunden (French-Datei hat ein anderes Format).")
    spalten = [s.strip() for s in zeilen[kopf].split(",")[1:]]
    monate, werte = [], []
    for z in zeilen[kopf + 1:]:
        if not _MONAT.match(z):
            break
        teile = [t.strip() for t in z.split(",")]
        if len(teile) != len(spalten) + 1:
            raise StudienAbbruch(f"Zeile {teile[0]} hat {len(teile) - 1} Werte statt {len(spalten)}.")
        monate.append(teile[0])
        werte.append([float(t) for t in teile[1:]])
    if not monate:
        raise StudienAbbruch("Die Tabelle von French enthält keine Monatszeilen.")
    index = pd.PeriodIndex([f"{m[:4]}-{m[4:]}" for m in monate], freq="M")
    tab = pd.DataFrame(werte, index=index, columns=spalten, dtype="float64")
    return tab


def lese_zip(inhalt: bytes, name: str) -> pd.DataFrame:
    """Rohwerte in Prozent, so wie sie in der Datei stehen (fehlende Werte bleiben als -99.99 sichtbar)."""
    return lese_tabelle(_zip_text(inhalt), ABSCHNITT if name == "branchen" else None)


def vor_dem_holdout(tab: pd.DataFrame) -> pd.DataFrame:
    """Alle Monate ab dem Holdout weg. Das passiert als Erstes, noch vor jeder Pruefung."""
    return tab.loc[tab.index < pd.Period(HOLDOUT_AB, freq="M")]


def daten_echt(ordner=None, holdout: bool = False, zeitpunkt=None) -> tuple[dict[str, pd.DataFrame], dict]:
    """Der neueste Abruf beider Dateien im Archiv. Ohne holdout=True sofort vor 2006 abgeschnitten.
    Rueckgabe: ({'branchen': Tabelle, 'faktoren': Tabelle} in Prozent, Herkunft je Datei)."""
    archiv, _ = _echtdaten()
    roh, herkunft = {}, {}
    for name in DATEIEN:
        eintrag = archiv.stand_bis(QUELLE, name, zeitpunkt, ordner)
        if eintrag is None:
            raise StudienAbbruch("Im Archiv liegt noch kein Abruf von Kenneth French. Bitte zuerst:\n"
                                 "    python -m referenz.branchen_studie --abrufen")
        try:
            tab = lese_zip(archiv.lesen(eintrag, ordner), name)
        except ValueError as fehler:
            raise StudienAbbruch(f"Abruf {eintrag['datei']} ist nicht lesbar: {fehler}") from fehler
        roh[name] = tab if holdout else vor_dem_holdout(tab)
        herkunft[name] = {x: eintrag[x] for x in ("abruf_utc", "sha256", "datei", "adresse")}
    return roh, herkunft


def daten_kuenstlich(saat: int = 7, vorteil: float = 0.0, bis: str = "2026-09") -> dict[str, pd.DataFrame]:
    """Kuenstliche Monatsrenditen in Prozent, gleiche Form wie die Dateien von French. vorteil > 0 legt in
    jede Branche einen eigenen, lang anhaltenden Trend (dann hat Momentum etwas zu finden)."""
    rng = np.random.default_rng(saat)
    index = pd.period_range(DATEN_AB, bis, freq="M")
    n = len(index)
    markt = rng.normal(0.8, 4.5, n)
    spalten = ["NoDur", "Durbl", "Manuf", "Enrgy", "Chems", "BusEq", "Telcm", "Utils", "Shops", "Hlth", "Money",
               "Other"]
    eigen = rng.normal(0.0, 3.0, (n, BRANCHEN))
    if vorteil:
        phase = np.repeat(rng.normal(0.0, vorteil, (math.ceil(n / 18), BRANCHEN)), 18, axis=0)[:n]
        eigen = eigen + phase
    branchen = pd.DataFrame(markt[:, None] + eigen, index=index, columns=spalten).round(2)
    faktoren = pd.DataFrame({"Mkt-RF": markt.round(2), "SMB": 0.0, "HML": 0.0,
                             "RF": np.full(n, 0.30)}, index=index)
    return {"branchen": branchen, "faktoren": faktoren}


def pruefen(roh: dict[str, pd.DataFrame], bis: str = FENSTER_BIS) -> tuple[pd.DataFrame, pd.Series]:
    """Die Abbruchregeln aus HYPOTHESEN.md. Rueckgabe: (Branchenrenditen, risikofreier Zins) als Dezimalzahlen,
    von DATEN_AB bis 'bis', gleiche Monate."""
    b, f = roh["branchen"], roh["faktoren"]
    if b.shape[1] != BRANCHEN:
        raise StudienAbbruch(f"Erwartet sind {BRANCHEN} Branchen, in der Datei stehen {b.shape[1]}.")
    if "RF" not in f.columns:
        raise StudienAbbruch("In der Faktoren-Datei fehlt die Spalte RF.")
    soll = pd.period_range(DATEN_AB, bis, freq="M")
    for name, tab in (("Branchen", b), ("Faktoren", f)):
        if tab.index.has_duplicates:
            raise StudienAbbruch(f"{name}: ein Monat steht doppelt in der Datei.")
        fehlen = soll.difference(tab.index)
        if len(fehlen):
            raise StudienAbbruch(f"{name}: {len(fehlen)} Monate fehlen zwischen {DATEN_AB} und {bis}, "
                                 f"zuerst {fehlen[0]}.")
    b, rf = b.loc[soll], f.loc[soll, "RF"]
    if not b.index.equals(rf.index):
        raise StudienAbbruch("Branchen und Faktoren haben nicht dieselben Monate.")
    schlecht = (b <= FEHLT) | b.isna()
    if schlecht.any().any():
        monat = schlecht.any(axis=1).idxmax()
        raise StudienAbbruch(f"Branchen: Wert als fehlend markiert, zuerst im Monat {monat}.")
    if ((rf <= FEHLT) | rf.isna()).any():
        raise StudienAbbruch("Faktoren: RF ist in mindestens einem Monat als fehlend markiert.")
    return b / 100.0, rf / 100.0


# ---------------------------------------------------------------------------
# Die Regel
# ---------------------------------------------------------------------------
def _index_mit_start(renditen: pd.DataFrame) -> pd.DataFrame:
    """Kursverlauf je Branche am Monatsende, mit dem Startwert 1 im Monat vor dem ersten Monat."""
    verlauf = (1.0 + renditen).cumprod()
    start = pd.DataFrame(1.0, index=pd.PeriodIndex([renditen.index[0] - 1], freq="M"), columns=renditen.columns)
    return pd.concat([start, verlauf])


def zielgewichte(renditen: pd.DataFrame, modus: str = "kombination") -> pd.DataFrame:
    """Zielanteile je Branche fuer jeden Monat t, entschieden am Ende von t-1. Der Rest liegt im risikofreien Zins.
    modus: 'kombination' (beste vier, jede nur im Aufwaertstrend), 'momentum' (beste vier), 'trend' (alle zwoelf
    zu je einem Zwoelftel, jede nur im Aufwaertstrend), 'halten' (alle zwoelf, immer).
    Monate ohne vollstaendige Vorgeschichte haben NaN."""
    idx = _index_mit_start(renditen)
    # Momentum fuer t: Index am Ende von t-2 geteilt durch Index am Ende von t-13 (Monate t-12 bis t-2)
    mom = (idx.shift(MOM_BIS) / idx.shift(MOM_VON + 1) - 1.0).loc[renditen.index]
    # Trend fuer t: Index am Ende von t-1 ueber dem Mittel der Monatsenden t-10 bis t-1
    schnitt = idx.rolling(TREND_MONATE).mean().shift(1)
    oben = (idx.shift(1) > schnitt).loc[renditen.index]
    bereit = mom.notna().all(axis=1) & schnitt.loc[renditen.index].notna().all(axis=1)
    if modus == "halten":
        g = pd.DataFrame(1.0 / BRANCHEN, index=renditen.index, columns=renditen.columns)
        return g.where(bereit, np.nan)
    if modus == "trend":
        g = oben.astype(float) / BRANCHEN
        return g.where(bereit, np.nan)
    if modus not in ("kombination", "momentum"):
        raise ValueError(f"unbekannter Modus: {modus}")
    werte = mom.to_numpy()
    wahl = np.zeros_like(werte, dtype=bool)
    for i in range(len(werte)):
        if bereit.iloc[i]:
            # stabil sortiert: bei Gleichstand gilt die Reihenfolge der Spalten in der Datei
            wahl[i, np.argsort(-werte[i], kind="stable")[:BESTE]] = True
    g = pd.DataFrame(wahl, index=renditen.index, columns=renditen.columns).astype(float) / BESTE
    if modus == "kombination":
        g = g * oben.astype(float)
    return g.where(bereit, np.nan)


def simuliere(renditen: pd.DataFrame, rf: pd.Series, gewichte: pd.DataFrame, satz: float = KOSTEN_JE_SEITE,
              von: str = FENSTER_VON, bis: str = FENSTER_BIS) -> pd.DataFrame:
    """Monat fuer Monat. Zu Monatsbeginn wird auf die Zielanteile gehandelt: je Branche der Unterschied zum Anteil,
    der sich seit dem Vormonat durch die Kurse ergeben hat. Kosten = satz * Summe dieser Unterschiede, sie gehen
    von der Rendite des Monats ab. Vor 'von' ist das Konto ganz im risikofreien Zins (der Kauf zu Beginn zaehlt mit).
    Rueckgabe je Monat: netto, brutto, kosten, anteil (in Branchen), rf."""
    monate = renditen.loc[von:bis].index
    if gewichte.loc[monate].isna().any().any():
        raise StudienAbbruch(f"Für das Messfenster ab {von} fehlt Vorgeschichte für die Entscheidung.")
    r = renditen.loc[monate].to_numpy()
    z = rf.loc[monate].to_numpy()
    w = gewichte.loc[monate].to_numpy()
    aus = np.empty((len(monate), 4))
    drift = np.zeros(r.shape[1])
    for i in range(len(monate)):
        handel = np.abs(w[i] - drift).sum()
        kosten = satz * handel
        anteil = w[i].sum()
        brutto = float(w[i] @ r[i] + (1.0 - anteil) * z[i])
        aus[i] = ((1.0 - kosten) * (1.0 + brutto) - 1.0, brutto, kosten, anteil)
        drift = w[i] * (1.0 + r[i]) / (1.0 + brutto)
    tab = pd.DataFrame(aus, index=monate, columns=["netto", "brutto", "kosten", "anteil"])
    tab["rf"] = z
    return tab


# ---------------------------------------------------------------------------
# Kennzahlen
# ---------------------------------------------------------------------------
def sharpe(ueber: np.ndarray) -> float:
    """Sharpe aus Monatsrenditen ueber dem risikofreien Zins, auf das Jahr gerechnet (Wurzel aus 12)."""
    s = ueber.std()
    return float(ueber.mean() / s * math.sqrt(12)) if s > 0 else 0.0


def groesster_rueckgang(netto: pd.Series) -> float:
    verlauf = (1.0 + netto).cumprod()
    hoch = np.maximum(np.maximum.accumulate(verlauf.to_numpy()), 1.0)
    return float((verlauf.to_numpy() / hoch - 1.0).min())


def kennzahlen(sim: pd.DataFrame) -> dict:
    netto, ueber = sim["netto"], (sim["netto"] - sim["rf"]).to_numpy()
    jahre = len(sim) / 12.0
    return {"ertrag_jahr": float((1.0 + netto).prod() ** (1.0 / jahre) - 1.0),
            "schwankung_jahr": float(netto.std() * math.sqrt(12)),
            "sharpe": sharpe(ueber), "rueckgang": groesster_rueckgang(netto),
            "kosten_jahr": float(sim["kosten"].sum() / jahre), "anteil": float(sim["anteil"].mean())}


def vorteil(a: pd.DataFrame, b: pd.DataFrame, durchlaeufe: int, block: int, seed: int) -> dict:
    """Sharpe-Unterschied a minus b mit gepaartem Block-Bootstrap: dieselben Monate fuer beide, Bloecke von
    'block' aufeinanderfolgenden Monaten mit zufaelligem Start. p = Anteil der Durchlaeufe mit Unterschied <= 0."""
    x = (a["netto"] - a["rf"]).to_numpy()
    y = (b["netto"] - b["rf"]).to_numpy()
    n = len(x)
    echt = sharpe(x) - sharpe(y)
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n - block + 1, size=(durchlaeufe, math.ceil(n / block)))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(durchlaeufe, -1)[:, :n]

    def _sr(v):
        s = v.std(axis=1)
        return np.where(s > 0, v.mean(axis=1) / np.where(s > 0, s, 1.0) * math.sqrt(12), 0.0)
    diffs = _sr(x[idx]) - _sr(y[idx])
    return {"unterschied": float(echt), "p": float((diffs <= 0).mean()), "sharpe_a": sharpe(x), "sharpe_b": sharpe(y)}


def zeitabschnitte(a: pd.DataFrame, b: pd.DataFrame) -> dict:
    """Bedingung 3. d = Ueberrendite von a geteilt durch ihre Schwankung im ganzen Fenster minus dasselbe fuer b.
    Die Summe aller d ist der Vorsprung. Verletzt, wenn die Summe nicht positiv ist oder ein Abschnitt mehr als
    die Haelfte davon liefert."""
    x, y = a["netto"] - a["rf"], b["netto"] - b["rf"]
    d = x / x.std() - y / y.std()
    gesamt = float(d.sum())
    zeilen = []
    for name, von, bis in ABSCHNITTE:
        maske = (d.index.year >= von) & (d.index.year <= bis)
        if not maske.any():
            continue
        summe = float(d[maske].sum())
        zeilen.append({"abschnitt": name, "monate": int(maske.sum()), "summe": summe,
                       "anteil": summe / gesamt if gesamt > 0 else float("nan"),
                       "sharpe_unterschied": sharpe(x[maske].to_numpy()) - sharpe(y[maske].to_numpy())})
    groesster = max(zeilen, key=lambda z: z["summe"])
    erfuellt = gesamt > 0 and groesster["summe"] <= ANTEIL_GRENZE * gesamt
    return {"gesamt": gesamt, "zeilen": zeilen, "groesster": groesster["abschnitt"],
            "groesster_anteil": groesster["anteil"], "erfuellt": bool(erfuellt)}


# ---------------------------------------------------------------------------
# Rechnen und Urteil
# ---------------------------------------------------------------------------
def rechnen(renditen: pd.DataFrame, rf: pd.Series, von: str = FENSTER_VON, bis: str = FENSTER_BIS) -> dict:
    """Stufe 1: Hauptzahl, die drei Bedingungen, Nebenzahlen. Alles im Messfenster von..bis."""
    sims = {m: simuliere(renditen, rf, zielgewichte(renditen, m), KOSTEN_JE_SEITE, von, bis) for m in NAMEN}
    haupt = vorteil(sims["kombination"], sims["halten"], **BOOTSTRAP)
    doppelt = {m: simuliere(renditen, rf, zielgewichte(renditen, m), 2 * KOSTEN_JE_SEITE, von, bis)
               for m in ("kombination", "halten")}
    diff_doppelt = sharpe((doppelt["kombination"]["netto"] - doppelt["kombination"]["rf"]).to_numpy()) - \
        sharpe((doppelt["halten"]["netto"] - doppelt["halten"]["rf"]).to_numpy())
    teile = zeitabschnitte(sims["kombination"], sims["halten"])
    bedingungen = {
        "1_unterschied_belegt": bool(haupt["unterschied"] > 0 and haupt["p"] < ALPHA),
        "2_doppelte_kosten": bool(diff_doppelt > 0),
        "3_kein_abschnitt_ueber_haelfte": teile["erfuellt"],
    }
    bestanden = all(bedingungen.values())
    neben = {m: (sharpe((sims[m]["netto"] - sims[m]["rf"]).to_numpy())
                 - sharpe((sims["halten"]["netto"] - sims["halten"]["rf"]).to_numpy()))
             for m in ("momentum", "trend")}
    return {"fenster": {"von": str(sims["halten"].index[0]), "bis": str(sims["halten"].index[-1]),
                        "monate": int(len(sims["halten"]))},
            "haupt": haupt, "doppelte_kosten": float(diff_doppelt), "abschnitte": teile,
            "bedingungen": bedingungen,
            "urteil": {"bestanden": bestanden,
                       "text": "Stufe 1 bestanden (Holdout noch zu)" if bestanden else "widerlegt"},
            "kennzahlen": {m: kennzahlen(s) for m, s in sims.items()}, "neben_sharpe_unterschied": neben,
            "kurven": {m: (1.0 + s["netto"]).cumprod() for m, s in sims.items()}}


def rechnen_holdout(renditen: pd.DataFrame, rf: pd.Series) -> dict:
    """Die Holdout-Pruefung: dieselbe Fassung ab Januar 2006 bis zum letzten Monat des Abrufs."""
    bis = str(renditen.index[-1])
    sims = {m: simuliere(renditen, rf, zielgewichte(renditen, m), KOSTEN_JE_SEITE, HOLDOUT_AB, bis)
            for m in ("kombination", "halten")}
    x = (sims["kombination"]["netto"] - sims["kombination"]["rf"]).to_numpy()
    y = (sims["halten"]["netto"] - sims["halten"]["rf"]).to_numpy()
    kz = {m: kennzahlen(s) for m, s in sims.items()}
    diff = sharpe(x) - sharpe(y)
    bestanden = bool(diff > 0 and kz["kombination"]["rueckgang"] >= kz["halten"]["rueckgang"])
    return {"fenster": {"von": HOLDOUT_AB, "bis": bis, "monate": int(len(x))},
            "haupt": {"unterschied": float(diff), "sharpe_a": sharpe(x), "sharpe_b": sharpe(y)},
            "kennzahlen": kz, "urteil": {"bestanden": bestanden,
                                         "text": "Holdout bestanden" if bestanden else "widerlegt (Holdout)"},
            "kurven": {m: (1.0 + s["netto"]).cumprod() for m, s in sims.items()}}


# ---------------------------------------------------------------------------
# Laufzettel: welcher Lauf zaehlt
# ---------------------------------------------------------------------------
def code_studie() -> str:
    """Fingerabdruck dieser Datei. Aendert sie sich, ist ein neuer Lauf ein neuer Versuch."""
    return hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]


def datenstand(roh: dict[str, pd.DataFrame]) -> str:
    teile = sorted((n, laufzettel.abdruck(t)) for n, t in roh.items())
    return hashlib.sha256(json.dumps(teile).encode()).hexdigest()[:16]


def fruehere_laeufe(datei: Path, art: str = "stufe1") -> list[dict]:
    """Vollstaendige echte Laeufe dieser Studie, aelteste zuerst."""
    treffer = []
    for kennung, lauf in laufzettel.lese(datei).items():
        s, e = lauf["start"], lauf["ende"]
        if s.get("studie") == STUDIE and not s.get("kuenstlich") and s.get("lauf_art", "stufe1") == art and e:
            treffer.append({"kennung": kennung, "start": s, "ende": e})
    return treffer


# ---------------------------------------------------------------------------
# Bericht
# ---------------------------------------------------------------------------
def zahl(x, stellen: int = 2, vorzeichen: bool = False, prozent: bool = False) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "nicht bestimmbar"
    if prozent:
        x = x * 100
    text = f"{x:+.{stellen}f}" if vorzeichen else f"{x:.{stellen}f}"
    return text.replace(".", ",") + (" %" if prozent else "")


def pwert(p: float) -> str:
    return "unter 0,0002" if p == 0 else zahl(p, 4)


def chart(kurven: dict[str, pd.Series], datei: Path, ueberschrift: str, hinweis: str) -> Path:
    """Oben: was aus 1 wurde (log). Unten: Rueckgang vom letzten Hoch."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    farben = {"kombination": "#2a78d6", "halten": "#6b7280", "momentum": "#eda100", "trend": "#1baf5c"}
    fig, (oben, unten) = plt.subplots(2, 1, figsize=(9.5, 6.2), sharex=True, gridspec_kw={"height_ratios": [3, 1.4]})
    for ax in (oben, unten):
        ax.grid(True, color="#e5e7eb", linewidth=0.6)
        for seite in ("top", "right"):
            ax.spines[seite].set_visible(False)
        ax.tick_params(labelsize=8)
    for name, kurve in kurven.items():
        zeit = kurve.index.to_timestamp(how="end")
        breite = 1.8 if name in ("kombination", "halten") else 0.9
        oben.plot(zeit, kurve.to_numpy(), color=farben[name], linewidth=breite, label=NAMEN[name])
        if name in ("kombination", "halten"):
            werte = kurve.to_numpy()
            hoch = np.maximum(np.maximum.accumulate(werte), 1.0)
            unten.plot(zeit, (werte / hoch - 1.0) * 100, color=farben[name], linewidth=1.2)
    oben.set_yscale("log")
    oben.set_ylabel("Wert von 1 (nach Kosten, log)", fontsize=8)
    unten.set_ylabel("Rückgang in %", fontsize=8)
    oben.legend(fontsize=8, frameon=False, loc="upper left")
    oben.set_title(ueberschrift, fontsize=11, loc="left")
    fig.text(0.01, 0.01, hinweis, fontsize=7, color="#6b7280")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(datei, dpi=140)
    plt.close(fig)
    return datei


def _zeile_kennzahlen(name: str, k: dict) -> str:
    return (f"| {NAMEN[name]} | {zahl(k['ertrag_jahr'], 2, True, True)} | {zahl(k['schwankung_jahr'], 2, False, True)} "
            f"| {zahl(k['sharpe'])} | {zahl(k['rueckgang'], 1, False, True)} | {zahl(k['kosten_jahr'], 2, False, True)} "
            f"| {zahl(k['anteil'], 0, False, True)} |")


def bericht_text(e: dict) -> str:
    h, f = e["haupt"], e["fenster"]
    z = [f"# {STUDIE}", ""]
    if e.get("kuenstlich"):
        z += ["**KÜNSTLICHE DATEN. Das ist kein Ergebnis, nur ein Probelauf.**", ""]
    holdout = e.get("lauf_art") == "holdout"
    z += [f"- Lauf: {e['lauf_id']}" + (" (Holdout-Prüfung)" if holdout else ""),
          f"- Messfenster: {f['von']} bis {f['bis']}, {f['monate']} Monate",
          f"- Zählt dieser Lauf: {e['zaehlt']}", ""]
    z += ["## Urteil", "", f"**{e['urteil']['text']}.**", ""]
    z += ["## Hauptzahl", "",
          f"Sharpe-Unterschied nach Kosten: **{zahl(h['unterschied'], 2, True)}** "
          f"(Kombination {zahl(h['sharpe_a'])}, Halten {zahl(h['sharpe_b'])})"
          + ("" if holdout else f", p = {pwert(h['p'])}") + ".", ""]
    if not holdout:
        b, t = e["bedingungen"], e["abschnitte"]
        ja = lambda x: "erfüllt" if x else "NICHT erfüllt"                      # noqa: E731
        z += ["## Die drei Bedingungen", "",
              f"1. Unterschied größer als null und p unter {zahl(ALPHA)}: **{ja(b['1_unterschied_belegt'])}**",
              f"2. Mit doppelten Kosten bleibt der Unterschied über null "
              f"({zahl(e['doppelte_kosten'], 2, True)}): **{ja(b['2_doppelte_kosten'])}**",
              f"3. Kein Zeitabschnitt liefert mehr als die Hälfte des Vorsprungs (größter: {t['groesster']} mit "
              f"{zahl(t['groesster_anteil'], 0, False, True)}): **{ja(b['3_kein_abschnitt_ueber_haelfte'])}**", ""]
    z += ["## Kennzahlen (Nebenzahlen, entscheiden nichts)", "",
          "| | Ertrag pro Jahr | Schwankung | Sharpe | Größter Rückgang | Kosten pro Jahr | In Branchen |",
          "|---|---|---|---|---|---|---|"]
    z += [_zeile_kennzahlen(m, k) for m, k in e["kennzahlen"].items()]
    z += [""]
    if not holdout:
        n = e["neben_sharpe_unterschied"]
        z += [f"Sharpe-Unterschied gegen Halten: nur Momentum {zahl(n['momentum'], 2, True)}, "
              f"nur Trendfilter {zahl(n['trend'], 2, True)}.", "",
              "## Je Zeitabschnitt", "", "| Abschnitt | Monate | Sharpe-Unterschied | Anteil am Vorsprung |",
              "|---|---|---|---|"]
        z += [f"| {r['abschnitt']} | {r['monate']} | {zahl(r['sharpe_unterschied'], 2, True)} "
              f"| {zahl(r['anteil'], 0, False, True)} |" for r in e["abschnitte"]["zeilen"]]
        z += [""]
    z += ["## Woher die Daten kommen", ""]
    for name, hk in (e.get("herkunft") or {}).items():
        z += [f"- {name}: Abruf {hk['abruf_utc']}, SHA-256 {hk['sha256'][:16]}…, {hk['adresse']}"]
    if not e.get("herkunft"):
        z += ["- künstlich erzeugt"]
    z += ["", f"Code der Studie: {e['code_studie']}. Datenstand: {e['datenstand']}.",
          "" if holdout else "Alle Monate ab Januar 2006 (Holdout) wurden vor der Rechnung abgeschnitten.", ""]
    return "\n".join(z)


def _json(x):
    if isinstance(x, dict):
        return {str(k): _json(w) for k, w in x.items()}
    if isinstance(x, (list, tuple)):
        return [_json(w) for w in x]
    if isinstance(x, (np.floating, float)):
        return None if math.isnan(float(x)) else float(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.bool_,)):
        return bool(x)
    return x


# ---------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------
def _fuer_zettel(roh: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Tabellen mit Datum als Zeilenbeschriftung (Monatsende), so wie der Laufzettel sie einfriert."""
    return {n: t.set_axis(t.index.to_timestamp(how="end").normalize()) for n, t in roh.items()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=f"{STUDIE} (HYPOTHESEN.md)")
    ap.add_argument("--demo", action="store_true", help="künstliche Daten (zeigt nur, dass alles läuft)")
    ap.add_argument("--abrufen", action="store_true", help="die zwei Dateien von Kenneth French ins Archiv holen")
    ap.add_argument("--holdout", action="store_true", help="Holdout-Prüfung ab 2006 (einmal, nur mit Awas Ja)")
    ap.add_argument("--awa-sagt-ja", action="store_true", help="gehört zu --holdout: Awa hat ausdrücklich zugestimmt")
    ap.add_argument("--ausgabe", default=str(ERGEBNISSE))
    a = ap.parse_args(argv)
    if sum((a.demo, a.abrufen, a.holdout)) > 1:
        print("--demo, --abrufen und --holdout gehen nicht zusammen.")
        return 2
    ausgabe = Path(a.ausgabe)
    try:
        if a.abrufen:
            for d in abrufen():
                print(f"abgelegt: {d['name']}  ({d['bytes']} Bytes)  {d['datei']}")
            print("Fertig. Jetzt:  python -m referenz.branchen_studie")
            return 0
        if a.holdout:
            return _holdout(a, ausgabe)
        if a.demo:
            roh, herkunft = {n: vor_dem_holdout(t) for n, t in daten_kuenstlich(vorteil=1.0).items()}, None
        else:
            roh, herkunft = daten_echt()
        renditen, rf = pruefen(roh)
    except StudienAbbruch as fehler:
        print(fehler)
        print("Nichts gerechnet, kein Laufzettel, kein Versuch.")
        return 2
    except RuntimeError as fehler:                             # Netzfehler beim Abruf
        print(f"Abruf gescheitert: {fehler}")
        return 2
    datei = LAUFZETTEL_DEMO if a.demo else LAUFZETTEL
    vorher = [] if a.demo else fruehere_laeufe(datei)
    zaehlt = "nein, künstliche Daten" if a.demo else (
        "ja, das ist der erste vollständige Lauf" if not vorher else
        f"nein, entscheidend bleibt der erste Lauf {vorher[0]['kennung']} (dieser ist Lauf Nr. {len(vorher) + 1})")
    felder = {"studie": STUDIE, "lauf_art": "stufe1", "kuenstlich": bool(a.demo), "holdout_ab": HOLDOUT_AB,
              "datenstand": datenstand(roh), "herkunft": herkunft or {}, "code_studie": code_studie(),
              "kosten": KOSTEN_JE_SEITE, "bootstrap": BOOTSTRAP}
    daten = laufzettel.einfrieren(_fuer_zettel(roh), None if a.demo else ARCHIV)
    zettel = laufzettel.neu(datei, vorsatz="S", **felder, regeln={STUDIE: {"daten": daten}})
    if zettel.nicht_geschrieben and not a.demo:
        print(f"Der Laufzettel ließ sich nicht schreiben ({zettel.nicht_geschrieben[0]}). Ohne ihn lässt sich nicht "
              "festhalten, welcher Lauf zuerst kam. Nichts gerechnet, kein Versuch.")
        return 2
    e = rechnen(renditen, rf)
    e.update({"lauf_id": zettel.lauf_id, "lauf_art": "stufe1", "kuenstlich": bool(a.demo), "herkunft": herkunft,
              "zaehlt": zaehlt, "code_studie": felder["code_studie"], "datenstand": felder["datenstand"]})
    _ablegen(e, ausgabe, "branchen_demo" if a.demo else f"branchen_{zettel.lauf_id}",
             "Branchen-Kombination und Halten nach Kosten",
             ("KÜNSTLICHE DATEN, kein Ergebnis. " if a.demo else f"Lauf {zettel.lauf_id}. ")
             + "Monate ab Januar 2006 (Holdout) abgeschnitten.")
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


def _ablegen(e: dict, ausgabe: Path, name: str, titel: str, hinweis: str) -> None:
    ausgabe.mkdir(parents=True, exist_ok=True)
    e["datei"] = str(ausgabe / f"{name}.md")
    zahlen = {x: w for x, w in e.items() if x != "kurven"}
    (ausgabe / f"{name}.json").write_text(json.dumps(_json(zahlen), ensure_ascii=False, indent=1), encoding="utf-8")
    chart(e["kurven"], ausgabe / f"{name}.png", titel, hinweis)
    (ausgabe / f"{name}.md").write_text(bericht_text(e), encoding="utf-8")


def _holdout(a, ausgabe: Path, datei: Path | None = None, tresor: Path | None = None, ordner=None) -> int:
    """Die einzige Tuer zum Holdout dieser Studie. Vier Riegel: Awas Ja, ein bestandener erster Lauf, derselbe
    Abruf und derselbe Code wie damals, und die Tuer war noch nie offen."""
    datei = datei or LAUFZETTEL
    tresor = tresor or HOLDOUT_DATEI
    if not a.awa_sagt_ja:
        print("Der Holdout öffnet sich nur mit Awas ausdrücklichem Ja:  --holdout --awa-sagt-ja")
        return 2
    if tresor.exists():
        print(f"Der Holdout dieser Studie wurde schon geöffnet ({tresor.name}). Die Tür öffnet sich nur einmal.")
        return 2
    laeufe = fruehere_laeufe(datei)
    if not laeufe:
        print("Es gibt noch keinen vollständigen Lauf von Stufe 1. Der Holdout bleibt zu.")
        return 2
    erster = laeufe[0]
    if not (erster["ende"].get("urteil") or {}).get("bestanden"):
        print(f"Der erste Lauf {erster['kennung']} hat Stufe 1 nicht bestanden. Der Holdout bleibt zu.")
        return 2
    if erster["start"].get("code_studie") != code_studie():
        print("Der Code der Studie hat sich seit dem ersten Lauf geändert. Der Holdout bleibt zu "
              "(die Prüfung gilt nur für genau die Fassung, die Stufe 1 bestanden hat).")
        return 2
    # der Abruf des ersten Laufs: beide Dateien, also bis zur spaeteren der zwei Abrufzeiten
    grenze = max(h["abruf_utc"] for h in (erster["start"].get("herkunft") or {}).values())
    roh, herkunft = daten_echt(ordner, holdout=True, zeitpunkt=grenze)
    if datenstand({n: vor_dem_holdout(t) for n, t in roh.items()}) != erster["start"].get("datenstand"):
        print("Der Abruf im Archiv ist nicht mehr der des ersten Laufs. Der Holdout bleibt zu.")
        return 2
    letzter = str(min(t.index[-1] for t in roh.values()))
    renditen, rf = pruefen(roh, bis=letzter)
    felder = {"studie": STUDIE, "lauf_art": "holdout", "kuenstlich": False, "datenstand": datenstand(roh),
              "herkunft": herkunft, "code_studie": code_studie(), "erster_lauf": erster["kennung"]}
    zettel = laufzettel.neu(datei, vorsatz="S", **felder)
    # Zuerst festhalten, dass die Tuer offen war. Scheitert danach etwas, bleibt sie trotzdem verbraucht.
    tresor.parent.mkdir(parents=True, exist_ok=True)
    with open(tresor, "x", encoding="utf-8") as f:
        json.dump({"geoeffnet_von": zettel.lauf_id, "erster_lauf": erster["kennung"]}, f)
    e = rechnen_holdout(renditen, rf)
    e.update({"lauf_id": zettel.lauf_id, "lauf_art": "holdout", "kuenstlich": False, "herkunft": herkunft,
              "zaehlt": "ja, die einmalige Holdout-Prüfung", "code_studie": felder["code_studie"],
              "datenstand": felder["datenstand"]})
    _ablegen(e, ausgabe, f"branchen_holdout_{zettel.lauf_id}", "Branchen-Kombination im Holdout ab 2006",
             f"Lauf {zettel.lauf_id}. Einmalige Holdout-Prüfung.")
    tresor.write_text(json.dumps(_json({"geoeffnet_von": zettel.lauf_id, "erster_lauf": erster["kennung"],
                                        "urteil": e["urteil"], "haupt": e["haupt"], "fenster": e["fenster"]}),
                                 ensure_ascii=False, indent=1), encoding="utf-8")
    zettel.schreibe(laufzettel.ENDE, urteil=e["urteil"], haupt=e["haupt"], bericht=e["datei"])
    print(f"\n{STUDIE}  (HOLDOUT)")
    print(f"Sharpe-Unterschied {zahl(e['haupt']['unterschied'], 2, True)}, größter Rückgang Kombination "
          f"{zahl(e['kennzahlen']['kombination']['rueckgang'], 1, False, True)}, Halten "
          f"{zahl(e['kennzahlen']['halten']['rueckgang'], 1, False, True)}")
    print(f"Urteil: {e['urteil']['text']}")
    print(f"Bericht: {e['datei']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
