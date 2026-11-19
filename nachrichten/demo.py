"""
Kuenstliche Nachrichtenwelt zum Ausprobieren und Testen (ohne Internet)
======================================================================

demo_welt() erzeugt Handelstage, einen Goldkurs und Meldungen, in denen alle Faelle vorkommen,
die der Motor erkennen soll:
  - Agenturmeldung (reuters.com) + woertliche Kopien auf anderen Seiten          (43, 44)
  - Folgeberichte, die die Agentur nennen, und solche mit eigenen Zitaten/Zahlen  (44)
  - amtliche Pressemitteilungen (federalreserve.gov) und Zeitungsmeldungen mit
    richtigen oder falschen Zahlen                                                (46)
  - Spekulationen, die tagelang wiederholt werden                                 (48)
  - Ereignisse, die zuerst auf Spanisch oder Deutsch gemeldet werden              (50)
  - spaet erfasste Meldungen und Meldungen nur mit Datum                          (45)
  - Goldkurs, der auf manche Nachrichten wie erwartet reagiert, auf andere nicht   (47, 49)

WICHTIG: Alles hier ist erfunden. Ergebnisse auf diesen Daten beweisen nur, dass der Code das
tut, was er soll - sie sagen NICHTS darueber, ob Nachrichten echte Kurse vorhersagen.
"""
from __future__ import annotations

from datetime import timedelta

import numpy as np
import pandas as pd

from nachrichten.meldung import Meldung, zeit_utc

KOPIER_SEITEN = ["finanzen-portal.example", "markets-daily.example", "news-aggregator.example", "yahoo.example"]


def _zeit(tag: pd.Timestamp, stunde_ny: float) -> pd.Timestamp:
    h, m = int(stunde_ny), int(round((stunde_ny % 1) * 60))
    return pd.Timestamp(zeit_utc(f"{tag.date()} {h:02d}:{m:02d}", naiv_ist="America/New_York"))


