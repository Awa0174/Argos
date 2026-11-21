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

Eine Stimme zaehlt fruehestens ab dem Tag, an dem der Lauf sie geschrieben hat (Spalte lauf), nicht
schon ab dem Tag ihrer Daten (Spalte datum). Sonst wirkte ein verspaeteter oder nachgeholter Lauf
rueckwirkend: Die Auswertung haette an Tagen gehandelt, an denen es die Stimme noch gar nicht gab.

Dieses Programm entscheidet nichts und aendert keine Freigabe. Es zeigt nur.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

import regeln as rg
import validierung as v

ORDNER = Path(__file__).parent
STIMMEN_DATEI = ORDNER / "regeln_stimmen.csv"
BERICHT_DATEI = ORDNER / "schatten_bericht.txt"
KOSTEN = v.KostenModell()
MIN_TAGE_FUER_AUSSAGE = 252      # darunter steht immer "zu kurz" dabei
MAX_LUECKE_TAGE = 10             # laenger ohne neuen Eintrag: als Luecke melden
MAX_GEWICHT = 3.0                # groesser ist kein Zielgewicht: Dann hat ein anderes Programm die Zahl veraendert
MAX_VERSPAETUNG_TAGE = 3         # Lauf mehr Tage nach dem Datum der Stimme (laenger als ein Wochenende): melden
PFLICHT_SPALTEN = ["lauf", "regel", "ziel", "freigegeben", "gewicht", "datum"]


class StimmenFehler(ValueError):
    """Die Stimmen-Datei ist so veraendert, dass sie sich nicht auswerten laesst (Text auf Deutsch)."""


def wirksam_ab(datum: pd.Series, lauf: pd.Series) -> pd.Series:
    """Ab welchem Tag eine Stimme zaehlt: ab dem Tag ihrer Daten (datum), fruehestens aber ab dem Tag, an dem
    der Lauf sie geschrieben hat (lauf). Die Stimme steht in der Auswertung an diesem Tag und wird, wie jede
    Entscheidung, zur naechsten Eroeffnung gehandelt.

    Fund der Bestandsaufnahme vom 21.11.2026: Vorher zaehlte nur 'datum'. Schrieb ein Lauf vom Freitag eine
    Stimme mit den Daten vom Dienstag, handelte die Auswertung schon ab Mittwoch danach, also zwei Tage bevor
    es die Stimme gab. Derselbe Fehler steckte in jedem Lauf, der die laufende Tageskerze noch nicht hatte.

    Bewusst vorsichtig: Laeuft das Programm an einem Tag ohne Handel (Wochenende), zaehlt die Stimme erst ab
    dem naechsten Handelstag und wird einen Tag spaeter gehandelt, als es moeglich gewesen waere. Genauer geht
    es erst mit einem Boersenkalender je Markt. Ohne lesbare Uhrzeit in 'lauf' bleibt es beim Datum."""
    datum = pd.to_datetime(datum)
    lauf_tag = pd.to_datetime(lauf, errors="coerce").dt.normalize()
    return datum.where(lauf_tag.isna() | (lauf_tag <= datum), lauf_tag)


