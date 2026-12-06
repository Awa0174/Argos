import copy
import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from Aegis.chronos import CHECK_PROFILE, validate_study
from Chronos.integration import VALIDATOR, run_registered_study
from Chronos.laboratory import generate
from Chronos.research import StudyConfig, run_study, study_costs
from Mnemosyne.core import Actor, ResearchError
from Mnemosyne.registry import Registry
from Mnemosyne.storage import reference


class ChronosIntegrationTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)
        self.dataset = generate(seed=19, sessions=490).dataset
        self.config = StudyConfig(train_sessions=84, fold_sessions=42, min_folds=2,
                                  bootstrap_draws=40, placebo_draws=8, placebo_minimum=3,
                                  placebo_attempts=150)
        self.request_id = "integration-fixture"

    def run_registered(self):
        return run_registered_study(self.home, self.dataset, self.config, request_id=self.request_id)

    def test_registration_precedes_computation_and_validation_is_versioned(self):
        operator = Registry(self.home, Actor("test.operator", "operator"))

        def verify_start(dataset, instrument=None, config=None):
            registrations = operator.search(kind="registration")
            running = operator.search(kind="run")
            self.assertEqual(len(registrations), 1)
            self.assertEqual(len(running), 1)
            self.assertEqual(running[0]["body"]["status"], "started")
            self.assertLessEqual(registrations[0]["recorded_at"], running[0]["recorded_at"])
            return run_study(dataset, instrument=instrument, config=config)

        with patch("Chronos.research.run_study", side_effect=verify_start) as compute:
            result = self.run_registered()
            self.assertEqual(result["status"], "completed", result["report"])
            self.assertEqual(result["purpose"], "exploratory")
            self.assertEqual(result["partition"], "fixture")
            self.assertEqual(result["outcome"], "inconclusive")
            self.assertEqual(len(result["validation_refs"]), 5)
            evidence = [operator.get(ref["id"], ref["version"], "validation_result")
                        for ref in result["validation_refs"]]
            for record in evidence:
                self.assertEqual(record["owner"], VALIDATOR)
                self.assertEqual(record["body"]["run"], result["run_ref"])
                self.assertEqual(record["body"]["payload"]["profile"], CHECK_PROFILE)
                self.assertEqual(record["body"]["payload"]["status"], "pass", record["body"]["payload"])
            report = operator.get(result["report_ref"]["id"], result["report_ref"]["version"], "artifact")
            self.assertEqual(reference(report), result["report_ref"])
            self.assertEqual(operator.artifact_bytes(report["id"]).decode(), result["report"])
            self.assertIn("SYNTHETISCH", result["report"])
            study_ref = operator.get(result["run_ref"]["id"], kind="run")["body"]["artifacts"]["study"]
            self.assertEqual(json.loads(operator.artifact_bytes(study_ref["id"])), result["study_result"])
            self.assertEqual(self.run_registered(), result)
            self.assertEqual(compute.call_count, 1)
        with self.assertRaises(ResearchError) as caught:
            run_registered_study(self.home, generate(seed=20, sessions=490).dataset, self.config,
                                 request_id=self.request_id)
        self.assertEqual(caught.exception.code, "version_conflict")

    def test_compute_failure_keeps_terminal_run_and_report(self):
        with patch("Chronos.research.run_study", side_effect=RuntimeError("test")) as compute:
            failed = self.run_registered()
            repeated = self.run_registered()
        self.assertEqual(failed, repeated)
        self.assertEqual(compute.call_count, 1)
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["outcome"], "invalid")
        self.assertIsNone(failed["study_result"])
        self.assertEqual(failed["validation_refs"], [])
        self.assertIn("fehlgeschlagen", failed["report"])

    def test_short_fixture_records_unavailable_scientific_evidence(self):
        run = run_registered_study(self.home, generate(seed=19, sessions=64).dataset, self.config,
                                   request_id=self.request_id)
        self.assertEqual(run["status"], "completed")
        self.assertEqual(run["study_result"]["reason"], "no_complete_evaluation_fold")
        statuses = {check["test"]: check["status"] for check in run["validation"]}
        self.assertEqual(statuses["registered_design"], "pass")
        self.assertEqual(statuses["volatility_rule_recalculation"], "inconclusive")
        self.assertEqual(statuses["paired_net_recalculation"], "inconclusive")

    def test_aegis_rejects_modified_time_and_return_evidence(self):
        result = self.run_registered()
        self.assertEqual(result["status"], "completed", result["report"])
        tampered = copy.deepcopy(result["study_result"])
        state = next(row for row in tampered["states"] if row["tradable_from"] is not None)
        state["tradable_from"] = state["observation_at"]
        state["volatility"] += 0.1
        tampered["models"][0]["high_threshold"] += 0.1
        row = next(row for row in tampered["rows"] if row["scored"])
        row["arms"]["B"]["net"] += 0.1
        checks = validate_study(self.dataset.to_dict(), asdict(self.config), tampered,
                                dataset_version=self.dataset.dataset_version, costs=asdict(study_costs()))
        statuses = {check["test"]: check["status"] for check in checks}
        self.assertEqual(statuses["decision_timing"], "fail")
        self.assertEqual(statuses["volatility_rule_recalculation"], "fail")
        self.assertEqual(statuses["paired_net_recalculation"], "fail")


