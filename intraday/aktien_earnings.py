"""Ereignisregister für US-Quartalszahlen. Keine Kurs- oder Renditeabfrage."""
import csv
import datetime as dt
from hashlib import sha256
from html import unescape
from io import StringIO
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from ereignisse import kalender
from intraday.aktien_orb_regel import lade_aktienregel
from intraday.aktienpilot_datencheck import KUERZEL, ticker
from unternehmen.edgar import ARCHIV_URL, SUBMISSIONS_URL, SecClient, SecFehler, cik10
from validierung import schreibe_sicher


ZIEL = Path(__file__).resolve().parent / "ergebnisse" / "aktien_earnings_sec.csv"
NY = ZoneInfo(kalender.ZONE)
ANNAHME = re.compile(r">\s*Accepted\s*</div>\s*<div[^>]*>\s*(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", re.I)
ITEM_202 = re.compile(r"(?<![\d.])2\.02(?![\d.])")
ITEM_701 = re.compile(r"(?<![\d.])7\.01(?![\d.])")
QUARTAL = re.compile(r"\bquarter(?:ly)?\b|\b(?:three|3)[\w ,–-]{0,28} months ended\b", re.I)
ERGEBNIS = re.compile(r"\b(?:results of (?:its )?operations|financial results|operating results|"
                      r"earnings (?:release|results)|sales and earnings)\b", re.I)
VEROEFFENTLICHUNG = re.compile(r"\b(?:issued|released|published|announced|announcing|reporting)\b", re.I)
FELDER = ("cik", "cusip", "ticker", "tag_ny", "sec_annahme_ny", "einreichung",
          "berichtsdatum", "accession", "items", "zeitfenster", "index_geprueft", "index_sha256",
          "inhalt_indiz", "dokument_sha256", "sec_index", "dokument")


def _reihen(client, cik, von, bis):
    def datei(name):
        return client.hole_json(SUBMISSIONS_URL.format(datei=name))

    quelle = datei(f"CIK{cik10(cik)}.json")["filings"]
    spalten = ("form", "items", "filingDate", "reportDate", "acceptanceDateTime", "accessionNumber",
               "primaryDocument")
    seiten = [quelle["recent"]]
    for alt in quelle.get("files", []):
        if alt["filingFrom"] <= bis and alt["filingTo"] >= von:
            seiten.append(datei(alt["name"]))
    for seite in seiten:
        for form, items, filed, report, accepted, accession, dokument in zip(*(seite[s] for s in spalten), strict=True):
            relevant = items and (ITEM_202.search(items) or (cik == 34088 and ITEM_701.search(items)))
            if form == "8-K" and relevant and von <= filed <= bis:
                yield filed, report, accepted, accession, items, dokument


def _timestamp(roh):
    if not roh:
        return None
    wert = dt.datetime.fromisoformat(roh)
    if wert.tzinfo is None:
        raise ValueError("SEC-API-Zeitstempel ohne Zeitzone.")
    return wert.astimezone(NY)


def _fenster(zeit):
    if zeit is None:
        return "sec_zeit_fehlt"
    tag = zeit.date()
    if not kalender.ist_handelstag(tag):
        return "tag_ohne_boersenhandel"
    uhr = zeit.time()
    if uhr < dt.time(9, 25):
        return "sec_vor_0925"
    if uhr < dt.time(9, 30):
        return "sec_0925_bis_0930"
    return "sec_nach_schluss" if uhr >= kalender.schlusszeit(tag) else "sec_waehrend_sitzung"


def _indexzeit(roh):
    m = ANNAHME.search(roh.decode("utf-8", errors="replace"))
    return dt.datetime.fromisoformat(m.group(1)).replace(tzinfo=NY) if m else None


