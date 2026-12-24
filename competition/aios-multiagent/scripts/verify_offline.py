"""Validate review entry links and archived evidence without a live backend."""

import subprocess
import sys
from zipfile import ZipFile
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit


PROJECT = Path(__file__).resolve().parent.parent
ROOT = PROJECT.parents[1]
REVIEW_DOCUMENTS = (
    ROOT / "README.md",
    ROOT / "docs/process/CONTRIBUTIONS.md",
    PROJECT / "README.md",
    PROJECT / "DEMO_RUNBOOK.md",
    PROJECT / "EVIDENCE_INDEX.md",
)
LINK = re.compile(r"\[[^\]\n]+\]\((<[^>]+>|[^\s)]+)\)")
HEADING = re.compile(r"^#{1,6}\s+(.+)$", re.MULTILINE)


def section_ids(text):
    counts = {}
    anchors = set()
    for title in HEADING.findall(text):
        words = re.sub(r"[^\w -]", "", title.strip().lower())
        slug = words.replace(" ", "-")
        suffix = counts.get(slug, 0)
        anchors.add(f"{slug}-{suffix}" if suffix else slug)
        counts[slug] = suffix + 1
    return anchors


def check_references():
    errors, checked = [], 0
    for document in REVIEW_DOCUMENTS:
        for match in LINK.finditer(document.read_text(encoding="utf-8")):
            reference = match[1].strip("<>")
            url = urlsplit(reference)
            if url.scheme or url.netloc:
                continue
            target = (document.parent / unquote(url.path)).resolve() if url.path else document
            if not target.is_relative_to(ROOT) or not target.exists():
                errors.append(f"{document.relative_to(ROOT)}: unresolved link {reference}")
            elif url.fragment and target.suffix == ".md":
                if unquote(url.fragment) not in section_ids(target.read_text(encoding="utf-8")):
                    errors.append(f"{document.relative_to(ROOT)}: missing heading {reference}")
            checked += 1
    return errors, checked


def check_archives():
    evidence = PROJECT / "validation_20261216"
    manifest = json.loads((evidence / "checksums.json").read_text(encoding="utf-8"))
    if not manifest:
        return ["Evidence manifest is empty"], 0
    errors = []
    for name, expected in manifest.items():
        target = (evidence / name).resolve()
        if not target.is_relative_to(evidence) or not target.is_file():
            errors.append(f"Evidence file missing: {name}")
        elif hashlib.sha256(target.read_bytes()).hexdigest() != expected:
            errors.append(f"Evidence checksum mismatch: {name}")
    return errors, len(manifest)


def check_pair(name):
    with ZipFile(PROJECT / "validation_20261216" / name) as archive:
        summary = json.loads(archive.read("pairs/summary.json"))
        if summary["pairs_passed"] != 1 or summary["pairs_requested"] != 1:
            raise ValueError(f"{name}: invalid pair")
        pair, = summary["measurements"]
        if pair["serial"]["workload"] != pair["parallel"]["workload"]:
            raise ValueError(f"{name}: workload mismatch")
        workload = pair["serial"]["workload"]
        if (sorted(workload["actions"]) != ["disk", "log", "policy", "service_detail"]
                or len(workload["model_routes"]) != 4):
            raise ValueError(f"{name}: unexpected actions or model calls")
        seconds, wall = [], []
        for workers, side in [(1, "serial"), (4, "parallel")]:
            run = json.loads(archive.read(f"pairs/pair-01-w{workers}.json"))
            final = run["final"]
            reviews = {m["message_id"] for m in run["messages"] if m.get("review_valid") is True}
            expected = {"peer_disk_to_log_reply", "peer_log_to_service_reply",
                        "peer_service_to_safety_reply"}
            if (run["workers"] != workers or not pair[side]["correct"]
                    or final["write_authorized"] is not False
                    or len({e["path"] for e in final["evidence_chain"]}) != 2
                    or reviews != expected):
                raise ValueError(f"{name}: {side} diagnosis or review mismatch")
            seconds.append(run["finished_at"] - run["started_at"])
            wall.append(run["workflow_wall_seconds"])
        savings = 1 - seconds[1] / seconds[0]
        wall_savings = 1 - wall[1] / wall[0]
        if (abs(savings - summary["median_paired_savings_fraction"]) > 1e-8
                or abs(wall_savings - summary["median_paired_wall_savings_fraction"]) > 1e-8):
            raise ValueError(f"{name}: timing mismatch")
        print(f"{name}: 2 roots, 3 reviews per run, workflow {savings:.2%}, wall {wall_savings:.2%}")


def main():
    subprocess.run([sys.executable, "-I", "-S", "-B", "-m", "unittest", "discover",
                    "-s", str(PROJECT / "tools")], cwd=ROOT, check=True)
    link_errors, links = check_references()
    archive_errors, archives = check_archives()
    errors = link_errors + archive_errors
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"Verified {links} local review links and {archives} evidence checksums.")
    for name in ("ollama-four-slot-accepted-pair.zip",
                 "ollama-four-slot-h17b51cb7b2-pair.zip",
                 "ollama-h17-parallel-collection-pair.zip"):
        check_pair(name)


if __name__ == "__main__":
    main()
