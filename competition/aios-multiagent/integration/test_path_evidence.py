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

    def test_readonly_mount_requires_the_mount_object_and_its_observation(self):
        symptom = "/spool/cache/result.log"
        op = {"paths": [symptom], "action": "write", "errno": errno.EROFS}
        candidate = {"path": "/spool", "errno": errno.EROFS, "evidence_ref": "A1"}
        args = ([op], {}, "app", "E3", "A2", "A3")
        self.assertFalse(path_chain([{**candidate, "path": symptom}], *args))
        self.assertFalse(path_chain([{**candidate, "evidence_ref": "E3"}], *args, {symptom: "/spool"}))
        self.assertEqual("A1", path_chain([candidate], *args, {symptom: "/spool"})[0]["mount_ref"])

    def test_live_readonly_error_without_mount_observation_stays_unresolved(self):
        target = "example.service"
        symptom = "/spool/cache/result.log"
        run = AdaptiveRun("http://127.0.0.1:8005", DiagnosticRequest(target_unit=target))
        run.evidence["E3"] = {"source_scope": "service_detail", "facts": {"unit_state": "failed"},
                              "model_input": {"output": f"Active: failed\n\nCannot write {symptom}: Read-only file system"}}
        assessment = {"state": "sufficient", "root_candidates":
                      [{"path": symptom, "errno": errno.EROFS, "evidence_ref": "E3"}]}
        self.assertEqual("unresolved", run.conclusion(assessment)["cause_status"])

    def test_live_verifies_two_independent_operations_and_requires_their_actual_objects(self):
        target = "example.service"
        run = AdaptiveRun("http://127.0.0.1:8005", DiagnosticRequest(target_unit=target))
        parent, leaf = "/work/blocker", "/work/blocker/settings"
        mount, output = "/spool", "/spool/cache/result.log"
        rows = [{"operation_path": leaf, "errno": errno.ENOTDIR,
                 "components": [{"path": parent, "mode": "-rw-r--r--", "owner": "app"}]},
                {"operation_path": output, "errno": errno.EROFS, "components": [],
                 "mount_observation": {"mount_point": mount, "read_only": True, "source": "backend_mountinfo"}}]
        run.evidence["E3"] = {"source_scope": "service_detail",
                              "facts": {"unit_state": "failed", "directory_failure_observed": True},
                              "model_input": {"path_evidence": rows}}
        candidates = [{"path": parent, "errno": errno.ENOTDIR, "evidence_ref": "E3"},
                      {"path": mount, "errno": errno.EROFS, "evidence_ref": "E3"}]
        assessment = {"state": "sufficient", "root_candidates": candidates}
        result = run.conclusion(assessment)
        self.assertEqual("supported", result["cause_status"])
        self.assertEqual({parent, mount}, {row["path"] for row in result["evidence_chain"]})
        self.assertEqual("E3", result["evidence_chain"][1]["mount_ref"])
        self.assertEqual("unresolved", run.conclusion({**assessment, "root_candidates": candidates[:1]})["cause_status"])
        rows[1]["mount_observation"]["read_only"] = False
        self.assertEqual("unresolved", run.conclusion(assessment)["cause_status"])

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
        self.assertEqual("validated_path_observation", observation_based["cause_origin"])
        self.assertEqual(parent, observation_based["root_candidates"][0]["path"])
        service["model_input"]["path_evidence"] = []
        unresolved = run.conclusion({**assessment, "root_candidates": []})
        self.assertEqual("unresolved", unresolved["cause_status"])
        self.assertNotIn("cause_origin", unresolved)
