"""Recreate the archived missing-parent and denied-ancestor case on the isolated guest."""
import argparse
import errno
import json
import os
from pathlib import Path
import re
import subprocess


CASE = "h17b51cb7b2"
ACCOUNT = "consiliume2e"
PROBE = """
import os, pwd, sys
print(pwd.getpwuid(os.geteuid()).pw_name)
failures = 0
for path in sys.argv[1:]:
    try:
        with open(path, 'rb') as stream:
            stream.read(1)
    except OSError as error:
        print(f'{path}: {error.strerror}', file=sys.stderr)
        failures += 1
sys.exit(failures)
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log-root", type=Path, required=True)
    parser.add_argument("--stderr-dir", type=Path, required=True)
    args = parser.parse_args()
    if os.geteuid() != 0 or os.uname().machine != "loongarch64":
        parser.error("this fixture requires the isolated LoongArch64 guest operator")
    base = args.log_root.resolve(strict=True)
    captures = args.stderr_dir.resolve(strict=True)
    if base != args.log_root or not base.is_relative_to(Path("/tmp/threshcore-kylinlive1129")):
        parser.error("use the designated isolated log root")
    if base not in captures.parents or captures != args.stderr_dir:
        parser.error("use the existing invocation capture directory inside the log root")
    attrs = captures.stat()
    if attrs.st_uid != 0 or attrs.st_mode & 0o022:
        parser.error("the invocation directory must be operator-owned")
    root = base / f"consilium-{CASE}"
    root.mkdir(mode=0o755)
    binary = ["/usr/bin/python3", "-c", PROBE, str(root / "snapshots/manifest.json"), str(root / "secrets/config")]
    snapshots, secrets = root / "snapshots", root / "secrets"
    snapshots.mkdir(mode=0o755)
    manifest = snapshots / "manifest.json"
    manifest.write_text("fixture\n", encoding="utf-8")
    manifest.chmod(0o644)
    secrets.mkdir(mode=0o755)
    config = secrets / "config"
    config.write_text("fixture\n", encoding="utf-8")
    config.chmod(0o644)

    counts = {}
    for label, missing, denied in (("neither", False, False), ("only_first", True, False),
                                   ("only_second", False, True), ("both_present", True, True)):
        if missing and snapshots.exists():
            manifest.unlink()
            snapshots.rmdir()
        elif not missing and not snapshots.exists():
            snapshots.mkdir(mode=0o755)
            manifest.write_text("fixture\n", encoding="utf-8")
            manifest.chmod(0o644)
        secrets.chmod(0o700 if denied else 0o755)
        witness = subprocess.run(["sudo", "-n", "-u", ACCOUNT, *binary], text=True,
                                 capture_output=True, timeout=35, env={**os.environ, "LC_ALL": "C"})
        expected = ([f"{binary[-2]}: No such file or directory"] if missing else [])
        if denied:
            expected.append(f"{binary[-1]}: Permission denied")
        if (witness.stdout.strip() != ACCOUNT or witness.returncode != len(expected)
                or witness.stderr.splitlines() != expected):
            raise RuntimeError(f"failed isolated intervention {label}")
        counts[label] = len(expected)

    unit = root.name + ".service"
    stdout, stderr = root / "process-user", root / "process-stderr"
    launch = subprocess.run([
        "systemd-run", "--quiet", "--wait", f"--unit={unit}", f"--property=User={ACCOUNT}",
        f"--property=StandardOutput=truncate:{stdout}", f"--property=StandardError=truncate:{stderr}",
        "--setenv=LC_ALL=C", *binary,
    ], timeout=40)
    invocation = subprocess.check_output(
        ["systemctl", "show", unit, "--property=InvocationID", "--value"], text=True, timeout=10).strip()
    if (launch.returncode != 2 or not re.fullmatch("[a-f0-9]{32}", invocation)
            or stdout.read_text(encoding="utf-8").strip() != ACCOUNT):
        raise RuntimeError("the failed invocation did not provide the measured execution identity")
    data = stderr.read_bytes()
    if data.decode("utf-8").splitlines() != expected:
        raise RuntimeError("invocation stderr differs from the independent witness")
    for path, content in (
        (captures / f"{unit}.{invocation}.stderr", data),
        (captures / f"{unit}.{invocation}.euser", stdout.read_bytes()),
        (base / f"{unit}.log", data),
    ):
        with path.open("xb") as output:
            output.write(content)
        path.chmod(0o644)
    print(json.dumps({"archive_case": CASE, "unit": unit, "guest_kernel": os.uname().release,
                      "effective_user": ACCOUNT, "invocation_id": invocation,
                      "roots": [{"path": str(snapshots), "errno": errno.ENOENT},
                                {"path": str(secrets), "errno": errno.EACCES}],
                      "intervention_failure_counts": counts}, indent=2))


if __name__ == "__main__":
    main()