class SharedRegistryTests(unittest.TestCase):
    def test_demo_registers_in_the_shared_mnemosyne_home_and_reproduces_from_it(self):
        import contextlib
        import io
        import os

        from Chronos.__main__ import main
        from Mnemosyne.__main__ import demo as sma_pilot
        from Mnemosyne.operations import verify

        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        home, output = Path(scratch.name) / "register", Path(scratch.name) / "export"
        with patch.dict(os.environ, {"MNEMOSYNE_HOME": str(home)}), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["demo", "--output", str(output)]), 0)
            self.assertEqual(main(["reproduce", "--study", str(output / "studie.json")]), 0)
        self.assertTrue((home / "research.sqlite").is_file())
        self.assertFalse((output / "registry").exists())
        # Der SMA-Pilot von Mnemosyne landet im selben Register, und das Register bleibt in sich stimmig.
        self.assertEqual(sma_pilot(home)["body"]["status"], "completed")
        operator = Registry(home, Actor("test.operator", "operator"))
        self.assertEqual(len(operator.search(kind="project")), 2)
        self.assertTrue(verify(operator)["ok"])

    def test_demo_keeps_working_after_a_code_change_and_old_runs_stay_registered(self):
        import contextlib
        import io

        from Chronos import integration, reproduction
        from Chronos.__main__ import main
        from Mnemosyne.operations import verify

        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        home, output = Path(scratch.name) / "register", Path(scratch.name) / "export"
        demo = ["demo", "--home", str(home), "--output", str(output)]
        reproduce = ["reproduce", "--home", str(home), "--study", str(output / "studie.json")]
        operator = Registry(home, Actor("test.operator", "operator"))
        text, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(text), contextlib.redirect_stderr(errors):
            self.assertEqual(main(demo), 0)
            first = json.loads((output / "studie.json").read_text(encoding="utf-8"))["run_ref"]
            package, files = integration._source_package()
            changed = (package + b"x", {**files, "risiko.py": "0" * 64})
            with patch.object(integration, "_source_package", return_value=changed), \
                    patch.object(reproduction, "_source_package", return_value=changed):
                # Der alte Export laesst sich mit geaendertem Code nicht nachrechnen, und die Meldung sagt warum.
                self.assertEqual(main(reproduce), 2)
                self.assertIn("anderen Stand von Code oder Umgebung", errors.getvalue())
                # Die Demo laeuft trotzdem: eigener Auftrag fuer den neuen Stand, beliebig oft wiederholbar.
                self.assertEqual(main(demo), 0, errors.getvalue())
                second = json.loads((output / "studie.json").read_text(encoding="utf-8"))["run_ref"]
                self.assertNotEqual(second, first)
                self.assertEqual(main(demo), 0, errors.getvalue())
                self.assertEqual(json.loads((output / "studie.json").read_text(encoding="utf-8"))["run_ref"], second)
                self.assertEqual(main(reproduce), 0, errors.getvalue())
            # Beide Laeufe stehen im Register, der erste unveraendert.
            self.assertEqual(operator.get(first["id"], first["version"], "run")["sha256"], first["sha256"])
            self.assertEqual(len(operator.search(kind="run")), 2)
            self.assertTrue(verify(operator)["ok"])
            # Ein aelterer Export mit eigenem Register daneben wird nie ueberschrieben.
            (output / "registry").mkdir()
            self.assertEqual(main(demo), 2)
            self.assertIn("--output", errors.getvalue())
            (output / "registry").rmdir()
            # Die Projektion einer Studie mit Entwicklungsdaten ersetzt die Demo nie.
            study = json.loads((output / "studie.json").read_text(encoding="utf-8"))
            study["partition"] = "development"
            (output / "studie.json").write_text(json.dumps(study), encoding="utf-8")
            before = (output / "studie.json").read_bytes()
            self.assertEqual(main(demo), 2)
            self.assertEqual((output / "studie.json").read_bytes(), before)
            self.assertNotIn("python -m Chronos study", errors.getvalue())
            self.assertEqual(main(reproduce), 2)                # der zweite Lauf, jetzt wieder mit anderem Code
            self.assertIn("\"python -m Chronos study\" mit einer neuen --request-id", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
