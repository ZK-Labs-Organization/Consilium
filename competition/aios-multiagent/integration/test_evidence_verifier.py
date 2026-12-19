"""Evidence publication boundaries through the real report and workbench APIs."""
from copy import deepcopy
from unittest import TestCase

from adaptive_workflow import AdaptiveRun, DiagnosticRequest, publishable_conclusion
from dashboard import public_report


class EvidencePublicationTests(TestCase):
    def setUp(self):
        self.run = AdaptiveRun("http://localhost:8007", DiagnosticRequest(target_unit="demo.service"))
        self.service = {"id": "E3", "source_scope": "service_detail",
                        "facts": {"unit_state": "failed"}, "model_input": {
                            "path_evidence_source": "unit_invocation_stderr",
                            "path_evidence": [
                                {"operation_path": "/work/store/config", "errno": 20,
                                 "components": [{"path": "/work", "mode": "drwxr-xr-x"},
                                                {"path": "/work/store", "mode": "-rw-r--r--"}]},
                                {"operation_path": "/work/missing/config", "errno": 2,
                                 "components": [{"path": "/work", "mode": "drwxr-xr-x"},
                                                {"path": "/work/missing", "missing": True}]}]}}
        self.run.evidence = {"E3": self.service}
        self.assessment = {"state": "sufficient", "followup": [], "evidence_refs": ["E3"],
                           "root_candidates": [
                               {"path": row["operation_path"], "errno": row["errno"], "evidence_ref": "E3"}
                               for row in self.service["model_input"]["path_evidence"]]}

    def final(self):
        return publishable_conclusion(self.run.conclusion(self.assessment), "assessment")

    def test_two_roots_publish_with_original_proposals_and_exported_audit(self):
        before = deepcopy(self.assessment)
        final = self.final()
        audit = public_report({"final": final})["final"]["evidence_verification"]
        self.assertEqual("verified", audit["status"])
        self.assertEqual(before["root_candidates"], audit["model_candidates"])
        self.assertEqual(["/work/store", "/work/missing"], [r["path"] for r in audit["verified_candidates"]])
        self.assertEqual(0, audit["additional_model_calls"])
        self.assertEqual(before, self.assessment)
        self.assertEqual(audit["input_sha256"], self.final()["evidence_verification"]["input_sha256"])
        self.service["model_input"]["path_evidence"][0]["components"].pop(0)
        self.assertNotEqual(audit["input_sha256"], self.final()["evidence_verification"]["input_sha256"])

    def test_missing_operation_or_neighbor_claim_cannot_publish_partial_success(self):
        original = deepcopy(self.assessment["root_candidates"])
        for proposals in (original[:1], [original[0], {**original[1], "path": "/neighbor/config"}]):
            with self.subTest(proposals=proposals):
                self.assessment["root_candidates"] = proposals
                final = self.final()
                self.assertEqual("unresolved", final["cause_status"])
                self.assertFalse(final["root_candidates"])
                self.assertEqual(proposals, final["evidence_verification"]["model_candidates"])
                self.assertFalse(final["evidence_verification"]["verified_candidates"])

    def test_no_proposal_is_never_filled_from_observations(self):
        self.assessment["root_candidates"] = []
        self.assertEqual("no_model_candidates", self.final()["evidence_verification"]["reason"])
        self.assertFalse(self.final()["root_candidates"])

    def test_stale_source_and_noncontiguous_components_are_rejected(self):
        context = self.service["model_input"]
        context["path_evidence_source"] = "journal_history"
        self.assertEqual("incomplete_evidence", self.final()["evidence_verification"]["reason"])
        context["path_evidence_source"] = "unit_invocation_stderr"
        context["path_evidence"][0]["components"].insert(0, {"path": "/", "mode": "drwxr-xr-x"})
        context["path_evidence"][0]["components"].pop(1)
        self.assertEqual("rejected", self.final()["evidence_verification"]["status"])

    def test_healthy_or_incomplete_target_keeps_hypothesis_out_of_published_causes(self):
        self.service["facts"]["unit_state"] = "active"
        self.assertEqual("not_applicable", self.final()["cause_status"])
        self.assertFalse(self.final()["root_candidates"])
        self.service["facts"]["unit_state"] = "failed"
        self.assessment["state"] = "insufficient"
        self.assertEqual("assessment_incomplete", self.final()["evidence_verification"]["reason"])
        self.assertFalse(self.final()["root_candidates"])
