from __future__ import annotations

import base64
import http.client
import json
import os
import sqlite3
import threading
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from Mnemosyne import Actor, Registry, ResearchError
from Mnemosyne.core import now, sha256, source_bytes
from Mnemosyne.integration import Aegis, module_record
from Mnemosyne.intelligence import Intelligence
from Mnemosyne.knowledge import Knowledge
from Mnemosyne.metaresearch import MetaResearch
from Mnemosyne.migration import migrate
from Mnemosyne.operations import backup, restore, verify
from Mnemosyne.pilot import WINDOW, create_pilot, pilot, replay
from Mnemosyne.server import build_server
from Mnemosyne.storage import reference


class FixtureCase(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.registry = Registry(self.root / "registry", Actor("test.operator", "operator"))
        self.registry.initialize()

    def actor(self, name, role, project=None):
        return Registry(self.registry.store.root, Actor(name, role, frozenset({project}) if project else None))

    def proof(self, run):
        return json.loads(self.registry.artifact_bytes(run["body"]["artifacts"]["manifest"]["id"]))

    def test_exact_pilot_and_duplicates(self):
        original = pilot(self.registry)
        repeat = replay(self.registry, original["id"], request_id="replay")
        self.assertEqual(pilot(self.registry)["id"], original["id"])
        self.assertEqual(replay(self.registry, original["id"], request_id="replay")["id"], repeat["id"])
        self.assertEqual(self.proof(repeat)["reproduction"]["status"], "exact")
        self.assertEqual(len(self.proof(repeat)["reproduction"]["comparison"]), 8)
        self.assertEqual([r["id"] for r in self.registry.duplicates(original["project"], original["id"])],
                         [repeat["id"]])
        self.assertAlmostEqual(Intelligence(self.registry).behavior(original["id"], repeat["id"])["return_correlation"],
                               1.0)
        self.assertTrue(verify(self.registry)["ok"])

    def test_freeze_and_amendment_with_original_preserved(self):
        experiment, inputs = create_pilot(self.registry)
        project, refs = experiment["project"], experiment["body"]
        before = self.registry.get(refs["protocol"]["id"])
        after = self.registry.define(project, "protocol", before["title"], {**before["body"], "seed": 77},
                                     prior=reference(before))
        amend = self.registry.register(project, refs["hypothesis"], reference(after),
                                       previous=refs["registration"], reason="Neuer Seed für eigene Untersuchung.")
        self.assertEqual(amend["body"]["previous"], refs["registration"])
        self.assertEqual(self.registry.get(before["id"], 1), before)
        with self.assertRaises(ResearchError):
            self.registry.start(experiment["id"], {**inputs, "seed": 77})
        with self.assertRaises(sqlite3.IntegrityError), self.registry.store.connect(write=True) as db:
            db.execute("UPDATE versions SET title='changed' WHERE id=?", (before["id"],))
        with self.assertRaises(ResearchError):
            self.registry.experiment(project, "Nachträglich", "confirmatory", refs["hypothesis"], reference(after),
                                     refs["dataset"], registration=refs["registration"])

    def test_failure_retention_and_competing_finalizations(self):
        experiment, inputs = create_pilot(self.registry)
        start = self.registry.start(experiment["id"], inputs, request_id="same-start")
        with self.assertRaises(ResearchError):
            self.registry.start(experiment["id"], {**inputs, "seed": 4}, request_id="same-start")
        self.assertEqual(self.registry.start(experiment["id"], inputs, request_id="same-start"), start)

        def finish(i):
            try:
                return self.registry.finalize(start["id"], "failed", "invalid", failures=["TECH-01"],
                                              reason="Erzwungener Testfehler.", request_id=f"terminal-{i}")
            except ResearchError as error:
                return error.code

        with ThreadPoolExecutor(4) as pool:
            result = list(pool.map(finish, range(4)))
        self.assertEqual(result.count("invalid_transition"), 3)
        final = self.registry.get(start["id"])
        self.assertEqual(final["body"]["outcome"], "invalid")
        self.assertEqual(self.registry.get(start["id"], 1)["body"]["status"], "started")
        self.assertEqual(len(self.registry.search(experiment["project"], kind="run", outcome="invalid")), 1)

    def test_protected_content_stays_out_of_search_graph_and_assistant(self):
        run = pilot(self.registry)
        project = run["project"]
        aegis = Aegis(self.actor("aegis.test", "validator", project))
        payload = {"contract_version": 1, "record_type": "validation_result", "id": "test-evidence",
                   "created_at": now(), "run": reference(run),
                   "payload": {"test": "unique secret fixture", "status": "pass"}}
        secret = aegis.record(project, payload)
        self.assertEqual(aegis.record(project, payload)["id"], secret["id"])
        with self.assertRaises(ResearchError):
            aegis.record(project, {**payload, "payload": {"test": "changed", "status": "pass"}})
        with self.assertRaises(ResearchError):
            aegis.record(project, {**payload, "id": "fixture-live", "record_type": "validation_decision",
                                   "payload": {"status": "approved", "scope": "test"}})
        reader = self.actor("reader", "researcher", project)
        self.assertEqual(reader.search(project, text="unique secret fixture"), [])
        self.assertNotIn(secret["id"], json.dumps(Knowledge(reader).graph(run["id"])))
        with self.assertRaisesRegex(ResearchError, "nicht gefunden"):
            reader.get(secret["id"])
        self.assertEqual(Intelligence(reader).assistant(project, "unique secret fixture")["sources"], [])

    def test_scientific_outcomes_have_separate_execution_states(self):
        experiment, inputs = create_pilot(self.registry)
        examples = (("completed", "rejected", "ECON-01"), ("completed", "inconclusive", "STAT-03"),
                    ("completed", "invalid", "DATA-02"), ("aborted", "aborted", "TECH-03"))
        for status, outcome, code in examples:
            with self.subTest(outcome=outcome):
                started = self.registry.start(experiment["id"], inputs)
                result = self.registry.finalize(started["id"], status, outcome, failures=[code],
                                                reason="Synthetischer Klassifikationstest.")
                self.assertEqual(result["body"]["status"], status)
                self.assertEqual(result["body"]["outcome"], outcome)
                self.assertEqual(result["body"]["failures"], [code])

    def test_holdout_consumed_only_once_and_no_generic_bytes(self):
        original, inputs = create_pilot(self.registry)
        project, refs = original["project"], original["body"]
        validator = self.actor("aegis.fixture-test", "validator", project)
        ds = self.registry.get(refs["dataset"]["id"])["body"]
        artifact = validator.artifact(project, "Geschützte Testdaten", b"fixture-holdout", zone="C")
        dataset = validator.define(project, "dataset", "Holdout", {**ds, "artifact": reference(artifact),
                                   "partition": "final_holdout"}, zone="C")
        p = self.registry.get(refs["protocol"]["id"])["body"]
        protocol = validator.define(project, "protocol", "Holdout-Plan", {**p, "dataset": reference(dataset)}, zone="C")
        reg = validator.register(project, refs["hypothesis"], reference(protocol))
        exp = validator.experiment(project, "Geschütztes Experiment", "confirmatory", refs["hypothesis"],
                                   reference(protocol), reference(dataset), registration=reference(reg),
                                   strategy=refs["strategy"])
        aegis = Aegis(validator)
        grant = aegis.reserve_holdout(project, exp["id"], request_id="reserve-one")
        with self.assertRaises(ResearchError):
            aegis.reserve_holdout(project, exp["id"], request_id="reserve-again")
        with self.assertRaises(ResearchError):
            validator.artifact_bytes(artifact["id"])
        start = validator.start(exp["id"], {**inputs, "holdout_reservation": reference(grant)})
        self.assertEqual(aegis.read_holdout(grant["id"], start["id"]), b"fixture-holdout")
        with self.assertRaises(ResearchError):
            aegis.read_holdout(grant["id"], start["id"])
        self.assertEqual(validator.get(grant["id"])["body"]["status"], "consumed")
        self.assertTrue(verify(self.registry)["ok"])

    def test_review_with_counterevidence(self):
        run = pilot(self.registry)
        previous = replay(self.registry, run["id"], request_id="replication")
        project = run["project"]
        knowledge = Knowledge(self.registry)
        support = knowledge.finding(project, reference(run), "Messwert stabil", "Fenster A", ["Fixture"])
        counter = knowledge.finding(project, reference(previous), "Vergleichsgrenze offen", "Fenster B", ["Fixture"])
        claim = knowledge.claim(project, "Synthetische These", "Fenster A", ["Fixture"], [reference(support)],
                                [reference(counter)])
        review = Knowledge(self.actor("peer", "reviewer", project))
        with self.assertRaises(ResearchError):
            review.review(project, reference(claim), "E3", "contested", "Fixture ist noch kein Marktbeleg.")
        version = review.review(project, reference(claim), "E1", "contested", "Testumgebung.")
        self.assertEqual(version["version"], 2)
        self.assertEqual(self.registry.get(claim["id"], 1)["body"]["status"], "under_review")
        self.assertEqual(knowledge.contradictions(project)[0]["scopes"], ["Fenster A", "Fenster B"])

    def test_similarity_structure_priority_and_source_bound_assistant(self):
        run = pilot(self.registry)
        project = run["project"]
        prior = self.registry.search(project, kind="strategy")[0]
        self.registry.define(project, "strategy", "Kopie", prior["body"])
        self.registry.define(project, "publication", "Studie zur Trendfolge", {
            "citation": "Fiktiver Beleg über Handelskosten", "locator": "fixture:1"})
        self.registry.define(project, "task", "Nächste Frage", {
            "question": "Wie wirken Kosten auf Momentum?", "readiness": .6, "effort": .1, "information_value": .8})
        engine = Intelligence(self.registry)
        self.assertTrue(engine.structural_duplicates(project, prior["id"])[0]["exact_structure"])
        self.assertTrue(engine.similar(project, "Momentum und Gebühren"))
        self.assertGreater(engine.priorities(project)[0]["score"], 0)
        self.assertTrue(all(x["kind"] != "hypothesis" for x in engine.assistant(project, "Trendfolge")["sources"]))
        with self.assertRaises(ResearchError):
            engine.assistant(project, "Trendfolge", provider=lambda _: {
                "suggestion": "Fiktive Quelle", "citations": ["invented"]})

    def test_migration_reports_unfinished_and_preserves_input(self):
        argos = self.root / "argos"
        argos.mkdir()
        (argos / "HYPOTHESEN.md").write_text("# Forschung\n\n## Entwurf\n", encoding="utf-8")
        journal = argos / "laufzettel_studien.jsonl"
        source = b'{"art":"LAUFZETTEL","lauf_id":"S-1"}\n{bad\n'
        journal.write_bytes(source)
        preview = migrate(self.registry, argos)
        self.assertEqual(preview["journals"][journal.name]["missing_terminal"], 1)
        self.assertEqual(len(preview["quarantine"]), 1)
        first = migrate(self.registry, argos, dry_run=False)
        measured = verify(self.registry)["events"]
        self.assertEqual(migrate(self.registry, argos, dry_run=False), first)
        self.assertEqual(verify(self.registry)["events"], measured)
        self.assertEqual(journal.read_bytes(), source)
        self.assertEqual(self.actor("reader", "researcher", first["project"]).search(text="S-1"), [])

    def test_oracle_and_module_contract(self):
        project = self.registry.project("Module")["id"]
        record = {"record_type": "source", "contract_version": 1, "source_id": "fixture-source",
                  "source_version": 1, "name": "Fixture", "kind": "macro", "base_url": "https://example.test/",
                  "license_note": "fixture", "recorded_at": now()}
        oracle = self.actor("module.oracle", "adapter", project)
        obj = module_record(oracle, project, "Oracle", record)
        self.assertEqual(module_record(oracle, project, "Oracle", record)["id"], obj["id"])
        with self.assertRaises(ResearchError):
            module_record(oracle, project, "Oracle", {**record, "contract_version": 2})
        with self.assertRaises(ResearchError):
            module_record(oracle, project, "Eden", {"contract_version": 1, "record_type": "simulation",
                                                   "id": "simulation-1", "version": 1})

    def test_meta_registration_assignment_and_premature_analysis(self):
        project = self.registry.project("Forschungsvergleich")["id"]
        meta = MetaResearch(self.registry)
        units = ["fixture-a", "fixture-b", "fixture-c", "fixture-d", "fixture-e", "fixture-f"]
        study = meta.register(project, "Synthetische Vergleichsprobe", units=units, seed=4,
                              budget_minutes=20, data_policy="Gleicher Fixture-Zugriff",
                              primary="elapsed_minutes", request_id="meta-design")
        self.assertEqual(meta.analyze(study["id"])["status"], "incomplete")
        for i, unit in enumerate(units):
            metrics = {"duplicate_attempts": 0, "reproductions_attempted": 1, "reproductions_successful": 1,
                       "elapsed_minutes": i + 10, "independent_confirmations": 0}
            meta.observe(study["id"], unit, metrics, contamination="none_reported", request_id=f"observation-{i}")
        report = meta.analyze(study["id"])
        self.assertEqual(report["groups"], {"baseline": 3, "mnemosyne": 3})
        self.assertEqual(report["status"], "descriptive")
        self.assertIsNotNone(report["difference"])

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_encrypted_restore_reconstitutes_pilot_and_rejects_bad_snapshot(self):
        run = pilot(self.registry)
        destination = self.root / "research.mnbackup"
        snapshot = backup(self.registry, destination)
        target = self.root / "recovered"
        recovered = restore(destination, target, expected_head=snapshot["audit_head"])
        self.assertEqual(recovered["events"], snapshot["events"])
        recovery_registry = Registry(target, self.registry.actor)
        result = replay(recovery_registry, run["id"], request_id="after-restore")
        manifest = json.loads(recovery_registry.artifact_bytes(result["body"]["artifacts"]["manifest"]["id"]))
        self.assertEqual(manifest["reproduction"]["status"], "exact")
        with zipfile.ZipFile(destination) as original, zipfile.ZipFile(self.root / "bad.mnb", "w") as corrupted:
            for name in original.namelist():
                corrupted.writestr(name, b"tampered" if name == "0/0" else original.read(name))
        bad_target = self.root / "invalid"
        with self.assertRaises(ResearchError):
            restore(self.root / "bad.mnb", bad_target)
        self.assertFalse(bad_target.exists())

    def test_dashboard_and_authenticated_api(self):
        run = pilot(self.registry)
        token, password = "test-adapter-token", "test-render-password"
        allowed = {sha256(token.encode()): Actor("app-adapter", "adapter", frozenset({run["project"]}))}
        server = build_server(self.registry.store.root, 0, password, actors=allowed)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)

        def request(method, path, auth=None, body=None):
            headers = {"Authorization": auth} if auth else {}
            if body is not None:
                headers["Content-Type"] = "application/json"
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, response.read()

        try:
            try:
                status, _ = request("GET", "/")
            except PermissionError as error:
                self.skipTest(f"Loopback-Zugriff durch die Testumgebung gesperrt: {error.errno}")
            self.assertEqual(status, 401)
            basic = "Basic " + base64.b64encode(f"mnemosyne:{password}".encode()).decode()
            self.assertIn(b"Mnemosyne", request("GET", "/", basic)[1])
            self.assertEqual(request("GET", "/app.js", basic)[0], 200)
            data = request("GET", f"/v1/runs/{run['id']}/manifest", basic)
            self.assertEqual(json.loads(data[1])["classification"], "synthetic-fixture")
            self.assertEqual(request("POST", "/v1/commands/search", basic, "{}")[0], 403)
            self.assertEqual(request("POST", "/v1/commands/search", f"Bearer {token}", "{}")[0], 200)
            self.assertEqual(request("POST", "/v1/commands/store_validation", f"Bearer {token}", "{}")[0], 403)
        finally:
            connection.close()
            server.shutdown()
            server.server_close()
            worker.join()


