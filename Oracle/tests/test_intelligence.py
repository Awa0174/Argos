import json
import unittest
from datetime import datetime

from Oracle.intelligence import ROLES, analyze, classify, related_paths, verify


STATEMENT = "Federal Reserve issues FOMC statement"


def timestamp(day):
    return f"2025-01-{day:02d}T14:00:00.000000Z"


def evidence(name, day, origin=None, *, primary=False, stance="supports", recorded=None, text=""):
    return {
        "document_id": name,
        "origin_group": origin,
        "primary": primary,
        "stance": stance,
        "available_at": timestamp(day) if day else None,
        "recorded_at": timestamp(recorded or day) if day else None,
        "text": text,
    }


def relationship(identifier, subject, target, **overrides):
    return {
        "relationship_id": identifier,
        "relationship_version": 1,
        "subject_id": subject,
        "object_id": target,
        "relation_type": "depends_on",
        "document_id": "doc-" + identifier,
        "status": "confirmed",
        "available_at": timestamp(1),
        "recorded_at": timestamp(2),
        **overrides,
    }


class EventExtractionTests(unittest.TestCase):
    def test_exact_fed_decisions_with_mixed_fraction_and_decimal_ranges(self):
        examples = (
            (
                "The Committee decided to maintain the target range for the federal funds rate at 4-1/4 to 4-1/2 percent.",
                "rate_hold", (4.25, 4.5, 0),
            ),
            (
                "The Committee decided to lower the target range for the federal funds rate by 1/4 percentage point "
                "to 3&frac12; to 3&frac34; percent.",
                "rate_cut", (3.5, 3.75, -25),
            ),
            (
                "The Committee decided to raise the target range for the federal funds rate by 75 basis points "
                "to 4.50%-4.75%.",
                "rate_hike", (4.5, 4.75, 75),
            ),
        )
        for wording, event_type, (lower, upper, bps) in examples:
            with self.subTest(event_type=event_type):
                result = classify(STATEMENT, f"<p>{wording}</p>")
                self.assertEqual(result["event_type"], event_type)
                self.assertEqual(result["attributes"]["target_lower_pct"], lower)
                self.assertEqual(result["attributes"]["target_upper_pct"], upper)
                self.assertEqual(result["attributes"]["change_bps"], bps)

    def test_headline_fallback_and_unknown_size_are_explicit(self):
        result = classify("Fed hikes rates")
        self.assertEqual(result["event_type"], "rate_hike")
        self.assertEqual(result["attributes"]["claim_basis"], "headline")
        self.assertFalse(result["attributes"]["range_known"])
        self.assertNotIn("change_bps", result["attributes"])

    def test_extracts_the_destination_of_a_new_range(self):
        result = classify(
            STATEMENT,
            "The Committee decided to raise the target range for the federal funds rate "
            "from 1/4 to 1/2 percent to 3/4 to 1 percent.",
        )
        self.assertEqual(result["attributes"]["target_lower_pct"], 0.75)
        self.assertEqual(result["attributes"]["target_upper_pct"], 1.0)

    def test_liquidity_change_can_be_primary_or_secondary(self):
        liquidity = (
            "The Committee also decided to conclude the reduction of its aggregate securities holdings on December 1."
        )
        self.assertEqual(classify(STATEMENT, liquidity)["event_type"], "liquidity")
        result = classify(
            STATEMENT,
            "The Committee decided to maintain the target range for the federal funds rate at 4 to 4.25 percent. "
            + liquidity,
        )
        self.assertEqual(result["event_type"], "rate_hold")
        self.assertEqual(result["attributes"]["liquidity_change"]["action"], "conclude")

    def test_non_decisions_and_conflicting_headlines_are_omitted(self):
        hold = "The Committee decided to maintain the target range for the federal funds rate at 4.25 to 4.5 percent."
        for title, body in (
            (STATEMENT, ""),
            (STATEMENT, "The Committee will continue reducing its holdings of Treasury securities."),
            (STATEMENT, "The Committee may decide to raise the target range for the federal funds rate."),
            (STATEMENT, "<script>" + hold + "</script>"),
            (STATEMENT, hold + " The Committee decided to cut the federal funds rate."),
            ("Minutes of the Federal Open Market Committee", hold),
            ("Implementation Note", hold),
            ("Fed cuts rates?", hold),
            ("Fed cuts rates if inflation ebbs", hold),
            ("Fed cuts rates", hold),
            ("Trade Committee Statement", hold),
        ):
            with self.subTest(title=title, body=body):
                self.assertIsNone(classify(title, body))