def stimmen_lesen(datei: Path | None = None) -> pd.DataFrame:
    """regeln_stimmen.csv lesen (und, falls vorhanden, die Nachbardatei ..._nachtrag.csv).

    Zeilen ohne Gewicht (die Regel hatte an dem Abend einen Fehler) fallen weg. Jede Stimme bekommt die Spalte
    'wirksam' (siehe wirksam_ab). Gab es fuer denselben Tag mehrere Laeufe, zaehlt der letzte; bei gleicher
    Uhrzeit die Zeile, die weiter hinten steht.
    Zeilen, die sich nicht lesen lassen, werden NICHT geraten, sondern weggelassen und gezaehlt: Die
    Meldungen dazu stehen in  .attrs["hinweise"]  und kommen in den Bericht."""
    datei = Path(datei) if datei is not None else STIMMEN_DATEI      # erst beim Aufruf nachsehen, nicht beim Import
    if not datei.exists():
        raise FileNotFoundError(datei)
    teile, kaputt = [pd.DataFrame(columns=rg.STIMMEN_SPALTEN, dtype=object)], 0
    for quelle in (datei, rg.nachtrag_datei(datei)):
        if not quelle.exists():
            continue
        kopf, zeilen, schlecht = rg.protokoll_zeilen(quelle)
        if not kopf:                                 # leere Datei
            continue
        fehlt = [s for s in PFLICHT_SPALTEN if s not in kopf]
        if fehlt:
            raise StimmenFehler(
                f"{quelle.name} hat nicht mehr die erwartete Kopfzeile (es fehlt: {', '.join(fehlt)}).\n"
                "Wurde die Datei in einem anderen Programm veraendert und gespeichert (z. B. Excel)?\n"
                f"Die erste Zeile muss so aussehen: {';'.join(rg.STIMMEN_SPALTEN)}")
        teile.append(pd.DataFrame(zeilen, columns=kopf, dtype=object))
        kaputt += len(schlecht)
    roh = pd.concat(teile, ignore_index=True)
    hinweise = []
    if kaputt:
        hinweise.append(f"{kaputt} Zeile(n) haben eine falsche Zahl von Feldern (z. B. ein Lauf, der mitten im "
                        "Schreiben abbrach) und fehlen in der Auswertung.")

    def text(spalte: str) -> pd.Series:
        return roh[spalte].fillna("").astype(str).str.strip()

    roh = roh[text("gewicht") != ""]                 # ohne Gewicht: Die Regel hatte an dem Abend einen Fehler
    ohne_namen = (text("regel") == "") | (text("ziel") == "")
    if ohne_namen.any():
        hinweise.append(f"{int(ohne_namen.sum())} Zeile(n) ohne Regelname oder ohne Markt fehlen in der Auswertung.")
    roh = roh[~ohne_namen]
    gewicht = rg.protokoll_zahl(roh["gewicht"])
    datum, datum_deutsch = rg.protokoll_zeit(roh["datum"], rg.DATUM_FORMATE)
    lauf, lauf_deutsch = rg.protokoll_zeit(roh["lauf"], rg.ZEIT_FORMATE)
    unlesbar = gewicht.isna() | (gewicht.abs() > MAX_GEWICHT) | datum.isna()
    if unlesbar.any():
        beispiel = roh[unlesbar].iloc[0]
        hinweise.append(
            f"{int(unlesbar.sum())} Zeile(n) haben ein Datum oder ein Gewicht, das sich nicht sicher lesen laesst, "
            f"und fehlen in der Auswertung (Beispiel: Regel {beispiel['regel']}, datum '{beispiel['datum']}', "
            f"gewicht '{beispiel['gewicht']}'). Erlaubt sind nur JJJJ-MM-TT und TT.MM.JJJJ.")
    deutsch = int(((datum_deutsch | lauf_deutsch) & ~unlesbar).sum())
    if deutsch:
        hinweise.append(
            f"{deutsch} Zeile(n) stehen im deutschen Datumsformat (TT.MM.JJJJ). Die Datei wurde vermutlich in "
            "Excel gespeichert. Das Datum wurde richtig gelesen. Excel kann beim Speichern aber auch Zahlen "
            "veraendern; das laesst sich nicht sicher erkennen. Bitte die Datei nur ansehen, nie speichern.")
    aus = pd.DataFrame({
        "lauf": lauf, "regel": text("regel"), "ziel": text("ziel"),
        "freigegeben": pd.to_numeric(text("freigegeben"), errors="coerce").fillna(0).astype(int),
        "uebung": pd.to_numeric(text("uebung"), errors="coerce").fillna(0).astype(int),   # aeltere Datei: leer
        "gewicht": gewicht, "datum": datum, "wirksam": wirksam_ab(datum, lauf)})[~unlesbar]
    spaet = aus[(aus["wirksam"] - aus["datum"]).dt.days > MAX_VERSPAETUNG_TAGE]
    if len(spaet):
        b = spaet.iloc[0]
        hinweise.append(
            f"{len(spaet)} Stimme(n) wurden mehr als {MAX_VERSPAETUNG_TAGE} Tage nach dem Datum ihrer Daten "
            f"geschrieben (Beispiel: Regel {b['regel']}, Daten vom {b['datum']:%d.%m.%Y}, Lauf am "
            f"{b['wirksam']:%d.%m.%Y}). Die Daten der Regel waren an dem Abend alt, oder der Lauf wurde nachgeholt. "
            "Diese Stimmen zaehlen ab dem Tag des Laufs, nicht rueckwirkend.")
    # Der letzte Lauf zaehlt. Stabil sortieren: Bei gleicher Uhrzeit bleibt die Reihenfolge der Datei.
    aus = aus.sort_values("lauf", kind="stable", na_position="first")
    aus = aus.drop_duplicates(["regel", "ziel", "wirksam"], keep="last").reset_index(drop=True)
    # Gezaehlt wird erst jetzt: Eine Zeile ohne Uhrzeit, die einer mit Uhrzeit am selben Tag weicht, zaehlt nicht
    ohne_uhrzeit = int(aus["lauf"].isna().sum())
    if ohne_uhrzeit:
        hinweise.append(f"{ohne_uhrzeit} Zeile(n) haben in der Spalte lauf keine lesbare Uhrzeit. Sie zaehlen ab "
                        "ihrem Datum, also vielleicht schon, bevor es sie gab, und koennen die Auswertung besser "
                        "aussehen lassen. Gab es an einem Tag mehrere Laeufe, zaehlt eine Zeile mit lesbarer Uhrzeit "
                        "vor einer ohne, sonst die Zeile, die in der Datei weiter hinten steht.")
    aus.attrs["hinweise"] = hinweise
    return aus


