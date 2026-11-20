"""
Schattenbetrieb auswerten: Was haetten die Regeln seit Beginn des Mitschreibens gebracht?
==========================================================================================

Jeden Abend schreibt  python paper_trading_mt5.py --handeln  in regeln_stimmen.csv, was JEDE Regel
an diesem Tag gesagt hat - auch die nicht freigegebenen (Schattenbetrieb). Dieses Programm rechnet
daraus nach, wie jede Regel seitdem gelaufen waere, neben "die Maerkte der Regel einfach halten".

Start (aus trading_ki, mit aktivierter .venv):
  python schatten_auswerten.py            echte Kurse von Yahoo, schreibt schatten_bericht.txt
  python schatten_auswerten.py --demo     kuenstliche Stimmen und Kurse, nur Funktionstest

Warum das wichtig ist: Diese Tage hat beim Bauen der Regeln noch niemand gekannt. Sie sind der
ehrlichste Test, den es gibt - aber nur, wenn man lange genug wartet. Ein paar Wochen sagen NICHTS:
Bei einem Vierteljahr liegt die Unsicherheit des Sharpe bei etwa plus/minus 4. Erst nach einem
Jahr und mehr wird die Zahl langsam brauchbar. Das Programm schreibt die Unsicherheit immer dazu.

Dieses Programm entscheidet nichts und aendert keine Freigabe. Es zeigt nur.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

import validierung as v

ORDNER = Path(__file__).parent
STIMMEN_DATEI = ORDNER / "regeln_stimmen.csv"
BERICHT_DATEI = ORDNER / "schatten_bericht.txt"
KOSTEN = v.KostenModell()
MIN_TAGE_FUER_AUSSAGE = 252      # darunter steht immer "zu kurz" dabei
MAX_LUECKE_TAGE = 10             # laenger ohne neuen Eintrag: als Luecke melden


def stimmen_lesen(datei: Path = STIMMEN_DATEI) -> pd.DataFrame:
    """regeln_stimmen.csv lesen. Zeilen ohne Gewicht (Regel hatte an dem Tag einen Fehler) fallen weg.
    Gab es fuer denselben Tag mehrere Laeufe, zaehlt der letzte."""
    roh = pd.read_csv(datei, sep=";", dtype={"regel": str, "ziel": str})
    roh = roh.dropna(subset=["gewicht", "datum"])
    roh["datum"] = pd.to_datetime(roh["datum"])
    roh = roh.sort_values("lauf").drop_duplicates(["regel", "ziel", "datum"], keep="last")
    if "uebung" not in roh:                          # aeltere Datei: Die Spalte gab es noch nicht
        roh["uebung"] = 0
    roh["uebung"] = pd.to_numeric(roh["uebung"], errors="coerce").fillna(0).astype(int)
    return roh[["lauf", "regel", "ziel", "freigegeben", "uebung", "gewicht", "datum"]].reset_index(drop=True)


def gewichte_je_regel(stimmen: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Regel -> Tabelle (Zeilen = Entscheidungstage, Spalten = Maerkte) mit den mitgeschriebenen Gewichten."""
    return {regel: teil.pivot(index="datum", columns="ziel", values="gewicht").sort_index()
            for regel, teil in stimmen.groupby("regel")}


def unsicherheit(sharpe_jahr: float, tage: int) -> float:
    """Halbe Breite des 95-%-Bereichs um den gemessenen Jahres-Sharpe (Faustformel nach Lo, 2002)."""
    return v.sharpe_unsicherheit(sharpe_jahr, tage)


