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
import math
from pathlib import Path

import pandas as pd

FELDER = ["id", "erstellt_utc", "strategie", "version", "ticker", "basis_datum", "basis_kurs",
          "ziel_datum", "richtung", "wahrscheinlichkeit", "kommentar", "vorher_hash", "hash"]
AUSGANG_FELDER = ["id", "ausgewertet_utc", "ziel_kurs", "rendite", "treffer"]


def _hash(zeile: dict) -> str:
    inhalt = "|".join(str(zeile[f]) for f in FELDER if f != "hash")
    return hashlib.sha256(inhalt.encode("utf-8")).hexdigest()[:16]


class VorhersageGedaechtnis:
    def __init__(self, ordner: str | Path = "."):
        ordner = Path(ordner)
        self.datei = ordner / "vorhersagen.csv"
        self.ausgang_datei = ordner / "vorhersagen_ausgang.csv"

    # ------------------------------------------------------------- lesen
    def alle(self) -> pd.DataFrame:
        if not self.datei.exists():
            return pd.DataFrame(columns=FELDER)
        return pd.read_csv(self.datei, sep=";", dtype=str, keep_default_na=False)

    def ausgaenge(self) -> pd.DataFrame:
        if not self.ausgang_datei.exists():
            return pd.DataFrame(columns=AUSGANG_FELDER)
        return pd.read_csv(self.ausgang_datei, sep=";", dtype=str, keep_default_na=False)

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
        zeile = {
            "id": f"V{len(bisher) + 1:05d}",
            "erstellt_utc": jetzt.strftime("%Y-%m-%dT%H:%M:%S"),
            "strategie": strategie, "version": version, "ticker": ticker,
            "basis_datum": basis.isoformat(), "basis_kurs": f"{float(basis_kurs):.6g}",
            "ziel_datum": ziel.isoformat(), "richtung": str(int(richtung)),
            "wahrscheinlichkeit": "" if wahrscheinlichkeit is None else f"{wahrscheinlichkeit:.4f}",
            "kommentar": kommentar.replace(";", ",").replace("\n", " "),
            "vorher_hash": vorher,
        }
        zeile["hash"] = _hash(zeile)
        neu = not self.datei.exists()
        with open(self.datei, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FELDER, delimiter=";")
            if neu:
                w.writeheader()
            w.writerow(zeile)
        return zeile["id"]

    def pruefe_integritaet(self) -> list[str]:
        """Leere Liste = niemand hat alte Vorhersagen veraendert oder geloescht."""
        fehler, vorher = [], "start"
        for _, z in self.alle().iterrows():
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
            neu_datei = not self.ausgang_datei.exists()
            with open(self.ausgang_datei, "a", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=AUSGANG_FELDER, delimiter=";")
                if neu_datei:
                    w.writeheader()
                w.writerows(neue)
        return len(neue)

    def statistik(self, strategie: str | None = None) -> dict:
        """Wie gut sind die Vorhersagen wirklich?
        Trefferquote, p-Wert gegen Muenzwurf (50 %) und Brier-Score (Genauigkeit der Wahrscheinlichkeiten)."""
        v = self.alle().merge(self.ausgaenge(), on="id")
        if strategie:
            v = v[v["strategie"] == strategie]
        n = len(v)
        if n == 0:
            return {"ausgewertet": 0, "offen": len(self.alle()) - len(self.ausgaenge())}
        treffer = int(v["treffer"].astype(int).sum())
        # Exakter Binomialtest einseitig: P(mindestens so viele Treffer | reiner Zufall 50 %)
        p = sum(math.comb(n, k) for k in range(treffer, n + 1)) / 2 ** n
        ergebnis = {
            "ausgewertet": n,
            "offen": len(self.alle()) - len(self.ausgaenge()),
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
