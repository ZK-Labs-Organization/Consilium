"""Freeze real Kylin service traces and their separately recorded truth."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess

OLD = Path(__file__).resolve().parents[2] / "kylin-live/paper_guest_cases.py"
FAMILIES = ("ancestor_file", "missing_ancestor", "denied_ancestor", "sticky_owner",
            "ancestor_and_sticky", "missing_and_denied", "healthy_clean", "healthy_neighbor_error")
VARIANTS = 5
EXTENSION = r"""
FAMILIES = ("ancestor_file", "missing_ancestor", "denied_ancestor", "sticky_owner",
            "ancestor_and_sticky", "missing_and_denied", "healthy_clean", "healthy_neighbor_error")
VARIANTS = 5
ParentScenario = Scenario
capture_full = make_case
PROBE = PROBE.replace('        elif action == "rmdir":',
                     '        elif action == "unlink":\n            os.unlink(paths[0])\n        elif action == "rmdir":')

class Scenario(ParentScenario):
    def ancestor_file(self):
        parent = self.root / ("export" if self.variant % 2 else "stage")
        target = parent / "release.conf"
        self.add("read", target)
        def on():
            if parent.is_dir():
                target.unlink()
                parent.rmdir()
            parent.write_text("not a directory\n")
        def off():
            parent.unlink()
            parent.mkdir()
            target.write_text("ready\n")
        self.fault(errno.ENOTDIR, parent, on, off)

    def missing_ancestor(self):
        parent = self.root / ("generated" if self.variant % 2 else "snapshots")
        target = parent / "manifest.json"
        self.add("read", target)
        def on():
            if parent.exists():
                target.unlink()
                parent.rmdir()
        def off():
            parent.mkdir()
            target.write_text("{}\n")
        self.fault(errno.ENOENT, parent, on, off)

    def denied_ancestor(self):
        parent = self.root / ("restricted" if self.variant % 2 else "secrets")
        parent.mkdir()
        target = parent / "config"
        target.write_text("fixture\n")
        self.add("read", target)
        self.fault(errno.EACCES, parent, lambda: parent.chmod(0o700), lambda: parent.chmod(0o755))

    def sticky_owner(self):
        parent = self.root / ("exchange" if self.variant % 2 else "leases")
        parent.mkdir()
        target = parent / "lease"
        self.add("unlink", target)
        def on():
            target.write_text("held\n")
            parent.chmod(0o1777)
        def off():
            parent.chmod(0o777)
        self.fault(errno.EPERM, target, on, off)

    def arrange(self, family):
        pairs = {"ancestor_and_sticky": (self.ancestor_file, self.sticky_owner),
                 "missing_and_denied": (self.missing_ancestor, self.denied_ancestor)}
        if family in pairs:
            methods = pairs[family]
            for method in reversed(methods) if self.variant % 2 else methods:
                method()
            if self.variant >= 2:
                self.healthy()
        else:
            super().arrange(family)


def make_case(case, family, variant, base, program):
    evidence, truth, repairs = capture_full(case, family, variant, base, program)
    truth["observation_class"] = "healthy" if not truth["roots"] else "diagnosable"
    if truth["roots"] and variant == 4:
        # Keep the target exit and the real neighbor window. This replay simulates
        # telemetry retention that captured no operation-level or path observations.
        truth["observation_class"] = "insufficient"
        service = evidence["initial"]["E3"]
        service.pop("operations")
        service["operation_details_available"] = False
        evidence["initial"]["E2"].pop("target_window_excerpt")
        evidence["followup"].update(A1=[], A3=[], A2={"unit": service["unit"],
                                      "journal_available": False, "operation_results": []})
    return evidence, truth, repairs
"""


PATH_FAMILIES = ("ancestor_file", "missing_ancestor", "denied_ancestor", "leaf_missing", "leaf_denied",
                 "missing_and_denied", "healthy_clean", "healthy_neighbor_error")
PATH_EXTENSION = r"""
FAMILIES = ("ancestor_file", "missing_ancestor", "denied_ancestor", "leaf_missing", "leaf_denied",
            "missing_and_denied", "healthy_clean", "healthy_neighbor_error")
VARIANTS = 2
PreviousScenario = Scenario
collect_path_case = make_case

