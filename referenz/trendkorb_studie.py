"""
Studie: Trend-Korb gegen gehaltenen Korb
========================================

Was die Studie fragt, wie sie misst und was sie entscheidet, steht in HYPOTHESEN.md unter
"Studie: Trend-Korb gegen gehaltenen Korb". Dort stand es, bevor diese Datei geschrieben war und bevor der
Trend-Korb echte Kurse gesehen hat. Die Werte hier muessen genau dazu passen (das prueft ein Test). Wer hier
etwas aendert, macht einen neuen Versuch.

Start (aus trading_ki, mit aktivierter .venv):
  python -m referenz.trendkorb_studie --demo             Probelauf mit KUENSTLICHEN Kursen (zeigt nur, dass alles
                                                         laeuft)
  python -m referenz.trendkorb_studie                    mit den echten Kursen aus echtdaten/ (Abrufe bis 21.11.2026)
  python -m referenz.trendkorb_studie --kurse-von S...   noch einmal mit den eingefrorenen Kursen eines frueheren Laufs

Ergebnis: referenz/ergebnisse/trendkorb_<Kennung>.md, dazu ein Chart (.png) und die Zahlen (.json). Jeder Lauf mit
echten Kursen hat einen Laufzettel (laufzettel_studien.jsonl, Kennung S...) und friert seine Kurse in kurse_archiv/
ein. Kurse ab dem 05.07.2022 (Holdout) werden gleich nach dem Lesen abgeschnitten, bevor irgendetwas mit ihnen
geschieht. Passen die Kurse nicht zu den Regeln in HYPOTHESEN.md (nicht von Yahoo, Adj Close fehlt, Kurs nicht
groesser als null, zu viele fehlende Handelstage), bricht die Studie ab, BEVOR sie rechnet. Ein solcher Abbruch
ist kein Versuch.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

if __package__ in (None, ""):                       # auch als  python referenz/trendkorb_studie.py  startbar
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import laufzettel  # noqa: E402
import trendkorb as tk  # noqa: E402
import validierung as v  # noqa: E402
from ereignisse import auswertung, bericht, kalender  # noqa: E402

ORDNER = Path(__file__).resolve().parent
PROJEKT = ORDNER.parent
STUDIE = "Studie: Trend-Korb gegen gehaltenen Korb"     # Ueberschrift in HYPOTHESEN.md
ERGEBNISSE = ORDNER / "ergebnisse"
LAUFZETTEL = PROJEKT / laufzettel.DATEI_STUDIEN
LAUFZETTEL_DEMO = PROJEKT / laufzettel.DATEI_STUDIEN_DEMO
ARCHIV = PROJEKT / laufzettel.ARCHIV

# ---- Festgelegt in HYPOTHESEN.md (vor dem ersten Kurs) ------------------------------------------------
MAERKTE = list(tk.MAERKTE)                 # SPY, IWM, EFA, EEM, VNQ, IEF, TLT, LQD, GLD, DBC
PARAMS = dict(tk.STANDARD)                 # {"sma": 200}: die eine Variante der Regel
VORLAUF = tk.VORLAUF                       # 260: gemessen wird ab dem 261. gemeinsamen Kurstag
HOLDOUT_AB = "2022-07-05"
KURSSTAND = "2026-11-21"                   # je Markt der neueste Abruf bis einschliesslich dieses Tages
QUELLE = "yahoo"
PRUEF_VON, PRUEF_BIS = tk.START, "2022-07-04"     # an diesen Tagen muessen Adj Close, Open, Close > 0 sein
KALENDER_BIS = "2022-07-01"                # NYSE-Tage vom 06.02.2006 bis hier ...
MAX_FEHLTAGE = 20                          # ... duerfen hoechstens so viele als gemeinsamer Kurstag fehlen
MISCHUNG = 0.70                            # Anteil des gehaltenen Korbs in der Mischung, Rest Cash
BOOTSTRAP = {"durchlaeufe": 2000, "block": 20, "seed": 0}
ZUFALL = {"durchlaeufe": 300, "seed": 0}
ALPHA = 0.05
MIN_TAGE = 2520                            # unter 10 Jahren Messfenster: kein Urteil
VOLA_GRENZE = 0.25                         # Mischung "nicht aehnlich genug", wenn |Vola Mischung / Vola Trend - 1| > 0,25
TEILZEITEN = (("erster Messtag bis 31.12.2011", None, "2011-12-31"),
              ("01.01.2012 bis 31.12.2016", "2012-01-01", "2016-12-31"),
              ("01.01.2017 bis letzter Messtag", "2017-01-01", None))
ERWARTET = {"von": "2007-02-20", "bis": "2022-07-01", "tage": 3870}     # nur zum Vergleich im Bericht
KOERBE = {"trend": "Trend-Korb", "halten": "Gehaltener Korb", "mischung": "Mischung 70 % Korb, 30 % Cash"}
TAGE = v.TAGE_PRO_JAHR


class StudienAbbruch(Exception):
    """Die Kurse passen nicht zu den Regeln der Studie. Gerechnet wird nicht (Text auf Deutsch)."""


# ---------------------------------------------------------------------------
# Kurse
# ---------------------------------------------------------------------------
def vor_dem_holdout(tab: pd.DataFrame) -> pd.DataFrame:
    """Alle Zeilen ab dem Holdout weg. Das passiert als Erstes mit jeder Kurstabelle, noch vor jeder Pruefung:
    Was im Holdout steht, darf nichts beeinflussen, auch nicht, ob gerechnet wird."""
    tage = pd.DatetimeIndex(pd.to_datetime(tab.index))
    if tage.tz is not None:
        tage = tage.tz_localize(None)
    return tab.loc[np.asarray(tage.normalize() < pd.Timestamp(HOLDOUT_AB))]


def _echtdaten_quellen():
    try:
        from echtdaten import quellen
    except ModuleNotFoundError as fehler:
        if (fehler.name or "").split(".")[0] != "echtdaten":
            raise StudienAbbruch(f"echtdaten/ ist da, braucht aber das Paket {fehler.name!r}. Bitte in der .venv: "
                                 f"python -m pip install {fehler.name}") from fehler
        raise StudienAbbruch("Der Ordner echtdaten/ fehlt, und mit ihm die Kursabrufe bis 21.11.2026, mit denen die "
                             "Studie laut HYPOTHESEN.md rechnet. Ein neuer Abruf hilft nicht, er wird nie genommen. "
                             "Die Studie dort starten, wo diese Abrufe liegen (echtdaten/rohdaten/ auf dem Laptop).") from None
    except ImportError as fehler:
        raise StudienAbbruch(f"echtdaten/ lässt sich nicht laden: {fehler}") from fehler
    return quellen


def kurse_echt(ordner=None) -> tuple[dict[str, pd.DataFrame], dict]:
    """Je Markt der neueste Abruf im Archiv bis einschliesslich KURSSTAND, sofort vor dem Holdout abgeschnitten.
    Rueckgabe: (Rohtabellen je Markt, Herkunft je Markt)."""
    quellen = _echtdaten_quellen()
    roh, herkunft = {}, {}
    for t in MAERKTE:
        try:
            tab, eintrag = quellen.kurse_aus_archiv(t, KURSSTAND, ordner)
        except FileNotFoundError:
            raise StudienAbbruch(
                f"{t}: Im Archiv von echtdaten/ gibt es keinen Abruf bis einschließlich 21.11.2026 ({KURSSTAND}). "
                "Laut HYPOTHESEN.md rechnet die Studie nur mit diesem Kursstand. Ein neuer Abruf hilft deshalb nicht, "
                "er wird nie genommen. Die Abrufe liegen in echtdaten/rohdaten/ auf dem Rechner, der sie geholt hat "
                "(dem Laptop). Dort starten.") from None
        except ValueError as fehler:                   # z. B. Pruefsumme passt nicht: Datei nach dem Abruf veraendert
            raise StudienAbbruch(f"{t}: Der Abruf im Archiv lässt sich nicht lesen: {fehler}") from None
        roh[t] = vor_dem_holdout(tab)
        herkunft[t] = {k: eintrag.get(k) for k in ("abruf_utc", "sha256", "datei", "abdruck", "adresse", "hinweis")}
    return roh, herkunft


def kurse_aus_lauf(kennung: str, datei: Path | None = None, archiv: Path | None = None) -> tuple[dict, dict]:
    """Die eingefrorenen Kurse eines frueheren Laufs dieser Studie (zum Nachrechnen) und ihre damalige Herkunft."""
    datei, archiv = datei or LAUFZETTEL, archiv or ARCHIV
    laeufe = laufzettel.lese(datei)
    if kennung not in laeufe:
        raise StudienAbbruch(f"Den Laufzettel {kennung} gibt es in {Path(datei).name} nicht.")
    start = laeufe[kennung]["start"]
    if start.get("studie") != STUDIE:
        raise StudienAbbruch(f"Der Lauf {kennung} gehört nicht zu dieser Studie ({start.get('studie')}).")
    daten = ((start.get("regeln") or {}).get(STUDIE) or {}).get("daten") or {}
    roh = {}
    for t in MAERKTE:
        if t not in daten:
            raise StudienAbbruch(f"Im Laufzettel {kennung} fehlen die Kurse von {t}.")
        try:
            roh[t] = vor_dem_holdout(laufzettel.auftauen(t, daten[t], archiv))
        except laufzettel.ArchivFehler as fehler:
            raise StudienAbbruch(f"Die Kurse von {t} aus {kennung} sind nicht mehr da: {fehler}") from None
    herkunft = {t: {**(start.get("herkunft") or {}).get(t, {}), "aus_lauf": kennung} for t in MAERKTE}
    return roh, herkunft


def kurse_kuenstlich(saat: int = 11, trend: float = 0.0, bis: str = "2026-11-20") -> dict[str, pd.DataFrame]:
    """Kuenstliche Kurse im Yahoo-Format (unbereinigt plus Adj Close) auf dem NYSE-Kalender, schon vor dem Holdout
    abgeschnitten. trend = 0: Tagesrenditen ohne Gedaechtnis, mit leicht positiver Drift. Dann kann Timing nichts
    bringen, ein richtiges Programm findet keinen belegten Vorteil. trend > 0: Jeder Markt wechselt zwischen langen
    Auf- und Abwaertsphasen (im Mittel etwa ein halbes Jahr), die Drift einer Phase ist +-trend pro Jahr. Dann
    sollte die Trendregel klar besser sein als das Halten."""
    rng = np.random.default_rng(saat)
    start = {"SPY": "1993-01-29", "IWM": "2000-05-26", "EFA": "2001-08-27", "EEM": "2003-04-14",
             "VNQ": "2004-09-29", "IEF": "2002-07-30", "TLT": "2002-07-30", "LQD": "2002-07-30",
             "GLD": "2004-11-18", "DBC": tk.START}
    tage = kalender.handelstage("1993-01-29", bis)
    n = len(tage)
    gemeinsam = rng.normal(0, 0.007, n)                       # Marktbewegung, die alle teilen
    aus = {}
    for i, t in enumerate(MAERKTE):
        vola = 0.006 + 0.001 * i
        r = 0.00025 + 0.6 * gemeinsam * (1 if i < 5 or i > 7 else -0.3) + rng.normal(0, vola, n)
        if trend > 0:
            phase = np.empty(n)
            zustand = 1.0
            for k in range(n):
                if rng.random() < 1 / 126:
                    zustand = -zustand
                phase[k] = zustand
            r = r + phase * trend / TAGE
        close = 50 * np.exp(np.cumsum(np.log1p(r)))
        luecke = rng.normal(0, 0.002, n)
        opn = np.r_[close[0], close[:-1]] * (1 + luecke)
        # Dividenden: Adj Close liegt in der Vergangenheit etwas tiefer (wie bei Yahoo)
        faktor = np.exp(-np.linspace(0.0, 0.02 * n / TAGE, n)[::-1])
        tab = pd.DataFrame({"Open": opn, "High": np.maximum(opn, close) * 1.003, "Low": np.minimum(opn, close) * 0.997,
                            "Close": close / faktor, "Adj Close": close, "Volume": 1_000_000.0,
                            "Dividends": 0.0, "Stock Splits": 0.0}, index=tage)
        tab["Open"] = opn / faktor                                # unbereinigt wie Close
        tab.index.name = "Date"
        aus[t] = vor_dem_holdout(tab.loc[tab.index >= pd.Timestamp(start[t])])
    return aus


def pruefen_und_bereinigen(roh: dict[str, pd.DataFrame], herkunft: dict | None) -> tuple[dict, dict]:
    """Die Pruefungen aus HYPOTHESEN.md, dann bereinigen und angleichen. herkunft=None: kuenstliche Kurse (keine
    Quellenpruefung). Rueckgabe: (bereinigte Kurse Open/Close auf dem gemeinsamen Kalender ab trendkorb.START,
    Kalender-Befund). Passt etwas nicht: StudienAbbruch mit allen Gruenden."""
    fehler, sauber = [], {}
    von, bis = pd.Timestamp(PRUEF_VON), pd.Timestamp(PRUEF_BIS)
    for t in MAERKTE:
        if t not in roh:
            fehler.append(f"{t}: keine Kurse")
            continue
        if herkunft is not None and (herkunft.get(t) or {}).get("adresse") != QUELLE:
            q = (herkunft.get(t) or {}).get("adresse") or "unbekannt"
            fehler.append(f"{t}: Der Abruf stammt nicht von Yahoo (Quelle: {q}). Ohne Yahoo fehlen die Dividenden.")
        tab = roh[t]
        fehlend = [s for s in ("Open", "Close", "Adj Close") if s not in tab.columns]
        if fehlend:
            fehler.append(f"{t}: Spalte {', '.join(fehlend)} fehlt")
            continue
        tage = pd.DatetimeIndex(pd.to_datetime(tab.index))
        if tage.tz is not None:
            tage = tage.tz_localize(None)
        tage = tage.normalize()
        genutzt = tab.loc[np.asarray((tage >= von) & (tage <= bis))]
        for spalte in ("Adj Close", "Open", "Close"):
            werte = pd.to_numeric(genutzt[spalte], errors="coerce")
            schlecht = werte.isna() | (werte <= 0)
            if schlecht.any():
                beispiele = ", ".join(str(pd.Timestamp(d).date()) for d in genutzt.index[np.asarray(schlecht)][:3])
                fehler.append(f"{t}: {spalte} fehlt oder ist nicht größer als null an {int(schlecht.sum())} "
                              f"Tagen (zum Beispiel {beispiele})")
        try:
            sauber[t] = auswertung.bereinigt(tab)
        except ValueError as f:
            fehler.append(f"{t}: {f}")
    if fehler:
        raise StudienAbbruch("Die Kurse passen nicht zu den Regeln der Studie, gerechnet wird nicht:\n  "
                             + "\n  ".join(fehler))
    kurse = tk.angleichen(sauber)
    kurse = {t: k.loc[k.index >= pd.Timestamp(tk.START)] for t, k in kurse.items()}
    tage = kurse[MAERKTE[0]].index
    soll = kalender.handelstage(tk.START, KALENDER_BIS)
    im_bereich = tage[tage <= pd.Timestamp(KALENDER_BIS)]
    fehlen, zu_viel = soll.difference(im_bereich), im_bereich.difference(soll)
    befund = {"nyse_tage": len(soll), "gemeinsame_tage": len(im_bereich), "fehlen": [str(d.date()) for d in fehlen],
              "zu_viel": [str(d.date()) for d in zu_viel]}
    if len(fehlen) > MAX_FEHLTAGE:
        raise StudienAbbruch(f"Zwischen {pd.Timestamp(tk.START).date():%d.%m.%Y} und 01.07.2022 fehlen {len(fehlen)} "
                             f"Handelstage der NYSE als gemeinsamer Kurstag (erlaubt sind {MAX_FEHLTAGE}), zum "
                             f"Beispiel {', '.join(befund['fehlen'][:5])}. Gerechnet wird nicht.")
    return kurse, befund


# ---------------------------------------------------------------------------
# Rechnen
# ---------------------------------------------------------------------------
def sharpe_wie_hauptzahl(r) -> float:
    """Genau die Formel aus validierung.vorteil_gegen: Mittel / Standardabweichung (ddof 0) mal Wurzel aus 252."""
    x = np.asarray(pd.Series(r).dropna(), dtype=float)
    s = x.std()
    return float(x.mean() / s * math.sqrt(TAGE)) if len(x) and s > 0 else 0.0


def _orders_im_fenster(sim: v.Simulation, fenster: pd.DatetimeIndex) -> int:
    if sim.orders_je_tag is not None:
        return int(sim.orders_je_tag.loc[fenster].sum())
    g = sim.gewichte
    wechsel = (g - g.shift(1).fillna(0.0)).abs() > 1e-9          # dieselbe Zaehlung wie in simuliere()
    return int(wechsel.loc[fenster].sum().sum())


def urteil(diff: float, p: float, tage: int) -> dict:
    if tage < MIN_TAGE:
        return {"art": "kein Urteil", "text": f"kein Urteil: nur {tage} Messtage, nötig sind {MIN_TAGE} (10 Jahre)"}
    if not (math.isfinite(diff) and math.isfinite(p)):
        return {"art": "kein Urteil", "text": "kein Urteil: Die Hauptzahl ließ sich nicht rechnen"}
    if diff > 0 and p < ALPHA:
        return {"art": "nicht widerlegt", "text": "nicht widerlegt: Der Trend-Korb hat auf den Entwicklungsdaten einen "
                                                  "belegten Vorteil gegen den gehaltenen Korb"}
    grund = "der Sharpe-Unterschied ist nicht größer als null" if diff <= 0 else \
        "der p-Wert ist 0,05 oder größer"
    return {"art": "widerlegt", "text": f"widerlegt: kein belegter Vorteil gegen den gehaltenen Korb ({grund})"}


def rechnen(kurse: dict[str, pd.DataFrame]) -> dict:
    """Alle Zahlen aus HYPOTHESEN.md. kurse: bereinigt und angeglichen (pruefen_und_bereinigen)."""
    index = kurse[MAERKTE[0]].index
    if len(index) and index.max() >= pd.Timestamp(HOLDOUT_AB):          # Schutz: nichts aus dem Holdout
        raise StudienAbbruch("Kurse ab dem Holdout sind in der Rechnung. Das darf nicht sein.")
    kosten = v.KostenModell()
    gew = {"trend": tk.strategie(kurse, PARAMS), "halten": tk.korb_halten(kurse)}
    gew["mischung"] = gew["halten"] * MISCHUNG
    sims = {k: v.simuliere(kurse, g, kosten, "open") for k, g in gew.items()}
    fenster = index[VORLAUF:]
    if len(fenster) < 2:                       # nach der Kalenderpruefung unmoeglich, aber nie still weiterrechnen
        raise StudienAbbruch(f"Das Messfenster hat nur {len(fenster)} Tage. Gerechnet wird nicht.")
    r = {k: s.renditen.loc[fenster] for k, s in sims.items()}
    haupt = v.vorteil_gegen(r["trend"], r["halten"], **BOOTSTRAP)
    tage = len(fenster)
    aus = {"fenster": {"von": str(fenster[0].date()) if tage else "", "bis": str(fenster[-1].date()) if tage else "",
                       "tage": tage, "erwartet": ERWARTET},
           "haupt": {"sharpe_trend": sharpe_wie_hauptzahl(r["trend"]), "sharpe_halten": sharpe_wie_hauptzahl(r["halten"]),
                     "unterschied": float(haupt.sharpe_jahr), "p": float(haupt.p_wert)}}
    aus["urteil"] = urteil(aus["haupt"]["unterschied"], aus["haupt"]["p"], tage)
    # (a) die drei Koerbe
    koerbe = {}
    for k, s in sims.items():
        kz = v.kennzahlen(r[k])
        koerbe[k] = {"name": KOERBE[k], "sharpe": float(kz["Sharpe"]), "ertrag": float(kz["CAGR"]),
                     "schwankung": float(kz["Vola"]), "rueckgang": float(kz["MaxDD"]),
                     "kosten_jahr": float(s.kosten.loc[fenster].mean() * TAGE) if tage else float("nan"),
                     "orders": _orders_im_fenster(s, fenster)}
    anteil = sims["trend"].gewichte.loc[fenster].sum(axis=1)
    ganz, nichts = anteil >= 1 - 1e-9, anteil <= 1e-9
    koerbe["trend"]["investiert"] = {"mittel": float(anteil.mean()), "ganz": float(ganz.mean()),
                                     "teilweise": float((~ganz & ~nichts).mean()), "gar_nicht": float(nichts.mean())}
    aus["koerbe"] = koerbe
    # (b) Trend-Korb gegen Mischung
    t, m = koerbe["trend"], koerbe["mischung"]
    verhaeltnis = m["schwankung"] / t["schwankung"] if t["schwankung"] > 0 else float("nan")
    aus["mischung"] = {"sharpe": t["sharpe"] - m["sharpe"], "ertrag": t["ertrag"] - m["ertrag"],
                       "rueckgang": t["rueckgang"] - m["rueckgang"], "vola_verhaeltnis": verhaeltnis,
                       "aehnlich": bool(math.isfinite(verhaeltnis) and abs(verhaeltnis - 1) <= VOLA_GRENZE)}
    # (c) Zufalls-Timing auf den Tagen des Messfensters
    z = v.zufallstest(v.daten_zwischen(kurse, fenster[0], fenster[-1]), gew["trend"].loc[fenster], kosten, **ZUFALL)
    aus["zufall"] = {"sharpe": float(z.sharpe_jahr), "p": float(z.p_wert), "text": z.beschreibung}
    # (d) doppelte Kosten fuer beide Koerbe
    doppelt = {k: v.simuliere(kurse, gew[k], kosten.mal(2), "open").renditen.loc[fenster] for k in ("trend", "halten")}
    aus["doppelt"] = {"sharpe_trend": sharpe_wie_hauptzahl(doppelt["trend"]),
                      "sharpe_halten": sharpe_wie_hauptzahl(doppelt["halten"])}
    aus["doppelt"]["unterschied"] = aus["doppelt"]["sharpe_trend"] - aus["doppelt"]["sharpe_halten"]
    # (e) drei Teilzeiten aus denselben Tagesrenditen
    teile = []
    for name, von, bis in TEILZEITEN:
        a, b = r["trend"].loc[von:bis], r["halten"].loc[von:bis]
        teile.append({"name": name, "tage": len(a), "sharpe_trend": sharpe_wie_hauptzahl(a),
                      "sharpe_halten": sharpe_wie_hauptzahl(b),
                      "unterschied": sharpe_wie_hauptzahl(a) - sharpe_wie_hauptzahl(b)})
    aus["teilzeiten"] = teile
    aus["kurven"] = {k: (1 + r[k]).cumprod() for k in r}
    return aus


# ---------------------------------------------------------------------------
# Versuche
# ---------------------------------------------------------------------------
CODE_DATEIEN = ("trendkorb.py", "validierung.py", "ereignisse/auswertung.py", "ereignisse/kalender.py")


def code_studie() -> str:
    """Fingerabdruck des Codes, der die Zahlen oder einen Abbruch bestimmt: referenz/ und CODE_DATEIEN (die Regel,
    die Simulation, das Bereinigen der Kurse und der Boersenkalender). Aendert sich eine davon, ist das ein neuer
    Versuch."""
    teile = sorted((k, w) for k, w in laufzettel.code_abdruck().items()
                   if k.startswith("referenz/") or k in CODE_DATEIEN)
    return hashlib.sha256(json.dumps(teile).encode()).hexdigest()[:16]


def kursstand(roh: dict[str, pd.DataFrame]) -> str:
    """Fingerabdruck der Kurse, mit denen gerechnet wird (schon vor dem Holdout abgeschnitten)."""
    teile = sorted((t, laufzettel.abdruck(tab)) for t, tab in roh.items())
    return hashlib.sha256(json.dumps(teile).encode()).hexdigest()[:16]


def kosten_werte() -> list:
    k = v.KostenModell()
    return [k.satz(), k.gebuehr_fix, k.konto]


_FASSUNG = (("kursstand", "Kursstand"), ("code_studie", "Code der Studie (referenz/, " + ", ".join(CODE_DATEIEN) + ")"),
            ("kosten", "Kosten"), ("mischung", "Mischung"))


def _fassung(start: dict) -> tuple:
    return tuple(json.dumps(start.get(f), sort_keys=True) for f, _ in _FASSUNG)


def _zahlen_lesen(datei: Path) -> dict | None:
    """Die Zahlen (.json) eines Laufs, wenn sie ein Urteil und die Hauptzahl enthalten. Sonst None."""
    try:
        z = json.loads(Path(datei).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not (isinstance(z, dict) and isinstance(z.get("urteil"), dict) and z["urteil"].get("text")
            and isinstance(z.get("haupt"), dict)):
        return None
    return z


def _ordner(wert: str) -> Path:
    """Ausgabeordner aus dem Laufzettel: relativ gespeichert heisst relativ zum Projektordner (der umziehen darf)."""
    pfad = Path(wert)
    return pfad if pfad.is_absolute() else PROJEKT / pfad


def ergebnis_von(kennung: str, lauf: dict) -> dict | None:
    """Urteil und Hauptzahl eines frueheren Laufs: aus seinem Ergebnis-Eintrag im Laufzettel, sonst aus seinen
    Zahlen (trendkorb_<Kennung>.json im Ausgabeordner aus dem Laufzettel oder in referenz/ergebnisse/). Die Zahlen
    entstehen vor dem Bericht: Wer ein Ergebnis sehen konnte, hat auch die Zahlen. Fehlt beides, war der Lauf nicht
    vollstaendig: None."""
    if lauf.get("ende") is not None:
        return {"urteil": (lauf["ende"].get("urteil") or {}).get("text"), "haupt": lauf["ende"].get("haupt"),
                "quelle": "Laufzettel"}
    orte = [_ordner(lauf["start"]["ausgabe"])] if lauf["start"].get("ausgabe") else []
    for ordner in orte + [ERGEBNISSE]:
        z = _zahlen_lesen(ordner / f"trendkorb_{kennung}.json")
        if z is not None:
            return {"urteil": z["urteil"]["text"], "haupt": z["haupt"], "quelle": f"trendkorb_{kennung}.json"}
    return None


def ergebnisse_ohne_zettel(frueher: dict, ordner: list[Path]) -> dict[str, dict]:
    """Zahlen echter, nicht nachgerechneter Laeufe dieser Studie, die in den Ordnern liegen, aber nicht im Laufzettel
    stehen. So geht es, wenn laufzettel_studien.jsonl verloren ging, der Bericht aber noch da ist (er liegt im Repo).
    Auch sie koennen der erste vollstaendige Lauf sein."""
    aus = {}
    for o in ordner:
        for datei in sorted(Path(o).glob("trendkorb_S*.json")):
            z = _zahlen_lesen(datei)
            if z is None or z.get("studie_name", STUDIE) != STUDIE:
                continue
            k = str(z.get("lauf_id") or datei.stem[len("trendkorb_"):])
            if k in frueher or k in aus or z.get("kuenstlich") is not False or z.get("kurse_von"):
                continue
            aus[k] = {"urteil": z["urteil"]["text"], "haupt": z["haupt"], "quelle": datei.name,
                      "fassung": z.get("fassung") if isinstance(z.get("fassung"), dict) else None}
    return aus


def _zeitfolge(kennung: str) -> str:
    """Kennungen beginnen mit der Startzeit (S, JJMMTT-hhmmss, UTC): so lassen sie sich der Zeit nach ordnen."""
    return kennung[:14]


def versuche(frueher: dict, jetzt: dict, bezug: str | None = None, ohne_zettel: dict | None = None) -> dict:
    """Der wievielte Versuch ist dieser Lauf, was hat sich geaendert, und welcher Lauf entscheidet?
    frueher: laufzettel.lese(...) VOR diesem Lauf. jetzt: die Felder dieses Laufs (wie im Laufzettel).
    ohne_zettel: ergebnisse_ohne_zettel(...), Ergebnisse echter Laeufe, die im Laufzettel fehlen.
    Ein Versuch ist eine Fassung aus Kursstand, Code, Kosten und Mischung. Gezaehlt wird jeder begonnene Lauf.
    Entscheidend ist laut HYPOTHESEN.md der erste vollstaendige Lauf mit echten Kursen (nicht nachgerechnet).
    Vollstaendig heisst: Sein Ergebnis steht im Laufzettel oder in seinen Zahlen (ergebnis_von)."""
    begonnen = [(k, lauf) for k, lauf in frueher.items() if lauf["start"].get("studie") == STUDIE]
    ohne_zettel = ohne_zettel or {}
    # alle frueheren Laeufe der Zeit nach: (Kennung, Fassung oder None, Lauf im Laufzettel oder None)
    alle = sorted([(k, lauf["start"], lauf) for k, lauf in begonnen]
                  + [(k, e.get("fassung"), None) for k, e in ohne_zettel.items()], key=lambda x: _zeitfolge(x[0]))
    fassungen = []
    for _, fassung, _ in alle:
        if fassung is not None and _fassung(fassung) not in fassungen:
            fassungen.append(_fassung(fassung))
    if _fassung(jetzt) not in fassungen:
        fassungen.append(_fassung(jetzt))
    aus = {"versuche": len(fassungen), "fassung_nr": fassungen.index(_fassung(jetzt)) + 1, "vorher": None,
           "aenderungen": [], "entscheidend": None, "unvollstaendig": [], "ohne_zettel": sorted(ohne_zettel),
           "fassung_unbekannt": [k for k, fassung, _ in alle if fassung is None]}
    fertig = []
    for nr, (k, lauf) in enumerate(begonnen):
        s = lauf["start"]
        if s.get("kuenstlich") or s.get("kurse_von"):
            continue
        e = ergebnis_von(k, lauf)
        if e is None:
            aus["unvollstaendig"].append(k)
        else:
            fertig.append((_zeitfolge(k), nr, k, e))
    for nr, (k, e) in enumerate(sorted(ohne_zettel.items())):
        fertig.append((_zeitfolge(k), len(begonnen) + nr, k, {x: e[x] for x in ("urteil", "haupt", "quelle")}))
    if fertig:
        _, _, k, e = min(fertig)
        aus["entscheidend"] = {"lauf": k, **e}
    if bezug:
        lauf = dict(begonnen).get(bezug)
        vergleich = (bezug, lauf["start"], lauf) if lauf is not None else None
    else:
        vergleich = alle[-1] if alle else None
    if vergleich is None:
        return aus
    k, fassung, lauf = vergleich
    aus["vorher"] = k
    frueheres = ergebnis_von(k, lauf) if lauf is not None else ohne_zettel[k]
    aus["vorher_haupt"] = (frueheres or {}).get("haupt")
    if fassung is None:
        aus["aenderungen"].append("Fassung dieses Laufs unbekannt (seine Zahlen nennen sie nicht)")
        return aus
    for feld, text in _FASSUNG:
        if json.dumps(fassung.get(feld), sort_keys=True) != json.dumps(jetzt.get(feld), sort_keys=True):
            aus["aenderungen"].append(f"{text} geändert")
    return aus


# ---------------------------------------------------------------------------
# Bericht
# ---------------------------------------------------------------------------
def zahl(x, stellen: int = 2, vorzeichen: bool = False) -> str:
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "-"
    return f"{x:{'+' if vorzeichen else ''}.{stellen}f}".replace(".", ",")


def chart(kurven: dict[str, pd.Series], datei: Path, ueberschrift: str, hinweis: str) -> Path:
    """Oben: was aus 1 Euro wurde (log), unten: Rueckgang vom letzten Hoch. Drei Koerbe in fester Farbe."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.ticker
    fig, (oben, unten) = plt.subplots(2, 1, figsize=(9.5, 6.2), sharex=True, gridspec_kw={"height_ratios": [3, 1.4]})
    fig.patch.set_facecolor(bericht.FLAECHE)
    for ax in (oben, unten):
        ax.set_facecolor(bericht.FLAECHE)
        ax.grid(True, color=bericht.RASTER, linewidth=0.6)
        for seite in ("top", "right"):
            ax.spines[seite].set_visible(False)
        for seite in ("left", "bottom"):
            ax.spines[seite].set_color(bericht.RASTER)
        ax.tick_params(colors=bericht.TEXT_LEISE, labelsize=8)
    enden = []
    for nr, (k, kurve) in enumerate(kurven.items()):
        farbe = bericht.FARBEN[nr % len(bericht.FARBEN)]
        oben.plot(kurve.index, kurve.values, color=farbe, linewidth=2.0, label=KOERBE[k])
        unten.plot(kurve.index, (kurve / kurve.cummax() - 1).values, color=farbe, linewidth=1.4)
        enden.append((float(kurve.iloc[-1]), KOERBE[k], farbe))
    oben.set_yscale("log")
    oben.yaxis.set_major_locator(matplotlib.ticker.FixedLocator([0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4, 6, 8, 12, 16]))
    oben.yaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    oben.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda y, _: zahl(y).rstrip("0").rstrip(",")))
    oben.set_ylabel("aus 1 wurde (log)", color=bericht.TEXT_LEISE, fontsize=8)
    unten.set_ylabel("Rückgang vom Hoch", color=bericht.TEXT_LEISE, fontsize=8)
    unten.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    if kurven:
        letzter = next(iter(kurven.values())).index[-1]
        for wert, name, farbe in enden:
            oben.annotate(f"{name}: {zahl(wert)}", (letzter, wert), xytext=(4, 0), textcoords="offset points",
                          fontsize=7, color=bericht.TEXT, va="center")
    oben.legend(loc="upper left", frameon=False, fontsize=8)
    fig.suptitle(ueberschrift, x=0.01, ha="left", fontsize=11, color=bericht.TEXT)
    fig.text(0.01, 0.005, hinweis, fontsize=7, color=bericht.TEXT_LEISE)
    fig.tight_layout(rect=(0, 0.03, 0.9, 0.95))
    datei = Path(datei)
    datei.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(datei, dpi=110, facecolor=bericht.FLAECHE)
    plt.close(fig)
    return datei


