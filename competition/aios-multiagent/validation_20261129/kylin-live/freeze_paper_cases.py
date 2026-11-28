"""Freeze Kylin holdout observations and independently verified truth before prediction."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

from matched_rca import dump, sha
from paper_guest_cases import FAMILIES, VARIANTS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if head != args.commit:
        raise ValueError("collector must run from the frozen commit")
    args.out.mkdir()
    guest = Path(__file__).with_name("paper_guest_cases.py").read_bytes()
    dump(args.out / "capture.json", {"source_commit": head, "guest_collector_sha256": sha(guest)})
    captured = subprocess.run(
        ["ssh.exe", "-p", "10023", "-i", str(args.key), "-o", "BatchMode=yes",
         "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=yes",
         "root@127.0.0.1", "/usr/bin/python3", "-"],
        input=guest, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=480,
    )
    (args.out / "capture.stderr.txt").write_bytes(captured.stderr.replace(b"\r\n", b"\n"))
    if captured.returncode:
        (args.out / "capture.partial.txt").write_bytes(captured.stdout)
        captured.check_returncode()
    records = json.loads(captured.stdout)
    counts = Counter(row["group"] for row in records["truth"].values())
    if (counts != {name: VARIANTS for name in FAMILIES}
            or not records["inputs"].keys() == records["truth"].keys() == records["interventions"].keys()):
        raise ValueError("incomplete frozen holdout")
    for file, contents in (("inputs.json", records["inputs"]), ("truth.json", records["truth"]),
                           ("interventions.json", records["interventions"])):
        dump(args.out / file, contents)
    dump(args.out / "manifest.json", {
        "scope": "held-out Kylin systemd captures; family-level grouped variants",
        "platform": records["platform"], "source_commit": head,
        "input_sha256": sha((args.out / "inputs.json").read_bytes()),
        "truth_sha256": sha((args.out / "truth.json").read_bytes()),
        "verification_sha256": sha((args.out / "interventions.json").read_bytes()),
        "groups": counts, "cases": len(records["inputs"]),
    })
    print(f"Frozen {len(records['inputs'])} cases across {len(counts)} families.", flush=True)


if __name__ == "__main__":
    main()
