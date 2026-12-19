import errno
from unittest import TestCase

from verify_operation_roots import readonly_mount_for, verify_one


class RootEvidenceTests(TestCase):
    def test_most_specific_mount_controls_and_must_be_read_only(self):
        target = "/spool/active/output.log"
        parent = {"operation_path": target, "mount": "/spool tmpfs tmpfs ro"}
        child = {"operation_path": target, "mount": "/spool/active tmpfs tmpfs rw"}
        self.assertIsNone(readonly_mount_for(target, [parent, child]))
        self.assertEqual("/spool", readonly_mount_for(target, [parent]))
        self.assertIsNone(readonly_mount_for(target, [parent, {**parent, "mount": "/spool x tmpfs rw"}]))

    def test_failed_path_can_be_mapped_to_observed_mount_but_not_neighbor(self):
        target = "/spool/output.log"
        operation = {"paths": [target], "errno": errno.EROFS, "action": "append"}
        candidate = {"path": target, "errno": errno.EROFS, "evidence_ref": "A2"}
        evidence = {"A2": {}, "A1": [{"operation_path": target, "mount": "/spool tmpfs tmpfs ro"}]}
        root, link = verify_one(operation, candidate, evidence)
        self.assertEqual("/spool", root["path"])
        self.assertEqual("A1", link["mount_ref"])
        self.assertIsNone(verify_one(operation, {**candidate, "path": "/neighbor/output.log"}, evidence))
        self.assertIsNone(verify_one(operation, candidate, {"A2": {}}))

    def test_nondirectory_claim_requires_contiguous_observed_components(self):
        target = "/work/stage/config"
        operation = {"paths": [target], "errno": errno.ENOTDIR, "action": "read"}
        proposal = {"path": target, "errno": errno.ENOTDIR, "evidence_ref": "A3"}
        components = [{"path": "/", "mode": "drwxr-xr-x"},
                      {"path": "/work", "mode": "drwxr-xr-x"},
                      {"path": "/work/stage", "mode": "-rw-r--r--"}]
        evidence = {"E3": {}, "A3": [{"operation_path": target, "components": components}]}
        self.assertEqual("/work/stage", verify_one(operation, proposal, evidence)[0]["path"])
        components.pop(1)
        self.assertIsNone(verify_one(operation, proposal, evidence))
