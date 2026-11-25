"""Archiviert und prüft Kapitalmaßnahmen für die registrierte Aktien-Ausbruchsstudie."""
import datetime as dt
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from echtdaten import archiv
from intraday.aktien_datencheck_alpaca import alpaca_kopf
from intraday.aktien_orb_regel import lade_aktienregel
from intraday.aktienpilot_datencheck import KUERZEL, ticker
from lauf_sperre import exklusiver_lauf


QUELLE = "alpaca_corporate_actions"
ENDPUNKT = "https://data.alpaca.markets/v1/corporate-actions"
ARTEN = ("forward_split", "reverse_split", "unit_split")
# Unabhängige Plausibilitätsprüfung gegen bekannte Aktienklassen und erste
# splitbereinigte Handelstage, einschließlich des Ex-Tags beider Alphabet-Klassen.
SPLIT_QUELLEN = {
    ("023135106", "2022-06-06"): "https://www.sec.gov/Archives/edgar/data/1018724/000110465922065872/tm2215904d1_8k.htm",
    ("02079K305", "2022-07-18"): "https://infomemo.theocc.com/infomemos?number=50542",
    ("02079K107", "2022-07-18"): "https://infomemo.theocc.com/infomemos?number=50543",
    ("88160R101", "2022-08-25"): "https://ir.tesla.com/press-release/tesla-announces-three-one-stock-split",
    ("67066G104", "2024-06-10"): "https://investor.nvidia.com/files/doc_downloads/2024/05/NVIDIA-2024-Stock-Split-FAQ.pdf",
}


def _zeitraum(regel):
    von, bis = regel.vorlauf_ab, regel.holdout - dt.timedelta(days=1)
    regel.daten_pruefen(von, bis)
    return von, bis


def _parameter(von, bis):
    symbole = set(KUERZEL.values())
    symbole.update(ticker(cusip, von) for cusip in KUERZEL)
    return {"symbols": ",".join(sorted(symbole)), "types": ",".join(ARTEN),
            "start": von.isoformat(), "end": bis.isoformat(), "region": "us",
            "data_quality": "all", "limit": 1000}


def _seiten(parameter, kopf):
    parameter = dict(parameter)
    tokens = set()
    while True:
        anfrage = Request(f"{ENDPUNKT}?{urlencode(parameter)}")
        for name, wert in kopf.items():
            anfrage.add_unredirected_header(name, wert)
        with urlopen(anfrage, timeout=30) as antwort:
            seite = json.load(antwort)
        if not isinstance(seite, dict) or not isinstance(seite.get("corporate_actions"), dict):
            raise ValueError("Alpaca lieferte kein gültiges Objekt corporate_actions.")
        yield seite["corporate_actions"]
        token = seite.get("next_page_token")
        if not token:
            return
        if not isinstance(token, str) or token in tokens:
            raise ValueError("Alpaca lieferte einen ungültigen oder wiederholten Seitenschlüssel.")
        tokens.add(token)
        parameter["page_token"] = token


def _norm_symbol(wert):
    return wert.strip().upper().replace("/", ".")


def _ereignisse(seiten, von, bis):
    """Ordnet Maßnahmen per CUSIP zu. Heutige Kürzel sind lediglich ein Gegencheck."""
    alias = {_norm_symbol(symbol): cusip for cusip, symbol in KUERZEL.items()}
    alias.update({_norm_symbol(ticker(cusip, von)): cusip for cusip in KUERZEL})
    gesehen = {}
    for seite in seiten:
        for gruppe, zeilen in seite.items():
            if not zeilen:
                continue
            if gruppe not in {art + "s" for art in ARTEN} or not isinstance(zeilen, list):
                raise ValueError(f"Unerwartete Alpaca-Ereignisgruppe {gruppe}.")
            for datensatz in zeilen:
                if not isinstance(datensatz, dict):
                    raise ValueError("Alpaca-Split hat ein unerwartetes Format.")
                kennung = datensatz.get("id")
                symbol = datensatz.get("symbol") or datensatz.get("old_symbol") or ""
                wirksamkeit = "effective_date" if gruppe == "unit_splits" else "ex_date"
                try:
                    tag = dt.date.fromisoformat(datensatz[wirksamkeit])
                except (KeyError, ValueError, TypeError):
                    raise ValueError(f"Unvollständiger Alpaca-Split für {symbol or 'unbekannt'} ({wirksamkeit} fehlt).") from None
                if not von <= tag <= bis:
                    continue
                cusips = {datensatz.get(feld) for feld in ("cusip", "old_cusip", "new_cusip")}
                passende = cusips & KUERZEL.keys()
                if not isinstance(kennung, str) or not kennung or not symbol or len(passende) != 1:
                    raise ValueError(f"Alpaca-Split für {symbol or 'unbekannt'} am {tag} ist keiner Aktienklasse eindeutig zugeordnet.")
                cusip, = passende
                beteiligte_symbole = (symbol, datensatz.get("new_symbol") or "")
                bekannte = {alias[s] for s in map(_norm_symbol, beteiligte_symbole) if s in alias}
                if bekannte != {cusip}:
                    raise ValueError(f"Ticker und CUSIP widersprechen sich beim Alpaca-Split für {symbol} am {tag}.")
                zeile = {"id": kennung, "cusip": cusip, "symbol": symbol, "art": gruppe,
                         "wirksam_am": tag.isoformat(), "datensatz": datensatz}
                if kennung in gesehen and gesehen[kennung] != zeile:
                    raise ValueError(f"Widersprüchliche Versionen des Alpaca-Splits für {symbol} am {tag}.")
                gesehen[kennung] = zeile
    return sorted(gesehen.values(), key=lambda z: (z["wirksam_am"], z["cusip"], z["id"]))