class SourceFingerprintTests(unittest.TestCase):
    def test_source_bytes_ignore_windows_line_endings(self):
        with TemporaryDirectory() as directory:
            unix, windows = Path(directory) / "unix.py", Path(directory) / "windows.py"
            unix.write_bytes(b"a = 1\nb = 2\n")
            windows.write_bytes(b"a = 1\r\nb = 2\r\n")
            self.assertEqual(source_bytes(unix), b"a = 1\nb = 2\n")
            self.assertEqual(sha256(source_bytes(unix)), sha256(source_bytes(windows)))


class SharedHomeTests(unittest.TestCase):
    def test_demo_keeps_working_after_a_code_change_and_never_overwrites_a_stored_pilot(self):
        from unittest.mock import patch

        from Mnemosyne import __main__ as cli
        from Mnemosyne import pilot as pilot_module
        from Mnemosyne.__main__ import demo, demo_run

        with TemporaryDirectory() as directory:
            first, key = demo_run(directory)
            self.assertEqual((first["body"]["status"], key), ("completed", "sma200-v1"))
            self.assertEqual(demo(directory)["id"], first["id"])                  # unveraendert: derselbe Lauf
            package, files = pilot_module.source_package()
            changed = (package, {**files, "validierung.py": "0" * 64})
            with patch.object(pilot_module, "source_package", return_value=changed), \
                    patch.object(cli, "source_package", return_value=changed):
                # Ohne eigenen Schluessel: ein eigener Lauf fuer den neuen Stand, beliebig oft wiederholbar.
                second, new_key = demo_run(directory)
                self.assertEqual(second["body"]["status"], "completed")
                self.assertNotEqual(second["id"], first["id"])
                self.assertRegex(new_key, r"^sma200-v1-[0-9a-f]{8}$")
                self.assertEqual(demo_run(directory), (second, new_key))
                # Mit eigenem Schluessel: eine Meldung, die sagt, wie es weitergeht.
                with self.assertRaises(ResearchError) as error:
                    demo(directory, key="sma200-v1")
                self.assertEqual(error.exception.code, "version_conflict")
                self.assertIn("--key sma200-v1-b", str(error.exception))
            self.assertEqual(demo(directory)["id"], first["id"])                  # der erste Lauf steht unveraendert
            self.assertEqual(demo_run(directory, key=""), (first, "sma200-v1"))   # leer heisst: kein eigener
            other, other_key = demo_run(directory, sma=150)                       # anderer Parameter: eigener Lauf
            self.assertEqual(other["body"]["status"], "completed")
            self.assertNotIn(other_key, ("sma200-v1", new_key))
            registry = Registry(directory, Actor("test.operator", "operator"))
            self.assertTrue(verify(registry)["ok"])

    def test_the_argos_entry_keeps_working_after_a_code_change(self):
        import contextlib
        import io
        from unittest.mock import patch

        import regeln_pruefen
        from Mnemosyne import __main__ as cli
        from Mnemosyne import pilot as pilot_module

        with TemporaryDirectory() as directory, patch.dict(os.environ, {"MNEMOSYNE_HOME": directory}):
            package, files = pilot_module.source_package()
            changed = (package, {**files, "risiko.py": "1" * 64})
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                regeln_pruefen.main(["--demo", "--mnemosyne"])
                with patch.object(pilot_module, "source_package", return_value=changed), \
                        patch.object(cli, "source_package", return_value=changed):
                    regeln_pruefen.main(["--demo", "--mnemosyne"])
            runs = [json.loads(line) for line in output.getvalue().splitlines() if line.startswith("{")]
            self.assertEqual([run["status"] for run in runs], ["completed", "completed"])
            self.assertNotEqual(runs[0]["id"], runs[1]["id"])

    def test_one_home_per_profile_with_explicit_and_environment_override(self):
        from unittest.mock import patch

        from Mnemosyne.__main__ import parser, profile_of
        from Mnemosyne.storage import RUNTIME, home

        with patch.dict(os.environ, clear=False) as environment:
            environment.pop("MNEMOSYNE_HOME", None)
            self.assertEqual(home("fixture"), RUNTIME / "pilot")
            self.assertEqual(home("research"), RUNTIME / "archiv")
            self.assertEqual(home("research", "anderswo"), Path("anderswo"))
            environment["MNEMOSYNE_HOME"] = "aus-umgebung"
            self.assertEqual(home("research"), Path("aus-umgebung"))
            self.assertEqual(home("fixture", "anderswo"), Path("anderswo"))
        with self.assertRaises(ResearchError):
            home("unbekannt")
        expected = {("doctor",): "fixture", ("--forschung", "doctor"): "research", ("import-history",): "research",
                    ("init",): "research", ("init", "--profile", "fixture"): "fixture",
                    ("--forschung", "demo"): "fixture",
                    # Das echte Aegis-Register gehoert ins Forschungsregister, eine genannte Uebungsdatei nicht.
                    ("aegis-mirror",): "research", ("aegis-mirror", "--status"): "research",
                    ("aegis-mirror", "--db", "uebung.sqlite3"): "fixture",
                    ("--forschung", "aegis-mirror", "--db", "x.sqlite3"): "research"}
        for arguments, profile in expected.items():
            self.assertEqual(profile_of(parser().parse_args(arguments)), profile, arguments)


