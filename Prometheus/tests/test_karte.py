"""Tests für die Literaturkarte: Was ist gültig, was wird abgelehnt, und was darf sich nie ändern."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from Mnemosyne.core import digest
from Prometheus import karte as karten

ORDNER = Path(__file__).resolve().parents[1]
BEISPIEL = ORDNER / "beispiele" / "uebungskarte.json"


def echte_karte():
    """Eine gültige Karte für einen echten Artikel (Angaben für den Test erfunden)."""
    return {
        "schema": "prometheus-karte-v1", "contract_version": 1, "record_type": "publication",
        "id": "PRO-PUB-0007", "version": 1, "synthetic": False,
        "title": "Ein Testartikel", "citation": "Tester, T. (2019): Ein Testartikel. Testjournal 4(2), 5-9.",
        "authors": ["T. Tester"], "year": 2019, "edition": "journal_article", "peer_review": "verified",
        "doi": "10.1234/test.2019.7", "url": "https://example.org/artikel/7",
        "extraction": {"method": "assistant_suggestion", "by": "Assistent", "at": "2026-12-07", "basis": "full_text"},
        "idea_refs": ["I-20261129-1"],
        "claims": [{
            "id": "PRO-PUB-0007-C01", "statement": "Die Regel im Test schlug den Markt im Zeitraum der Autoren.",
            "claim_type": "empirical", "source_locations": [{"section": "4", "equation": "2"}],
            "reported_numbers": [{"name": "Sharpe", "value": 0.9, "unit": "dimensionless"},
                                 {"name": "Beobachtungen", "value": 1250, "unit": "Tage"}],
            "evidence": {"sample": {"start": "1990-01", "end": "2015-12-31"}, "costs": "net",
                         "replication": "supports", "data_availability": "paid"},
            "review_status": "verified", "review": {"by": "Awa", "at": "2026-12-07"},
        }],
    }


class KarteTest(unittest.TestCase):
    def fehler(self, karte):
        return "\n".join(karten.pruefe(karte))

    def test_die_uebungskarte_ist_gueltig(self):
        karte = karten.lade(BEISPIEL)
        self.assertEqual(karten.pruefe(karte), [])
        self.assertEqual(karten.zusammenfassung(karte), {"claims": 2, "draft": 1, "verified": 1, "rejected": 0})

    def test_die_uebungskarte_ist_eingefroren(self):
        """Die Übungskarte liegt nach dem ersten "demo" für immer in Registern. Ein geänderter Inhalt würde dort
        abgelehnt. Ein anderes Beispiel ist deshalb eine neue Datei mit neuer Kennung, nie eine Änderung dieser."""
        titel, body = karten.teile(karten.lade(BEISPIEL))
        self.assertEqual(digest({"title": titel, "body": body}),
                         "6825b2cba925b3b0568801e28f59be02671a1889ce3ccf101bd29990f73a874e")

    def test_der_registerinhalt_einer_echten_karte_ist_festgenagelt(self):
        """Fundort und Registerinhalt dürfen sich durch spätere Codeänderungen nicht verschieben, sonst würde eine
        unveränderte Kartendatei plötzlich als "anderer Inhalt" abgelehnt."""
        karte = echte_karte()
        karte.update(version=2, change_note="Seitenangabe der Fundstelle berichtigt.")
        self.assertEqual(karten.pruefe(karte), [])
        titel, body = karten.teile(karte)
        self.assertEqual(body["locator"], "doi:10.1234/test.2019.7")
        self.assertNotIn("title", body)
        self.assertEqual({name: wert for name, wert in body.items() if name != "locator"},
                         {name: wert for name, wert in karte.items() if name != "title"})
        self.assertEqual(digest({"title": titel, "body": body}),
                         "961a4153db6972490c94eee8692aadcc11a9f931c33b424b3e5183c791c10301")
        self.assertEqual(karten.pruefe(karten.karte_aus(titel, body)), [])     # der Rückweg ergibt wieder eine Karte
        ohne_doi = echte_karte()
        del ohne_doi["doi"]
        self.assertEqual(karten.fundort(ohne_doi), "https://example.org/artikel/7")

    def test_alle_mitgelieferten_karten_sind_gueltig_und_heissen_wie_ihre_kennung(self):
        dateien = sorted((ORDNER / "karten").glob("*.json"))
        self.assertIn("PRO-PUB-0001.json", [datei.name for datei in dateien])
        for datei in dateien:
            karte = karten.lade(datei)
            self.assertEqual(karten.pruefe(karte), [], datei.name)
            self.assertEqual((datei.stem, karte["synthetic"]), (karte["id"], False))

    def test_die_erste_echte_karte_ist_ein_ungepruefter_entwurf(self):
        """Die Karte zur Deflated Sharpe Ratio stammt aus den Planungsdokumenten, nicht aus dem Artikel. Bis ein
        Mensch sie mit dem Artikel verglichen hat, bleibt jede Behauptung ein Entwurf ohne Seitenzahl."""
        karte = karten.lade(ORDNER / "karten" / "PRO-PUB-0001.json")
        self.assertEqual((karte["extraction"]["method"], karte["extraction"]["basis"], karte["peer_review"]),
                         ("assistant_suggestion", "secondary_source", "unknown"))
        self.assertEqual(karten.fundort(karte), "doi:10.3905/jpm.2014.40.5.094")
        self.assertEqual({behauptung["review_status"] for behauptung in karte["claims"]}, {"draft"})
        self.assertFalse(any("page_label" in stelle for behauptung in karte["claims"]
                             for stelle in behauptung["source_locations"]))
        zahlen = {zahl["name"]: zahl["value"] for zahl in karte["claims"][1]["reported_numbers"]}
        self.assertEqual((zahlen["Deflated Sharpe Ratio der Autoren, gerundet"], zahlen["Unabhängige Versuche N"],
                          zahlen["Beobachtungen T"]), (0.9004, 100, 1250))

    def test_alle_fehler_kommen_auf_einmal_und_nennen_das_feld(self):
        karte = echte_karte()
        karte["year"] = "2019"
        karte["edition"] = "zeitschrift"
        karte["claims"][0]["evidence"]["costs"] = "brutto"
        probleme = karten.pruefe(karte)
        self.assertEqual(len(probleme), 3, probleme)
        for anfang in ("year: ", "edition: ", "claims[0].evidence.costs: "):
            self.assertTrue(any(zeile.startswith(anfang) for zeile in probleme), anfang)
        self.assertEqual(karten.pruefe([]), ["Karte: muss ein Objekt in geschweiften Klammern sein."])

    def test_unbekannte_felder_werden_auf_jeder_ebene_abgelehnt(self):
        for ort, name in (((), "abstract"), ((), "holdout"), (("claims", 0), "backtest"),
                          (("claims", 0), "replication_status"), (("claims", 0, "evidence"), "quote"),
                          (("claims", 0, "source_locations", 0), "text"), (("extraction",), "model"),
                          (("claims", 0, "review"), "score"), (("claims", 0, "reported_numbers", 0), "own_result")):
            karte = echte_karte()
            ziel = karte
            for schritt in ort:
                ziel = ziel[schritt]
            ziel[name] = "x"
            self.assertIn(f"{name}: dieses Feld kennt das Format nicht.", self.fehler(karte), name)

    def test_feste_felder_und_kennung(self):
        for name, wert in (("schema", "prometheus-karte-v2"), ("contract_version", 2), ("contract_version", True),
                           ("record_type", "claim"), ("id", "PRO-PUB-7"), ("id", "PUB-0007"), ("version", 0),
                           ("version", "1"), ("version", True), ("title", " Titel"), ("title", ""),
                           ("authors", []), ("authors", ["A", 3]), ("year", 1500), ("peer_review", "ja")):
            karte = echte_karte()
            karte[name] = wert
            self.assertIn(f"{name.split('[')[0]}", self.fehler(karte), (name, wert))
            self.assertTrue(karten.pruefe(karte), (name, wert))

    def test_nur_gewoehnliche_ziffern_und_speicherbare_zeichen(self):
        """Was "check" gültig nennt, muss das Register auch speichern können. Ziffern anderer Schriften und halbe
        Sonderzeichen würden erst dort scheitern, deshalb lehnt schon die Karte sie ab."""
        for ort, name, wert in (((), "id", "PRO-PUB-٠٠٠٧"), (("claims", 0), "id", "PRO-PUB-0007-C٠١"),
                                ((), "doi", "10.١٢٣٤/x"), ((), "idea_refs", ["I-٢٠٢٦١١٢٩-1"]),
                                (("extraction",), "at", "٢٠٢٦-12-07"),
                                (("claims", 0, "evidence", "sample"), "start", "١٩٩٠")):
            karte = echte_karte()
            ziel = karte
            for schritt in ort:
                ziel = ziel[schritt]
            ziel[name] = wert
            self.assertIn(name, self.fehler(karte), (name, wert))
        karte = echte_karte()
        karte["id"] = "PRO-PUB-٠٠٠٧"
        self.assertIn("id: muss PRO-PUB-", self.fehler(karte))
        for name in ("title", "citation"):
            karte = echte_karte()
            karte[name] = "Ein halbes \ud83d Zeichen"
            self.assertIn("Karte: enthält ein unvollständiges Sonderzeichen", self.fehler(karte), name)
            self.assertIn(f"{name}: hier steht das unvollständige Sonderzeichen.", self.fehler(karte), name)
        karte = echte_karte()
        karte["version"] = 1000
        self.assertIn("version: muss eine ganze Zahl von 1 bis 999 sein", self.fehler(karte))

    def test_beleglage_ist_pflicht_und_kennt_ein_ausdrueckliches_steht_nicht_drin(self):
        karte = echte_karte()
        del karte["claims"][0]["evidence"]
        self.assertIn("claims[0].evidence: fehlt.", self.fehler(karte))
        karte = echte_karte()
        del karte["claims"][0]["evidence"]["replication"]
        self.assertIn("claims[0].evidence.replication: fehlt.", self.fehler(karte))
        karte = echte_karte()
        karte["claims"][0]["evidence"] = {"sample": "not_reported", "costs": "not_reported",
                                          "replication": "not_searched", "data_availability": "unknown"}
        self.assertEqual(karten.pruefe(karte), [])
        for zeitraum in ("unbekannt", {"start": "2015", "end": "1990"}, {"start": "1990"},
                         {"start": "1990-13", "end": "2000"}, None):
            karte["claims"][0]["evidence"]["sample"] = zeitraum
            self.assertIn("claims[0].evidence.sample", self.fehler(karte), zeitraum)

    def test_ein_monat_als_ende_reicht_bis_zu_seinem_letzten_tag(self):
        karte = echte_karte()
        for start, ende in (("2015-12-31", "2015-12"), ("2015-03-30", "2015-03"), ("2016-02-29", "2016-02"),
                            ("9999-01", "9999-12")):
            karte["claims"][0]["evidence"]["sample"] = {"start": start, "end": ende}
            self.assertEqual(karten.pruefe(karte), [], (start, ende))
        for start, ende in (("2015-03-01", "2015-02"), ("2015-02-29", "2015-03"), ("2015-12", "2015-13")):
            karte["claims"][0]["evidence"]["sample"] = {"start": start, "end": ende}
            self.assertIn("claims[0].evidence.sample", self.fehler(karte), (start, ende))

    def test_bestaetigt_braucht_fundstelle_namen_und_datum(self):
        karte = echte_karte()
        karte["claims"][0]["source_locations"] = []
        self.assertIn("eine bestätigte Behauptung braucht mindestens eine Fundstelle", self.fehler(karte))
        karte = echte_karte()
        del karte["claims"][0]["review"]
        self.assertIn("claims[0].review: fehlt.", self.fehler(karte))
        karte = echte_karte()
        del karte["claims"][0]["review"]["at"]
        self.assertIn("claims[0].review.at: fehlt.", self.fehler(karte))
        karte = echte_karte()
        karte["claims"][0]["source_locations"] = [{"note": "irgendwo"}]
        self.assertIn("braucht mindestens eine Angabe aus", self.fehler(karte))

    def test_ein_entwurf_hat_keine_pruefung(self):
        karte = echte_karte()
        karte["claims"][0]["review_status"] = "draft"
        self.assertIn("ein Entwurf (draft) hat noch keine Prüfung", self.fehler(karte))
        del karte["claims"][0]["review"]
        self.assertEqual(karten.pruefe(karte), [])

    def test_ein_vorschlag_des_assistenten_kann_sich_nicht_selbst_bestaetigen(self):
        karte = echte_karte()
        karte["claims"][0]["review"]["by"] = "Assistent"
        self.assertIn("muss jemand anderes prüfen", self.fehler(karte))
        karte["claims"][0]["review_status"] = "rejected"
        self.assertIn("muss jemand anderes prüfen", self.fehler(karte))
        for name in ("assistent", "Assistent.", "ASSISTENT"):          # derselbe Name, nur anders geschrieben
            karte["claims"][0]["review"]["by"] = name
            self.assertIn("muss jemand anderes prüfen", self.fehler(karte), name)
        karte["claims"][0]["review"]["by"] = "Awa"
        self.assertEqual(karten.pruefe(karte), [])
        karte["claims"][0]["review"]["by"] = "Assistent"
        karte["extraction"]["method"] = "manual"                       # von Hand erfasst und selbst geprüft: erlaubt
        self.assertEqual(karten.pruefe(karte), [])

    def test_doi_und_link_werden_streng_geprueft_statt_berichtigt(self):
        for doi in ("https://doi.org/10.1234/test.2019.7", "doi:10.1234/test.2019.7", "10.1234/TEST.2019.7",
                    " 10.1234/test.2019.7", "10.12/x", 10.1234, "10.1234/test\x00x", "10.1234/te\x7fst",
                    "10.1234/te\x1b[31mst", "10.1234/te st", "10.1234/te\u200bst"):
            karte = echte_karte()
            karte["doi"] = doi
            self.assertIn("doi: bitte nur die DOI selbst und klein geschrieben", self.fehler(karte), doi)
        for url in ("http://example.org/a", "https://nutzer:geheim@example.org/a", "https://example.org:8443/a",
                    "ftp://example.org/a", "https://", "example.org/a", "https://example.org/a b", 7,
                    "https://example.org/artikel\n/7", "https://exam\nple.org/a", "https://example.org/a\tb",
                    "\x01https://example.org/a", "https://@example.org/a", "https://:@example.org/a",
                    "https://example.org:/a", "https://example.org/a\u00a0b", "https://example.org/übung",
                    "https://example.org/" + "a" * 481):
            karte = echte_karte()
            karte["url"] = url
            self.assertIn("url: muss ein Link mit https:// sein", self.fehler(karte), url)
        karte = echte_karte()
        karte["url"] = "https://example.org/" + "a" * 480              # genau 500 Zeichen: erlaubt
        self.assertEqual(karten.pruefe(karte), [])
        karte["doi"] = "10.1002/(sici)1096-9934(199906)19:4<377::aid-fut1>3.0.co;2-x"     # ältere DOI mit < und >
        self.assertEqual(karten.pruefe(karte), [])
        for url in ("https://doi.org/10.1234/test.2019.7", "https://dx.doi.org/10.1234/test.2019.7",
                    "https://www.doi.org/10.1234/test.2019.7", "https://DOI.ORG./10.1234/test.2019.7"):
            karte = echte_karte()
            karte["url"] = url
            self.assertIn("url: ist ein DOI-Link. Die DOI gehört ohne https://doi.org/ ins Feld doi.",
                          self.fehler(karte))
        karte = echte_karte()
        del karte["doi"], karte["url"]
        self.assertIn("eine echte Karte braucht doi oder url", self.fehler(karte))
        karte["locator"] = "doi:10.1234/test.2019.7"                   # nur der eigentliche Fehler wird genannt
        self.assertEqual(len(karten.pruefe(karte)), 1, karten.pruefe(karte))
        karte = echte_karte()
        karte["locator"] = "doi:10.1234/anders"
        self.assertIn("locator: wird aus doi oder url abgeleitet", self.fehler(karte))
        karte["locator"] = "doi:10.1234/test.2019.7"
        self.assertEqual(karten.pruefe(karte), [])

    def test_uebungskarte_und_echte_karte_lassen_sich_nicht_verwechseln(self):
        karte = echte_karte()
        karte["synthetic"] = True
        self.assertIn("synthetic: muss bei PRO-UEB-Karten true und bei PRO-PUB-Karten false sein", self.fehler(karte))
        karte = karten.lade(BEISPIEL)
        karte["synthetic"] = False
        self.assertIn("synthetic: muss bei PRO-UEB-Karten true", self.fehler(karte))
        karte = karten.lade(BEISPIEL)
        karte["doi"] = "10.1234/test.2019.7"
        self.assertIn("eine erfundene Übungskarte hat weder doi noch url", self.fehler(karte))
        karte = echte_karte()
        karte["synthetic"] = "false"
        self.assertIn("synthetic: muss true oder false sein", self.fehler(karte))

    def test_nummern_der_behauptungen_gehoeren_zur_karte_und_sind_eindeutig(self):
        karte = echte_karte()
        karte["claims"].append(copy.deepcopy(karte["claims"][0]))
        self.assertIn("claims[1].id: PRO-PUB-0007-C01 gibt es auf dieser Karte schon.", self.fehler(karte))
        karte["claims"][1]["id"] = "PRO-PUB-0008-C02"
        self.assertIn("claims[1].id: muss mit der Kennung der Karte beginnen", self.fehler(karte))
        karte["claims"][1]["id"] = "C02"
        self.assertIn("claims[1].id: muss aus der Kennung der Karte und -C01", self.fehler(karte))
        karte["claims"][1]["id"] = "PRO-PUB-0007-C02"
        self.assertEqual(karten.pruefe(karte), [])
        karte["claims"] = []                                           # ein Artikel ohne erfasste Behauptung ist erlaubt
        self.assertEqual(karten.pruefe(karte), [])

    def test_berichtigung_braucht_eine_begruendung(self):
        karte = echte_karte()
        karte["change_note"] = "Das gehört noch nicht hierher."
        self.assertIn("change_note: gehört erst zu einer Berichtigung", self.fehler(karte))
        karte = echte_karte()
        karte["version"] = 2
        self.assertIn("change_note: fehlt.", self.fehler(karte))
        karte["change_note"] = "zu kurz"
        self.assertIn("change_note: braucht 15 bis 800 Zeichen", self.fehler(karte))

    def test_namen_zahlen_und_ideenkarten(self):
        karte = echte_karte()
        karte["extraction"]["by"] = "jemand@example.org"
        self.assertIn("extraction.by: muss ein kurzer Name sein", self.fehler(karte))
        karte = echte_karte()
        karte["extraction"]["at"] = "07.12.2026"
        self.assertIn("extraction.at: muss ein Datum in der Form JJJJ-MM-TT sein", self.fehler(karte))
        for wert in ("0,9", True, float("inf"), float("nan"), None, 10 ** 400):
            karte = echte_karte()
            karte["claims"][0]["reported_numbers"][0]["value"] = wert
            self.assertIn("reported_numbers[0].value: muss eine Zahl sein", self.fehler(karte), wert)
        karte = echte_karte()
        karte["idea_refs"] = ["I-20261129-1", "Idee 3"]
        self.assertIn("idea_refs[1]: muss die Nummer einer Ideenkarte sein", self.fehler(karte))
        karte["idea_refs"] = ["I-20261129-1", "I-20261129-1"]
        self.assertIn("idea_refs: nennt eine Ideenkarte doppelt.", self.fehler(karte))

    def test_hinweise_nennen_die_schwachen_stellen_und_werden_nicht_gespeichert(self):
        karte = karten.lade(BEISPIEL)
        hinweise = karten.hinweise(karte)
        for satz in ("Erfundene Übungskarte, kein echter Artikel.", "C01: ohne Handelskosten berichtet.",
                     "C01: Replikationen nicht gesucht.", "C02: noch nicht von einem Menschen bestätigt (Entwurf).",
                     "C02: Testzeitraum der Autoren nicht berichtet.", "C02: unklar, ob man an die Daten kommt."):
            self.assertIn(satz, hinweise)
        self.assertNotIn("hinweise", json.dumps(karten.teile(karte)))
        gut = echte_karte()
        self.assertEqual(karten.hinweise(gut), [])                     # nichts zu bemängeln, also kein Hinweis
        gut["extraction"]["basis"] = "secondary_source"
        gut["claims"][0]["evidence"]["replication"] = "contradicts"
        self.assertEqual(karten.hinweise(gut), [
            "Die Karte beruht auf einer Quelle aus zweiter Hand, nicht auf dem Artikel selbst.",
            "C01: Replikationen widersprechen der Behauptung."])


class LadeTest(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.datei = Path(ordner.name) / "karte.json"

    def meldung(self, inhalt):
        self.datei.write_bytes(inhalt)
        with self.assertRaises(ValueError) as fehler:
            karten.lade(self.datei)
        return str(fehler.exception)

    def test_typische_anfaengerfehler_bekommen_eine_deutsche_meldung(self):
        self.assertIn("gibt es nicht", self.assert_fehlt())
        self.assertIn("kein gültiges JSON (Zeile 3, Spalte 3)", self.meldung(b'{\n  "id": "x"\n  "version": 1\n}'))
        self.assertIn("kein gültiges JSON", self.meldung(b'{"id": "x",}'))
        self.assertIn("als UTF-16 gespeichert", self.meldung('{"id": "x"}'.encode("utf-16")))
        self.assertIn("als UTF-16 gespeichert", self.meldung('{"id": "x"}'.encode("utf-16-le")))
        self.assertIn("nicht als UTF-8 gespeichert", self.meldung('{"title": "Üben"}'.encode("cp1252")))
        self.assertIn("muss ein JSON-Objekt", self.meldung(b"[1, 2]"))
        self.assertIn("steht doppelt in der Datei", self.meldung(b'{"id": "a", "id": "b"}'))
        self.assertIn("keine erlaubte Zahl", self.meldung(b'{"value": NaN}'))
        self.assertIn("größer als 64 KB", self.meldung(b'{"citation": "' + b"x" * 70000 + b'"}'))
        self.assertIn("mehr als 300 Stellen", self.meldung(b'{"value": 1' + b"0" * 400 + b"}"))
        self.assertIn("mehr als 300 Stellen", self.meldung(b'{"value": -' + b"9" * 301 + b"}"))
        self.datei.write_bytes(b'{"value": -' + b"9" * 300 + b"}")       # das Minus zählt nicht als Stelle
        self.assertEqual(karten.lade(self.datei)["value"], -int("9" * 300))

    def assert_fehlt(self):
        with self.assertRaises(ValueError) as fehler:
            karten.lade(self.datei.with_name("fehlt.json"))
        return str(fehler.exception)

    def test_eine_datei_mit_bom_aus_dem_windows_editor_wird_gelesen(self):
        self.datei.write_bytes(b"\xef\xbb\xbf" + BEISPIEL.read_bytes())
        self.assertEqual(karten.pruefe(karten.lade(self.datei)), [])


if __name__ == "__main__":
    unittest.main()
