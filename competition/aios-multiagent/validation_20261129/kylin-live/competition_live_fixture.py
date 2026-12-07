"""Prepare a verified two-root fixture inside a disposable Kylin test guest."""
import argparse
import errno
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import mkdtemp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, required=True, help="approved backend-readable test directory")
    parser.add_argument("--stderr-dir", type=Path, help="configured scoped stderr directory inside the test root")
    args = parser.parse_args()
    if os.geteuid() != 0 or os.uname().machine != "loongarch64":
        parser.error("run as the test operator in the isolated LoongArch64 guest")
    parent = args.parent.resolve(strict=True)
    if not re.fullmatch(r"/(?:tmp|var/tmp|home/consiliume2e)/[\w./-]+", str(parent)):
        parser.error("use an isolated scratch directory")
    stderr_dir = None
    if args.stderr_dir:
        stderr_dir = args.stderr_dir.resolve()
        if parent not in stderr_dir.parents:
            parser.error("stderr directory must be inside the approved test root")
        stderr_dir.mkdir(mode=0o755, exist_ok=True)

    root = Path(mkdtemp(prefix="consilium-dual-", dir=parent))
    root.chmod(0o755)
    blocked, missing = root / "blocked", root / "missing"
    name = root.name
    oracle_runs = {}

    for label, first, second in (
        ("neither", False, False), ("only_first", True, False),
        ("only_second", False, True), ("both_present", True, True),
    ):
        if blocked.is_dir() and first:
            (blocked / "config").unlink()
            blocked.rmdir()
        if first:
            blocked.write_text("blocking file\n", encoding="utf-8")
        elif not blocked.is_dir():
            blocked.unlink(missing_ok=True)
            blocked.mkdir()
            (blocked / "config").write_text("first control\n", encoding="utf-8")
        if second:
            missing.unlink(missing_ok=True)
        else:
            missing.write_text("second control\n", encoding="utf-8")

        target = name if label == "both_present" else f"{name}-{label.replace('_', '-')}"
        command = [
            "systemd-run", "--quiet", "--wait", "--pipe", f"--unit={target}",
            "--property=User=consiliume2e", "--setenv=LC_ALL=C", "/usr/bin/python3", "-c",
            "import sys\n"
            "failures=0\n"
            "for path in sys.argv[1:]:\n"
            "    try:\n"
            "        with open(path, 'rb') as source: source.read(1)\n"
            "    except OSError as exc:\n"
            "        print(f'{path}: {exc.strerror}', file=sys.stderr)\n"
            "        failures += 1\n"
            "sys.exit(failures)\n",
            str(blocked / "config"), str(missing),
        ]
        if label == "both_present":
            # Keep default journal streams for the diagnosis fixture. Witness the
            # two failures with the same fresh inputs and the same service user.
            witness = subprocess.run(command[:3] + ["--pipe", f"--unit={target}-witness", *command[5:]],
                                     capture_output=True, text=True, timeout=30)
            output_options = []
            if stderr_dir:
                captured = root / "invocation.stderr"
                output_options = [f"--property=StandardError=truncate:{captured}"]
            service = subprocess.run(command[:3] + output_options + command[4:],
                                     capture_output=True, text=True, timeout=45)
            if service.returncode != 2:
                raise ValueError("injected target service did not fail on both operations")
            if stderr_dir:
                invocation = subprocess.check_output(
                    ["systemctl", "show", f"{target}.service", "--property=InvocationID", "--value"],
                    text=True, timeout=10).strip()
                if not re.fullmatch(r"[a-f0-9]{32}", invocation):
                    raise ValueError("service invocation ID was not available")
                contents = captured.read_bytes()
                if not 0 < len(contents) <= 8192:
                    raise ValueError("service stderr was empty or exceeded the evidence budget")
                evidence = stderr_dir / f"{target}.service.{invocation}.stderr"
                with evidence.open("xb") as stream:
                    stream.write(contents)
                evidence.chmod(0o644)
        else:
            witness = subprocess.run(command, capture_output=True, text=True, timeout=30)
        failures = {
            "first": f"{blocked}/config: Not a directory" in witness.stderr,
            "second": f"{missing}: No such file or directory" in witness.stderr,
        }
        if failures != {"first": first, "second": second} or (witness.returncode != 0) != (first or second):
            raise ValueError(f"independent intervention did not match {label}: {witness.returncode} {failures}")
        oracle_runs[label] = sum(failures.values())

    print(json.dumps({
        "unit": f"{name}.service",
        "roots": [{"path": str(blocked), "errno": errno.ENOTDIR},
                  {"path": str(missing), "errno": errno.ENOENT}],
        "intervention_failure_counts": oracle_runs,
        "guest_kernel": os.uname().release,
    }, indent=2))


if __name__ == "__main__":
    main()
