"""Deterministic verification of proposed roots; no model calls or truth labels."""
import errno
import hashlib
import json
from pathlib import PurePosixPath

from path_evidence import observed_blocker


def readonly_mount_for(target, observations):
    target_path = PurePosixPath(target)
    matches = []
    for observation in observations:
        if observation["operation_path"] != target:
            continue
        fields = observation["mount"].split(maxsplit=3)
        if len(fields) != 4 or not fields[0].startswith("/"):
            return None
        path = PurePosixPath(fields[0])
        if path not in (target_path, *target_path.parents):
            return None
        modes = set(fields[3].split(",")) & {"ro", "rw"}
        if len(modes) != 1:
            return None
        matches.append((path, "ro" in modes))
    if not matches:
        return None
    depth = max(len(path.parts) for path, _ in matches)
    deepest = {(path, readonly) for path, readonly in matches if len(path.parts) == depth}
    if len(deepest) != 1:
        return None
    path, readonly = deepest.pop()
    return str(path) if readonly else None


def verify_one(operation, candidate, evidence, *, scoped_components=False):
    targets = operation.get("paths", [])
    code = operation.get("errno")
    if len(targets) != 1 or candidate["errno"] != code or candidate["evidence_ref"] not in evidence:
        return None
    target = targets[0]
    path = PurePosixPath(target)
    if not path.is_absolute() or ".." in path.parts or str(path) != target:
        return None
    if code == errno.EROFS:
        blocker = readonly_mount_for(target, evidence.get("A1", []))
        ref, field = "A1", "mount_ref"
    elif code in (errno.EACCES, errno.ENOENT, errno.ENOTDIR):
        rows = [row["components"] for row in evidence.get("A3", []) if row["operation_path"] == target]
        if len(rows) != 1:
            return None
        components = rows[0]
        lineage = [str(part) for part in (*reversed(path.parents), path)]
        paths = [item["path"] for item in components]
        # The production collector traverses securely from root but publishes
        # only policy-approved metadata. ENOENT/ENOTDIR can be established by
        # that contiguous observed suffix. Permission checks still need root.
        if scoped_components and code in (errno.ENOENT, errno.ENOTDIR) and paths:
            if paths[0] not in lineage:
                return None
            lineage = lineage[lineage.index(paths[0]):]
        if paths != lineage[:len(paths)]:
            return None
        blocker = observed_blocker(code, target, operation["action"], components,
                                   evidence["E3"].get("effective_user"))
        ref, field = "A3", "path_ref"
    else:
        return None
    if blocker is None or candidate["path"] not in (target, blocker):
        return None
    return (
        {"path": blocker, "errno": code, "evidence_ref": ref},
        {"path": blocker, "operation_path": target, "errno": code,
         "status_ref": "E3", "operation_ref": "A2", field: ref},
    )


def _service_operation(row):
    return {"paths": [row.get("operation_path")], "errno": row.get("errno"),
            "action": row.get("action", "unknown")}


def _service_evidence(context):
    return {"E3": context, "A3": context.get("path_evidence", []), "A1": context.get("mount_evidence", [])}


def observed_service_operations(context):
    """Check whether the captured operations support distinct roots before inference."""
    if context.get("path_evidence_source") != "unit_invocation_stderr":
        return []
    evidence = _service_evidence(context)
    pairs = []
    for row in evidence["A3"]:
        target, code = row.get("operation_path"), row.get("errno")
        try:
            checked = verify_one(_service_operation(row), {"path": target, "errno": code, "evidence_ref": "E3"},
                                 evidence, scoped_components=True)
        except (KeyError, TypeError, ValueError, IndexError):
            checked = None
        if not checked:
            return []
        pairs.append(checked[1])
    return pairs if len({(row["path"], row["errno"]) for row in pairs}) == len(pairs) else []


def verify_live_conclusion(conclusion, assessment, service, pending=False):
    """Require a complete operation chain from the target service observation.

    Model proposals remain in the audit even when publication is rejected. The
    same verify_one primitive is used by archived prediction replay.
    """
    proposals = [dict(row) for row in assessment.get("root_candidates", [])]
    context = service.get("model_input", {})
    rows = context.get("path_evidence", [])
    audit = {"version": 1, "status": "rejected", "reason": "incomplete_evidence",
             "model_candidates": proposals, "verified_candidates": [],
             "additional_model_calls": 0,
             "input_sha256": hashlib.sha256(json.dumps(
                 {"target": conclusion["observed_target"], "assessment": assessment,
                  "service": service, "pending": pending},
                 sort_keys=True, ensure_ascii=False).encode()).hexdigest()}
    result = {**conclusion, "cause_status": "unresolved", "evidence_verification": audit}
    target_status = conclusion["observed_target"]["status"]
    if target_status in ("active", "succeeded"):
        audit.update(status="not_applicable", reason="target_healthy")
        result["cause_status"] = "not_applicable" if not proposals else "unresolved"
        return result
    if target_status != "failed":
        audit["reason"] = "target_unobserved"
        return result
    if assessment.get("state") != "sufficient" or pending:
        audit["reason"] = "assessment_incomplete"
        return result
    if not proposals:
        audit["reason"] = "no_model_candidates"
        return result
    if (not rows or service.get("source_scope") != "service_detail"
            or context.get("path_evidence_source") != "unit_invocation_stderr"):
        return result
    # Production E3 bundles invocation-scoped operations and path observations.
    evidence = _service_evidence(context)
    verified, chain = [], []
    for row in rows:
        operation = _service_operation(row)
        matches = []
        for candidate in proposals:
            if candidate.get("evidence_ref") != "E3":
                continue
            try:
                checked = verify_one(operation, candidate, evidence, scoped_components=True)
            except (KeyError, TypeError, ValueError, IndexError):
                checked = None
            if checked:
                matches.append(checked)
        if len(matches) != 1:
            audit["reason"] = "operation_not_uniquely_supported"
            return result
        candidate, link = matches[0]
        candidate = {**candidate, "evidence_ref": "E3"}
        link = {key: ("E3" if key.endswith("_ref") else value) for key, value in link.items()}
        if candidate not in verified:
            verified.append(candidate)
        chain.append(link)
    # Reject extra, unrelated hypotheses as well as omitted operations.
    for proposal in proposals:
        if not any(proposal.get("evidence_ref") == "E3" and
                   proposal.get("errno") == item["errno"] and
                   proposal.get("path") in (item["path"], item["operation_path"])
                   for item in chain):
            audit["reason"] = "uncorroborated_candidate"
            return result
    audit.update(status="verified", reason="complete_operation_chain", verified_candidates=verified)
    return {**result, "cause_status": "supported", "root_candidates": verified,
            "evidence_chain": chain, "cause_origin": "validated_path_observation"}