class AegisMirrorTests(unittest.TestCase):
    def test_aegis_records_are_mirrored_once_and_protected_results_stay_in_zone_c(self):
        from Aegis import lab
        from Aegis.registry import Registry as AegisRegistry
        from Mnemosyne.aegis_mirror import mirror, status

        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        with self.assertRaises(ResearchError):
            mirror(root / "fehlt.sqlite3", root / "register")
        self.assertEqual(status(root / "fehlt.sqlite3", root / "register")["aegis_register"], "fehlt")
        lab.demo(root / "aegis")
        aegis = AegisRegistry(root / "aegis" / "fixture.sqlite3")
        before = aegis.path.read_bytes()
        self.assertEqual(status(aegis, root / "register")["mnemosyne_register"], "fehlt")
        first = mirror(aegis, root / "register")
        self.assertGreaterEqual(first["added"], 6)
        self.assertEqual(first["already_mirrored"], 0)
        again = mirror(aegis, root / "register")
        self.assertEqual((again["added"], again["already_mirrored"]), (0, first["records"]))
        self.assertEqual(status(aegis, root / "register")["missing"], 0)
        self.assertEqual(aegis.path.read_bytes(), before)

        operator = Registry(root / "register", Actor("test.operator", "operator"))
        rows = operator.search(first["project"], kind="module_record", limit=100)
        self.assertEqual(len(rows), first["records"])
        zones = {row["body"]["record"]["record_type"]: row["zone"] for row in rows}
        self.assertEqual((zones["protocol"], zones["development"], zones["holdout"]), ("B", "B", "C"))
        holdout = next(row for row in rows if row["body"]["record"]["record_type"] == "holdout")
        self.assertEqual(holdout["body"]["source_sha256"], aegis.require("holdout", "synthetic-chain")["sha256"])
        researcher = Registry(root / "register", Actor("test.researcher", "researcher", frozenset({first["project"]})))
        visible = {row["body"]["record"]["record_type"] for row in researcher.search(kind="module_record", limit=100)}
        self.assertIn("development", visible)
        self.assertFalse(visible & {"holdout", "prospective", "monitor"})
        self.assertTrue(verify(operator)["ok"])

    def test_records_never_land_in_a_register_of_the_other_kind_and_the_command_line_picks_research(self):
        import contextlib
        import io
        from unittest.mock import patch

        from Aegis import lab
        from Mnemosyne.__main__ import main
        from Mnemosyne.aegis_mirror import mirror, status
        from Mnemosyne.storage import Store

        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        lab.demo(root / "aegis")
        aegis = root / "aegis" / "fixture.sqlite3"
        # Uebungsbelege kommen nie in ein Forschungsregister und umgekehrt: Eintraege lassen sich nicht loeschen.
        operator = Registry(root / "forschung", Actor("test.operator", "operator"))
        operator.initialize("research")
        before = verify(operator)["versions"]
        with self.assertRaises(ResearchError) as refused:
            mirror(aegis, root / "forschung", profile="fixture")
        self.assertEqual(refused.exception.code, "version_conflict")
        self.assertIn("nichts geschrieben", str(refused.exception))
        self.assertEqual(verify(operator)["versions"], before)
        mirror(aegis, root / "uebung", profile="fixture")
        with self.assertRaises(ResearchError):
            mirror(aegis, root / "uebung", profile="research")
        self.assertEqual(status(aegis, root / "forschung")["mnemosyne_profile"], "research")
        with patch.dict(os.environ, {"MNEMOSYNE_HOME": str(root / "uebung")}), \
                contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(main(["aegis-mirror", "--db", str(aegis)]), 0)
            self.assertEqual(main(["--forschung", "aegis-mirror", "--db", str(aegis)]), 1)
        self.assertIn("Uebungsregister", errors.getvalue())
        # Kein Register, eine leere Datei und ein abgebrochener erster Start zaehlen als "noch kein Register".
        self.assertIsNone(Store(root / "fehlt").existing_profile())
        self.assertFalse((root / "fehlt").exists())
        (root / "leer").mkdir()
        (root / "leer" / "research.sqlite").touch()
        self.assertIsNone(Store(root / "leer").existing_profile())
        self.assertGreater(mirror(aegis, root / "leer")["added"], 0)
        self.assertEqual(Store(root / "leer").existing_profile(), "fixture")
        # Die Befehlszeile ohne --db: das echte Aegis-Register (hier ueber AEGIS_REGISTRY) geht ins
        # Forschungsregister, also dorthin, wo oekosystem_pruefen.py nachsieht.
        with patch.dict(os.environ, {"AEGIS_REGISTRY": str(aegis)}), \
                patch("Mnemosyne.storage.RUNTIME", root / "daten"), contextlib.redirect_stdout(io.StringIO()) as text:
            os.environ.pop("MNEMOSYNE_HOME", None)
            self.assertEqual(main(["aegis-mirror"]), 0)
            self.assertEqual(main(["aegis-mirror", "--status"]), 0)
        self.assertEqual(Store(root / "daten" / "archiv").existing_profile(), "research")
        self.assertFalse((root / "daten" / "pilot").exists())
        self.assertIn('"missing": 0', text.getvalue())
        self.assertEqual(status(aegis, profile="research", home=root / "daten" / "archiv")["missing"], 0)


if __name__ == "__main__":
    unittest.main()