def werte_regel(gewichte: pd.DataFrame, kurse: dict[str, pd.DataFrame]) -> dict | None:
    """Eine Regel nachrechnen. gewichte: Entscheidungen je Abend. kurse: Tageskurse ihrer Maerkte.
    Rueckgabe None, wenn Kurse fehlen oder noch kein Handelstag nach der ersten Entscheidung liegt."""
    maerkte = list(gewichte.columns)
    if any(m not in kurse for m in maerkte):
        return None
    kalender = None
    for m in maerkte:                                # gemeinsame Handelstage aller Maerkte der Regel
        kalender = kurse[m].index if kalender is None else kalender.intersection(kurse[m].index)
    kalender = kalender[kalender >= gewichte.index[0]]
    if len(kalender) < 3:
        return None
    daten = {m: kurse[m].loc[kalender] for m in maerkte}
    # An Tagen ohne Eintrag (kein Lauf, Feiertag) gilt die letzte Entscheidung weiter
    g = gewichte.reindex(kalender.union(gewichte.index)).ffill().reindex(kalender).fillna(0.0)
    regel = v.simuliere(daten, g, KOSTEN).renditen.iloc[1:]          # Tag 1 = erste Ausfuehrung
    halten = v.simuliere(daten, pd.DataFrame(1.0 / len(maerkte), index=kalender, columns=maerkte),
                         KOSTEN).renditen.iloc[1:]
    eintraege = gewichte.index[gewichte.index >= kalender[0]]
    luecke = int(pd.Series(eintraege).diff().dt.days.max()) if len(eintraege) > 1 else 0
    tage = len(regel)
    s = v.sharpe(regel)
    return {"Tage": tage, "Rendite": float((1 + regel).prod() - 1), "Halten": float((1 + halten).prod() - 1),
            "Sharpe": s, "Unsicherheit": unsicherheit(s, tage),
            "Sharpe Halten": v.sharpe(halten), "Maerkte": len(maerkte), "groesste Luecke": luecke,
            "von": kalender[0], "bis": kalender[-1]}