def demo_welt(tage: int = 260, seed: int = 7) -> dict:
    """-> {"handelstage", "gold" (Series), "meldungen" (list), "geplant" (DataFrame mit der Wahrheit)}"""
    rng = np.random.default_rng(seed)
    handelstage = pd.bdate_range("2025-11-03", periods=tage)
    rendite = rng.normal(0.0002, 0.009, tage)
    meldungen: list[Meldung] = []
    geplant = []

    def neu(titel, quelle, zeit, text="", sprache="en", **kw):
        # Wie ein Sammler, der regelmaessig abruft: erfasst wenige Minuten nach Erscheinen
        kw.setdefault("erfasst", zeit + timedelta(minutes=int(rng.integers(1, 6))))
        meldungen.append(Meldung(titel=titel, quelle=quelle, veroeffentlicht=zeit, text=text, sprache=sprache,
                                 url=f"https://{quelle}/{len(meldungen)}", herkunft="demo", **kw))
        return meldungen[-1]

    zins = 4.5
    for i, tag in enumerate(handelstage):
        if i < 70:
            continue                                   # Vorlauf fuer Schwankungs-Schaetzungen
        r = rng.random()
        # --- Zinsentscheid: Fed-Pressemitteilung + Agentur + Kopien + Folgeberichte ---------
        if i % 30 == 0:
            schritt = rng.choice([0.25, -0.25])
            zins += schritt
            richtung = "raise" if schritt > 0 else "lower"
            bp = int(abs(schritt) * 100)
            t0 = _zeit(tag, 14.0)
            neu("Federal Reserve issues FOMC statement", "federalreserve.gov", t0,
                f"The Committee decided to {richtung} the target range for the federal funds rate by 1/4 percentage "
                f"point to {zins - 0.25:g} to {zins:g} percent. Inflation remains somewhat elevated.")
            verb = "raises" if schritt > 0 else "cuts"
            agentur_text = (f"The Federal Reserve {verb[:-1]}d its benchmark interest rate by {bp} basis points on "
                            f"Wednesday to a range of {zins - 0.25:g} to {zins:g} percent, citing inflation.")
            a = neu(f"Fed {verb} interest rates by {bp} basis points", "reuters.com", t0 + timedelta(minutes=3), agentur_text)
            for k, seite in enumerate(KOPIER_SEITEN[: rng.integers(2, 5)]):
                neu(a.titel, seite, t0 + timedelta(minutes=10 + 7 * k), "(Reuters) - " + agentur_text)
            neu(f"Fed {verb} rates again", "zeitung-eins.example", t0 + timedelta(minutes=40),
                f"The Fed {verb} the interest rate, Reuters reported. Markets now await the next meeting.")
            falsch = round(abs(schritt) * 2, 2)
            neu(f"Fed {verb} rates by {falsch} points in surprise move", "eilmeldung.example", t0 + timedelta(minutes=8),
                f"The Federal Reserve {verb} the federal funds rate target range by {falsch} percentage point, citing inflation.")
            neu("Powell: further moves depend on data", "zeitung-zwei.example", t0 + timedelta(minutes=90),
                f'The Federal Reserve {verb} its interest rate. "We will stay attentive to inflation risks", Powell said. '
                f"Mortgage rates moved to {6.5 + schritt:.2f} percent.")
            # Erwartung fuer Gold: Zinssenkung gut (+1), Zinserhoehung schlecht (-1)
            reaktion = -schritt * 0.08 if rng.random() < 0.7 else schritt * 0.06   # 30 % Widerspruch
            rendite[i] += reaktion
            geplant.append({"tag": tag, "art": "zins", "erwartung_gold": int(-np.sign(schritt)),
                            "widerspruch": bool(np.sign(reaktion) == np.sign(schritt)), "agentur_id": a.id})
        # --- Spekulation, die mehrere Tage wiederholt wird ----------------------------------
        if i % 30 in (25, 26, 27, 28):
            neu("Fed could change interest rates at next meeting, analysts say", f"analyse{i % 3}.example",
                _zeit(tag, 9.5), "Analysts expect the Federal Reserve to move interest rates at its next meeting.")
        # --- Kupfer-Streik: zuerst Spanisch, dann Englisch, dann Deutsch ---------------------
        if r < 0.03:
            t0 = _zeit(tag, 6.0)
            neu("Huelga en la mina de cobre Escondida en Chile", "diario-chile.example", t0,
                "Los trabajadores de la mina de cobre iniciaron una huelga.", sprache="es")
            neu("Strike halts Chile copper mine Escondida", "reuters.com", t0 + timedelta(hours=2),
                "Workers at the Chilean copper mine went on strike.", erfasst=t0 + timedelta(hours=2, minutes=5))
            neu("Streik in chilenischer Kupfermine", "boersen-zeitung.example", t0 + timedelta(hours=4),
                "In der Kupfermine Escondida in Chile wird gestreikt.", sprache="de")
            geplant.append({"tag": tag, "art": "streik", "erwartung_gold": 0, "widerspruch": False, "agentur_id": None})
        # --- Goldmeldungen mit Stimmung -------------------------------------------------------
        if 0.03 <= r < 0.33:
            gut = rendite[i] > 0
            text = ("Gold prices rise as investors seek safety; the metal gained to a record high."
                    if gut else "Gold prices fall as the dollar strengthens; the metal slumped in New York trading.")
            neu(("Gold rises" if gut else "Gold falls") + f" on day {i}", "kitco.example", _zeit(tag, 15.5), text)
        # --- Unternehmens- und Konfliktmeldungen (fuer die Klassifikation) ------------------
        if 0.33 <= r < 0.38:
            neu("Retailer files for Chapter 11 bankruptcy protection", "reuters.com", _zeit(tag, 11.0),
                "The retailer filed for Chapter 11 bankruptcy after sales slumped.")
        if 0.38 <= r < 0.42:
            neu("Missile strike hits port; oil jumps", "apnews.com", _zeit(tag, 3.0),
                "A missile strike hit a major port. Oil prices jumped and gold rose on safe-haven demand.")
            rendite[i] += 0.01
        # --- Zeitprobleme: spaet erfasst und nur Datum bekannt ------------------------------
        if 0.42 <= r < 0.45:
            neu("EU agrees new sanctions package", "eu-nachrichten.example", _zeit(tag, 10.0),
                "The European Union agreed new sanctions.", erfasst=_zeit(tag, 18.0))
        if 0.45 <= r < 0.47:
            neu("Monatsbericht: Inflation sinkt", "statistik.example", pd.Timestamp(f"{tag.date()} 00:00", tz="UTC"),
                "Die Inflation sinkt auf 2,1 Prozent.", sprache="de", nur_datum=True, erfasst=_zeit(tag, 13.0))

    gold = pd.Series(2000 * np.exp(np.cumsum(rendite)), index=handelstage, name="GLD")
    return {"handelstage": handelstage, "gold": gold, "meldungen": meldungen, "geplant": pd.DataFrame(geplant)}
