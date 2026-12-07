"""Tests für Literaturkarten im Mnemosyne-Register: Was wird gespeichert, was abgelehnt, und was bleibt unberührt."""

import ast
import copy
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from Mnemosyne.core import Actor, ResearchError
from Mnemosyne.operations import verify
from Mnemosyne.registry import Registry
from Prometheus import integration
from Prometheus import karte as karten
from Prometheus.integration import aufnehmen, liste, status, zeige
from Prometheus.tests.test_karte import BEISPIEL, ORDNER, echte_karte

WURZEL = ORDNER.parent


class RegisterTest(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.ordner = Path(ordner.name)
        self.probe = self.ordner / "probe"
        # Kein Test darf je das wirkliche gemeinsame Register berühren.
        for stelle in (patch.dict(os.environ), patch("Mnemosyne.storage.RUNTIME", self.ordner / "daten")):
            stelle.start()
            self.addCleanup(stelle.stop)
        os.environ.pop("MNEMOSYNE_HOME", None)
        self.uebung = karten.lade(BEISPIEL)

    def fassungen(self, ordner):
        """Anzahl aller gespeicherten Fassungen je Art in einem Register."""
        db = sqlite3.connect(Path(ordner) / "research.sqlite")
        try:
            return dict(db.execute("SELECT o.kind, count(*) FROM versions v JOIN objects o ON o.id=v.id GROUP BY 1"))
        finally:
            db.close()

    def abgelehnt(self, karte, text, code=None, **ziel):
        with self.assertRaises(ValueError) as fehler:
            aufnehmen(karte, **ziel)
        self.assertIn(text, str(fehler.exception))
        self.assertIn("Es wurde nichts geschrieben.", str(fehler.exception))
        if code:
            self.assertEqual(fehler.exception.code, code)
        return str(fehler.exception)

    def zweite_fassung(self):
        karte = copy.deepcopy(self.uebung)
        karte.update(version=2, change_note="Die zweite Behauptung wurde am Artikel geprüft.")
        karte["claims"][1].update(review_status="rejected", review={"by": "Argos Pruefung", "at": "2026-12-08"})
        return karte


class AufnehmenTest(RegisterTest):
    def test_einmal_gespeichert_und_beim_zweiten_mal_unveraendert_erkannt(self):
        erst = aufnehmen(self.uebung, home=self.probe)
        noch = aufnehmen(self.uebung, home=self.probe)
        self.assertEqual((erst["status"], noch["status"]), ("created", "unchanged"))
        self.assertEqual(erst["publication_ref"], noch["publication_ref"])
        self.assertEqual((erst["id"], erst["version"], erst["profile"]), ("PRO-UEB-0001", 1, "fixture"))
        self.assertEqual(erst["claims"], {"claims": 2, "draft": 1, "verified": 1, "rejected": 0})
        self.assertEqual(self.fassungen(self.probe), {"project": 1, "publication": 1})
        zeile = Registry(self.probe, Actor("test.operator", "operator")).get(erst["publication_ref"]["id"])
        self.assertEqual((zeile["kind"], zeile["zone"], zeile["owner"]), ("publication", "A", "module.prometheus"))
        self.assertEqual(karten.pruefe(karten.karte_aus(zeile["title"], zeile["body"])), [])

    def test_ohne_ordner_geht_die_uebungskarte_ins_gemeinsame_uebungsregister(self):
        ergebnis = aufnehmen(self.uebung)
        self.assertEqual(Path(ergebnis["register"]), self.ordner / "daten" / "pilot")
        self.assertFalse((self.ordner / "daten" / "archiv").exists())

    def test_anderer_inhalt_unter_derselben_fassung_wird_abgelehnt(self):
        aufnehmen(self.uebung, home=self.probe)
        karte = copy.deepcopy(self.uebung)
        karte["year"] = 2021
        text = self.abgelehnt(karte, "Fassung 1 von PRO-UEB-0001 ist im Übungsregister schon mit anderem Inhalt",
                              "version_conflict", home=self.probe)
        self.assertIn("\"version\": 2 setzen", text)
        self.assertEqual(self.fassungen(self.probe), {"project": 1, "publication": 1})

    def test_eine_berichtigung_ist_eine_neue_fassung_desselben_eintrags(self):
        erst = aufnehmen(self.uebung, home=self.probe)
        neu = aufnehmen(self.zweite_fassung(), home=self.probe)
        self.assertEqual((neu["status"], neu["version"]), ("versioned", 2))
        self.assertEqual(neu["publication_ref"]["id"], erst["publication_ref"]["id"])
        self.assertEqual(neu["claims"]["rejected"], 1)
        self.assertEqual(self.fassungen(self.probe), {"project": 1, "publication": 2})
        # Beide Fassungen lassen sich unverändert noch einmal einreichen, die alte bleibt lesbar.
        self.assertEqual(aufnehmen(self.uebung, home=self.probe)["publication_ref"], erst["publication_ref"])
        self.assertEqual(aufnehmen(self.zweite_fassung(), home=self.probe)["status"], "unchanged")
        # Eine geänderte alte Fassung wird abgelehnt und nennt die nächste freie Nummer.
        karte = copy.deepcopy(self.uebung)
        karte["year"] = 2021
        self.assertIn("\"version\": 3 setzen", self.abgelehnt(karte, "Fassung 1 von", home=self.probe))

    def test_fassungen_lassen_sich_nicht_ueberspringen(self):
        karte = self.zweite_fassung()
        self.abgelehnt(karte, "die erste Fassung muss \"version\": 1 haben", home=self.probe)
        self.assertFalse(self.probe.exists())                          # auch kein leerer Ordner
        aufnehmen(self.uebung, home=self.probe)
        karte["version"] = 3
        self.abgelehnt(karte, "Die nächste Fassung ist 2, nicht 3.", home=self.probe)
        self.assertEqual(self.fassungen(self.probe), {"project": 1, "publication": 1})

    def test_eine_behauptung_darf_in_einer_neuen_fassung_nicht_verschwinden(self):
        aufnehmen(self.uebung, home=self.probe)
        karte = self.zweite_fassung()
        del karte["claims"][1]
        self.abgelehnt(karte, "darf keine Behauptung verschwinden (es fehlt: PRO-UEB-0001-C02)", home=self.probe)
        self.assertEqual(self.fassungen(self.probe), {"project": 1, "publication": 1})

    def test_derselbe_artikel_unter_einer_zweiten_kennung_wird_abgelehnt(self):
        aufnehmen(echte_karte(), home=self.probe)
        karte = echte_karte()
        karte["id"] = "PRO-PUB-0008"
        karte["claims"][0]["id"] = "PRO-PUB-0008-C01"
        self.abgelehnt(karte, "(doi:10.1234/test.2019.7) ist hier schon als PRO-PUB-0007 gespeichert",
                       "version_conflict", home=self.probe)
        karte["doi"] = "10.1234/test.2019.8"                           # ein anderer Artikel: angenommen
        self.assertEqual(aufnehmen(karte, home=self.probe)["status"], "created")
        self.assertEqual(self.fassungen(self.probe), {"project": 1, "publication": 2})

    def test_derselbe_artikel_wird_auch_erkannt_wenn_nur_eine_karte_die_doi_nennt(self):
        """Ein Arbeitspapier wird oft erst nur mit Link erfasst und später noch einmal mit DOI."""
        ohne_doi = echte_karte()
        ohne_doi["id"] = "PRO-PUB-0008"
        ohne_doi["claims"][0]["id"] = "PRO-PUB-0008-C01"
        del ohne_doi["doi"]
        for erst, dann, alt in ((echte_karte(), ohne_doi, "PRO-PUB-0007"), (ohne_doi, echte_karte(), "PRO-PUB-0008")):
            ordner = self.ordner / alt
            aufnehmen(erst, home=ordner)
            text = self.abgelehnt(dann, f"ist hier schon als {alt} gespeichert", "version_conflict", home=ordner)
            self.assertIn("Derselbe Artikel (https://example.org/artikel/7)", text)       # genannt wird, was gleich ist
            self.assertEqual(self.fassungen(ordner), {"project": 1, "publication": 1})
        # Übungskarten haben weder DOI noch Link: Zwei verschiedene gelten nie als derselbe Artikel.
        zweite = json.loads(json.dumps(self.uebung).replace("PRO-UEB-0001", "PRO-UEB-0002"))
        aufnehmen(self.uebung, home=self.probe)
        self.assertEqual(aufnehmen(zweite, home=self.probe)["status"], "created")

    def test_eine_alte_fassung_bleibt_wiederholbar_auch_wenn_ihre_doi_inzwischen_einer_anderen_karte_gehoert(self):
        aufnehmen(echte_karte(), home=self.probe)
        berichtigt = echte_karte()
        berichtigt.update(version=2, change_note="Die DOI war vertippt und ist jetzt richtig.", doi="10.1234/test.2019.9",
                          url="https://example.org/artikel/9")
        aufnehmen(berichtigt, home=self.probe)
        andere = echte_karte()
        andere["id"] = "PRO-PUB-0008"
        andere["claims"][0]["id"] = "PRO-PUB-0008-C01"
        self.assertEqual(aufnehmen(andere, home=self.probe)["status"], "created")
        self.assertEqual(aufnehmen(echte_karte(), home=self.probe)["status"], "unchanged")
        self.assertEqual(aufnehmen(berichtigt, home=self.probe)["status"], "unchanged")

    def test_unveraendert_heisst_zeichen_fuer_zeichen_derselbe_inhalt(self):
        aufnehmen(echte_karte(), home=self.probe)
        karte = echte_karte()
        karte["claims"][0]["reported_numbers"][1]["value"] = 1250.0     # gespeichert ist 1250
        self.abgelehnt(karte, "schon mit anderem Inhalt gespeichert", "version_conflict", home=self.probe)
        self.assertEqual(zeige("PRO-PUB-0007", home=self.probe)["body"]["claims"][0]["reported_numbers"][1]["value"],
                         1250)
        self.assertEqual(self.fassungen(self.probe), {"project": 1, "publication": 1})

    def test_was_das_register_nicht_speichern_kann_scheitert_vor_dem_ersten_schreiben(self):
        """Zwei Sicherungen hintereinander: Die Kartenprüfung lehnt solche Karten ab. Hätte sie einmal eine Lücke,
        scheitert die Karte trotzdem, bevor Register oder Projekt entstehen."""
        halb, ziffern = copy.deepcopy(self.uebung), echte_karte()
        halb["title"] = "Ein halbes \ud83d Zeichen"
        ziffern["id"] = "PRO-PUB-٠٠٠٧"
        for karte in (halb, ziffern):
            with self.assertRaises(karten.KartenFehler):
                aufnehmen(karte, home=self.probe)
            with patch.object(karten, "verlange_gueltig"), self.assertRaises(ResearchError):
                aufnehmen(karte, home=self.probe)
        self.assertFalse(self.probe.exists())

    def test_eine_ungueltige_karte_legt_kein_register_an(self):
        karte = copy.deepcopy(self.uebung)
        karte["abstract"] = "Ein Auszug aus dem Artikel."
        with self.assertRaises(karten.KartenFehler) as fehler:
            aufnehmen(karte, home=self.probe)
        self.assertEqual(fehler.exception.probleme, ["abstract: dieses Feld kennt das Format nicht."])
        self.assertFalse(self.probe.exists())


class SperrenTest(RegisterTest):
    def test_uebungskarten_kommen_nie_ins_forschungsregister(self):
        self.abgelehnt(self.uebung, "Eine erfundene Übungskarte gehört nicht ins Forschungsregister",
                       profile="research")
        self.abgelehnt(self.uebung, "gehört nicht ins Forschungsregister", profile="research", home=self.probe)
        self.assertEqual(list(self.ordner.iterdir()), [])

    def test_echte_karten_kommen_nie_ins_gemeinsame_uebungsregister(self):
        text = "Eine echte Karte kommt nicht ins gemeinsame Übungsregister"
        self.abgelehnt(echte_karte(), text)
        self.abgelehnt(echte_karte(), text, home=self.ordner / "daten" / "pilot")
        os.environ["MNEMOSYNE_HOME"] = str(self.probe)                 # kein ausdrücklich genannter Ordner
        self.abgelehnt(echte_karte(), text)
        self.assertEqual(list(self.ordner.iterdir()), [])

    def test_ins_forschungsregister_kommt_nur_eine_karte_mit_geprueftem_inhalt(self):
        karte = echte_karte()
        karte["claims"][0]["review_status"] = "draft"
        del karte["claims"][0]["review"]
        self.abgelehnt(karte, "erst, wenn mindestens eine Behauptung von einem Menschen geprüft ist",
                       profile="research")
        karte["claims"] = []
        self.abgelehnt(karte, "erst, wenn mindestens eine Behauptung", profile="research")
        self.assertEqual(list(self.ordner.iterdir()), [])
        ergebnis = aufnehmen(echte_karte(), profile="research")
        self.assertEqual((ergebnis["status"], ergebnis["profile"]), ("created", "research"))
        self.assertEqual(Path(ergebnis["register"]), self.ordner / "daten" / "archiv")
        self.assertFalse((self.ordner / "daten" / "pilot").exists())

    def test_die_mitgelieferte_entwurfskarte_laesst_sich_nicht_dauerhaft_speichern(self):
        entwurf = karten.lade(ORDNER / "karten" / "PRO-PUB-0001.json")
        self.abgelehnt(entwurf, "erst, wenn mindestens eine Behauptung von einem Menschen geprüft ist",
                       profile="research")
        self.abgelehnt(entwurf, "Eine echte Karte kommt nicht ins gemeinsame Übungsregister")
        self.assertEqual(list(self.ordner.iterdir()), [])
        self.assertEqual(aufnehmen(entwurf, home=self.probe)["status"], "created")       # nur zum Ausprobieren

    def test_der_weg_einer_echten_karte_vom_ausprobieren_bis_ins_forschungsregister(self):
        """Ausprobieren im Wegwerf-Ordner darf den Weg ins Forschungsregister nie verbauen: Dort ist die Karte neu
        und beginnt mit Fassung 1, egal wie oft sie vorher im Probeordner lag."""
        entwurf = echte_karte()
        entwurf["claims"][0]["review_status"] = "draft"
        del entwurf["claims"][0]["review"]
        self.assertEqual(aufnehmen(entwurf, home=self.probe)["status"], "created")
        geprueft = echte_karte()                                        # dieselbe Datei nach dem Vergleich mit dem Artikel
        text = self.abgelehnt(geprueft, "Fassung 1 von PRO-PUB-0007 ist in diesem Probeordner schon mit anderem "
                                        "Inhalt gespeichert", "version_conflict", home=self.probe)
        self.assertIn("einen neuen leeren --home-Ordner nehmen", text)
        self.assertNotIn("\"version\": 2", text)                       # dieser Rat würde in die Sackgasse führen
        self.assertEqual(aufnehmen(geprueft, home=self.ordner / "probe2")["status"], "created")
        self.assertEqual(aufnehmen(geprueft, profile="research")["status"], "created")
        berichtigt = echte_karte()
        berichtigt.update(version=2, change_note="Fundstelle der ersten Behauptung berichtigt.")
        berichtigt["claims"][0]["source_locations"] = [{"section": "5"}]
        self.assertEqual(aufnehmen(berichtigt, profile="research")["version"], 2)
        text = self.abgelehnt(echte_karte() | {"year": 2018}, "ist im Forschungsregister schon mit anderem Inhalt",
                              profile="research")
        self.assertIn("\"version\": 3 setzen", text)

    def test_der_feste_ordner_des_anderen_registers_ist_auch_mit_home_gesperrt(self):
        """Sonst entstünde dort ein Register der falschen Art, und das richtige ließe sich nie mehr anlegen."""
        daten = self.ordner / "daten"
        self.abgelehnt(self.uebung, "ist der feste Platz für das Forschungsregister", home=daten / "archiv")
        self.abgelehnt(echte_karte(), "ist der feste Platz für das Forschungsregister", home=daten / "archiv")
        self.abgelehnt(echte_karte(), "ist der feste Platz für das Übungsregister", profile="research",
                       home=daten / "pilot")
        os.environ["MNEMOSYNE_HOME"] = str(daten / "archiv")
        self.abgelehnt(self.uebung, "ist der feste Platz für das Forschungsregister")
        self.assertEqual(list(self.ordner.iterdir()), [])

    @unittest.skipIf(os.name == "nt", "Verknüpfungen brauchen unter Windows besondere Rechte")
    def test_ein_ordner_der_sich_nicht_aufloesen_laesst_wird_verstaendlich_abgelehnt(self):
        kreis = self.ordner / "kreis"
        kreis.symlink_to(kreis)
        for karte in (self.uebung, echte_karte()):
            # Python 3.11 und 3.12 scheitern beim Auflösen (ResearchError), 3.13 erst beim Anlegen (OSError).
            # Beides zeigt der Befehl als eine Zeile. Ein RuntimeError wäre dort ein Absturz mit Traceback.
            with self.assertRaises((ResearchError, OSError)):
                aufnehmen(karte, home=kreis)
        self.assertEqual([datei.name for datei in self.ordner.iterdir()], ["kreis"])

    def test_ein_register_der_anderen_art_bleibt_unberuehrt(self):
        Registry(self.probe, Actor("test.operator", "operator")).initialize("research")
        self.abgelehnt(self.uebung, "liegt ein Forschungsregister, diese Karte gehört in ein Übungsregister",
                       "version_conflict", home=self.probe)
        self.assertEqual(self.fassungen(self.probe), {})
        uebung = self.ordner / "uebung"
        aufnehmen(self.uebung, home=uebung)
        self.abgelehnt(echte_karte(), "liegt ein Übungsregister, diese Karte gehört in ein Forschungsregister",
                       "version_conflict", profile="research", home=uebung)
        self.assertEqual(self.fassungen(uebung), {"project": 1, "publication": 1})


class AnschlussTest(RegisterTest):
    def test_ein_register_anderer_module_bekommt_das_prometheus_projekt_erst_mit_der_ersten_karte(self):
        """So sieht der Laptop am ersten Tag aus: Das Register gibt es schon, Prometheus kennt es noch nicht."""
        operator = Registry(self.probe, Actor("test.operator", "operator"))
        operator.initialize("fixture")
        operator.project("Ein anderes Modul")
        self.assertIsNone(integration._projekt(self.probe))
        self.assertEqual(self.fassungen(self.probe), {"project": 1})
        aufnehmen(self.uebung, home=self.probe)
        self.assertEqual(self.fassungen(self.probe), {"project": 2, "publication": 1})
        self.assertEqual(integration._projekt(self.probe)["title"], "Prometheus · Literatur")

    def test_lesen_legt_nichts_an_und_kommt_mit_jedem_zustand_des_registers_zurecht(self):
        leer = {"zustand": "fehlt", "register": str(self.probe), "karten": 0, "behauptungen": 0, "bestaetigt": 0}
        self.assertEqual(status(home=self.probe), leer)
        self.assertEqual(liste(home=self.probe)["karten"], [])
        with self.assertRaises(ResearchError) as fehler:
            zeige("PRO-UEB-0001", home=self.probe)
        self.assertEqual(fehler.exception.code, "not_found")
        self.assertFalse(self.probe.exists())
        # Register anderer Module ohne Prometheus-Projekt: keine Karten, kein Fehler, nichts geschrieben.
        operator = Registry(self.probe, Actor("test.operator", "operator"))
        operator.initialize("fixture")
        operator.project("Ein anderes Modul")
        self.assertEqual(status(home=self.probe), leer | {"zustand": "ok"})
        self.assertEqual(status(profile="research", home=self.probe), leer | {"zustand": "anderes_profil"})
        with self.assertRaises(ResearchError) as fehler:
            zeige("PRO-UEB-0001", profile="research", home=self.probe)
        self.assertEqual(fehler.exception.code, "version_conflict")
        self.assertEqual(self.fassungen(self.probe), {"project": 1})
        aufnehmen(self.uebung, home=self.probe)
        aufnehmen(echte_karte(), home=self.probe)
        self.assertEqual(status(home=self.probe), leer | {"zustand": "ok", "karten": 2, "behauptungen": 3,
                                                           "bestaetigt": 2})
        self.assertEqual([zeile["body"]["id"] for zeile in liste(home=self.probe)["karten"]],
                         ["PRO-PUB-0007", "PRO-UEB-0001"])

    def test_als_karte_zaehlt_nur_was_prometheus_selbst_geschrieben_hat(self):
        ergebnis = aufnehmen(self.uebung, home=self.probe)
        fremd = Registry(self.probe, Actor("test.operator", "operator"))
        for body in ({"schema": karten.SCHEMA}, {"schema": karten.SCHEMA, "id": 7}):
            fremd.define(ergebnis["project_ref"]["id"], "publication", "Kein Eintrag von Prometheus",
                         body | {"citation": "Fremder Eintrag", "locator": "urn:test:fremd"})
        self.assertEqual(status(home=self.probe)["karten"], 1)
        self.assertEqual([zeile["body"]["id"] for zeile in liste(home=self.probe)["karten"]], ["PRO-UEB-0001"])
        self.assertEqual(aufnehmen(self.uebung, home=self.probe)["status"], "unchanged")
        # Hängt jemand anderes eine Fassung an eine Karte von Prometheus, zählt sie nicht mehr als geprüfte Karte,
        # und Prometheus schreibt in dieses Register nichts mehr, statt "gespeichert" zu melden.
        fremd.define(ergebnis["project_ref"]["id"], "publication", "Von fremder Hand geändert",
                     zeige("PRO-UEB-0001", home=self.probe)["body"], prior=ergebnis["publication_ref"])
        self.assertEqual(status(home=self.probe)["karten"], 0)
        for karte in (self.uebung, self.zweite_fassung()):
            self.abgelehnt(karte, "hat jemand anderes als Prometheus eine Karte geändert", "integrity_error",
                           home=self.probe)
        self.assertEqual(self.fassungen(self.probe), {"project": 1, "publication": 4})

    def test_zeige_nennt_bei_einer_echten_karte_das_forschungsregister(self):
        aufnehmen(self.uebung)
        with self.assertRaises(ResearchError) as fehler:
            zeige("PRO-PUB-0001")
        self.assertIn("Echte Karten liegen im Forschungsregister: --forschung anhängen.", str(fehler.exception))
        for kennung, ziel in (("PRO-UEB-0002", {}), ("PRO-PUB-0001", {"home": self.probe})):
            with self.assertRaises(ResearchError) as fehler:
                zeige(kennung, **ziel)
            self.assertNotIn("--forschung", str(fehler.exception))
        os.environ["MNEMOSYNE_HOME"] = str(self.ordner / "daten" / "pilot")     # --forschung führte in denselben Ordner
        with self.assertRaises(ResearchError) as fehler:
            zeige("PRO-PUB-0001")
        self.assertNotIn("--forschung", str(fehler.exception))

    def test_zeige_liefert_jede_fassung(self):
        aufnehmen(self.uebung, home=self.probe)
        aufnehmen(self.zweite_fassung(), home=self.probe)
        neu, alt = zeige("PRO-UEB-0001", home=self.probe), zeige("PRO-UEB-0001", 1, home=self.probe)
        self.assertEqual((neu["version"], neu["latest_version"], alt["version"], alt["latest_version"]), (2, 2, 1, 2))
        self.assertEqual(karten.karte_aus(alt["title"], alt["body"]), self.uebung | {"locator": alt["body"]["locator"]})
        for fassung in (0, 3, "1", True):
            with self.assertRaises(ResearchError):
                zeige("PRO-UEB-0001", fassung, home=self.probe)

    def test_prometheus_schreibt_nur_projekt_und_artikel_und_das_register_bleibt_stimmig(self):
        aufnehmen(self.uebung, home=self.probe)
        aufnehmen(self.zweite_fassung(), home=self.probe)
        aufnehmen(echte_karte(), home=self.probe)
        self.assertEqual(self.fassungen(self.probe), {"project": 1, "publication": 3})
        operator = Registry(self.probe, Actor("test.operator", "operator"))
        self.assertTrue(verify(operator)["ok"])
        self.assertEqual({zeile["owner"] for zeile in operator.search(kind="publication")}, {"module.prometheus"})

    def test_die_festen_namen_im_register_aendern_sich_nie(self):
        """Diese Namen stehen in jedem Register, das Prometheus benutzt hat. Wer sie ändert, findet dort weder
        Projekt noch Karten wieder. Deshalb stehen sie hier noch einmal ausgeschrieben."""
        self.assertEqual((integration.PROJECT_TITLE, integration.PROJECT_REQUEST, integration.OPERATOR,
                          integration.ADAPTER, integration.READER, karten.SCHEMA),
                         ("Prometheus · Literatur", "prometheus.project.v1", "prometheus.local.operator",
                          "module.prometheus", "prometheus.leser", "prometheus-karte-v1"))
        ergebnis = aufnehmen(self.uebung, home=self.probe)
        operator = Registry(self.probe, Actor("prometheus.local.operator", "operator"))
        projekt = operator.project("Prometheus · Literatur", request_id="prometheus.project.v1")
        self.assertEqual(projekt["id"], ergebnis["project_ref"]["id"])
        db = sqlite3.connect(self.probe / "research.sqlite")
        self.addCleanup(db.close)
        self.assertEqual(sorted(db.execute("SELECT actor, request_id FROM commands")),
                         [("module.prometheus", "prometheus.karte.PRO-UEB-0001.v1"),
                          ("prometheus.local.operator", "prometheus.project.v1")])

    def test_prometheus_laedt_nur_die_standardbibliothek_und_mnemosyne(self):
        """Finden und festhalten, nie testen: kein pandas, kein Backtest-Code, kein Netzwerkzugriff."""
        erlaubt = {"__future__", "argparse", "datetime", "json", "math", "pathlib", "re", "sqlite3", "sys",
                   "urllib.parse", "Mnemosyne", "Mnemosyne.core", "Mnemosyne.registry", "Mnemosyne.storage"}
        dateien = sorted(datei for datei in ORDNER.rglob("*.py") if "tests" not in datei.relative_to(ORDNER).parts)
        self.assertIn("integration.py", [datei.name for datei in dateien])
        for datei in dateien:
            for knoten in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))):
                if isinstance(knoten, ast.Import):
                    module = [name.name for name in knoten.names]
                elif isinstance(knoten, ast.ImportFrom):
                    module = [] if knoten.level else [knoten.module]    # mit Punkt: Dateien von Prometheus selbst
                    if knoten.module == "Mnemosyne":
                        self.assertEqual([name.name for name in knoten.names], ["storage"], datei.name)
                else:
                    continue
                for modul in module:
                    self.assertIn(modul, erlaubt, f"{datei.name} lädt {modul}")

    def test_der_abendlauf_kennt_prometheus_nicht(self):
        for name in ("taeglich.ps1", "paper_trading_mt5.py", "oberflaeche_daten.py"):
            self.assertNotIn("prometheus", (WURZEL / name).read_text(encoding="utf-8", errors="replace").lower(), name)

    def test_keine_kennung_im_register_haengt_an_einer_doi(self):
        with self.assertRaises(ResearchError):
            Actor("10.1234/test")                                      # ein Schrägstrich ist in Kennungen verboten
        ergebnis = aufnehmen(echte_karte(), home=self.probe)
        self.assertEqual(ergebnis["id"], "PRO-PUB-0007")


if __name__ == "__main__":
    unittest.main()