def gewichte_je_regel(stimmen: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Regel -> Tabelle (Zeilen = Tage, ab denen die Stimme zaehlt, Spalten = Maerkte) mit den Gewichten.
    Fehlt die Spalte 'wirksam' (Tabelle nicht aus stimmen_lesen), wird sie hier aus lauf und datum gebildet."""
    if "wirksam" not in stimmen.columns:
        stimmen = stimmen.assign(wirksam=wirksam_ab(stimmen["datum"], stimmen["lauf"]) if "lauf" in stimmen.columns
                                 else pd.to_datetime(stimmen["datum"]))
        stimmen = stimmen.drop_duplicates(["regel", "ziel", "wirksam"], keep="last")
    return {regel: teil.pivot(index="wirksam", columns="ziel", values="gewicht").sort_index()
            for regel, teil in stimmen.groupby("regel")}


def unsicherheit(sharpe_jahr: float, tage: int) -> float:
    """Halbe Breite des 95-%-Bereichs um den gemessenen Jahres-Sharpe (Faustformel nach Lo, 2002)."""
    return v.sharpe_unsicherheit(sharpe_jahr, tage)


def werte_regel(gewichte: pd.DataFrame, kurse: dict[str, pd.DataFrame]) -> dict | str:
    """Eine Regel nachrechnen. gewichte: Entscheidungen je Abend. kurse: Tageskurse ihrer Maerkte.
    Rueckgabe: die Kennzahlen, oder ein Satz, warum es (noch) nichts zu rechnen gibt.

    Gezaehlt werden nur Tage, die durch Eintraege gedeckt sind: Schreibt die Regel (oder einer ihrer
    Maerkte) seit mehr als MAX_LUECKE_TAGE nichts mehr, endet die Auswertung am letzten Tag, an dem noch
    alle Maerkte einen Eintrag hatten. Sonst liefe die letzte Stimme endlos weiter und saehe aus wie
    ein Ergebnis der Regel."""
    maerkte = list(gewichte.columns)
    ohne = [m for m in maerkte if m not in kurse]
    if ohne:
        return f"keine Kurse fuer {', '.join(ohne)}"
    gemeinsam = None
    for m in maerkte:                                # gemeinsame Handelstage aller Maerkte der Regel
        gemeinsam = kurse[m].index if gemeinsam is None else gemeinsam.intersection(kurse[m].index)
    kalender = gemeinsam[gemeinsam >= gewichte.index[0]]
    if len(kalender) < 3:
        return "noch kein Handelstag nach dem ersten Eintrag"
    letzte = {m: gewichte[m].last_valid_index() for m in maerkte}
    letzter = min(letzte.values())                   # bis hierhin hatten ALLE Maerkte einen Eintrag
    stumm = (kalender[-1] - letzter).days > MAX_LUECKE_TAGE
    if stumm:
        kalender = kalender[kalender <= letzter]
        if len(kalender) < 3:
            return f"zu wenige Eintraege: seit {letzter:%d.%m.%Y} kein Eintrag mehr"
    daten = {m: kurse[m].loc[kalender] for m in maerkte}
    # An Tagen ohne Eintrag (kein Lauf, Feiertag) gilt die letzte Entscheidung weiter
    g = gewichte.reindex(kalender.union(gewichte.index)).ffill().reindex(kalender).fillna(0.0)
    regel = v.simuliere(daten, g, KOSTEN).renditen.iloc[1:]          # Tag 1 = erste Ausfuehrung
    halten = v.simuliere(daten, pd.DataFrame(1.0 / len(maerkte), index=kalender, columns=maerkte),
                         KOSTEN).renditen.iloc[1:]
    luecke = 0
    for m in maerkte:                                # je Markt: laengster Abstand zwischen zwei Eintraegen
        tage_m = gewichte[m].dropna().index
        tage_m = tage_m[(tage_m >= kalender[0]) & (tage_m <= kalender[-1])]
        if len(tage_m) > 1:
            luecke = max(luecke, int(pd.Series(tage_m).diff().dt.days.max()))
    im_fenster = gewichte.index[gewichte.index <= kalender[-1]]
    stumme = sorted(m for m in maerkte if (gemeinsam[-1] - letzte[m]).days > MAX_LUECKE_TAGE) if stumm else []
    tage = len(regel)
    s = v.sharpe(regel)
    return {"Tage": tage, "Rendite": float((1 + regel).prod() - 1), "Halten": float((1 + halten).prod() - 1),
            "Sharpe": s, "Unsicherheit": unsicherheit(s, tage),
            "Sharpe Halten": v.sharpe(halten), "Maerkte": len(maerkte), "groesste Luecke": luecke,
            "von": kalender[0], "bis": kalender[-1],
            "stumm seit": letzter if stumm else pd.NaT,
            "stumme Maerkte": stumme if len(stumme) < len(maerkte) else [],     # alle stumm: keine Namen noetig
            "ohne gemeinsamen Kurs": int((~im_fenster.isin(gemeinsam)).sum())}


def auswerten(stimmen: pd.DataFrame, kurse: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Alle Regeln nachrechnen. Eine Zeile je Regel; Regeln ohne Kurse stehen mit Hinweis dabei."""
    zeilen = []
    zuletzt = stimmen.sort_values("lauf", kind="stable").groupby("regel").last()
    frei = zuletzt["freigegeben"]
    uebung = zuletzt["uebung"] if "uebung" in zuletzt else frei * 0
    for regel, g in gewichte_je_regel(stimmen).items():
        e = werte_regel(g, kurse)
        if isinstance(e, str):
            zeilen.append({"Regel": regel, "Hinweis": e})
            continue
        hinweis = []
        if e["Tage"] < MIN_TAGE_FUER_AUSSAGE:
            hinweis.append("zu kurz fuer eine Aussage")
        if not pd.isna(e["stumm seit"]):
            wer = f" fuer {', '.join(e['stumme Maerkte'])}" if e["stumme Maerkte"] else ""
            hinweis.append(f"seit {e['stumm seit']:%d.%m.%Y} kein Eintrag mehr{wer}, Auswertung endet dort")
        if e["groesste Luecke"] > MAX_LUECKE_TAGE:
            hinweis.append(f"Luecke von {e['groesste Luecke']} Tagen ohne Eintrag")
        if e["ohne gemeinsamen Kurs"]:
            hinweis.append(f"{e['ohne gemeinsamen Kurs']} Entscheidung(en) an Tagen ohne Kurs aller Maerkte: "
                           "nicht oder erst spaeter gehandelt")
        stand = "ja" if int(frei[regel]) else "Uebung" if int(uebung[regel]) else "-"
        zeilen.append({"Regel": regel, "freigegeben": stand, **e, "Hinweis": "; ".join(hinweis)})
    return pd.DataFrame(zeilen)


def _warnung_zur_dauer(t: pd.DataFrame) -> list[str]:
    """Der laute Block am Ende: Reicht die Zeit schon fuer eine Aussage? Gemessen an den Regeln, die noch
    mitschreiben. Eine laengst verstummte Regel mit vielen Tagen darf die Warnung nicht ausschalten."""
    laufend = t[t["stumm seit"].isna()] if "stumm seit" in t else t
    if laufend.empty:
        ende = t["stumm seit"].max()
        return ["",
                f"ACHTUNG: Seit dem {ende:%d.%m.%Y} hat keine Regel mehr einen Eintrag. Die Auswertung endet dort.",
                "Laeuft der taegliche Lauf noch?  python paper_trading_mt5.py --handeln"]
    kurz = laufend[laufend["Tage"] < MIN_TAGE_FUER_AUSSAGE]
    if kurz.empty:
        return []
    if len(kurz) == len(laufend):
        anfang = f"ACHTUNG: Erst {int(laufend['Tage'].max())} Handelstage. Das ist zu kurz, um gute von " \
                 f"schlechten Regeln zu unterscheiden."
    else:
        von, bis = int(kurz["Tage"].min()), int(kurz["Tage"].max())
        spanne = str(von) if von == bis else f"{von} bis {bis}"
        anfang = (f"ACHTUNG: {len(kurz)} von {len(laufend)} laufenden Regeln haben erst {spanne} Handelstage. "
                  "Fuer sie ist es zu kurz fuer eine Aussage.")
    return ["", anfang,
            "In so kurzer Zeit sind die Unterschiede in der Tabelle vor allem Zufall. Bitte keine Regel "
            "deswegen aendern.",
            f"Brauchbar wird die Auswertung fruehestens nach etwa {MIN_TAGE_FUER_AUSSAGE} Handelstagen "
            f"(ein Jahr)."]


def bericht(tabelle: pd.DataFrame, hinweise: list[str] | tuple = ()) -> str:
    """Tabelle als Text, mit der Warnung zur Aussagekraft. hinweise: Meldungen von stimmen_lesen()."""
    datei = [f"ACHTUNG zur Datei {STIMMEN_DATEI.name}: {h}" for h in hinweise]
    if tabelle.empty or "Tage" not in tabelle:
        ohne = [f"  {z['Regel']}: {z['Hinweis']}" for _, z in tabelle.iterrows()] if "Regel" in tabelle else []
        return "\n".join(["Noch nichts auszuwerten: Es gibt keine Regel mit Kursen nach ihrer ersten Entscheidung."]
                         + ohne + ([""] + datei if datei else []))
    t = tabelle.dropna(subset=["Tage"]).copy()
    zeilen = [f"Schattenbetrieb von {t['von'].min().date()} bis {t['bis'].max().date()}", ""]
    if datei:
        zeilen += datei + [""]
    anzeige = pd.DataFrame({
        "Regel": t["Regel"], "frei": t["freigegeben"], "Tage": t["Tage"].astype(int),
        "Rendite": t["Rendite"].map("{:+.1%}".format), "Halten": t["Halten"].map("{:+.1%}".format),
        "Sharpe": t["Sharpe"].map("{:+.2f}".format),
        "Unsicherheit": t["Unsicherheit"].map("+/- {:.1f}".format), "Hinweis": t["Hinweis"]})
    zeilen.append(anzeige.to_string(index=False))
    for _, z in tabelle[tabelle["Tage"].isna()].iterrows():
        zeilen.append(f"  {z['Regel']}: {z['Hinweis']}")
    zeilen += ["",
               "Lesehilfe:",
               "  frei              ja = Pruefung bestanden. Uebung = handelt mit Spielgeld, OHNE bestanden zu haben.",
               "                    - = laeuft nur im Schatten mit. Gezeigt wird der Stand vom letzten Lauf.",
               "  Tage              Handelstage seit dem ersten Eintrag. Schreibt eine Regel nicht mehr mit,",
               "                    endet die Zaehlung an ihrem letzten Eintrag.",
               "  Rendite / Halten  Ergebnis der Regel und ihrer Maerkte bei einfachem Halten, nach Kosten.",
               "  Sharpe            Rendite geteilt durch Schwankung, auf ein Jahr gerechnet.",
               "  Unsicherheit      Der wahre Sharpe liegt mit etwa 95 % Sicherheit in Sharpe +/- diesem Wert.",
               "                    Das gilt, wenn die Tage voneinander unabhaengig sind. Bei echten Kursen ist",
               "                    der Bereich eher noch etwas breiter."]
    zeilen += _warnung_zur_dauer(t)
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
    hinweise = []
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
        try:
            stimmen = stimmen_lesen()
        except (StimmenFehler, OSError) as e:
            text = (f"{STIMMEN_DATEI.name} laesst sich nicht lesen.\n{e}" if isinstance(e, StimmenFehler) else
                    f"{STIMMEN_DATEI.name} laesst sich nicht oeffnen ({type(e).__name__}). Ist die Datei in "
                    f"einem anderen Programm offen (z. B. Excel)? Bitte dort schliessen und noch einmal starten.")
            print(text)
            return text
        hinweise = stimmen.attrs.get("hinweise", [])
        if stimmen.empty:
            text = "\n".join([f"{STIMMEN_DATEI.name} enthaelt noch keine verwertbaren Zeilen."]
                             + [f"ACHTUNG zur Datei: {h}" for h in hinweise])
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
    text = kopf + bericht(auswerten(stimmen, kurse), hinweise)
    print(text)
    if not args.demo:
        try:
            BERICHT_DATEI.write_text(text, encoding="utf-8")
            print(f"\nGespeichert: {BERICHT_DATEI.name}")
        except OSError as e:
            print(f"\nHINWEIS: {BERICHT_DATEI.name} konnte nicht gespeichert werden ({type(e).__name__}). "
                  "Der Bericht steht oben. Ist die Datei in einem anderen Programm offen?")
    return text


if __name__ == "__main__":
    main()