def bericht_text(e: dict) -> str:
    h, f, k = e["haupt"], e["fenster"], e["koerbe"]
    z = []
    z.append(f"# {STUDIE}\n")
    if e["kuenstlich"]:
        z.append("**KÜNSTLICHE KURSE. Dieser Bericht zeigt nur, dass das Programm läuft. Er ist kein "
                 "Ergebnis.**\n")
    z.append(f"- Lauf: {e['lauf_id']}" + (f", nachgerechnet mit den Kursen von {e['kurse_von']}" if e.get("kurse_von")
                                         else ""))
    z.append(f"- Holdout: Kurse ab dem 05.07.2022 sind vor dem Rechnen abgeschnitten. Nichts in diesem Bericht "
             f"stammt aus der Zeit danach.")
    z.append(f"- Messfenster: {f['von']} bis {f['bis']}, {f['tage']} Messtage (erwartet: {ERWARTET['von']} bis "
             f"{ERWARTET['bis']}, {ERWARTET['tage']} Messtage)." + ("" if (f["von"], f["bis"], f["tage"]) ==
                                                                   (ERWARTET["von"], ERWARTET["bis"], ERWARTET["tage"])
                                                                   else " **Weicht ab.**"))
    z.append(f"- Was entscheidet, stand vorher in HYPOTHESEN.md unter „{STUDIE}“.\n")
    for hw in e.get("hinweise") or []:
        z.append(f"- **Hinweis: {hw}**")
    z.append("## Ergebnis\n")
    z.append(f"**{e['urteil']['text'][0].upper() + e['urteil']['text'][1:]}.**\n")
    z.append(f"- Hauptzahl: Sharpe-Unterschied Trend-Korb minus gehaltener Korb nach Kosten: "
             f"**{zahl(h['unterschied'], vorzeichen=True)}** (Trend-Korb {zahl(h['sharpe_trend'])}, gehaltener Korb "
             f"{zahl(h['sharpe_halten'])}).")
    z.append(f"- p-Wert: **{bericht.pwert(h['p'])}** (gepaarter Block-Bootstrap, 2000 Durchläufe, Blöcke von "
             f"20 Tagen, Anteil der Unterschiede, die 0 oder kleiner sind). Grenze: 0,05.")
    z.append("- Zur Einordnung: Der Test ist schwach. Bei rund 15 Jahren liegt die Unsicherheit des "
             "Sharpe-Unterschieds bei etwa 0,2. Ein Nein heißt „kein belegter Vorteil“, nicht "
             "„kein Vorteil“.")
    v_ = e["versuch"]
    if e["kuenstlich"]:
        z.append("- Entscheidend: nichts, es sind künstliche Kurse.\n")
    elif v_.get("entscheidend"):
        ent = v_["entscheidend"]
        z.append(f"- Entscheidend bleibt der erste vollständige Lauf {ent['lauf']} ({ent.get('urteil')}). Dieser "
                 "Lauf entscheidet nichts.\n")
    elif e.get("kurse_von"):
        z.append("- Dieser Lauf rechnet nur nach und entscheidet nichts.\n")
    else:
        z.append("- Dies ist der erste vollständige Lauf mit echten Kursen. Er entscheidet.\n")
    if e.get("nachgerechnet"):
        z.append(f"Nachgerechnet gegen {e['kurse_von']}: **{e['nachgerechnet']}**\n")
    z.append("## Die drei Körbe im Messfenster (Nebenzahl a)\n")
    zeilen = [{"korb": k[x]["name"], "sharpe": zahl(k[x]["sharpe"]), "ertrag": bericht.pz(k[x]["ertrag"]),
               "schwankung": bericht.pz(k[x]["schwankung"], vorzeichen=False), "rueckgang": bericht.pz(k[x]["rueckgang"]),
               "kosten": bericht.pz(k[x]["kosten_jahr"], 3, vorzeichen=False), "orders": k[x]["orders"]}
              for x in ("trend", "halten", "mischung")]
    z.append(bericht.tabelle_md(zeilen, [("korb", "Korb"), ("sharpe", "Sharpe"), ("ertrag", "Ertrag pro Jahr"),
                                         ("schwankung", "Schwankung pro Jahr"), ("rueckgang", "größter Rückgang"),
                                         ("kosten", "Kosten pro Jahr"), ("orders", "Orders")]))
    inv = k["trend"]["investiert"]
    z.append(f"\nDer Trend-Korb war im Mittel zu {bericht.pz(inv['mittel'], 1, False)} investiert: an "
             f"{bericht.pz(inv['ganz'], 1, False)} der Tage ganz, an {bericht.pz(inv['teilweise'], 1, False)} teilweise "
             f"und an {bericht.pz(inv['gar_nicht'], 1, False)} gar nicht. Kosten und Orders zählen nur die Tage "
             "des Messfensters. Cash bringt 0 % Zins.\n")
    m = e["mischung"]
    z.append("## Trend-Korb gegen Mischung (Nebenzahl b, entscheidet nichts)\n")
    z.append(f"- Unterschied Trend-Korb minus Mischung: Sharpe {zahl(m['sharpe'], vorzeichen=True)}, Ertrag pro Jahr "
             f"{bericht.pz(m['ertrag'])}, größter Rückgang {bericht.pz(m['rueckgang'])} "
             "(positiv heißt: Der Trend-Korb verlor weniger).")
    z.append(f"- Schwankung der Mischung geteilt durch die des Trend-Korbs: {zahl(m['vola_verhaeltnis'])}. "
             + ("Die Mischung schwankt ähnlich genug (höchstens 25 % mehr oder weniger)." if m["aehnlich"]
                else "**Die Mischung schwankt nicht ähnlich genug** (mehr als 25 % mehr oder weniger)."))
    z.append("- Einen eigenen p-Wert gibt es hier nicht. Weil Cash keinen Zins bringt, ist der Sharpe der Mischung "
             "fast derselbe wie der des gehaltenen Korbs.\n")
    zf = e["zufall"]
    z.append("## Zufalls-Timing (Nebenzahl c, entscheidet nichts)\n")
    z.append(f"- {zf['text']} (300 Durchläufe). p-Wert {bericht.pwert(zf['p'])}. Die Simulation beginnt dabei am "
             f"ersten Messtag neu, ihr Sharpe ({zahl(zf['sharpe'])}) ist deshalb nicht genau der der Hauptzahl.\n")
    d = e["doppelt"]
    z.append("## Doppelte Kosten (Nebenzahl d, entscheidet nichts)\n")
    z.append(f"- Sharpe-Unterschied mit doppelten Kosten für beide Körbe: {zahl(d['unterschied'], vorzeichen=True)} "
             f"(Trend-Korb {zahl(d['sharpe_trend'])}, gehaltener Korb {zahl(d['sharpe_halten'])}).\n")
    z.append("## Teilzeiten (Nebenzahl e, entscheidet nichts)\n")
    z.append(bericht.tabelle_md([{"zeit": t["name"], "tage": t["tage"], "trend": zahl(t["sharpe_trend"]),
                                  "halten": zahl(t["sharpe_halten"]), "diff": zahl(t["unterschied"], vorzeichen=True)}
                                 for t in e["teilzeiten"]],
                                [("zeit", "Zeit"), ("tage", "Messtage"), ("trend", "Sharpe Trend-Korb"),
                                 ("halten", "Sharpe gehalten"), ("diff", "Unterschied")]))
    z.append("\n## Kurse\n")
    zeilen = []
    for t in MAERKTE:
        s, hk = e["stand"].get(t, {}), (e.get("herkunft") or {}).get(t, {})
        zeilen.append({"markt": t, "quelle": hk.get("adresse") or ("künstlich" if e["kuenstlich"] else "-"),
                       "abruf": str(hk.get("abruf_utc") or "-")[:16].replace("T", " "),
                       "sha": str(hk.get("sha256") or "-")[:16], "von": s.get("von", ""), "bis": s.get("bis", ""),
                       "zeilen": s.get("zeilen", "")})
    z.append(bericht.tabelle_md(zeilen, [("markt", "Markt"), ("quelle", "Quelle"), ("abruf", "Abruf (UTC)"),
                                         ("sha", "Prüfsumme"), ("von", "von"), ("bis", "bis (vor dem Holdout)"),
                                         ("zeilen", "Zeilen")]))
    kb = e["kalender"]
    z.append(f"\nGemeinsamer Kalender vom 06.02.2006 bis 01.07.2022: {kb['gemeinsame_tage']} Kurstage, die NYSE hatte "
             f"{kb['nyse_tage']} Handelstage. Es fehlen {len(kb['fehlen'])} (erlaubt: {MAX_FEHLTAGE})"
             + (f", zum Beispiel {', '.join(kb['fehlen'][:5])}" if kb["fehlen"] else "")
             + f". Kurstage an Tagen ohne Handel: {len(kb['zu_viel'])}.\n")
    z.append("## Versuch\n")
    z.append(f"- Fassung {v_['fassung_nr']} von {v_['versuche']} (eine Fassung = Kursstand, Code, Kosten, Mischung).")
    if v_.get("ohne_zettel"):
        z.append(f"- Ergebnisse früherer Läufe, die im Laufzettel fehlen (zählen bei der Frage, welcher Lauf "
                 f"entscheidet): {', '.join(v_['ohne_zettel'])}.")
    if v_.get("fassung_unbekannt"):
        z.append(f"- Fassung unbekannt (zählt nicht mit): {', '.join(v_['fassung_unbekannt'])}.")
    if v_.get("unvollstaendig"):
        z.append(f"- Ohne Ergebnis abgebrochen (zählen als Versuch, entscheiden nichts): "
                 f"{', '.join(v_['unvollstaendig'])}.")
    if v_.get("vorher"):
        z.append(f"- Verglichen mit dem Lauf {v_['vorher']}: "
                 + ("; ".join(v_["aenderungen"]) if v_["aenderungen"] else "nichts geändert") + ".")
    z.append("")
    z.append("## Grenzen\n")
    z.append("- Cash bringt 0 % Zins. In Jahren mit spürbarem Zins ist der Trend-Korb dadurch leicht benachteiligt.")
    z.append("- Die Rechnung setzt alle drei Körbe jeden Tag ohne Kosten auf ihre festen Anteile zurück.")
    z.append("- Die zehn Fonds wurden 2026 unter Fonds gewählt, die es bis heute gibt. Das bevorzugt eher das Halten.")
    z.append("- Dieses Urteil ersetzt nicht die fünf Prüfungen in `regeln_pruefen.py`. Diese Studie öffnet "
             "den Holdout nie.\n")
    if e.get("chart"):
        z.append(f"![Verlauf der drei Körbe]({Path(e['chart']).name})\n")
    return "\n".join(z)


