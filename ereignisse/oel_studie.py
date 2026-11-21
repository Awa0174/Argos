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

Ergebnis: ereignisse/ergebnisse/oel_<Datum>.md, dazu die Charts (.png) und die Zahlen (.json). Jeder Lauf mit
echten Kursen hat einen Laufzettel (laufzettel_studien.jsonl, Kennung S...) und friert seine Kurse in
kurse_archiv/ ein. Kurse ab dem 05.07.2022 (Holdout) liest die Studie nicht: Sie werden abgeschnitten, bevor
irgendetwas gerechnet wird.
"""
from __future__ import annotations

import argparse
import datetime as dt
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
LAUFZETTEL = PROJEKT / "laufzettel_studien.jsonl"
LAUFZETTEL_DEMO = PROJEKT / "laufzettel_studien_demo.jsonl"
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


def kosten_rundreisen() -> float:
    """Zwei Rundreisen nach validierung.KostenModell() (die Position und die Absicherung gegen den Markt):
    vier Orders, je Prozentkosten plus feste Gebuehr bezogen auf das Konto. Standardwerte: 0,52 %."""
    from validierung import KostenModell
    k = KostenModell()
    return 4 * (k.satz() + k.gebuehr_fix / k.konto)


# ---------------------------------------------------------------------------
# Register
# ---------------------------------------------------------------------------
def register_laden(datei: Path = REGISTER, verworfen_datei: Path = VERWORFEN) -> tuple[pd.DataFrame, pd.DataFrame]:
    reg = register.lade(datei, set(FAMILIEN) | {FALL})
    verw = register.lade(verworfen_datei, set(FAMILIEN), verworfen=True) if Path(verworfen_datei).exists() else \
        pd.DataFrame(columns=list(register.SPALTEN_VERWORFEN))
    return reg, verw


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
def kurse_echt() -> tuple[dict[str, pd.DataFrame], dict]:
    """Kurse aus dem Echtdaten-Archiv (echtdaten/), mit Dividenden bereinigt und vor dem Holdout abgeschnitten.
    Rueckgabe: (Kurse je Ticker, Herkunft je Ticker)."""
    try:
        from echtdaten import quellen
    except ImportError:
        raise SystemExit("Der Ordner echtdaten/ fehlt. Er kommt mit dem Echtdaten-PR. Danach: "
                         "python -m echtdaten.starten --nur kurse") from None
    kurse, herkunft = {}, {}
    for t in list(FONDS) + [MARKT]:
        try:
            tab, eintrag = quellen.kurse_aus_archiv(t)
        except FileNotFoundError as fehler:
            raise SystemExit(str(fehler)) from None
        kurse[t] = vor_dem_holdout(auswertung.bereinigt(tab))
        herkunft[t] = {k: eintrag.get(k) for k in ("abruf_utc", "sha256", "datei", "abdruck")}
    return kurse, herkunft


def vor_dem_holdout(tab: pd.DataFrame) -> pd.DataFrame:
    return tab.loc[tab.index < pd.Timestamp(HOLDOUT_AB)]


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
    """Je Familie, Fonds und Groesse (Luecke, handelbar 1/5/20 Tage): Zusammenfassung, Wert in Richtung der Idee
    nach Kosten und p-Werte. Die Luecke ist nicht handelbar: dort keine Kosten."""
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
                z["p_tausch"] = auswertung.vorzeichen_tausch_p(netto)
                z["p_vorzeichen"] = auswertung.vorzeichentest_p(netto)
                z["gegenbeispiele"] = [str(i) for i, w in zip(t["id"], netto) if w <= 0]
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
                               "unterschied": float(a.mean() - g.mean()), "p": auswertung.vertauschung_p(a, g)})
    return zeilen


def urteil(zeilen: list[dict]) -> dict:
    """Die Hauptzahl und was sie nach HYPOTHESEN.md bedeutet."""
    fam, f, h = HAUPT
    z = next((x for x in zeilen if (x["familie"], x["fonds"], x["groesse"]) == (fam, f, f"handelbar_{h}")), None)
    if z is None or z.get("n", 0) == 0:
        return {"text": "kein Urteil: keine Ereignisse in der Hauptfamilie gerechnet", "n": 0}
    aus = {"n": z["n"], "netto_mittel": z["netto_mittel"], "p": z["p_tausch"], "p_vorzeichen": z["p_vorzeichen"]}
    if z["n"] < MIN_N:
        aus["text"] = f"kein Urteil: nur {z['n']} Ereignisse in Familie A (mindestens {MIN_N}), nur Beschreibung"
    elif z["netto_mittel"] > 0 and z["p_tausch"] < ALPHA:
        aus["text"] = ("nicht widerlegt: nach dem ersten handelbaren Kurs bleibt nach Kosten im Mittel ein Plus, "
                       f"p = {bericht.pwert(z['p_tausch'])}. Eine Handelsregel entsteht daraus nicht von selbst, "
                       "erst muss der Holdout bestehen (nur mit Awas Ja)")
    else:
        grund = "im Mittel nicht ueber null" if z["netto_mittel"] <= 0 else \
            f"p = {bericht.pwert(z['p_tausch'])} ist nicht kleiner als {bericht.pwert(ALPHA)}"
        aus["text"] = (f"widerlegt: nach dem ersten handelbaren Kurs gibt es nach Kosten keinen belegten Vorteil "
                       f"({grund}). Aus dieser Studie wird keine Handelsregel gebaut")
    return aus


def nebenzahlen_holm(zeilen: list[dict]) -> dict:
    """Holm-Korrektur ueber alle Nebenzahlen (alles ausser der Hauptzahl)."""
    fam, f, h = HAUPT
    p = {(z["familie"], z["fonds"], z["groesse"]): z.get("p_tausch") for z in zeilen
         if z.get("n", 0) and (z["familie"], z["fonds"], z["groesse"]) != (fam, f, f"handelbar_{h}")}
    return auswertung.holm(p)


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


def bericht_text(ergebnis: dict) -> str:
    k = ergebnis
    zeilen = []
    kopf = "# Studie: \u00d6l-Angebotsschocks"
    if k["kuenstlich"]:
        kopf += " (K\u00dcNSTLICHE KURSE, kein Ergebnis)"
    zeilen += [kopf, "", f"Lauf {k['kennung']} vom {k['zeit']}. Festgelegt in `HYPOTHESEN.md` unter "
               f"\u201e{STUDIE}\u201c. Holdout ab {HOLDOUT_AB}: nicht gelesen.", ""]
    if k["kuenstlich"]:
        zeilen += ["**Achtung: Diese Kurse sind erfunden.** In die L\u00fccke ist eine Reaktion gelegt, danach gibt "
                   "es keine Nachbewegung. Das Programm sollte also eine gro\u00dfe L\u00fccke und keinen handelbaren "
                   "Vorteil melden.", ""]
    u = k["urteil"]
    zeilen += ["## Hauptzahl", "",
               f"Familie A, XLE, marktbereinigt vom ersten handelbaren Kurs bis zum 5. Schlusskurs danach, nach "
               f"Kosten ({bericht.pz(k['kosten'])}): **{bericht.pz(u.get('netto_mittel'))}** im Mittel, "
               f"{u.get('n', 0)} Ereignisse, p = {bericht.pwert(u.get('p'))} (Vorzeichen-Tausch), "
               f"Vorzeichentest p = {bericht.pwert(u.get('p_vorzeichen'))}.", "", f"**Urteil:** {u['text']}.", ""]
    zeilen += ["## Alle Zahlen", "",
               "Marktbereinigt (Fonds minus Beta mal SPY). \u201eNetto\u201c ist der Mittelwert in Richtung der "
               "Idee nach Kosten (bei der L\u00fccke ohne Kosten, sie war nicht handelbar). p nach Holm gilt f\u00fcr "
               "die Nebenzahlen.", ""]
    holm = k["holm"]
    tab = []
    for z in k["zahlen"]:
        if not z.get("n"):
            continue
        schluessel = (z["familie"], z["fonds"], z["groesse"])
        tab.append({"fam": f"{z['familie']} {FAMILIEN[z['familie']]}", "fonds": z["fonds"],
                    "was": teil_name(z["groesse"]),
                    "n": z["n"], "mittel": bericht.pz(z["mittel"]), "median": bericht.pz(z["median"]),
                    "streuung": bericht.pz(z["streuung"], vorzeichen=False),
                    "ueber": f"{z['anteil_ueber_null'] * 100:.0f} %",
                    "netto": bericht.pz(z["netto_mittel"]), "p": bericht.pwert(z["p_tausch"]),
                    "holm": "Hauptzahl" if schluessel == (HAUPT[0], HAUPT[1], f"handelbar_{HAUPT[2]}")
                    else bericht.pwert(holm.get(schluessel))})
    zeilen += [bericht.tabelle_md(tab, [("fam", "Familie"), ("fonds", "Fonds"), ("was", "Teil"), ("n", "n"),
                                        ("mittel", "Mittel"), ("median", "Median"), ("streuung", "Streuung"),
                                        ("ueber", "\u00fcber 0"), ("netto", "Netto"), ("p", "p"),
                                        ("holm", "p nach Holm")]), ""]
    if k["vergleich"]:
        zeilen += ["## Familie A gegen Familie G", "",
                   bericht.tabelle_md([{"fonds": v["fonds"], "was": teil_name(v["groesse"]),
                                        "n": f"{v['n_a']} / {v['n_g']}",
                                        "u": bericht.pz(v["unterschied"]), "p": bericht.pwert(v["p"])}
                                       for v in k["vergleich"]],
                                      [("fonds", "Fonds"), ("was", "Teil"), ("n", "n (A / G)"),
                                       ("u", "A minus G"), ("p", "p (Vertauschen)")]), ""]
    gegen = next((z for z in k["zahlen"] if (z["familie"], z["fonds"], z["groesse"]) ==
                  (HAUPT[0], HAUPT[1], f"handelbar_{HAUPT[2]}")), {})
    if gegen.get("gegenbeispiele"):
        zeilen += ["## Gegenbeispiele zur Hauptzahl", "",
                   "Ereignisse, bei denen nach Kosten nichts \u00fcbrig blieb: " + ", ".join(gegen["gegenbeispiele"]),
                   ""]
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
        zeilen += ["## Kontrolle mit den verworfenen Kandidaten (Nebenzahl)", "",
                   f"Hauptzahl mit allen verworfenen Kandidaten, die eine Familie haben: "
                   f"{bericht.pz(kz.get('netto_mittel'))}, {kz.get('n', 0)} Ereignisse, "
                   f"p = {bericht.pwert(kz.get('p'))}.", ""]
    zeilen += ["## Daten", ""]
    for t, s in k["stand"].items():
        zeilen.append(f"- {t}: {s.get('zeilen')} Tage, {s.get('von')} bis {s.get('bis')}, Abdruck {s.get('abdruck')}"
                      + (f", abgerufen {s['abruf_utc']}" if s.get("abruf_utc") else ""))
    zeilen += ["", f"Register: {k['register_abdruck']}. Code und Pakete stehen im Laufzettel {k['kennung']}.", ""]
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


def studie(kurse: dict, vorbereitet: dict, kuenstlich: bool, kennung: str, stand: dict, register_abdruck: str,
           ausgabe: Path) -> dict:
    """Rechnet alles und schreibt Bericht, Charts und Zahlen. Rueckgabe: das Ergebnis (wie in der .json-Datei)."""
    kosten = kosten_rundreisen()
    je_fonds = rechnen(kurse, vorbereitet["haupt"])
    z = zahlen(je_fonds, kosten)
    ergebnis = {"kennung": kennung, "zeit": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                "kuenstlich": kuenstlich, "kosten": kosten, "zahlen": z, "urteil": urteil(z),
                "holm": nebenzahlen_holm(z), "vergleich": vergleich_a_g(je_fonds), "stand": stand,
                "register_abdruck": register_abdruck}
    kontrolle = vorbereitet["kontrolle"]
    if len(kontrolle) != len(vorbereitet["haupt"]):
        ergebnis["kontrolle"] = urteil(zahlen(rechnen(kurse, kontrolle), kosten))
    ergebnis["ereignisse"] = [{"id": r["id"], "familie": r["familie"], "bezugstag": str(r["bezugstag"].date()),
                               "einstieg_tag": str(r["einstieg_tag"].date()), "einstieg_art": r["einstieg_art"],
                               "zaehlt": bool(r["zaehlt"]), "grund": r["grund"]}
                              for _, r in vorbereitet["haupt"].iterrows()]
    for e in ergebnis["ereignisse"]:
        e["status"] = _status(e, je_fonds)
    ausgabe.mkdir(parents=True, exist_ok=True)
    name = "oel_demo" if kuenstlich else f"oel_{dt.date.today().isoformat()}"
    hinweis = "K\u00dcNSTLICHE KURSE, kein Ergebnis." if kuenstlich else \
        f"Lauf {kennung}, Holdout ab {HOLDOUT_AB} nicht gelesen."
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Studie: Oel-Angebotsschocks (HYPOTHESEN.md)")
    ap.add_argument("--demo", action="store_true", help="kuenstliche Kurse (zeigt nur, dass alles laeuft)")
    ap.add_argument("--nur-pruefen", action="store_true", help="Register pruefen und Zeitpunkte zeigen, ohne Kurse")
    ap.add_argument("--register", default=str(REGISTER))
    ap.add_argument("--verworfen", default=str(VERWORFEN))
    ap.add_argument("--ausgabe", default=str(ERGEBNISSE))
    a = ap.parse_args(argv)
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
    register_abdruck = laufzettel.abdruck(pd.read_csv(a.register, sep=register.TRENNER, dtype=str))
    if a.demo:
        kurse, herkunft = kurse_kuenstlich(haupt), None
    else:
        kurse, herkunft = kurse_echt()
    for h in _kalender_pruefen(kurse):
        print("  HINWEIS Kalender:", h)
    stand = _stand(kurse, herkunft)
    zettel = laufzettel.neu(LAUFZETTEL_DEMO if a.demo else LAUFZETTEL, vorsatz="S", studie=STUDIE,
                            kuenstlich=bool(a.demo), holdout_ab=HOLDOUT_AB, register=register_abdruck,
                            regeln={STUDIE: {"daten": laufzettel.einfrieren(kurse, None if a.demo else ARCHIV)}})
    ergebnis = studie(kurse, vorbereitet, bool(a.demo), zettel.lauf_id, stand, register_abdruck, Path(a.ausgabe))
    zettel.schreibe(laufzettel.ENDE, urteil=ergebnis["urteil"], bericht=ergebnis["datei"])
    print(f"\nHauptzahl: {ergebnis['urteil']['text']}.")
    print(f"Bericht: {ergebnis['datei']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