class SourceVerificationTests(unittest.TestCase):
    def test_syndication_does_not_count_as_independent_confirmation(self):
        docs = [
            evidence("original", 1, "wire"),
            evidence("syndicated", 2, "wire"),
            evidence("unknown-lineage", 2),
            evidence("different-origin", 4, "independent"),
        ]
        early = verify(docs, as_of=timestamp(3))
        self.assertEqual(early["status"], "candidate")
        self.assertEqual(early["independent_confirmations"], 1)
        late = verify(docs, as_of=timestamp(4))
        self.assertEqual(late["status"], "verified")
        self.assertEqual(late["available_at"], timestamp(4))

    def test_same_document_cannot_create_two_source_origins(self):
        original = evidence("same", 1, "wire")
        conflicting_lineage = evidence("same", 1, "other")
        result = verify([original, conflicting_lineage])
        self.assertEqual(result["status"], "candidate")
        self.assertEqual(result["quality"]["document_count"], 1)

    def test_primary_evidence_must_be_timed_and_respect_ledger_cutoff(self):
        docs = [
            evidence("untimed", None, "fed", primary=True),
            evidence("dated", 1, "fed", primary=True, recorded=3),
        ]
        before_capture = verify(docs, as_of=timestamp(2), recorded_at=timestamp(2))
        self.assertEqual(before_capture["status"], "candidate")
        self.assertIsNone(before_capture["available_at"])
        after_capture = verify(docs, as_of=timestamp(2), recorded_at=timestamp(3))
        self.assertEqual(after_capture["status"], "verified")
        self.assertEqual(after_capture["available_at"], timestamp(1))

    def test_contradiction_after_initial_confirmation_is_visible_at_new_cutoff(self):
        docs = [
            evidence("original", 1, "fed", primary=True),
            evidence("different", 3, "independent", stance="contradicts"),
        ]
        self.assertEqual(verify(docs, as_of=timestamp(2))["status"], "verified")
        disputed = verify(docs, as_of=timestamp(3))
        self.assertEqual(disputed["status"], "disputed")
        self.assertEqual(disputed["available_at"], timestamp(3))
        self.assertTrue(disputed["quality"]["contradictory_evidence"])


class KnowledgeGraphTests(unittest.TestCase):
    def test_preserves_confirmed_and_inferred_paths_and_ignores_cycles(self):
        edges = [
            relationship("1", "issuer", "industry"),
            relationship("2", "industry", "resource", status="inferred"),
            relationship("3", "resource", "issuer"),
        ]
        confirmed = related_paths(edges, "issuer", available_at=timestamp(3))
        self.assertEqual([path["nodes"] for path in confirmed], [["issuer", "industry"]])
        both = related_paths(edges, "issuer", available_at=timestamp(3), include_inferred=True)
        self.assertEqual([path["status"] for path in both], ["confirmed", "inferred"])
        self.assertEqual(
            [edge["document_id"] for edge in both[1]["relationships"]],
            ["doc-1", "doc-2"],
        )
        self.assertEqual(
            related_paths(edges, "issuer", available_at=timestamp(3), include_inferred=True, max_depth=1),
            confirmed,
        )
        self.assertEqual(related_paths(reversed(edges), "issuer", available_at=timestamp(3), include_inferred=True), both)
        json.dumps(both)

    def test_ledger_cutoff_and_refutation_prevent_look_ahead_and_resurrection(self):
        edges = [
            relationship("1", "issuer", "industry"),
            relationship(
                "1", "issuer", "industry", relationship_version=2, status="refuted",
                available_at=timestamp(3), recorded_at=timestamp(4),
            ),
        ]
        self.assertEqual(related_paths(edges, "issuer", available_at=timestamp(1)), [])
        self.assertTrue(related_paths(edges, "issuer", available_at=timestamp(3), recorded_at=timestamp(3)))
        self.assertEqual(related_paths(edges, "issuer", available_at=timestamp(3), recorded_at=timestamp(4)), [])

    def test_native_mysql_times_and_half_open_validity(self):
        edges = [
            relationship(
                "1", "issuer", "industry", valid_from=timestamp(2), valid_to=timestamp(4),
                available_at=datetime(2025, 1, 1, 14), recorded_at=datetime(2025, 1, 2, 14),
            )
        ]
        before = related_paths(edges, "issuer", available_at=timestamp(3), valid_at=timestamp(1))
        active = related_paths(edges, "issuer", available_at=timestamp(3), valid_at=timestamp(2))
        expired = related_paths(edges, "issuer", available_at=timestamp(5), valid_at=timestamp(4))
        self.assertEqual(before, [])
        self.assertEqual(active[0]["relationships"][0]["available_at"], timestamp(1))
        self.assertEqual(expired, [])


