import errno
from pathlib import PurePosixPath
import unittest

from adaptive_workflow import AdaptiveRun, DiagnosticRequest
from dashboard import public_report
from path_evidence import path_chain, path_components


class PathEvidenceTest(unittest.TestCase):
    def test_directory_error_distinguishes_a_parent_from_the_reported_child(self):
        symptom = "/work/store/settings"
        rows = path_components({"operation_path": symptom, "namei": f"""f: {symptom}
drwxr-xr-x root root /
drwxr-xr-x root root work
-rw-r--r-- root root store
                      settings - Not a directory
"""})
        op = {"paths": [symptom], "action": "read", "errno": errno.ENOTDIR}
        cause = {"path": str(PurePosixPath(symptom).parent), "errno": errno.ENOTDIR}
        chain = path_chain([cause], [op], {symptom: rows}, "app", "E3", "A2", "A3")
        self.assertEqual([{"path": "/work/store", "operation_path": symptom, "errno": errno.ENOTDIR,
                           "status_ref": "E3", "operation_ref": "A2", "path_ref": "A3"}], chain)
        self.assertFalse(path_chain([{**cause, "path": symptom}], [op], {symptom: rows}, "app", "E3", "A2", "A3"))
        self.assertFalse(path_chain([cause], [op], {}, "app", "E3", "A2", "A3"))

    def test_permissions_require_an_observed_identity_and_a_known_affected_mode(self):
        symptom = "/work/config"
        rows = [{"path": "/work", "mode": "drwxr-xr-x", "owner": "root"},
                {"path": symptom, "mode": "-rw-------", "owner": "root"}]
        op = {"paths": [symptom], "action": "read", "errno": errno.EACCES}
        cause = {"path": symptom, "errno": errno.EACCES}
        self.assertTrue(path_chain([cause], [op], {symptom: rows}, "app", "E3", "A2", "A3"))
        self.assertFalse(path_chain([cause], [op], {symptom: rows}, None, "E3", "A2", "A3"))
        rows[-1]["mode"] = "-rw-r-----"
        self.assertFalse(path_chain([cause], [op], {symptom: rows}, "app", "E3", "A2", "A3"))

    def test_rejects_incomplete_coverage_and_symlink_metadata(self):
        observation = {"operation_path": "/link/config",
                       "namei": "f: /link/config\ndrwxr-xr-x root root /\nlrwxrwxrwx root root link -> /data\n"}
        self.assertEqual([], path_components(observation))
        observed = [{"paths": ["/work/first"], "action": "unlink", "errno": errno.EPERM},
                    {"paths": ["/work/second"], "action": "unlink", "errno": errno.EPERM}]
        self.assertFalse(path_chain([{"path": "/work/first", "errno": errno.EPERM}],
                                    observed, {}, "app", "E3", "A2", "A3"))


    def test_live_report_requires_actual_path_evidence_and_exports_verified_references(self):
        target = "example.service"
        run = AdaptiveRun("http://127.0.0.1:8005", DiagnosticRequest(target_unit=target))
        symptom = "/work/container/config.json"
        parent = "/work/container"
        service = {"id": "E3", "source_scope": "service_detail", "facts": {"unit_state": "failed"},
                   "model_input": {"output": f"Active: failed\nExecStart=/usr/bin/cat {symptom}"}}
        run.evidence["E3"] = service
        assessment = {"state": "sufficient", "root_candidates":
                      [{"path": symptom, "errno": errno.ENOTDIR, "evidence_ref": "E3"}]}
        self.assertEqual("unresolved", run.conclusion(assessment)["cause_status"])
        service["facts"]["directory_failure_observed"] = True
        service["model_input"]["path_evidence_source"] = "unit_invocation_stderr"
        service["model_input"]["path_evidence"] = [
            {"operation_path": symptom, "errno": errno.ENOTDIR,
             "components": [{"path": parent, "mode": "-rw-r--r--", "owner": "app"}]}]
        repaired = run.conclusion(assessment)
        self.assertEqual("supported", repaired["cause_status"])
        self.assertEqual("validated_path_observation", repaired["cause_origin"])
        self.assertEqual(parent, repaired["root_candidates"][0]["path"])
        self.assertEqual(symptom, assessment["root_candidates"][0]["path"])
        for change in ({"path": "/unrelated/config"}, {"errno": errno.EACCES}, {"evidence_ref": "E2"}):
            with self.subTest(change=change):
                conflicting = {**assessment, "root_candidates": [{**assessment["root_candidates"][0], **change}]}
                unresolved = run.conclusion(conflicting)
                self.assertEqual("unresolved", unresolved["cause_status"])
                self.assertNotIn("cause_origin", unresolved)
        unresolved = run.conclusion({**assessment, "followup": ["safety"]})
        self.assertEqual("unresolved", unresolved["cause_status"])
        self.assertNotIn("cause_origin", unresolved)

        assessment["root_candidates"][0]["path"] = parent
        final = run.conclusion(assessment)
        self.assertEqual("supported", final["cause_status"])
        self.assertEqual(symptom, final["evidence_chain"][0]["operation_path"])
        self.assertEqual(final["evidence_chain"], public_report({"final": final})["final"]["evidence_chain"])

        observation_based = run.conclusion({**assessment, "root_candidates": []})
        self.assertEqual("unresolved", observation_based["cause_status"])
        self.assertEqual("no_model_candidates", observation_based["evidence_verification"]["reason"])
        self.assertFalse(observation_based["root_candidates"])
        service["model_input"]["path_evidence_source"] = "unit_invocation_stderr"
        service["model_input"]["path_evidence"] = []
        unresolved = run.conclusion({**assessment, "root_candidates": []})
        self.assertEqual("unresolved", unresolved["cause_status"])
        self.assertNotIn("cause_origin", unresolved)