def _json(x):
    if isinstance(x, dict):
        return {str(k): _json(w) for k, w in x.items()}
    if isinstance(x, (list, tuple)):
        return [_json(w) for w in x]
    if isinstance(x, pd.Series):
        return None
    if isinstance(x, (np.floating, float)):
        return None if not math.isfinite(float(x)) else float(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, np.bool_):
        return bool(x)
    return x


def _stand(roh: dict) -> dict:
    return {t: {"zeilen": len(tab), "von": str(pd.Timestamp(tab.index.min()).date()) if len(tab) else "",
                "bis": str(pd.Timestamp(tab.index.max()).date()) if len(tab) else "", "abdruck": laufzettel.abdruck(tab)}
            for t, tab in roh.items()}


def _ablage_hinweise(zettel, daten: dict, demo: bool) -> list[str]:
    aus = []
    if zettel.nicht_geschrieben:
        aus.append(f"Der Laufzettel ließ sich nicht schreiben ({zettel.nicht_geschrieben[0]}). Dieser Lauf ist "
                   "nicht abgelegt und lässt sich später nicht nachprüfen.")
    ohne = sorted(n for n, eintrag in daten.items() if eintrag.get("nicht_abgelegt"))
    if ohne and not demo:
        aus.append(f"Diese Kurse ließen sich nicht in {ARCHIV.name}/ einfrieren: {', '.join(ohne)} "
                   f"({daten[ohne[0]]['nicht_abgelegt']}). Mit --kurse-von lässt sich der Lauf nicht nachrechnen.")
    return aus


