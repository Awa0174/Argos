"""Studie "Argos v1 Marktmodell" (HYPOTHESEN.md): ein Lauf mit echten Kursen zaehlt.

    python -m argos_ki studie          echte Kurse aus dem Archiv von echtdaten/
    python -m argos_ki studie --demo   kuenstliche Kurse (zeigt nur, dass alles laeuft)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from argos_ki import daten as dn
from argos_ki import merkmale as mk
from argos_ki import modelle as md
from argos_ki import replay as rp
from argos_ki import universum as u

ORDNER = Path(__file__).resolve().parent
PROJEKT = ORDNER.parent
if str(PROJEKT) not in sys.path:
    sys.path.insert(0, str(PROJEKT))

import laufzettel  # noqa: E402
import validierung as v  # noqa: E402
from referenz import branchen_studie as bs  # noqa: E402  (Sharpe, Block-Bootstrap, Zahlenformat; unveraendert)

ERGEBNISSE = ORDNER / "ergebnisse"
LAUFZETTEL = PROJEKT / laufzettel.DATEI_STUDIEN
LAUFZETTEL_DEMO = PROJEKT / laufzettel.DATEI_STUDIEN_DEMO
ARCHIV = PROJEKT / laufzettel.ARCHIV
URTEILE = {"bestaetigt": "bestätigt", "offen": "offen", "nicht_bestaetigt": "nicht bestätigt"}
NAMEN = {"hauptmodell": "Hauptmodell (Boosting)", "ridge": "Ridge", "ohne_markt": "Boosting ohne Marktgruppe",
         "verluststrafe": "Boosting mit Verluststrafe", "momentum": "Momentum-Regel 12-1",
         "korb": "Gleichgewichteter Korb (Benchmark)", "spy": "SPY halten", "bargeld": "Cash"}


def _sim(m: pd.Series) -> pd.DataFrame:
    return pd.DataFrame({"netto": m.to_numpy(), "rf": 0.0}, index=m.index)


def kennzahlen(d: rp.Depot) -> dict:
    m = d.monate()
    jahre = len(m) / 12.0
    return {"ertrag_jahr": float((1.0 + m).prod() ** (1.0 / jahre) - 1.0) if jahre else float("nan"),
            "schwankung_jahr": float(m.std() * np.sqrt(12)), "sharpe": bs.sharpe(m.to_numpy()),
            "rueckgang": bs.groesster_rueckgang(m),
            "investiert_mittel": float(d.investiert.iloc[1:].mean()) if len(d.investiert) > 1 else 0.0,
            "kaeufe": int(len(d.kaeufe))}


def urteil(unterschied: float, bedingungen: dict) -> dict:
    if not unterschied > 0:
        art = "nicht_bestaetigt"
    elif all(bedingungen.values()):
        art = "bestaetigt"
    else:
        art = "offen"
    return {"art": art, "text": URTEILE[art]}


def rechnen(t: dn.Tafel, melden=print) -> dict:
    """Die ganze Studie auf einer Tafel, die schon vor dem Holdout endet."""
    letzter = len(t.tage) - 1
    melden("Merkmale und Lernfälle bilden ...")
    faelle = mk.lernfaelle(t)
    schaetzungen, info, letzte = {}, {}, {}
    for name in md.MODELLE:
        melden(f"Vorwärtstest {NAMEN[name]} ...")
        schaetzungen[name], info[name], letzte[name] = md.vorwaerts(faelle, name, letzter)
    haupt = schaetzungen["hauptmodell"]
    if haupt.empty:
        raise dn.DatenFehler("Kein Testjahr hatte genug Lernfälle.")
    von, bis = int(haupt["kauf"].min()), letzter
    melden("Depots rechnen ...")
    depots = {name: rp.platz_depot(t, md.entscheidungen(s), von, bis) for name, s in schaetzungen.items()}
    depots["momentum"] = rp.platz_depot(t, md.entscheidungen(haupt, "momentum_12_1"), von, bis)
    depots["korb"] = rp.korb_depot(t, von, bis)
    depots["spy"] = rp.halten(t, "SPY", von, bis)
    depots["bargeld"] = rp.bargeld(t, von, bis)
    monate = {n: d.monate() for n, d in depots.items()}
    if len(monate["hauptmodell"]) < u.MONATE_MINDESTENS:
        raise dn.DatenFehler(f"Nur {len(monate['hauptmodell'])} Monate im Messfenster "
                             f"(mindestens {u.MONATE_MINDESTENS}): kein Urteil.")
    b = u.BOOTSTRAP
    hauptzahl = bs.vorteil(_sim(monate["hauptmodell"]), _sim(monate["korb"]), b["durchlaeufe"], b["block"], b["seed"])
    stress_modell = rp.platz_depot(t, md.entscheidungen(haupt), von, bis, kosten=u.KOSTEN_STRESS)
    stress_korb = rp.korb_depot(t, von, bis, kosten=u.KOSTEN_STRESS)
    stress = bs.sharpe(stress_modell.monate().to_numpy()) - bs.sharpe(stress_korb.monate().to_numpy())
    sharpe_momentum = bs.sharpe(monate["momentum"].to_numpy())
    sharpes_tage = [v.sharpe(depots[n].tage()) for n in md.MODELLE]
    dsr = v.deflated_sharpe(depots["hauptmodell"].tage(), sharpes_tage)
    bedingungen = {"1_unterschied_belegt": bool(hauptzahl["unterschied"] > 0 and hauptzahl["p"] < u.ALPHA),
                   "2_besser_als_momentum": bool(hauptzahl["sharpe_a"] > sharpe_momentum),
                   "3_doppelte_kosten": bool(stress > 0),
                   "4_deflated_sharpe": bool(dsr.p_wert < u.ALPHA)}
    neben = {n: bs.sharpe(monate[n].to_numpy()) - bs.sharpe(monate["korb"].to_numpy())
             for n in ("ridge", "ohne_markt", "verluststrafe", "momentum")}
    d_jahr = monate["hauptmodell"] - monate["korb"]
    melden("Merkmalswichtigkeit des letzten Hauptmodells ...")
    return {"fenster": {"von": str(depots["hauptmodell"].werte.index[1].date()),
                        "bis": str(t.tage[bis].date()), "monate": int(len(monate["hauptmodell"]))},
            "hauptzahl": hauptzahl, "sharpe_momentum": sharpe_momentum, "doppelte_kosten": float(stress),
            "deflated": {"p": float(dsr.p_wert), "sharpe_jahr": float(dsr.sharpe_jahr), "text": dsr.beschreibung,
                         "sharpes_tage": dict(zip(md.MODELLE, map(float, sharpes_tage)))},
            "bedingungen": bedingungen, "urteil": urteil(hauptzahl["unterschied"], bedingungen),
            "kennzahlen": {n: kennzahlen(d) for n, d in depots.items()},
            "neben_gegen_korb": neben,
            "je_jahr": {int(j): float(w) for j, w in d_jahr.groupby(d_jahr.index.year).sum().items()},
            "lernen": info, "lernfaelle": int(len(faelle)), "ohne_merkmal": int(faelle.attrs.get("ohne_merkmal", 0)),
            "wichtigkeit": md.wichtigkeit(letzte["hauptmodell"]),
            "_depots": depots, "_monate": monate}


# ------------------------------------------------------------------------------------------ Bericht
def zahl(x, stellen=2, vorzeichen=False, prozent=False) -> str:
    return bs.zahl(x, stellen, vorzeichen, prozent)


def bericht_text(e: dict) -> str:
    h, k, b = e["hauptzahl"], e["kennzahlen"], e["bedingungen"]
    ja = lambda x: "ja" if x else "nein"  # noqa: E731
    z = [f"# {u.STUDIE}" + ("  (KÜNSTLICHE DATEN, kein Ergebnis)" if e["kuenstlich"] else ""), "",
         f"Lauf {e['lauf_id']}. Zählt dieser Lauf: {e['zaehlt']}.", "",
         f"Messfenster {e['fenster']['von']} bis {e['fenster']['bis']}, {e['fenster']['monate']} Monate. "
         f"Kurse ab dem {u.HOLDOUT_AB:%d.%m.%Y} wurden vor dem Rechnen abgeschnitten.", "",
         f"## Urteil: {e['urteil']['text']}", "",
         f"Hauptzahl: Sharpe-Unterschied Hauptmodell minus Korb nach Kosten {zahl(h['unterschied'], 2, True)} "
         f"(Hauptmodell {zahl(h['sharpe_a'])}, Korb {zahl(h['sharpe_b'])}), p {bs.pwert(h['p'])}.", "",
         "| Bedingung | Wert | Erfüllt |", "|---|---|---|",
         f"| 1. Unterschied größer null und p unter 0,05 | {zahl(h['unterschied'], 2, True)}, p {bs.pwert(h['p'])} | "
         f"{ja(b['1_unterschied_belegt'])} |",
         f"| 2. Sharpe höher als Momentum-Regel | {zahl(h['sharpe_a'])} gegen {zahl(e['sharpe_momentum'])} | "
         f"{ja(b['2_besser_als_momentum'])} |",
         f"| 3. Mit 0,20 % Kosten je Seite größer null | {zahl(e['doppelte_kosten'], 2, True)} | "
         f"{ja(b['3_doppelte_kosten'])} |",
         f"| 4. Deflated Sharpe p unter 0,05 | p {zahl(e['deflated']['p'], 4)} | {ja(b['4_deflated_sharpe'])} |", "",
         "## Nebenzahlen (entscheiden nichts)", "",
         "| Depot | Ertrag pro Jahr | Schwankung | Sharpe | Größter Rückgang | investiert | Käufe |",
         "|---|---:|---:|---:|---:|---:|---:|"]
    for n, w in k.items():
        z.append(f"| {NAMEN[n]} | {zahl(w['ertrag_jahr'], 2, True, True)} | {zahl(w['schwankung_jahr'], 2, False, True)} | "
                 f"{zahl(w['sharpe'])} | {zahl(w['rueckgang'], 1, False, True)} | "
                 f"{zahl(w['investiert_mittel'], 0, False, True)} | {w['kaeufe']} |")
    z += ["", "Sharpe-Unterschied gegen den Korb: " + ", ".join(
        f"{NAMEN[n]} {zahl(w, 2, True)}" for n, w in e["neben_gegen_korb"].items()) + ".", "",
          f"Deflated Sharpe: {e['deflated']['text']}.", "",
          "| Jahr | Vorsprung Hauptmodell gegen Korb (Summe der Monatsunterschiede) |", "|---|---:|"]
    z += [f"| {j} | {zahl(w, 1, True, True)} |" for j, w in e["je_jahr"].items()]
    z += ["", f"Lernfälle gesamt: {e['lernfaelle']} (ohne vollständige Merkmale weggelassen: {e['ohne_merkmal']}).", "",
          "| Testjahr | Lernfälle | Entscheidungen | Fälle |", "|---|---:|---:|---:|"]
    z += [f"| {j} | {w['lernfaelle']} | {w['entscheidungen']} | {w['faelle']} |"
          for j, w in e["lernen"]["hauptmodell"].items()]
    if e["wichtigkeit"]:
        z += ["", "Merkmalswichtigkeit des letzten Hauptmodells (Permutation, auf Lernfällen, beschreibt nur): "
              + ", ".join(f"{n} {zahl(w, 5)}" for n, w in list(e["wichtigkeit"].items())[:8]) + "."]
    z += ["", f"Code der Studie: {e['code_studie']}.", ""]
    return "\n".join(z)


def code_studie() -> str:
    h = hashlib.sha256()
    for datei in sorted(ORDNER.glob("*.py")):
        if not datei.name.startswith("test_"):
            h.update(datei.read_bytes().replace(b"\r\n", b"\n"))
    h.update(Path(bs.__file__).read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def fruehere_laeufe(datei: Path) -> list[dict]:
    treffer = []
    for kennung, lauf in laufzettel.lese(datei).items():
        s, e = lauf["start"], lauf["ende"]
        if s.get("studie") == u.STUDIE and not s.get("kuenstlich") and e:
            treffer.append({"kennung": kennung})
    return treffer


def main(argv=None, roh=None, eintraege=None, datei: Path | None = None, tresor: Path | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m argos_ki studie", description=f"{u.STUDIE} (HYPOTHESEN.md)")
    ap.add_argument("--demo", action="store_true", help="künstliche Kurse (zeigt nur, dass alles läuft)")
    ap.add_argument("--ausgabe", default=str(ERGEBNISSE))
    a = ap.parse_args(argv)
    try:
        if roh is None:
            if a.demo:
                roh, eintraege = dn.demo_roh(vorteil=0.0015), {}
            else:
                roh, eintraege = dn.aus_archiv()
        print("Kurse prüfen und vor dem Holdout abschneiden ...")
        tafel, zaehlung = dn.tafel_bauen(roh)
        e = rechnen(tafel)
    except dn.DatenFehler as fehler:
        print(fehler)
        print("Nichts entschieden, kein Laufzettel, kein Versuch.")
        return 2
    datei = datei or (LAUFZETTEL_DEMO if a.demo else LAUFZETTEL)
    vorher = [] if a.demo else fruehere_laeufe(datei)
    zaehlt = "nein, künstliche Daten" if a.demo else (
        "ja, das ist der erste vollständige Lauf" if not vorher else
        f"nein, entscheidend bleibt der erste Lauf {vorher[0]['kennung']} (dieser ist Lauf Nr. {len(vorher) + 1})")
    felder = {"studie": u.STUDIE, "lauf_art": "argos_ki", "kuenstlich": bool(a.demo), "code_studie": code_studie(),
              "kosten": u.KOSTEN_JE_SEITE, "bootstrap": u.BOOTSTRAP, "abrufe": eintraege or {}, "zaehlung": zaehlung}
    tabellen = {"monate": pd.DataFrame(e["_monate"]).set_axis(
                    pd.DataFrame(e["_monate"]).index.to_timestamp(how="end").normalize()),
                "kaeufe_hauptmodell": e["_depots"]["hauptmodell"].kaeufe.set_index("datum")}
    eingefroren = laufzettel.einfrieren(tabellen, None if a.demo else (tresor or ARCHIV))
    zettel = laufzettel.neu(datei, vorsatz="S", **felder, regeln={u.STUDIE: {"daten": eingefroren}})
    if zettel.nicht_geschrieben and not a.demo:
        print(f"Der Laufzettel ließ sich nicht schreiben ({zettel.nicht_geschrieben[0]}). Kein Versuch.")
        return 2
    e.update({"lauf_id": zettel.lauf_id, "kuenstlich": bool(a.demo), "zaehlt": zaehlt, "code_studie": felder["code_studie"]})
    ausgabe = Path(a.ausgabe)
    ausgabe.mkdir(parents=True, exist_ok=True)
    name = "argos_v1_demo" if a.demo else f"argos_v1_{zettel.lauf_id}"
    e["datei"] = str(ausgabe / f"{name}.md")
    oeffentlich = {k: w for k, w in e.items() if not k.startswith("_")}
    (ausgabe / f"{name}.json").write_text(json.dumps(bs._json(oeffentlich), ensure_ascii=False, indent=1),
                                          encoding="utf-8")
    (ausgabe / f"{name}.md").write_text(bericht_text(e), encoding="utf-8")
    zettel.schreibe(laufzettel.ENDE, urteil=e["urteil"], haupt=e["hauptzahl"], bedingungen=e["bedingungen"],
                    bericht=e["datei"])
    h = e["hauptzahl"]
    print(f"\n{u.STUDIE}" + ("  (KÜNSTLICHE DATEN)" if a.demo else ""))
    print(f"Hauptzahl: Sharpe-Unterschied {zahl(h['unterschied'], 2, True)}, p {bs.pwert(h['p'])}")
    for bedingung, wert in e["bedingungen"].items():
        print(f"  Bedingung {bedingung}: {'erfüllt' if wert else 'NICHT erfüllt'}")
    print(f"Urteil: {e['urteil']['text']}")
    print(f"Zählt dieser Lauf: {zaehlt}")
    print(f"Bericht: {e['datei']}")
    return 0