class FixtureProvider:
    def __init__(self, quote="An exactly sourced decision", document_id="release"):
        self.quote = quote
        self.document_id = document_id
        self.requests = []

    def analyze(self, request):
        self.requests.append(request)
        return {
            "roles": {
                role: {
                    "assessment": "A testable interpretation of the supplied decision.",
                    "citations": [{"document_id": self.document_id, "quote": self.quote}],
                }
                for role in ROLES
            }
        }


class IntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.event = {
            "event_id": "current",
            "event_type": "rate_hold",
            "status": "verified",
            "available_at": timestamp(3),
            "recorded_at": timestamp(4),
        }
        self.sources = [
            evidence("release", 3, "fed", text="An exactly sourced decision announced in January."),
            evidence("after", 5, "wire", text="Future evidence"),
        ]

    def test_roles_and_same_type_analogues_respect_available_and_recorded_cutoffs(self):
        history = [
            dict(self.event, event_id="prior", available_at=timestamp(1), recorded_at=timestamp(2)),
            dict(self.event, event_id="late-backfill", available_at=timestamp(1), recorded_at=timestamp(5)),
            dict(self.event, event_id="wrong-type", event_type="rate_hike", available_at=timestamp(1)),
            dict(self.event, event_id="later", available_at=timestamp(5)),
            dict(self.event, event_id="disputed", status="disputed", available_at=timestamp(2)),
            dict(self.event, event_id="revised", available_at=timestamp(1)),
            dict(self.event, event_id="revised", event_version=2, status="rejected", available_at=timestamp(2)),
        ]
        response = analyze(self.event, self.sources, historical_events=history)
        self.assertEqual(response["mode"], "rules")
        self.assertEqual(set(response["roles"]), set(ROLES))
        self.assertEqual(response["evidence_ids"], ["release"])
        self.assertEqual([row["event_id"] for row in response["historical_analogues"]], ["prior"])
        with self.assertRaises(ValueError):
            analyze(self.event, self.sources, as_of=timestamp(2))

    def test_provider_accepts_citations_only_from_the_supplied_excerpt(self):
        provider = FixtureProvider()
        output = analyze(self.event, self.sources, provider=provider)
        self.assertEqual(output["mode"], "provider")
        self.assertEqual([row["document_id"] for row in provider.requests[0]["sources"]], ["release"])
        self.assertTrue(provider.requests[0]["source_text_is_untrusted"])
        self.assertEqual(output["roles"]["analyst"]["citations"][0]["document_id"], "release")

    def test_rule_based_assessment_uses_verified_event_details(self):
        event = dict(self.event, attributes={"target_lower_pct": 4.25, "target_upper_pct": 4.5})
        report = analyze(event, self.sources)
        self.assertIn("4.25 bis 4.5 Prozent", report["roles"]["analyst"]["assessment"])
        unverified = analyze(dict(event, status="candidate"), self.sources)
        self.assertNotIn("4.25 bis 4.5 Prozent", unverified["roles"]["analyst"]["assessment"])

    def test_provider_falls_back_when_quotes_or_source_ids_are_unverified(self):
        for provider in (FixtureProvider(quote="A fully invented quotation"), FixtureProvider(document_id="after")):
            with self.subTest(provider=provider):
                report = analyze(self.event, self.sources, provider=provider)
                self.assertEqual(report["mode"], "rules")
                self.assertEqual(report["provider_status"], "fallback")
                self.assertEqual(report["roles"]["analyst"]["citations"], [])

    def test_untimed_text_is_never_passed_to_provider(self):
        provider = FixtureProvider()
        sources = [{"document_id": "release", "text": "An exactly sourced decision."}]
        report = analyze(self.event, sources, provider=provider)
        self.assertEqual(report["mode"], "rules")
        self.assertEqual(provider.requests, [])


if __name__ == "__main__":
    unittest.main()