class Scenario(PreviousScenario):
    def leaf_missing(self):
        parent = self.root / ("active" if self.variant else "runtime")
        parent.mkdir()
        target = parent / ("config.json" if self.variant else "bootstrap.ini")
        self.add("read", target)
        self.fault(errno.ENOENT, target, lambda: target.unlink(missing_ok=True), lambda: target.write_text("ready"))

    def leaf_denied(self):
        parent = self.root / ("run" if self.variant else "settings")
        parent.mkdir()
        target = parent / "worker.conf"
        target.write_text("ready")
        self.add("read", target)
        self.fault(errno.EACCES, target, lambda: target.chmod(0o600), lambda: target.chmod(0o644))

def make_case(case, family, variant, base, program):
    packet, truth, repairs = collect_path_case(case, family, variant, base, program)
    if (family, variant) in (("denied_ancestor", 1), ("leaf_missing", 1)):
        truth["observation_class"] = "insufficient"
        packet["followup"]["A3"] = []
    return packet, truth, repairs
"""


RELEASE_FAMILIES = PATH_FAMILIES + ("ancestor_and_mount", "leaf_and_mount")
RELEASE_EXTENSION = r"""
FAMILIES += ("ancestor_and_mount", "leaf_and_mount")
PathScenario = Scenario

class Scenario(PathScenario):
    def arrange(self, family):
        combinations = {"ancestor_and_mount": (self.ancestor_file, self.readonly_mount),
                        "leaf_and_mount": (self.leaf_missing, self.readonly_mount)}
        if family not in combinations:
            return super().arrange(family)
        methods = combinations[family]
        for setup in reversed(methods) if self.variant else methods:
            setup()
"""

REVIEW_FAMILIES = RELEASE_FAMILIES + ("denied_and_mount", "missing_parent_and_mount")
REVIEW_EXTENSION = r"""
FAMILIES += ("denied_and_mount", "missing_parent_and_mount")
ReleaseScenario = Scenario

class Scenario(ReleaseScenario):
    def arrange(self, family):
        combinations = {"denied_and_mount": (self.denied_ancestor, self.readonly_mount),
                        "missing_parent_and_mount": (self.missing_ancestor, self.readonly_mount)}
        if family not in combinations:
            return super().arrange(family)
        methods = combinations[family]
        for setup in reversed(methods) if self.variant else methods:
            setup()
        # A successful operation in the same unit is a within-incident control.
        self.healthy()
"""

ROLE_FAMILIES = ("ancestor_and_mount", "leaf_and_mount", "denied_and_mount",
                 "missing_parent_and_mount", "ancestor_file", "healthy_neighbor_error")
ROLE_EXTENSION = r"""
FAMILIES = ("ancestor_and_mount", "leaf_and_mount", "denied_and_mount",
            "missing_parent_and_mount", "ancestor_file", "healthy_neighbor_error")
ReviewScenario = Scenario

class Scenario(ReviewScenario):
    def readonly_mount(self):
        parent = self.root / ("var" if self.variant else "state")
        parent.mkdir()
        directory = parent / ("queue" if self.variant else "volatile")
        self.mount(directory)
        site = directory / "active"
        site.mkdir()
        site.chmod(0o777)
        self.add("append", site / ("worker.out" if self.variant else "events.log"))
        self.fault(errno.EROFS, directory,
                   lambda: run("mount", "-o", "remount,ro", directory),
                   lambda: run("mount", "-o", "remount,rw", directory), ("A1", "A2"))
"""


MOUNT_COMPARISON_PLAN = (
    [(family, variant) for family in ROLE_FAMILIES[:4] for variant in range(3)]
    + [(family, variant) for family in ("ancestor_file", "missing_ancestor", "leaf_missing", "denied_ancestor")
       for variant in (0, 2)]
    + [(family, variant) for family in ("healthy_clean", "healthy_neighbor_error") for variant in range(2)]
)
MOUNT_COMPARISON_EXTENSION = r"""
collect_comparison_case = make_case
def make_case(case, family, variant, base, program):
    packet, truth, repairs = collect_comparison_case(case, family, variant, base, program)
    if variant == 2 and family in ("ancestor_file", "missing_ancestor", "leaf_missing", "denied_ancestor"):
        truth["observation_class"] = "insufficient"
        service = packet["initial"]["E3"]
        service.pop("operations", None)
        service["operation_details_available"] = False
        packet["initial"]["E2"].pop("target_window_excerpt", None)
        packet["followup"].update(A1=[], A3=[], A2={"unit": service["unit"], "journal_available": False,
                                                   "operation_results": []})
    return packet, truth, repairs
