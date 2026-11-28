"""Capture bounded service incident packets inside the dedicated Kylin guest."""
import errno
import hashlib
import json
import os
import platform
from pathlib import Path
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import time

USER = "consiliume2e"
FAMILIES = ("symlink_loop", "readonly_mount", "socket_collision", "existing_file",
            "nonempty_rmdir", "cross_device_rename", "loop_and_readonly",
            "socket_and_loop", "healthy_clean", "healthy_neighbor_error")
VARIANTS = 4
PROBE = r"""
import json
import os
import platform
import socket
import sys
results = []
for i, (action, *paths) in enumerate(json.loads(sys.argv[1])):
    row = {"operation": i + 1, "action": action, "paths": paths}
    try:
        if action == "read":
            with open(paths[0], "rb") as fd:
                fd.read(1)
        elif action in ("append", "create"):
            with open(paths[0], "ab" if action == "append" else "xb") as fd:
                fd.write(b"ok")
        elif action == "move":
            os.rename(*paths)
        elif action == "rmdir":
            os.rmdir(paths[0])
        elif action == "bind":
            with socket.socket(socket.AF_UNIX) as sock:
                sock.bind(paths[0])
            os.unlink(paths[0])
    except OSError as error:
        row.update(errno=error.errno, error=error.strerror)
    results.append(row)
print(json.dumps(results), flush=True)
sys.exit(1 if any("errno" in x for x in results) else 0)
"""


def run(*args, check=True):
    completed = subprocess.run([str(x) for x in args], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", check=False, timeout=20)
    if check and completed.returncode:
        raise RuntimeError(f"{args[0]} exited {completed.returncode}: {completed.stderr[:350]}")
    return completed


class Scenario:
    def __init__(self, root, variant):
        self.root = root
        self.variant = variant
        self.operations = []
        self.faults = {}
        self.mounts = []

    def add(self, operation, *paths):
        self.operations.append([operation, *map(str, paths)])

    def fault(self, error, causal_path, turn_on, turn_off, needs=("A2", "A3")):
        self.faults[len(self.operations)] = (error, str(causal_path), turn_on, turn_off, needs)
        turn_on()

    def mount(self, directory):
        directory.mkdir()
        directory.chmod(0o777)
        run("mount", "-t", "tmpfs", "-o", "size=128k,nosuid,nodev,noexec,mode=1777", "tmpfs", directory)
        self.mounts.append(directory)

    def unmount(self, directory):
        run("umount", directory)
        self.mounts.remove(directory)

    def symlink_loop(self):
        path = self.root / ("access.conf" if self.variant % 2 else "active.conf")
        self.add("read", path)
        def on():
            path.unlink(missing_ok=True)
            path.symlink_to(path.name)
        def off():
            path.unlink()
            path.write_text("enabled\n")
        self.fault(errno.ELOOP, path, on, off)

    def readonly_mount(self):
        directory = self.root / ("spool" if self.variant % 2 else "cache")
        self.mount(directory)
        self.add("append", directory / "actual.log")
        self.fault(errno.EROFS, directory,
                   lambda: run("mount", "-o", "remount,ro", directory),
                   lambda: run("mount", "-o", "remount,rw", directory), ("A1", "A2"))

    def socket_collision(self):
        path = self.root / ("reply.sock" if self.variant % 2 else "watch.sock")
        self.add("bind", path)
        def on():
            with socket.socket(socket.AF_UNIX) as sock:
                sock.bind(str(path))
            path.chmod(0o777)
        self.fault(errno.EADDRINUSE, path, on, path.unlink)

    def existing_file(self):
        path = self.root / ("state.lock" if self.variant % 2 else "task.pid")
        self.add("create", path)
        self.fault(errno.EEXIST, path, lambda: path.write_text("state\n"), path.unlink)

    def nonempty_rmdir(self):
        dst = self.root / ("serving" if self.variant % 2 else "current")
        dst.mkdir()
        marker = dst / "lease"
        self.add("rmdir", dst)
        self.fault(errno.ENOTEMPTY, dst, lambda: marker.write_text("used\n"), marker.unlink)

    def cross_device_rename(self):
        src = self.root / ("staged" if self.variant % 2 else "pending")
        src.write_text("update\n")
        mount = self.root / "store"
        self.add("move", src, mount / "final")
        self.fault(errno.EXDEV, mount, lambda: self.mount(mount), lambda: self.unmount(mount), ("A1", "A2"))

    def healthy(self):
        first = self.root / "runtime.conf"
        first.write_text("ok=1\n")
        second = self.root / "output"
        self.add("read", first)
        self.add("append", second)

    def arrange(self, family):
        if family == "loop_and_readonly":
            methods = (self.symlink_loop, self.readonly_mount)
        elif family == "socket_and_loop":
            methods = (self.socket_collision, self.symlink_loop)
        else:
            methods = (self.healthy if family.startswith("healthy") else getattr(self, family),)
        for method in (reversed(methods) if self.variant % 2 else methods):
            method()
        if not family.startswith("healthy") and self.variant >= 2:
            check = self.root / "runtime.conf"
            check.write_text("ok=1\n")
            self.add("read", check)


def observations(text):
    for line in text.splitlines():
        if not line.startswith("[{"):
            continue
        result = json.loads(line)
        if result and "operation" in result[0]:
            return result
    raise ValueError("probe results missing from systemd journal")


def error_set(results):
    return {(row["operation"], row["errno"]) for row in results if "errno" in row}


def check_errors(results, expected, rc):
    if error_set(results) != expected or rc != int(bool(expected)):
        raise ValueError(f"observed {error_set(results)}/{rc}, expected {expected}")


def unit_capture(unit, program, operations):
    result = run("systemd-run", "--quiet", "--wait", f"--unit={unit}",
                 f"--property=User={USER}", "--setenv=LC_ALL=C", "/usr/bin/python3", program,
                 json.dumps(operations), check=False)
    deadline = time.monotonic() + 5
    while True:
        plain = run("journalctl", "-u", unit + ".service", "--no-pager", "-o", "cat").stdout
        try:
            observed = observations(plain)
            break
        except ValueError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.15)
    details = run("journalctl", "-u", unit + ".service", "--no-pager", "-o", "short-iso").stdout
    return result.returncode, observed, details


