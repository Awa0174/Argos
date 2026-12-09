"""Studie "Argos v2 Meta-Labeling" (HYPOTHESEN.md): Ein Trendfilter nennt die Gelegenheiten (Spaeher), ein
Lernmodell entscheidet nur, ob man ihnen folgt (Pruefer).

    python -m argos_ki meta          echte Kurse aus dem Archiv von echtdaten/ (der erste Lauf zaehlt)
    python -m argos_ki meta --demo   kuenstliche Kurse (zeigt nur, dass alles laeuft)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from argos_ki import daten as dn
from argos_ki import merkmale as mk
from argos_ki import replay as rp
from argos_ki import studie as st
from argos_ki import universum as u
from argos_ki.studie import bs, laufzettel, v, zahl

STUDIE = "Studie: Argos v2 Meta-Labeling"                    # Ueberschrift in HYPOTHESEN.md
UNIVERSEN = {"A": list(u.ETFS),
             "B": ["SPY", "IWM", "EFA", "EEM", "VNQ", "IEF", "TLT", "LQD", "GLD", "DBC"]}
UNIVERSUM_NAME = {"A": "28 ETFs", "B": "10 Märkte des Trend-Korbs"}
PRUEFER = ["boosting", "logistisch"]
SCHWELLE = 0.5
RUECKGANG_SPIELRAUM = 0.03
SHARPES_V1 = [0.78, 0.21, 0.62, 0.43]                        # aus dem Bericht von v1 (S261209-121054-b891)


# ---------------------------------------------------------------------------------------------- Depot
def zustand_depot(t: dn.Tafel, zustaende: dict[int, pd.Series], von: int, bis: int, etfs: list[str],
                  kosten: float = u.KOSTEN_JE_SEITE) -> rp.Depot:
    """Jeder zugelassene ETF hat einen Platz von 1/N des Depotwerts. zustaende: Kauftag -> je ETF True
    (investiert) oder False. Gehandelt wird zur Eroeffnung, wenn ein Platz den Zustand wechselt, und am ersten
    Handelstag jedes Monats (alle investierten Plaetze auf 1/N). Bargeld 0 %."""
    o, c = t.eroeffnung[etfs].to_numpy(), t.schluss[etfs].to_numpy()
    erster = np.array([t.erster_tag[w] for w in etfs])
    stueck = np.zeros(len(etfs))
    an = np.zeros(len(etfs), bool)
    bargeld = 1.0
    werte, investiert, handel = {t.tage[von - 1]: 1.0}, {t.tage[von - 1]: 0.0}, []
    for tag in range(von, bis + 1):
        neuer_monat = t.tage[tag].month != t.tage[tag - 1].month
        if tag in zustaende or neuer_monat:
            if tag in zustaende:
                neu = zustaende[tag].reindex(etfs).fillna(False).to_numpy(bool)
            else:
                neu = an
            n = int(((tag - 1 - erster) >= u.VORLAUF).sum())
            wert = bargeld + float((stueck * o[tag]).sum())
            platz = wert / n if n else 0.0
            umsatz = 0.0
            for j in np.where(an & ~neu)[0]:                              # erst verkaufen
                betrag = stueck[j] * o[tag, j]
                bargeld += betrag * (1.0 - kosten)
                stueck[j], umsatz = 0.0, umsatz + betrag
            if neuer_monat:                                               # zu grosse Plaetze kuerzen
                for j in np.where(an & neu)[0]:
                    zuviel = stueck[j] * o[tag, j] - platz
                    if zuviel > 0:
                        stueck[j] -= zuviel / o[tag, j]
                        bargeld += zuviel * (1.0 - kosten)
                        umsatz += zuviel
            for j in np.where(neu)[0]:                                    # dann kaufen oder auffuellen
                if an[j] and not neuer_monat:
                    continue
                betrag = min(platz - stueck[j] * o[tag, j], bargeld)
                if betrag > 1e-12:
                    stueck[j] += betrag * (1.0 - kosten) / o[tag, j]
                    bargeld -= betrag
                    umsatz += betrag
            if umsatz > 0:
                handel.append({"datum": t.tage[tag], "etf": "Depot", "betrag": umsatz,
                               "schaetzung": float(neu.sum())})
            an = neu.copy()
        im_markt = float((stueck * c[tag]).sum())
        werte[t.tage[tag]] = bargeld + im_markt
        investiert[t.tage[tag]] = im_markt / (bargeld + im_markt)
    return rp.Depot(pd.Series(werte), pd.DataFrame(handel, columns=["datum", "etf", "betrag", "schaetzung"]),
                    pd.Series(investiert))


# -------------------------------------------------------------------------------------------- Pruefer
def neuer_pruefer(art: str):
    if art == "boosting":
        from sklearn.ensemble import HistGradientBoostingClassifier
        return HistGradientBoostingClassifier(**u.HGB)
    if art == "logistisch":
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        return make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000))
    raise ValueError(art)


def lernen(art: str, x: pd.DataFrame, y: pd.Series):
    return neuer_pruefer(art).fit(x, y)


def an_faelle(faelle: pd.DataFrame, etfs: list[str]) -> pd.DataFrame:
    """Nur die Faelle, in denen der Spaeher 'an' sagt (Schluss ueber dem 200-Tage-Schnitt)."""
    f = faelle[faelle["etf"].isin(etfs) & (faelle["abstand_sma200"] > 0)].copy()
    f["etikett"] = np.where(f["ziel"].notna(), (f["ziel"] > 0).astype(float), np.nan)
    return f


def vorwaerts(an: pd.DataFrame, art: str) -> tuple[pd.DataFrame, dict]:
    """Schaetzung des Pruefers fuer alle 'an'-Faelle der Testjahre. Gelernt wird je Testjahr nur mit Faellen,
    deren Verkaufstag vor dem ersten Entscheidungstag des Testjahres liegt."""
    teile, info = [], {}
    jahre = an["datum"].dt.year
    for jahr in u.TESTJAHRE:
        test = an[jahre == jahr]
        if test.empty:
            continue
        erster = int(test["tag"].min())
        lern = an[(an["verkauf"] < erster) & an["etikett"].notna()]
        if len(lern) < 2 * u.HGB["min_samples_leaf"] or lern["etikett"].nunique() < 2:
            continue
        modell = lernen(art, lern[mk.ALLE], lern["etikett"])
        test = test.copy()
        test["schaetzung"] = modell.predict_proba(test[mk.ALLE])[:, 1]
        teile.append(test)
        info[jahr] = {"lernfaelle": int(len(lern)), "faelle": int(len(test)),
                      "quote_plus_lernen": float(lern["etikett"].mean())}
    return (pd.concat(teile, ignore_index=True) if teile else an.iloc[:0].assign(schaetzung=[])), info


def zustaende(faelle: pd.DataFrame, etfs: list[str], test: pd.DataFrame | None, ab_tag: int) -> dict[int, pd.Series]:
    """Kauftag -> Zustand je ETF. test=None: Spaeher allein. Sonst: 'an' und Schaetzung >= SCHWELLE."""
    f = faelle[faelle["etf"].isin(etfs) & (faelle["tag"] >= ab_tag)]
    ja = set()
    if test is not None:
        g = test[test["schaetzung"] >= SCHWELLE]
        ja = set(zip(g["kauf"].astype(int), g["etf"]))
    aus = {}
    for kauf, g in f.groupby("kauf"):
        an = g["abstand_sma200"].to_numpy() > 0
        if test is not None:
            an = an & np.array([(int(kauf), e) in ja for e in g["etf"]])
        aus[int(kauf)] = pd.Series(an, index=g["etf"].to_numpy())
    return aus


# --------------------------------------------------------------------------------------------- Studie
def _guete(test: pd.DataFrame) -> dict:
    """Trefferquote des Pruefers auf Faellen mit bekanntem Etikett, gegen 'immer ja'."""
    g = test[test["etikett"].notna()]
    if g.empty:
        return {"faelle": 0}
    ja = g["schaetzung"] >= SCHWELLE
    return {"faelle": int(len(g)), "gestrichen": float(1.0 - (test["schaetzung"] >= SCHWELLE).mean()),
            "treffer": float((ja == (g["etikett"] == 1)).mean()), "immer_ja": float(g["etikett"].mean()),
            "plus_wenn_ja": float(g.loc[ja, "etikett"].mean()) if ja.any() else float("nan"),
            "plus_wenn_nein": float(g.loc[~ja, "etikett"].mean()) if (~ja).any() else float("nan")}


def rechnen(t: dn.Tafel, melden=print) -> dict:
    letzter = len(t.tage) - 1
    melden("Merkmale und Lernfälle bilden ...")
    faelle = mk.lernfaelle(t)
    depots, tests, info = {}, {}, {}
    erster = int(faelle.loc[faelle["datum"].dt.year >= u.TESTJAHRE[0], "tag"].min())
    von, bis = erster + 1, letzter
    for uni, etfs in UNIVERSEN.items():
        an = an_faelle(faelle, etfs)
        for art in PRUEFER:
            melden(f"Vorwärtstest Prüfer {art}, Universum {uni} ({UNIVERSUM_NAME[uni]}) ...")
            tests[(uni, art)], info[(uni, art)] = vorwaerts(an, art)
        haupt = tests[(uni, "boosting")]
        if haupt.empty:
            raise dn.DatenFehler(f"Universum {uni}: kein Testjahr hatte genug Lernfälle.")
        depots[(uni, "trend")] = zustand_depot(t, zustaende(faelle, etfs, None, erster), von, letzter, etfs)
        for art in PRUEFER:
            depots[(uni, art)] = zustand_depot(t, zustaende(faelle, etfs, tests[(uni, art)], erster), von,
                                               letzter, etfs)
    melden("Vergleiche rechnen ...")
    monate = {k: d.monate() for k, d in depots.items()}
    meta, trend = monate[("A", "boosting")], monate[("A", "trend")]
    if len(meta) < u.MONATE_MINDESTENS:
        raise dn.DatenFehler(f"Nur {len(meta)} Monate im Messfenster (mindestens {u.MONATE_MINDESTENS}): kein Urteil.")
    b = u.BOOTSTRAP
    hauptzahl = bs.vorteil(st._sim(meta), st._sim(trend), b["durchlaeufe"], b["block"], b["seed"])
    haupt, etfs_a = tests[("A", "boosting")], UNIVERSEN["A"]
    s_meta = zustand_depot(t, zustaende(faelle, etfs_a, haupt, erster), von, bis, etfs_a, kosten=u.KOSTEN_STRESS)
    s_trend = zustand_depot(t, zustaende(faelle, etfs_a, None, erster), von, bis, etfs_a, kosten=u.KOSTEN_STRESS)
    stress = bs.sharpe(s_meta.monate().to_numpy()) - bs.sharpe(s_trend.monate().to_numpy())
    rueckgang = {"meta": bs.groesster_rueckgang(meta), "trend": bs.groesster_rueckgang(trend)}
    sharpes_v2 = {f"{uni}_{art}": float(v.sharpe(depots[(uni, art)].tage())) for uni in UNIVERSEN for art in PRUEFER}
    dsr = v.deflated_sharpe(depots[("A", "boosting")].tage(), SHARPES_V1 + list(sharpes_v2.values()))
    bedingungen = {"1_unterschied_belegt": bool(hauptzahl["unterschied"] > 0 and hauptzahl["p"] < u.ALPHA),
                   "2_doppelte_kosten": bool(stress > 0),
                   "3_rueckgang": bool(rueckgang["meta"] >= rueckgang["trend"] - RUECKGANG_SPIELRAUM),
                   "4_deflated_sharpe": bool(dsr.p_wert < u.ALPHA)}
    referenz = {"korb": rp.korb_depot(t, von, bis), "spy": rp.halten(t, "SPY", von, bis)}
    d_jahr = meta - trend
    return {"fenster": {"von": str(t.tage[von].date()), "bis": str(t.tage[bis].date()), "monate": int(len(meta))},
            "hauptzahl": hauptzahl, "doppelte_kosten": float(stress), "rueckgang": rueckgang,
            "deflated": {"p": float(dsr.p_wert), "text": dsr.beschreibung, "sharpes_v1": SHARPES_V1,
                         "sharpes_v2": sharpes_v2},
            "bedingungen": bedingungen, "urteil": st.urteil(hauptzahl["unterschied"], bedingungen),
            "kennzahlen": {f"{uni}_{art}": st.kennzahlen(d) for (uni, art), d in depots.items()}
            | {n: st.kennzahlen(d) for n, d in referenz.items()},
            "neben": {f"{uni}_{art}": bs.sharpe(monate[(uni, art)].to_numpy()) - bs.sharpe(monate[(uni, "trend")].to_numpy())
                      for uni in UNIVERSEN for art in PRUEFER},
            "guete": {f"{uni}_{art}": _guete(tests[(uni, art)]) for uni in UNIVERSEN for art in PRUEFER},
            "je_jahr": {int(j): float(w) for j, w in d_jahr.groupby(d_jahr.index.year).sum().items()},
            "lernen": {f"{uni}_{art}": i for (uni, art), i in info.items()},
            "_monate": {f"{uni}_{art}": m for (uni, art), m in monate.items()}}


# -------------------------------------------------------------------------------------------- Bericht
def _name(schluessel: str) -> str:
    if schluessel in ("korb", "spy"):
        return {"korb": "Gleichgewichteter Korb (28 ETFs)", "spy": "SPY halten"}[schluessel]
    uni, art = schluessel.split("_")
    wer = {"trend": "Trend-Depot (Späher allein)", "boosting": "Meta-Depot Boosting",
           "logistisch": "Meta-Depot logistisch"}[art]
    return f"{uni}: {wer}"


def bericht_text(e: dict) -> str:
    h, b = e["hauptzahl"], e["bedingungen"]
    ja = lambda x: "ja" if x else "nein"  # noqa: E731
    z = [f"# {STUDIE}" + ("  (KÜNSTLICHE DATEN, kein Ergebnis)" if e["kuenstlich"] else ""), "",
         f"Lauf {e['lauf_id']}. Zählt dieser Lauf: {e['zaehlt']}.", "",
         f"Messfenster {e['fenster']['von']} bis {e['fenster']['bis']}, {e['fenster']['monate']} Monate. "
         f"Kurse ab dem {u.HOLDOUT_AB:%d.%m.%Y} wurden vor dem Rechnen abgeschnitten. "
         "Universum A = 28 ETFs (entscheidet), B = 10 Märkte des Trend-Korbs (Nebenversuch).", "",
         f"## Urteil: {e['urteil']['text']}", "",
         f"Hauptzahl: Sharpe-Unterschied Meta-Depot minus Trend-Depot (A) nach Kosten {zahl(h['unterschied'], 2, True)} "
         f"(Meta {zahl(h['sharpe_a'])}, Trend {zahl(h['sharpe_b'])}), p {bs.pwert(h['p'])}.", "",
         "| Bedingung | Wert | Erfüllt |", "|---|---|---|",
         f"| 1. Unterschied größer null und p unter 0,05 | {zahl(h['unterschied'], 2, True)}, p {bs.pwert(h['p'])} | "
         f"{ja(b['1_unterschied_belegt'])} |",
         f"| 2. Mit 0,20 % Kosten je Seite größer null | {zahl(e['doppelte_kosten'], 2, True)} | "
         f"{ja(b['2_doppelte_kosten'])} |",
         f"| 3. Größter Rückgang höchstens 3 Punkte schlechter | Meta {zahl(e['rueckgang']['meta'], 1, False, True)}, "
         f"Trend {zahl(e['rueckgang']['trend'], 1, False, True)} | {ja(b['3_rueckgang'])} |",
         f"| 4. Deflated Sharpe p unter 0,05 (acht Versuche) | p {zahl(e['deflated']['p'], 4)} | "
         f"{ja(b['4_deflated_sharpe'])} |", "",
         "## Nebenzahlen (entscheiden nichts)", "",
         "| Depot | Ertrag pro Jahr | Schwankung | Sharpe | Größter Rückgang | investiert |",
         "|---|---:|---:|---:|---:|---:|"]
    for n, w in e["kennzahlen"].items():
        z.append(f"| {_name(n)} | {zahl(w['ertrag_jahr'], 2, True, True)} | {zahl(w['schwankung_jahr'], 2, False, True)} | "
                 f"{zahl(w['sharpe'])} | {zahl(w['rueckgang'], 1, False, True)} | "
                 f"{zahl(w['investiert_mittel'], 0, False, True)} |")
    z += ["", "Sharpe-Unterschied gegen das Trend-Depot des eigenen Universums: " + ", ".join(
        f"{_name(n)} {zahl(w, 2, True)}" for n, w in e["neben"].items()) + ".", "",
          f"Deflated Sharpe: {e['deflated']['text']}.", "",
          "| Prüfer | Fälle | gestrichen | Treffer | immer ja | Plus bei Ja | Plus bei Nein |",
          "|---|---:|---:|---:|---:|---:|---:|"]
    for n, g in e["guete"].items():
        if g.get("faelle"):
            z.append(f"| {_name(n)} | {g['faelle']} | {zahl(g['gestrichen'], 0, False, True)} | "
                     f"{zahl(g['treffer'], 1, False, True)} | {zahl(g['immer_ja'], 1, False, True)} | "
                     f"{zahl(g['plus_wenn_ja'], 1, False, True)} | {zahl(g['plus_wenn_nein'], 1, False, True)} |")
    z += ["", "| Jahr | Vorsprung Meta-Depot gegen Trend-Depot, A (Summe der Monatsunterschiede) |", "|---|---:|"]
    z += [f"| {j} | {zahl(w, 1, True, True)} |" for j, w in e["je_jahr"].items()]
    z += ["", f"Code der Studie: {e['code_studie']}.", ""]
    return "\n".join(z)


def fruehere_laeufe(datei: Path) -> list[dict]:
    return [{"kennung": k} for k, lauf in laufzettel.lese(datei).items()
            if lauf["start"].get("studie") == STUDIE and not lauf["start"].get("kuenstlich") and lauf["ende"]]


def main(argv=None, roh=None, eintraege=None, datei: Path | None = None, tresor: Path | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m argos_ki meta", description=f"{STUDIE} (HYPOTHESEN.md)")
    ap.add_argument("--demo", action="store_true", help="künstliche Kurse (zeigt nur, dass alles läuft)")
    ap.add_argument("--ausgabe", default=str(st.ERGEBNISSE))
    a = ap.parse_args(argv)
    try:
        if roh is None:
            roh, eintraege = (dn.demo_roh(vorteil=0.0015), {}) if a.demo else dn.aus_archiv()
        print("Kurse prüfen und vor dem Holdout abschneiden ...")
        tafel, zaehlung = dn.tafel_bauen(roh)
        e = rechnen(tafel)
    except dn.DatenFehler as fehler:
        print(fehler)
        print("Nichts entschieden, kein Laufzettel, kein Versuch.")
        return 2
    datei = datei or (st.LAUFZETTEL_DEMO if a.demo else st.LAUFZETTEL)
    vorher = [] if a.demo else fruehere_laeufe(datei)
    zaehlt = "nein, künstliche Daten" if a.demo else (
        "ja, das ist der erste vollständige Lauf" if not vorher else
        f"nein, entscheidend bleibt der erste Lauf {vorher[0]['kennung']} (dieser ist Lauf Nr. {len(vorher) + 1})")
    felder = {"studie": STUDIE, "lauf_art": "argos_ki", "kuenstlich": bool(a.demo), "code_studie": st.code_studie(),
              "kosten": u.KOSTEN_JE_SEITE, "bootstrap": u.BOOTSTRAP, "abrufe": eintraege or {}, "zaehlung": zaehlung}
    m = pd.DataFrame(e["_monate"])
    tabellen = {"monate": m.set_axis(m.index.to_timestamp(how="end").normalize())}
    eingefroren = laufzettel.einfrieren(tabellen, None if a.demo else (tresor or st.ARCHIV))
    zettel = laufzettel.neu(datei, vorsatz="S", **felder, regeln={STUDIE: {"daten": eingefroren}})
    if zettel.nicht_geschrieben and not a.demo:
        print(f"Der Laufzettel ließ sich nicht schreiben ({zettel.nicht_geschrieben[0]}). Kein Versuch.")
        return 2
    e.update({"lauf_id": zettel.lauf_id, "kuenstlich": bool(a.demo), "zaehlt": zaehlt,
              "code_studie": felder["code_studie"]})
    ausgabe = Path(a.ausgabe)
    ausgabe.mkdir(parents=True, exist_ok=True)
    name = "argos_v2_demo" if a.demo else f"argos_v2_{zettel.lauf_id}"
    e["datei"] = str(ausgabe / f"{name}.md")
    oeffentlich = {k: w for k, w in e.items() if not k.startswith("_")}
    (ausgabe / f"{name}.json").write_text(json.dumps(bs._json(oeffentlich), ensure_ascii=False, indent=1),
                                          encoding="utf-8")
    (ausgabe / f"{name}.md").write_text(bericht_text(e), encoding="utf-8")
    zettel.schreibe(laufzettel.ENDE, urteil=e["urteil"], haupt=e["hauptzahl"], bedingungen=e["bedingungen"],
                    bericht=e["datei"])
    h = e["hauptzahl"]
    print(f"\n{STUDIE}" + ("  (KÜNSTLICHE DATEN)" if a.demo else ""))
    print(f"Hauptzahl: Sharpe-Unterschied {zahl(h['unterschied'], 2, True)}, p {bs.pwert(h['p'])}")
    for bedingung, wert in e["bedingungen"].items():
        print(f"  Bedingung {bedingung}: {'erfüllt' if wert else 'NICHT erfüllt'}")
    print(f"Urteil: {e['urteil']['text']}")
    print(f"Zählt dieser Lauf: {zaehlt}")
    print(f"Bericht: {e['datei']}")
    return 0