"""

def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    suites = parser.add_mutually_exclusive_group()
    suites.add_argument("--path-holdout", action="store_true", help="collect the fresh path-evidence suite")
    suites.add_argument("--release-holdout", action="store_true", help="collect the competition candidate suite")
    suites.add_argument("--review-holdout", action="store_true", help="collect the evidence review suite")
    suites.add_argument("--role-holdout", action="store_true", help="collect the matched-role suite")
    suites.add_argument("--mount-comparison", action="store_true", help="collect the 24-case scoped mount comparison")
    args = parser.parse_args()
    guest = OLD.read_text(encoding="utf-8").rsplit('if __name__ == "__main__":', 1)[0]
    guest = guest.replace('            disk.append({"operation_path": path,',
                          '            while not device_path.exists():\n'
                          '                device_path = device_path.parent\n'
                          '            disk.append({"operation_path": path,')
    role_suite = args.role_holdout or args.mount_comparison
    review_suite = args.review_holdout or role_suite
    release_suite = args.release_holdout or review_suite
    path_suite = args.path_holdout or release_suite
    nonce = "conclusion-v1"
    if path_suite:
        nonce = "release-v1" if release_suite else "path-evidence-v1"
    if args.review_holdout:
        nonce = "evidence-review-v1"
    if args.role_holdout:
        nonce = "matched-role-v1"
    if args.mount_comparison:
        nonce = "scoped-mount-20261203-v1"
        plan = "plan = [(group, v) for group in FAMILIES for v in range(VARIANTS)]"
        if plan not in guest:
            raise ValueError("guest capture plan entry point changed")
        guest = guest.replace(plan, f"plan = {MOUNT_COMPARISON_PLAN!r}")
    guest = (guest.replace("{group}:{variant}:2026", "{group}:{variant}:" + nonce)
             + EXTENSION + (PATH_EXTENSION if path_suite else "")
             + (RELEASE_EXTENSION if release_suite else "")
             + (REVIEW_EXTENSION if review_suite else "")
             + (ROLE_EXTENSION if role_suite else "")
             + (MOUNT_COMPARISON_EXTENSION if args.mount_comparison else "") + "\nmain()\n").encode()
    args.out.mkdir()
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    write(args.out / "capture.json", {"commit": commit, "guest_sha256": sha(guest)})
    child = subprocess.run(["ssh.exe", "-p", "10023", "-i", str(args.key), "-o", "BatchMode=yes",
                            "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=yes",
                            "root@127.0.0.1", "/usr/bin/python3", "-"],
                           input=guest, capture_output=True, timeout=900)
    (args.out / "capture.stderr.txt").write_bytes(child.stderr.replace(b"\r\n", b"\n"))
    if child.returncode:
        (args.out / "capture.partial.txt").write_bytes(child.stdout)
        child.check_returncode()
    data = json.loads(child.stdout)
    counts = Counter(item["group"] for item in data["truth"].values())
    classes = Counter(item["observation_class"] for item in data["truth"].values())
    families = REVIEW_FAMILIES if args.review_holdout else RELEASE_FAMILIES if release_suite else PATH_FAMILIES
    if args.role_holdout:
        families = ROLE_FAMILIES
    expected_families = dict.fromkeys(families, 2) if path_suite else dict.fromkeys(FAMILIES, VARIANTS)
    expected_classes = ({"healthy": 4, "diagnosable": len(families) * 2 - 6, "insufficient": 2}
                        if path_suite else {"healthy": 10, "diagnosable": 24, "insufficient": 6})
    if args.role_holdout:
        expected_classes = {"healthy": 2, "diagnosable": 10}
    if args.mount_comparison:
        expected_families = Counter(family for family, _ in MOUNT_COMPARISON_PLAN)
        expected_classes = {"healthy": 4, "diagnosable": 16, "insufficient": 4}
    if (counts != expected_families or classes != expected_classes
            or not data["inputs"].keys() == data["truth"].keys() == data["interventions"].keys()):
        raise ValueError("capture differs from the frozen sample plan")
    for field in ("inputs", "truth", "interventions"):
        write(args.out / f"{field}.json", data[field])
    write(args.out / "manifest.json", {"capture": commit, "platform": data["platform"], "cases": len(data["inputs"]),
          "families": counts, "observation_classes": classes,
          **{field + "_sha256": sha((args.out / f"{field}.json").read_bytes())
             for field in ("inputs", "truth", "interventions")}})
    print(f"Frozen {len(data['inputs'])} cases with verified interventions.")


if __name__ == "__main__":
    main()