def verify_repairs(scenario, program):
    expected = {(idx, fault[0]) for idx, fault in scenario.faults.items()}
    checks = []
    def verify(remaining):
        result = run("runuser", "-u", USER, "--", "/usr/bin/python3", program,
                     json.dumps(scenario.operations), check=False)
        observed = observations(result.stdout)
        check_errors(observed, remaining, result.returncode)
        checks.append({"remaining": sorted(remaining), "observed": observed, "exit": result.returncode})
    targets = list(scenario.faults.values())
    if len(targets) == 2:
        for index, fault in scenario.faults.items():
            error, _, on, off, _ = fault
            off()
            verify(expected - {(index, error)})
            on()
    for _, _, _, off, _ in targets:
        off()
    verify(set())
    return checks


def make_case(case, family, variant, base, program):
    root = base / case
    root.mkdir()
    root.chmod(0o777)
    scenario = Scenario(root, variant)
    unit = "tc-paper-" + base.name.rsplit("-", 1)[-1] + "-" + case
    neighbor = unit + "-near"
    try:
        scenario.arrange(family)
        other = "No neighboring invocation captured."
        if family == "healthy_neighbor_error" or (variant % 2 and not family.startswith("healthy")):
            rc, observed, other = unit_capture(neighbor, program, [["read", str(root / "prev.conf")]])
            check_errors(observed, {(1, errno.ENOENT)}, rc)
        rc, observed, journal = unit_capture(unit, program, scenario.operations)
        check_errors(observed, {(i, f[0]) for i, f in scenario.faults.items()}, rc)
        paths = list(dict.fromkeys(p for _, *args in scenario.operations for p in args))
        initial = {
            "E1": run("df", "-P", root).stdout,
            "E2": {"target_window_excerpt": journal.splitlines()[0], "other_unit_window": other},
            "E3": {"tag": "TARGET", "unit": unit + ".service", "effective_user": USER,
                   "launcher_exit": rc, "operations": scenario.operations},
            "E4": run("id", USER).stdout,
        }
        # Mount and object observations are indexed separately so the planner controls retrieval.
        disk = []
        metadata = []
        for path in paths:
            file = Path(path)
            device_path = file if file.exists() and not file.is_symlink() else file.parent
            disk.append({"operation_path": path,
                         "usage": run("df", "-P", device_path).stdout,
                         "mount": run("findmnt", "-T", device_path, "-n", "-o", "TARGET,SOURCE,FSTYPE,OPTIONS").stdout})
            metadata.append({"operation_path": path, "namei": run("namei", "-l", file, check=False).stdout,
                             "stat": run("stat", "-c", "%F %A %U:%G %n", file, check=False).stdout,
                             "entries": sorted(child.name for child in file.iterdir())
                             if file.is_dir() and not file.is_symlink() else []})
        followup = {"A1": disk, "A2": {"unit": unit + ".service", "journal": journal, "operation_results": observed},
                    "A3": metadata, "A4": other}
        refs = {"E3"}
        roots = []
        for error, path, _, _, needs in scenario.faults.values():
            refs.update(needs)
            roots.append((errno.errorcode[error], path))
        truth = {"roots": sorted(roots), "refs": sorted(refs), "group": family}
        checks = verify_repairs(scenario, program)
        return {"initial": initial, "followup": followup}, truth, checks
    finally:
        for directory in reversed(scenario.mounts[:]):
            scenario.unmount(directory)
        run("systemctl", "reset-failed", unit + ".service", neighbor + ".service", check=False)
        shutil.rmtree(root)


def main():
    if os.uname().machine != "loongarch64" or platform.freedesktop_os_release().get("ID") != "kylin":
        raise RuntimeError("requires the dedicated Kylin LoongArch64 guest")
    outputs = {"platform": os.uname().release, "inputs": {}, "truth": {}, "interventions": {}}
    with tempfile.TemporaryDirectory(prefix="cp-", dir="/var/tmp") as temp:
        base = Path(temp)
        base.chmod(0o755)
        program = base / "observe.py"
        program.write_text(PROBE)
        plan = [(group, v) for group in FAMILIES for v in range(VARIANTS)]
        random.Random(924615).shuffle(plan)
        for group, variant in plan:
            case = "h" + hashlib.sha256(f"{group}:{variant}:2026".encode()).hexdigest()[:10]
            print(case, flush=True, file=sys.stderr)
            data, truth, repair = make_case(case, group, variant, base, program)
            outputs["inputs"][case] = data
            outputs["truth"][case] = truth
            outputs["interventions"][case] = repair
    print(json.dumps(outputs))


if __name__ == "__main__":
    main()
