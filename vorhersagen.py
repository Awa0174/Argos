"""
18  Prediction Memory - das Gedaechtnis fuer Vorhersagen
=======================================================

Jede Vorhersage wird VORHER mit Zeitstempel gespeichert und spaeter mit dem
tatsaechlichen Ausgang verglichen. So kann sich niemand (auch die KI nicht)
nachtraeglich "eigentlich hatte ich recht" einreden.

Zwei Dateien:
  vorhersagen.csv          - nur anhaengen, nie aendern. Jede Zeile enthaelt einen
                             Pruefwert (Hash) der Zeile davor. Wird eine alte Zeile
                             veraendert oder geloescht, faellt das bei pruefe_integritaet() auf.
  vorhersagen_ausgang.csv  - die Ergebnisse, die auswerten() spaeter eintraegt.

Bricht ein Lauf mitten im Schreiben ab (Strom weg, Absturz), bleibt eine halbe Zeile am Ende stehen. Sie
zaehlt nicht als Vorhersage und wird nie veraendert: Die naechste Zeile beginnt in einer neuen Zeile, und
pruefe_integritaet() nennt die halbe Zeile. Eine leere Datei bekommt beim naechsten Eintrag ihre Kopfzeile.

Beispiel:
    from vorhersagen import VorhersageGedaechtnis
    g = VorhersageGedaechtnis()
    g.speichern("SMA200", "SPY", basis_datum="2026-11-16", basis_kurs=590.1,
                ziel_datum="2026-12-16", richtung=+1, wahrscheinlichkeit=0.6)
    ...einen Monat spaeter...
    g.auswerten(schlusskurse)        # dict Ticker -> Series der Schlusskurse
    print(g.statistik())
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import math
import os
import re
from pathlib import Path

import pandas as pd

FELDER = ["id", "erstellt_utc", "strategie", "version", "ticker", "basis_datum", "basis_kurs",
          "ziel_datum", "richtung", "wahrscheinlichkeit", "kommentar", "vorher_hash", "hash"]
AUSGANG_FELDER = ["id", "ausgewertet_utc", "ziel_kurs", "rendite", "treffer"]


def _hash(zeile: dict) -> str:
    inhalt = "|".join(str(zeile[f]) for f in FELDER if f != "hash")
    return hashlib.sha256(inhalt.encode("utf-8")).hexdigest()[:16]


def _vollstaendig(werte: list[str], felder: list[str]) -> bool:
    """Ist das eine ganze Zeile? Eine halbe Zeile hat weniger Felder, oder ihr letztes Feld ist abgeschnitten:
    Der Pruefwert hat dann keine 16 Zeichen. Bei den Ausgaengen ist das letzte Feld 0 oder 1."""
    if len(werte) != len(felder):
        return False
    if felder is FELDER:
        return re.fullmatch(r"[0-9a-f]{16}", werte[-1]) is not None
    return werte[-1] in ("0", "1")


def _zerlegen(roh: bytes) -> list[str] | None:
    """Eine Zeile (ohne Zeilenende) in ihre Felder zerlegen. None: Sie ist kein gueltiger Text (zum Beispiel
    mitten in einem Umlaut abgeschnitten)."""
    try:
        return next(csv.reader([roh.decode("utf-8")], delimiter=";"), [])
    except (UnicodeDecodeError, csv.Error):
        return None


MAX_ZEILEN_IM_FELD = 20                              # so viele Zeilenenden darf ein Feld aelterer Dateien haben
_ZEILENANFANG = re.compile(rb"(?:V\d+|id);")          # so beginnt eine Zeile (oder die Kopfzeile)


def _ohne_cr(z: bytes) -> bytes:
    return z[:-1] if z.endswith(b"\r") else z


def _lesen(datei: Path, felder: list[str]) -> tuple[pd.DataFrame, list[str], bool]:
    """Die Datei Zeile fuer Zeile lesen. Rueckgabe: (die ganzen Zeilen als Tabelle mit Text-Spalten,
    die halben oder kaputten Zeilen mit Nummer, gibt es eine Kopfzeile?). Eine fehlende oder leere Datei
    ergibt eine leere Tabelle. Kaputte Zeilen werden uebersprungen, nicht repariert.
    Gelesen wird als Bytes und getrennt nur am Zeilenende (\n): So macht ein abgeschnittenes Zeichen nur seine
    eigene Zeile kaputt, und ein \r in einem Feld (aeltere Dateien) trennt nichts. Ein BOM am Anfang (Excel,
    Editor) wird uebersprungen."""
    if not datei.exists():
        return pd.DataFrame(columns=felder), [], False
    roh = datei.read_bytes()
    if roh.startswith(b"\xef\xbb\xbf"):
        roh = roh[3:]
    roh_stuecke = roh.split(b"\n")                  # mit einem \r am Ende, falls die Zeile eins hatte
    stuecke = [_ohne_cr(z) for z in roh_stuecke]
    zeilen, kaputt, kopf, i = [], [], False, 0
    while i < len(stuecke):
        nummer, stueck = i + 1, stuecke[i]
        i += 1
        if not stueck.strip():
            continue
        werte = _zerlegen(stueck)
        if werte is not None and werte != felder and not _vollstaendig(werte, felder) \
                and stueck.count(b'"') % 2 == 1:
            # Ein Feld in Anfuehrungszeichen ueber mehrere Zeilen (aeltere Dateien): Die Stuecke werden so
            # zusammengesetzt, wie sie in der Datei stehen (auch mit \r\n im Feld), bis die Anfuehrungszeichen
            # aufgehen. Uebernommen wird das nur, wenn es eine ganze Zeile ergibt. Ein Stueck, das wie der Anfang
            # einer neuen Zeile aussieht, wird nie angehaengt: Sonst schluckte eine halbe Zeile die naechste ganze.
            zusammen, j = roh_stuecke[i - 1], i
            while j < len(stuecke) and j - i < MAX_ZEILEN_IM_FELD and not _ZEILENANFANG.match(stuecke[j]):
                zusammen, j = zusammen + b"\n" + roh_stuecke[j], j + 1
                if zusammen.count(b'"') % 2 == 0:
                    ganz = _zerlegen(_ohne_cr(zusammen))
                    if ganz is not None and _vollstaendig(ganz, felder):
                        werte, i = ganz, j
                    break
        if werte == felder:
            kopf = True
        elif werte is not None and _vollstaendig(werte, felder):
            zeilen.append(werte)
        else:
            kaputt.append(f"Zeile {nummer} ({stueck[:60].decode('utf-8', errors='replace')})")
    return pd.DataFrame(zeilen, columns=felder), kaputt, kopf


def _hoechste_nummer(*dateien: Path) -> int:
    """Die hoechste Vorhersage-Nummer (V00012 -> 12), die in irgendeiner Zeile steht, auch in einer kaputten.
    Die naechste Vorhersage bekommt die Nummer danach. So erbt eine neue Vorhersage nie die Nummer einer
    halben Zeile, deren Ausgang vielleicht schon eingetragen ist."""
    hoechste = 0
    for datei in dateien:
        if datei.exists():
            for treffer in re.finditer(rb"(?m)^(?:\xef\xbb\xbf)?V(\d+)", datei.read_bytes()):
                hoechste = max(hoechste, int(treffer.group(1)))
    return hoechste


def _sauber(text: str) -> str:
    """Zeichen, die eine Zeile trennen oder das Feld verlaengern koennten, durch harmlose ersetzen."""
    return re.sub(r"[\r\n\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]", " ", str(text)).replace(";", ",").replace('"', "'")


def _anhaengen(datei: Path, felder: list[str], zeilen: list[dict]) -> None:
    """Zeilen anhaengen. Endet die Datei mitten in einer Zeile (abgebrochenes Schreiben), beginnt die neue
    Zeile in einer eigenen Zeile. Fehlt die Kopfzeile (neue oder leere Datei), kommt sie zuerst."""
    _, _, kopf = _lesen(datei, felder)
    anfang = ""
    if datei.exists() and datei.stat().st_size > 0:
        with open(datei, "rb") as f:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                anfang = "\r\n"
    puffer = io.StringIO()
    w = csv.DictWriter(puffer, fieldnames=felder, delimiter=";")
    if not kopf:
        w.writeheader()
    w.writerows(zeilen)
    with open(datei, "a", encoding="utf-8", newline="") as f:
        f.write(anfang + puffer.getvalue())
        f.flush()
        os.fsync(f.fileno())


class VorhersageGedaechtnis:
    def __init__(self, ordner: str | Path = "."):
        ordner = Path(ordner)
        self.datei = ordner / "vorhersagen.csv"
        self.ausgang_datei = ordner / "vorhersagen_ausgang.csv"

    # ------------------------------------------------------------- lesen
    def alle(self) -> pd.DataFrame:
        return _lesen(self.datei, FELDER)[0]

    def ausgaenge(self) -> pd.DataFrame:
        return _lesen(self.ausgang_datei, AUSGANG_FELDER)[0]

    # --------------------------------------------------------- speichern
    def speichern(self, strategie: str, ticker: str, basis_datum, basis_kurs: float, ziel_datum,
                  richtung: int, wahrscheinlichkeit: float | None = None, version: str = "1",
                  kommentar: str = "", jetzt: dt.datetime | None = None) -> str:
        """Neue Vorhersage anhaengen. richtung: +1 = steigt, -1 = faellt.
        wahrscheinlichkeit: wie sicher (0.5 bis 1.0), optional.
        Gibt die ID zurueck."""
        jetzt = jetzt or dt.datetime.now(dt.timezone.utc)
        basis = pd.Timestamp(basis_datum).date()
        ziel = pd.Timestamp(ziel_datum).date()
        if richtung not in (1, -1):
            raise ValueError("richtung muss +1 oder -1 sein")
        if ziel <= jetzt.date():
            raise ValueError(f"Ziel-Datum {ziel} liegt nicht in der Zukunft. Rueckwirkende "
                             f"Vorhersagen sind wertlos und werden nicht gespeichert.")
        if basis > jetzt.date():
            raise ValueError("basis_datum liegt in der Zukunft - diese Daten kann es noch nicht geben.")
        if wahrscheinlichkeit is not None and not 0 <= wahrscheinlichkeit <= 1:
            raise ValueError("wahrscheinlichkeit muss zwischen 0 und 1 liegen")

        bisher = self.alle()
        vorher = bisher["hash"].iloc[-1] if len(bisher) else "start"
        nummer = max(len(bisher), _hoechste_nummer(self.datei, self.ausgang_datei)) + 1
        zeile = {
            "id": f"V{nummer:05d}",
            "erstellt_utc": jetzt.strftime("%Y-%m-%dT%H:%M:%S"),
            "strategie": _sauber(strategie), "version": _sauber(version), "ticker": _sauber(ticker),
            "basis_datum": basis.isoformat(), "basis_kurs": f"{float(basis_kurs):.6g}",
            "ziel_datum": ziel.isoformat(), "richtung": str(int(richtung)),
            "wahrscheinlichkeit": "" if wahrscheinlichkeit is None else f"{wahrscheinlichkeit:.4f}",
            "kommentar": _sauber(kommentar),
            "vorher_hash": vorher,
        }
        zeile["hash"] = _hash(zeile)
        _anhaengen(self.datei, FELDER, [zeile])
        return zeile["id"]

    def pruefe_integritaet(self) -> list[str]:
        """Leere Liste = niemand hat alte Vorhersagen veraendert oder geloescht, und keine Zeile ist halb.
        Eine halbe Zeile (abgebrochenes Schreiben) steht mit Nummer da. Sie unterbricht die Kette nicht, weil
        die Zeile danach an die letzte ganze Zeile anschliesst."""
        tabelle, kaputt, _ = _lesen(self.datei, FELDER)
        fehler = [f"{k}: unvollstaendig oder kaputt (zum Beispiel ein abgebrochenes Schreiben), zaehlt nicht mit"
                  for k in kaputt]
        vorher = "start"
        for _, z in tabelle.iterrows():
            z = z.to_dict()
            if z["vorher_hash"] != vorher:
                fehler.append(f"{z['id']}: Kette unterbrochen (Zeile davor geloescht oder veraendert)")
            if _hash(z) != z["hash"]:
                fehler.append(f"{z['id']}: Inhalt wurde nachtraeglich veraendert")
            vorher = z["hash"]
        return fehler

    # ---------------------------------------------------------- auswerten
    def auswerten(self, schlusskurse: dict[str, pd.Series],
                  jetzt: dt.datetime | None = None) -> int:
        """Traegt fuer alle faelligen Vorhersagen den Ausgang ein. Rueckgabe: Anzahl neu ausgewertet.
        Als Ziel-Kurs gilt der letzte Schlusskurs AM oder VOR dem Ziel-Datum."""
        jetzt = jetzt or dt.datetime.now(dt.timezone.utc)
        erledigt = set(self.ausgaenge()["id"])
        neue = []
        for _, v in self.alle().iterrows():
            if v["id"] in erledigt or v["ticker"] not in schlusskurse:
                continue
            kurse = schlusskurse[v["ticker"]].dropna()
            ziel = pd.Timestamp(v["ziel_datum"])
            if len(kurse) == 0 or kurse.index[-1] < ziel:
                continue                                  # noch nicht faellig
            ziel_kurs = float(kurse.loc[:ziel].iloc[-1])
            rendite = ziel_kurs / float(v["basis_kurs"]) - 1
            neue.append({"id": v["id"], "ausgewertet_utc": jetzt.strftime("%Y-%m-%dT%H:%M:%S"),
                         "ziel_kurs": f"{ziel_kurs:.6g}", "rendite": f"{rendite:.6f}",
                         "treffer": "1" if rendite * int(v["richtung"]) > 0 else "0"})
        if neue:
            _anhaengen(self.ausgang_datei, AUSGANG_FELDER, neue)
        return len(neue)

    def statistik(self, strategie: str | None = None) -> dict:
        """Wie gut sind die Vorhersagen wirklich?
        Trefferquote, p-Wert gegen Muenzwurf (50 %) und Brier-Score (Genauigkeit der Wahrscheinlichkeiten)."""
        alle, ausgaenge = self.alle(), self.ausgaenge()
        v = alle.merge(ausgaenge.drop_duplicates("id"), on="id")
        if strategie:
            v = v[v["strategie"] == strategie]
            alle = alle[alle["strategie"] == strategie]
        offen = int((~alle["id"].isin(ausgaenge["id"])).sum())
        n = len(v)
        if n == 0:
            return {"ausgewertet": 0, "offen": offen}
        treffer = int(v["treffer"].astype(int).sum())
        # Exakter Binomialtest einseitig: P(mindestens so viele Treffer | reiner Zufall 50 %)
        p = sum(math.comb(n, k) for k in range(treffer, n + 1)) / 2 ** n
        ergebnis = {
            "ausgewertet": n,
            "offen": offen,
            "Trefferquote": treffer / n,
            "p-Wert gegen Muenzwurf": p,
            "mittlere Rendite in Vorhersage-Richtung": float(
                (v["rendite"].astype(float) * v["richtung"].astype(int)).mean()),
        }
        mit_w = v[v["wahrscheinlichkeit"] != ""]
        if len(mit_w):
            w = mit_w["wahrscheinlichkeit"].astype(float)
            ergebnis["Brier-Score (0 = perfekt, 0.25 = Muenzwurf)"] = float(
                ((w - mit_w["treffer"].astype(int)) ** 2).mean())
        if n < 30:
            ergebnis["Hinweis"] = f"Erst {n} ausgewertet - unter 30 sagt die Trefferquote kaum etwas."
        return ergebnis