def _inhalt(roh):
    """Technisches Indiz aus dem 8-K-Hauptdokument. Die Original-Pressezeit bleibt separat."""
    html = roh.decode("utf-8", errors="replace")
    text = " ".join(unescape(re.sub(r"<[^>]*>", " ", html)).split())
    # Die allgemeine Item-Überschrift allein ist kein Ergebnisbeleg.
    text = re.sub(r"Item\s+2\.02\s*[.:]?\s*Results (?:of|from) Operations and Financial Condition", "", text, flags=re.I)
    text = re.split(r"\bSIGNATURES?\b", text, maxsplit=1, flags=re.I)[0]
    if re.search(r"(?:production and deliveries|vehicle production|vehicle deliveries)", text, re.I):
        return "lieferzahlen_oder_produktion"
    bericht = ERGEBNIS.search(text) or (VEROEFFENTLICHUNG.search(text)
                                      and re.search(r"\b(?:news|press) release\b", text, re.I)
                                      and re.search(r"\b(?:results|earnings)\b", text, re.I))
    if QUARTAL.search(text) and bericht:
        if not VEROEFFENTLICHUNG.search(text):
            return "terminhinweis_oder_unklar"
        return "quartalsergebnis_indiz"
    return "unklar"


def erfassen(client, von, bis):
    ticker_sec = client.ticker_tabelle()
    emis = {}
    for cusip, symbol in KUERZEL.items():
        # Die spätere Zuordnung von XOM gehört zu einer anderen Registrantennummer.
        cik = 34088 if cusip == "30231G102" else ticker_sec[symbol.replace(".", "-")]["cik"]
        emis.setdefault(cik, cusip)  # Alphabet einmal, erste Aktienklasse nach Pilot-Rang
    ergebnisse = {}
    for cik, cusip in emis.items():
        for filed, report, accepted, accession, items, dokument in _reihen(client, cik, von, bis):
            zeit = _timestamp(accepted)
            tag = zeit.date() if zeit else dt.date.fromisoformat(filed)
            if not von <= tag.isoformat() <= bis:
                continue
            fenster = _fenster(zeit)
            url = ARCHIV_URL.format(cik=cik, accn=accession.replace("-", ""), dokument=accession + "-index.htm")
            original = ARCHIV_URL.format(cik=cik, accn=accession.replace("-", ""), dokument=dokument)
            index_geprueft, abdruck = "", ""
            inhalt, dokument_sha = "", ""
            if fenster == "sec_vor_0925":
                try:
                    roh = client.hole(url, unveraenderlich=True)
                    abdruck = sha256(roh).hexdigest()
                    autoritativ = _indexzeit(roh)
                    index_geprueft = "ja" if autoritativ == zeit else "abweichend_oder_fehlt"
                except SecFehler:
                    index_geprueft = "abruf_fehlt"
                if report == tag.isoformat():
                    try:
                        roh = client.dokument(cik, accession, dokument)
                        dokument_sha = sha256(roh).hexdigest()
                        inhalt = _inhalt(roh)
                    except SecFehler:
                        inhalt = "abruf_fehlt"
            ergebnisse[(cik, accession)] = dict(
                cik=cik, cusip=cusip, ticker=ticker(cusip, tag), tag_ny=tag.isoformat(),
                sec_annahme_ny=zeit.isoformat() if zeit else "", einreichung=filed, berichtsdatum=report,
                accession=accession, items=items, zeitfenster=fenster, index_geprueft=index_geprueft,
                index_sha256=abdruck, inhalt_indiz=inhalt, dokument_sha256=dokument_sha,
                sec_index=url, dokument=original)
    return sorted(ergebnisse.values(), key=lambda z: (z["tag_ny"], z["sec_annahme_ny"], z["ticker"]))


def main():
    regel = lade_aktienregel()
    von = regel.entwicklung_ab
    bis = regel.holdout - dt.timedelta(days=1)
    regel.replay_pruefen(von, bis)
    zeilen = erfassen(SecClient(), von.isoformat(), bis.isoformat())
    puffer = StringIO(newline="")
    csv_datei = csv.DictWriter(puffer, fieldnames=FELDER, lineterminator="\n")
    csv_datei.writeheader()
    csv_datei.writerows(zeilen)
    ZIEL.parent.mkdir(parents=True, exist_ok=True)
    schreibe_sicher(ZIEL, puffer.getvalue())
    print(f"{len(zeilen)} Meldungskandidaten, {len({z['cik'] for z in zeilen})} Emittenten.")
    print(ZIEL)


if __name__ == "__main__":
    main()