def _ausgabe_text(ordner: Path) -> str:
    """Fuer den Laufzettel: relativ zum Projektordner, wenn der Ordner darin liegt (dann darf das Projekt umziehen)."""
    ziel = Path(ordner).resolve()
    try:
        return ziel.relative_to(PROJEKT.resolve()).as_posix()
    except ValueError:
        return str(ziel)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=f"{STUDIE} (HYPOTHESEN.md)")
    ap.add_argument("--demo", action="store_true", help="künstliche Kurse (zeigt nur, dass alles läuft)")
    ap.add_argument("--kurse-von", metavar="KENNUNG", help="mit den eingefrorenen Kursen eines früheren Laufs "
                                                           "nachrechnen (Kennung S... aus dem Laufzettel)")
    ap.add_argument("--ausgabe", default=str(ERGEBNISSE))
    a = ap.parse_args(argv)
    if a.demo and a.kurse_von:
        print("--demo und --kurse-von gehen nicht zusammen.")
        return 2
    try:
        if a.demo:
            roh, herkunft = kurse_kuenstlich(), None
        elif a.kurse_von:
            roh, herkunft = kurse_aus_lauf(a.kurse_von)
        else:
            roh, herkunft = kurse_echt()
        kurse, befund = pruefen_und_bereinigen(roh, herkunft)
    except StudienAbbruch as fehler:
        print(fehler)
        print("Nichts gerechnet, kein Laufzettel, kein Versuch.")
        return 2
    datei = LAUFZETTEL_DEMO if a.demo else LAUFZETTEL
    felder = {"studie": STUDIE, "kuenstlich": bool(a.demo), "holdout_ab": HOLDOUT_AB, "kursstand_bis": KURSSTAND,
              "kursstand": kursstand(roh), "herkunft": herkunft or {}, "code_studie": code_studie(),
              "kosten": kosten_werte(), "mischung": MISCHUNG, "kurse_von": a.kurse_von,
              "ausgabe": _ausgabe_text(Path(a.ausgabe))}
    frueher = laufzettel.lese(datei)                                            # vor dem eigenen Eintrag lesen
    ohne = None if a.demo else ergebnisse_ohne_zettel(frueher, [Path(a.ausgabe), ERGEBNISSE])
    versuch = versuche(frueher, felder, bezug=a.kurse_von, ohne_zettel=ohne)
    daten = laufzettel.einfrieren(roh, None if a.demo else ARCHIV)
    zettel = laufzettel.neu(datei, vorsatz="S", **felder, regeln={STUDIE: {"daten": daten}})
    start_da = not zettel.nicht_geschrieben
    if not start_da and not a.demo:
        # Ohne Eintrag zaehlt der Lauf nicht als Versuch, und ein spaeterer haelt sich faelschlich fuer den ersten
        print(f"Der Laufzettel ließ sich nicht schreiben ({zettel.nicht_geschrieben[0]}). Ohne ihn lässt sich nicht "
              "festhalten, welcher Lauf zuerst kam.")
        print("Nichts gerechnet, kein Versuch. Bitte prüfen, ob ein anderes Programm "
              f"{Path(datei).name} offen hat, und noch einmal starten.")
        return 2
    hinweise = _ablage_hinweise(zettel, daten, bool(a.demo))
    for h in hinweise:
        print("  HINWEIS:", h)
    ergebnis = rechnen(kurse)
    ergebnis.update({"lauf_id": zettel.lauf_id, "kuenstlich": bool(a.demo), "kurse_von": a.kurse_von,
                     "herkunft": herkunft, "stand": _stand(roh), "kalender": befund, "versuch": versuch,
                     "hinweise": hinweise})
    if a.kurse_von and versuch.get("vorher_haupt"):
        alt, neu = versuch["vorher_haupt"], ergebnis["haupt"]
        gleich = all(abs(float(alt.get(x, float("nan"))) - float(neu[x])) < 1e-9 for x in ("unterschied", "p"))
        ergebnis["nachgerechnet"] = "Gleich." if gleich else \
            f"Nicht gleich. Damals {zahl(alt.get('unterschied'), 4, True)} (p {bericht.pwert(alt.get('p'))}), jetzt " \
            f"{zahl(neu['unterschied'], 4, True)} (p {bericht.pwert(neu['p'])})."
    ausgabe = Path(a.ausgabe)
    ausgabe.mkdir(parents=True, exist_ok=True)
    name = "trendkorb_demo" if a.demo else f"trendkorb_{zettel.lauf_id}"
    hinweis = ("KÜNSTLICHE KURSE, kein Ergebnis. " if a.demo else f"Lauf {zettel.lauf_id}. ") + \
        "Kurse ab 05.07.2022 (Holdout) abgeschnitten und nicht gezeigt. Cash 0 % Zins."
    ergebnis.update({"studie_name": STUDIE, "chart": str(ausgabe / f"{name}.png"), "datei": str(ausgabe / f"{name}.md"),
                     "fassung": {f: felder[f] for f, _ in _FASSUNG}})
    # Zuerst die Zahlen: Sie belegen, dass dieser Lauf vollstaendig war, auch wenn danach etwas scheitert
    zahlen = {x: w for x, w in ergebnis.items() if x != "kurven"}
    (ausgabe / f"{name}.json").write_text(json.dumps(_json(zahlen), ensure_ascii=False, indent=1), encoding="utf-8")
    chart(ergebnis["kurven"], ausgabe / f"{name}.png", "Trend-Korb, gehaltener Korb und Mischung nach Kosten", hinweis)
    (ausgabe / f"{name}.md").write_text(bericht_text(ergebnis), encoding="utf-8")
    vorher = len(zettel.nicht_geschrieben)
    zettel.schreibe(laufzettel.ENDE, urteil=ergebnis["urteil"], haupt=ergebnis["haupt"], bericht=ergebnis["datei"])
    if len(zettel.nicht_geschrieben) > vorher:
        if a.demo:
            text = (f"Das Ergebnis ließ sich nicht in den Laufzettel schreiben ({zettel.nicht_geschrieben[-1]}). "
                    "Das ist ein Probelauf, er zählt nie. Es ist nichts zu tun.")
        elif a.kurse_von:
            text = (f"Das Ergebnis ließ sich nicht in den Laufzettel schreiben ({zettel.nicht_geschrieben[-1]}). "
                    "Dieser Lauf rechnet nur nach und entscheidet nichts. Es ist nichts zu tun.")
        else:
            text = (f"Das Ergebnis ließ sich nicht in den Laufzettel schreiben ({zettel.nicht_geschrieben[-1]}). "
                    f"Der Lauf steht dort ohne Ergebnis. Er gilt trotzdem als vollständig, weil seine Zahlen in "
                    f"{Path(ergebnis['datei']).with_suffix('.json').name} stehen. Diese Datei nicht löschen.")
        print("  HINWEIS:", text)
        with open(ergebnis["datei"], "a", encoding="utf-8") as f:
            f.write(f"\n## Hinweis nach dem Lauf\n\n- **{text}**\n")
    h = ergebnis["haupt"]
    print(f"\n{STUDIE}" + ("  (KÜNSTLICHE KURSE)" if a.demo else ""))
    print(f"Hauptzahl: Sharpe-Unterschied {zahl(h['unterschied'], vorzeichen=True)}, p {bericht.pwert(h['p'])}: "
          f"{ergebnis['urteil']['text']}.")
    print(f"Versuch: Fassung {versuch['fassung_nr']} von {versuch['versuche']}"
          + (f", geändert gegenüber {versuch['vorher']}: {'; '.join(versuch['aenderungen'])}"
             if versuch["aenderungen"] else ""))
    if ergebnis.get("nachgerechnet"):
        print(f"Nachgerechnet: {ergebnis['nachgerechnet']}")
    print(f"Bericht: {ergebnis['datei']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
