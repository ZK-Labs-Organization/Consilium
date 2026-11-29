import errno
from pathlib import PurePosixPath
import unittest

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
