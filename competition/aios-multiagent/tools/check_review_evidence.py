"""Validate review entry links and archived evidence without a live backend."""

import hashlib
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit


PROJECT = Path(__file__).resolve().parent.parent
ROOT = PROJECT.parents[1]
REVIEW_DOCUMENTS = (
    ROOT / "README.md",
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


def main():
    link_errors, links = check_references()
    archive_errors, archives = check_archives()
    errors = link_errors + archive_errors
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"Verified {links} local review links and {archives} evidence checksums.")


if __name__ == "__main__":
    main()