def auswerten(stimmen: pd.DataFrame, kurse: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Alle Regeln nachrechnen. Eine Zeile je Regel; Regeln ohne Kurse stehen mit Hinweis dabei."""
    zeilen = []
    zuletzt = stimmen.sort_values("lauf").groupby("regel").last()
    frei = zuletzt["freigegeben"]
    uebung = zuletzt["uebung"] if "uebung" in zuletzt else frei * 0
    for regel, g in gewichte_je_regel(stimmen).items():
        e = werte_regel(g, kurse)
        if e is None:
            zeilen.append({"Regel": regel, "Hinweis": "keine Kurse oder noch kein Handelstag"})
            continue
        hinweis = []
        if e["Tage"] < MIN_TAGE_FUER_AUSSAGE:
            hinweis.append("zu kurz fuer eine Aussage")
        if e["groesste Luecke"] > MAX_LUECKE_TAGE:
            hinweis.append(f"Luecke von {e['groesste Luecke']} Tagen ohne Eintrag")
        stand = "ja" if int(frei[regel]) else "Uebung" if int(uebung[regel]) else "-"
        zeilen.append({"Regel": regel, "freigegeben": stand, **e, "Hinweis": "; ".join(hinweis)})
    return pd.DataFrame(zeilen)


def bericht(tabelle: pd.DataFrame) -> str:
    """Tabelle als Text, mit der Warnung zur Aussagekraft."""
    if tabelle.empty or "Tage" not in tabelle:
        return "Noch nichts auszuwerten: Es gibt keine Regel mit Kursen nach ihrer ersten Entscheidung."
    t = tabelle.dropna(subset=["Tage"]).copy()
    zeilen = [f"Schattenbetrieb von {t['von'].min().date()} bis {t['bis'].max().date()}", ""]
    anzeige = pd.DataFrame({
        "Regel": t["Regel"], "frei": t["freigegeben"], "Tage": t["Tage"].astype(int),
        "Rendite": t["Rendite"].map("{:+.1%}".format), "Halten": t["Halten"].map("{:+.1%}".format),
        "Sharpe": t["Sharpe"].map("{:+.2f}".format),
        "Unsicherheit": t["Unsicherheit"].map("+/- {:.1f}".format), "Hinweis": t["Hinweis"]})
    zeilen.append(anzeige.to_string(index=False))
    ohne = tabelle[tabelle["Tage"].isna()] if tabelle["Tage"].isna().any() else tabelle.iloc[0:0]
    for _, z in ohne.iterrows():
        zeilen.append(f"  {z['Regel']}: {z['Hinweis']}")
    tage = int(t["Tage"].max())
    zeilen += ["",
               "Lesehilfe:",
               "  frei              ja = Pruefung bestanden. Uebung = handelt mit Spielgeld, OHNE bestanden zu haben.",
               "                    - = laeuft nur im Schatten mit.",
               "  Rendite / Halten  Ergebnis der Regel und ihrer Maerkte bei einfachem Halten, nach Kosten.",
               "  Sharpe            Rendite geteilt durch Schwankung, auf ein Jahr gerechnet.",
               "  Unsicherheit      Der wahre Sharpe liegt mit 95 % Sicherheit irgendwo in Sharpe +/- diesem Wert."]
    if tage < MIN_TAGE_FUER_AUSSAGE:
        zeilen += ["",
                   f"ACHTUNG: Erst {tage} Handelstage. Das ist zu kurz, um gute von schlechten Regeln zu "
                   f"unterscheiden.",
                   "Die Unsicherheit ist groesser als jeder Unterschied in der Tabelle. Bitte keine Regel "
                   "deswegen aendern.",
                   f"Brauchbar wird die Auswertung fruehestens nach etwa {MIN_TAGE_FUER_AUSSAGE} Handelstagen "
                   f"(ein Jahr)."]
    return "\n".join(zeilen)


def demo() -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """Kuenstliche Stimmen und Kurse fuer den Funktionstest (sagt nichts ueber echte Maerkte)."""
    from backtest_mit_risiko import demo_daten
    kurse = demo_daten(["GLD", "SPY"], "2026-01-05", tage=120, seed=5)
    zeilen = []
    for i, tag in enumerate(kurse["GLD"].index[:-1]):
        lauf = f"{tag:%Y-%m-%d} 22:15"
        zeilen.append([lauf, "SMA 200 (GLD)", "Grundregel", "GLD", "XAUUSD", 0, float(i % 40 < 25), tag.date(), "", 0])
        zeilen.append([lauf, "SMA 200 (SPY)", "Grundregel", "SPY", "US500", 0, 1.0, tag.date(), "", 1])
    spalten = ["lauf", "regel", "bereich", "ziel", "mt5", "freigegeben", "gewicht", "datum", "fehler", "uebung"]
    roh = pd.DataFrame(zeilen, columns=spalten)
    roh["datum"] = pd.to_datetime(roh["datum"])
    return roh, kurse


def main(argv=None) -> str:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--demo", action="store_true")
    args = a.parse_args(argv)
    if args.demo:
        stimmen, kurse = demo()
        kopf = "KUENSTLICHE Stimmen und Kurse - nur Funktionstest\n"
    else:
        if not STIMMEN_DATEI.exists():
            text = (f"{STIMMEN_DATEI.name} gibt es noch nicht. Die Datei entsteht, sobald der taegliche Lauf\n"
                    f"  python paper_trading_mt5.py --handeln\nzum ersten Mal gelaufen ist. Vorher gibt es "
                    f"nichts auszuwerten.")
            print(text)
            return text
        stimmen = stimmen_lesen()
        if stimmen.empty:
            text = f"{STIMMEN_DATEI.name} enthaelt noch keine verwertbaren Zeilen."
            print(text)
            return text
        from alternativ.basis import lade_kurse
        start = (stimmen["datum"].min() - pd.Timedelta(days=7)).strftime("%Y-%m-%d")
        try:
            kurse = lade_kurse(sorted(stimmen["ziel"].unique()), start=start)
        except SystemExit as e:
            text = f"Kurse konnten nicht geladen werden ({e}). Internet pruefen."
            print(text)
            return text
        kopf = ""
    text = kopf + bericht(auswerten(stimmen, kurse))
    print(text)
    if not args.demo:
        BERICHT_DATEI.write_text(text, encoding="utf-8")
        print(f"\nGespeichert: {BERICHT_DATEI.name}")
    return text


if __name__ == "__main__":
    main()