def _datumstabelle(ereignisse, von, bis):
    daten = {cusip: set() for cusip in KUERZEL}
    for ereignis in ereignisse:
        tag = dt.date.fromisoformat(ereignis["wirksam_am"])
        if ereignis["cusip"] not in daten or not von <= tag <= bis:
            raise ValueError("Das Split-Archiv enthält Daten außerhalb des registrierten Bereichs.")
        daten[ereignis["cusip"]].add(tag)
    for cusip, datum in SPLIT_QUELLEN:
        tag = dt.date.fromisoformat(datum)
        if von <= tag <= bis and tag not in daten[cusip]:
            raise ValueError(f"Der belegte Split für {KUERZEL[cusip]} am {datum} fehlt. Split-Abruf unvollständig.")
    return daten


def _name(von, bis):
    return f"aktien_orb_splits_{von}_{bis}"


def _lade(regel, ordner):
    von, bis = _zeitraum(regel)
    eintrag = archiv.stand_bis(QUELLE, _name(von, bis), ordner=ordner)
    if eintrag is None:
        raise FileNotFoundError("Split-Archiv fehlt. Zuerst python -m intraday.aktien_orb_splits ausführen.")
    inhalt = json.loads(archiv.lesen(eintrag, ordner=ordner))
    if (inhalt["anfrage"] != _parameter(von, bis) or inhalt["cusips"] != sorted(KUERZEL)):
        raise ValueError("Split-Archiv passt nicht zum registrierten Aktienuniversum oder Zeitraum.")
    daten = _datumstabelle(inhalt["splits"], von, bis)
    return daten, eintrag


def lade_splits(regel, *, ordner=None):
    """Vollständig geprüftes Archiv lesen, mit einem Eintrag je CUSIP."""
    return _lade(regel, ordner)[0]


def splitarchiv(regel, *, ordner=None):
    """Geprüften Archiveintrag mit SHA-256 für den Laufzettel liefern."""
    return _lade(regel, ordner)[1]


def archivieren(regel, *, ordner=None, seiten=None):
    """Fehlendes Split-Archiv abfragen. Bei Quellenfehlern wird nichts eingefroren."""
    von, bis = _zeitraum(regel)
    ordner = Path(ordner) if ordner is not None else archiv.ORDNER
    ordner.mkdir(parents=True, exist_ok=True)
    with exklusiver_lauf(ordner / "alpaca_aktien_orb_splits.lock"):
        vorhanden = archiv.stand_bis(QUELLE, _name(von, bis), ordner=ordner)
        if vorhanden is not None:
            return splitarchiv(regel, ordner=ordner)
        parameter = _parameter(von, bis)
        if seiten is None:
            seiten = _seiten(parameter, alpaca_kopf())
        ereignisse = _ereignisse(seiten, von, bis)
        _datumstabelle(ereignisse, von, bis)
        daten = {"anfrage": parameter, "cusips": sorted(KUERZEL), "splits": ereignisse,
                 "gegenbelege": [{"cusip": cusip, "tag": tag, "quelle": quelle}
                                  for (cusip, tag), quelle in SPLIT_QUELLEN.items()]}
        roh = json.dumps(daten, ensure_ascii=False, allow_nan=False, sort_keys=True).encode("utf-8")
        archiv.ablegen(QUELLE, _name(von, bis), roh, "json", adresse=ENDPUNKT,
                       hinweis="Split-Datum entsprechend Alpaca-Ex-Tag bzw. effective_date", ordner=ordner)
        return splitarchiv(regel, ordner=ordner)


def main():
    regel = lade_aktienregel()
    try:
        eintrag = archivieren(regel)
        splits = lade_splits(regel)
    except HTTPError as fehler:
        raise SystemExit(f"Alpaca-Abfrage für Kapitalmaßnahmen fehlgeschlagen (HTTP {fehler.code}).") from None
    except (URLError, TimeoutError):
        raise SystemExit("Alpaca-Marktdatenserver war für die Kapitalmaßnahmen nicht erreichbar.") from None
    except (KeyError, ValueError) as fehler:
        raise SystemExit(f"Split-Archiv unvollständig: {fehler}") from None
    for cusip, termine in splits.items():
        for tag in sorted(termine):
            print(f"{KUERZEL[cusip]} ({cusip}) · {tag}")
    print(f"Split-Archiv: {sum(map(len, splits.values()))} Klassenereignisse · {eintrag['datei']} · {eintrag['sha256']}")


if __name__ == "__main__":
    main()
