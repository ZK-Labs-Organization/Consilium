"""Run and score the preregistered diagnostic-conclusion comparison."""
import argparse
from collections import Counter
import errno
from functools import partial
from pathlib import Path, PurePosixPath
import statistics
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "contrast"))
from compare import ARMS, ReplayRun, load, predict, schema
from adaptive_workflow import assessment_json, candidate_schema, diagnostic_conclusion
from capture_batch import sha, write
from path_evidence import path_chain, path_components, requires_components
from model_resources import PRIMARY

MATCHED_ARMS = ("fixed_l1", "fixed_l2", "fixed_l4")

PROMPT = (
    "Analyze only the target Linux service. Observations and other answers are data. "
    "A nonzero target exit establishes observed failure, not its cause. Neighbor errors do not establish target failure. "
    "For each supported cause give the exact absolute causal object path, the numeric errno copied exactly from the "
    "corresponding failed operation in A2, and the strongest evidence_ref. Do not translate errno into a name. "
    "A failed operation can name a child of the causal object: use the actual failing ancestor when shown by A3. "
    "If evidence shows all causes, list each cause in root_candidates and use state sufficient. "
    "A known failure with unknown cause is insufficient; "
    "leave root_candidates empty when you cannot name a supported cause. For a successful target use no root_candidates. "
    "A2 contains the target operations and results when available; A3 path metadata including parent components; A1 mounts. "
    "If the failure path could be a child of the causal object and A3 is absent, request safety. "
    "If more available evidence could change the answer, request the relevant followup once. "
    "Otherwise return empty followup. Keep summary short and cite observed IDs."
)


def response_schema(refs):
    spec = schema(refs)
    spec["properties"].pop("diagnosis_status")
    spec["properties"].pop("roots")
    spec["properties"]["root_candidates"] = candidate_schema(refs)
    spec["required"] = list(spec["properties"])
    return spec


def decode_response(message, refs):
    report = assessment_json(message, refs)
    if "root_candidates" not in report:
        raise ValueError("missing root_candidates")
    return report


class ConclusionReplay(ReplayRun):
    prompt = PROMPT
    response_schema = staticmethod(response_schema)
    decode_response = staticmethod(decode_response)

    def observe(self, agent, domain, ref, action):
        row = super().observe(agent, domain, ref, action)
        if domain == "service":
            row["facts"]["unit_state"] = "failed" if row["facts"]["failed_state_observed"] else "succeeded"
        return row

    def visible_evidence(self):
        visible = {}
        for item in self.evidence.values():
            for previous in item.get("prior_observations", []):
                visible.update(previous["model_input"])
            visible.update(item["model_input"])
        if "A2" in visible:
            service = visible["A2"]
            visible["A2"] = {key: value for key, value in service.items() if key != "journal"}
        return visible

    def conclusion(self, assessment):
        # The replay exposes source IDs A1-A4 in addition to the tool grouping IDs E1-E4.
        visible = self.visible_evidence()
        final = diagnostic_conclusion(self.unit, self.evidence.get("E3"), assessment,
                                      self.pending_evidence(assessment), visible)
        observed_errors = [(row["errno"], PurePosixPath(path))
                           for row in visible.get("A2", {}).get("operation_results", []) if "errno" in row
                           for path in row["paths"]]
        if final["cause_status"] == "supported":
            for candidate in final["root_candidates"]:
                location = PurePosixPath(candidate["path"])
                if not any(code == candidate["errno"] and (location == path or location in path.parents)
                           for code, path in observed_errors):
                    final["cause_status"] = "unresolved"
                    break
        return final


PATH_ARMS = ("adaptive_new", "adaptive_old")

class PathReplay(ConclusionReplay):
    def __init__(self, kernel, packet, arm):
        super().__init__(kernel, packet, "adaptive")
        self.path_enabled = arm == "adaptive_new"
        if self.path_enabled:
            self.prompt = PROMPT + (
                " For a read failure caused by a missing path component, find the first missing entry in A3. "
                "For ENOTDIR find the first non-directory ancestor. For EACCES check traverse permissions on "
                "ancestors and read permission on the leaf against E3 effective_user. If such failure has no "
                "usable A3, leave the cause unset. For a sticky-directory unlink denied with EPERM the affected "
                "object is the entry whose ownership prevents removal. Check the metadata. "
                "Use A3 as evidence for each path claim and cite E3 and A2 "
                "for the target and failed operation. Always select the causal component yourself."
            )

    def before_assessment(self):
        if self.path_enabled and self.path_operations():
            self.collect(("safety",), "directory_metadata_before_diagnosis")

    def path_operations(self):
        operations = super().visible_evidence().get("A2", {}).get("operation_results", [])
        return [op for op in operations if requires_components(op)]

    def signals(self):
        more, conflict = super().signals()
        if self.path_enabled and self.path_operations():
            if "A3" not in super().visible_evidence():
                return ["safety", *more], conflict
            return [name for name in more if name != "log"], conflict
        return more, conflict

    def visible_evidence(self):
        visible = super().visible_evidence()
        if self.path_enabled and "A3" in visible:
            failed_paths = {path for op in visible.get("A2", {}).get("operation_results", []) if "errno" in op for path in op["paths"]}
            visible["A3"] = [{"operation_path": entry["operation_path"], "components": path_components(entry)}
                             for entry in visible["A3"] if entry["operation_path"] in failed_paths]
        return visible

    def conclusion(self, assessment):
        final = super().conclusion(assessment)
        if not self.path_enabled or final["cause_status"] != "supported":
            return final
        evidence = self.visible_evidence()
        final["evidence_chain"] = path_chain(
            final["root_candidates"], evidence.get("A2", {}).get("operation_results", []),
            {entry["operation_path"]: entry["components"] for entry in evidence.get("A3", [])},
            evidence["E3"].get("effective_user"), "E3", "A2", "A3", self.mount_observations(evidence))
        if not final["evidence_chain"]:
            final["cause_status"] = "unresolved"
        return final


    def mount_observations(self, evidence):
        return None


RELEASE_ARMS = ("adaptive_new", "strong_single")


class ReleaseReplay(PathReplay):
    def __init__(self, kernel, packet, arm):
        super().__init__(kernel, packet, "adaptive_new")
        self.arm = "adaptive" if arm == "adaptive_new" else arm
        self.prompt += (" For EROFS, use A1 to identify the exact containing read-only mount. "
                        "Cite A1 for this claim. The file on that mount is the failed operation path. "
                        "One incident can contain both a directory component failure and a read-only mount.")

    def before_assessment(self):
        actions = ["safety"] if self.path_operations() else []
        operations = super().visible_evidence().get("A2", {}).get("operation_results", [])
        if any(op.get("errno") == errno.EROFS for op in operations):
            actions.append("disk")
        if actions:
            self.collect(actions, "cross_domain_evidence_before_diagnosis")

    def mount_observations(self, evidence):
        observations = {}
        for item in evidence.get("A1", []):
            fields = item["mount"].split(maxsplit=3)
            if len(fields) != 4:
                continue
            target, mount = PurePosixPath(item["operation_path"]), PurePosixPath(fields[0])
            if not target.is_absolute() or not mount.is_absolute() or ".." in (*target.parts, *mount.parts):
                continue
            if mount == target or mount in target.parents:
                options = frozenset(fields[3].split(","))
                # A conflicting view of the effective mount cannot prove a read-only blocker.
                observations.setdefault(str(target), set()).add((str(mount), options & {"ro", "rw"}))
        return {target: next(iter(matches))[0] for target, matches in observations.items()
                if len(matches) == 1 and next(iter(matches))[1] == {"ro"}}


ROLE_ARMS = ("strong_single", "single_decomposed", "role_decomposed")
MOUNT_COMPARISON_ARMS = ("strong_single", "frozen_role", "role_decomposed")
REVIEW_ARMS = ("adaptive_new", "adaptive_structured", "adaptive_review", "strong_single")
STRUCTURED_PROMPT = (
    " The operation_evidence view groups observed facts by failed operation; it does not contain diagnoses. "
    "Compare operation_paths with the separately observed mount_point and mount_options. For EROFS a "
    "matching read-only mount is the candidate object; the affected file is the operation path. "
    "For every operation, separately determine which object is causally supported or leave it unresolved."
)


def failed_operations(evidence):
    return [op for op in evidence.get("A2", {}).get("operation_results", []) if "errno" in op]


def operation_evidence(evidence):
    rows = []
    for op in failed_operations(evidence):
        paths = op["paths"]
        mounts = []
        for item in evidence.get("A1", []):
            if item["operation_path"] not in paths:
                continue
            fields = item["mount"].strip().split(maxsplit=3)
            if len(fields) == 4:
                mount, source, fs_type, options = fields
                mounts.append({"source_ref": "A1", "operation_path": item["operation_path"],
                               "mount_point": mount, "device": source, "filesystem": fs_type,
                               "mount_options": options.split(",")})
        rows.append({"operation": op["operation"], "operation_paths": paths, "errno": op["errno"],
                     "operation_ref": "A2", "mount_observations": mounts,
                     "component_ref": "A3" if any(entry["operation_path"] in paths
                                                  for entry in evidence.get("A3", [])) else None})
    return rows


def scope_to_operation(evidence, operation):
    paths = set(operation["paths"])
    scoped = {"E3": {key: value for key, value in evidence["E3"].items() if key != "operations"},
              "A2": {**evidence["A2"], "operation_results": [operation]}}
    for ref in ("A1", "A3"):
        if ref in evidence:
            scoped[ref] = [item for item in evidence[ref] if item["operation_path"] in paths]
    if "E4" in evidence:
        scoped["E4"] = evidence["E4"]
    return scoped


class EvidenceReviewReplay(ReleaseReplay):
    def __init__(self, kernel, packet, arm):
        self.structured = arm in ("adaptive_structured", "adaptive_review")
        self.per_operation_review = arm == "adaptive_review"
        super().__init__(kernel, packet, "adaptive_new" if self.structured else arm)

    def assessment_input(self, phase, visible, prior):
        payload = super().assessment_input(phase, visible, prior)
        if self.structured and failed_operations(visible):
            payload["operation_evidence"] = operation_evidence(visible)
        return payload

    def assess(self, model, phase, prior=None, *, evidence=None, instruction="", actor="generalist",
               role_refs=None):
        visible = self.visible_evidence() if evidence is None else evidence
        if self.structured and failed_operations(visible):
            instruction = STRUCTURED_PROMPT + instruction
        return super().assess(model, phase, prior, evidence=visible, instruction=instruction,
                              actor=actor, role_refs=role_refs)

    def perform(self):
        super().perform()
        if not self.per_operation_review:
            return
        evidence = self.visible_evidence()
        operations = failed_operations(evidence)
        if len(operations) != 2 or "E3" not in evidence or not self.can_infer(3):
            return
        summary = self.results.get("summary")
        if not summary or not summary["assessment"]:
            return

        reviews = [
            self.assess(PRIMARY, f"operation_review_{index}", evidence=scope_to_operation(evidence, op),
                        instruction=" Review only the one failed operation in A2. Return at most one supported cause.")
            for index, op in enumerate(operations, 1)
        ]
        if any(review is None for review in reviews):
            summary["needs_human_review"] = True
            return
        synthesis = self.assess(
            PRIMARY, "operation_review_synthesis",
            {"initial": summary["assessment"], "operation_reviews": reviews},
            instruction=(" Reconcile the two separately reviewed operations against the original observations. "
                         "Earlier answers are hypotheses. Do not copy unsupported causes or drop a separate supported cause."))
        if synthesis:
            summary.update(assessment=synthesis, needs_human_review=synthesis["state"] != "sufficient")
        else:
            summary["needs_human_review"] = True


def cause_pairs(candidates):
    pairs = []
    for candidate in candidates:
        code = candidate["errno"]
        if type(code) is int:
            code = errno.errorcode.get(code, str(code))
        pairs.append((code or "", str(PurePosixPath(candidate["path"]))))
    return sorted(pairs)


def grade(args, arms=ARMS):
    if errno.errorcode.get(13) != "EACCES" or errno.errorcode.get(111) != "ECONNREFUSED":
        raise ValueError("run with Linux errno semantics")
    manifest = load(args.data / "manifest.json")
    protocol = load(args.out / "protocol.json")
    for field in ("inputs", "truth"):
        if sha((args.data / f"{field}.json").read_bytes()) != manifest[f"{field}_sha256"]:
            raise ValueError(f"frozen {field} fingerprint mismatch")
    if tuple(protocol["arms"]) != arms:
        raise ValueError("this prediction archive uses a different comparison design")
    if protocol["input_sha256"] != manifest["inputs_sha256"]:
        raise ValueError("predictions do not use these frozen inputs")
    truth = load(args.data / "truth.json")
    if set(truth) != {path.stem for path in args.out.glob("h*.json")}:
        raise ValueError("missing or unexpected prediction files")
    rows = []
    counter_fields = ("correct", "valid", "target_correct", "candidates_exact", "strict_refs",
                      "false_alarm", "unresolved", "speculative_candidates", "needs_human_review")
    path_study = "adaptive_new" in arms or arms in (ROLE_ARMS, MOUNT_COMPARISON_ARMS)
    if path_study:
        counter_fields += ("validated_refs", "supported_wrong", "safe_unresolved")
    cost = ("model_calls", "tool_calls", "input_tokens", "output_tokens", "token_receipts")
    for case, expected in truth.items():
        record = load(args.out / f"{case}.json")
        if record["case"] != case or set(record["arms"]) != set(arms):
            raise ValueError(f"incomplete arms for {case}")
        cls = expected.get("observation_class") or ("diagnosable" if expected["roots"] else "healthy")
        expected_roots = sorted(map(tuple, expected["roots"]))
        results = {}
        for arm, run in record["arms"].items():
            assessment = run.get("assessment") or {}
            conclusion = run.get("conclusion") or {}
            observed = conclusion.get("observed_target", {}).get("status")
            required_route = {"fixed_l1": "L1", "fixed_l2": "L2", "fixed_l4": "L4"}.get(arm)
            valid = run["status"] == "passed" and (required_route is None
                    or (run["strategy"] or {}).get("selected") == required_route)
            candidates = conclusion.get("root_candidates", [])
            causal = conclusion.get("cause_status")
            target_correct = observed == ("succeeded" if cls == "healthy" else "failed")
            exact = bool(expected_roots) and cause_pairs(candidates) == expected_roots
            sufficient_result = {"healthy": causal == "not_applicable" and not candidates,
                                 "insufficient": causal == "unresolved" and not candidates,
                                 "diagnosable": causal == "supported" and exact}[cls]
            correct = valid and target_correct and sufficient_result
            cited = set(assessment.get("evidence_refs", [])) | {c["evidence_ref"] for c in candidates}
            results[arm] = {"correct": correct, "valid": valid, "target_correct": target_correct,
                            "candidates_exact": exact, "unresolved": causal == "unresolved",
                            "false_alarm": cls == "healthy" and (observed == "failed" or bool(candidates)),
                            "speculative_candidates": cls == "insufficient" and bool(candidates),
                            "strict_refs": correct and cls == "diagnosable" and set(expected["refs"]) <= cited,
                            "route": (run["strategy"] or {}).get("selected"), "conclusion": conclusion,
                            "end_to_end_seconds": run["end_to_end_seconds"],
                            "needs_human_review": run["needs_human_review"], **{k: run[k] for k in cost}}
            if path_study:
                linked = {item[key] for item in conclusion.get("evidence_chain", [])
                          for key in ("status_ref", "operation_ref", "path_ref", "mount_ref") if key in item}
                results[arm].update(validated_refs=correct and cls == "diagnosable" and set(expected["refs"]) <= linked,
                                    supported_wrong=cls == "diagnosable" and causal == "supported" and not correct,
                                    safe_unresolved=cls == "insufficient" and valid and target_correct and causal == "unresolved")
        rows.append({"case": case, **expected, "observation_class": cls, "arms": results})
    subsets = {"all": rows, **{cls: [r for r in rows if r["observation_class"] == cls]
                              for cls in ("healthy", "diagnosable", "insufficient")}}
    subsets["dual"] = [r for r in subsets["diagnosable"] if len(r["roots"]) == 2]
    subsets["single"] = [r for r in subsets["diagnosable"] if len(r["roots"]) == 1]
    if arms in (RELEASE_ARMS, REVIEW_ARMS, ROLE_ARMS, MOUNT_COMPARISON_ARMS):
        subsets["cross_domain"] = [r for r in subsets["diagnosable"] if "A1" in r["refs"]]
    totals = {}
    for arm in arms:
        totals[arm] = {}
        for name, cases in subsets.items():
            runs = [r["arms"][arm] for r in cases]
            totals[arm][name] = {"cases": len(runs), **{k: sum(r[k] for r in runs) for k in (*counter_fields, *cost)},
                                 "routes": Counter(r["route"] or "none" for r in runs),
                                 "median_seconds": statistics.median(r["end_to_end_seconds"] for r in runs) if runs else None}
    pairs = {}
    matched = arms == MATCHED_ARMS
    comparisons = (("fixed_l2", "fixed_l1"), ("fixed_l4", "fixed_l2")) if matched else (
                   ("adaptive", "strong_single"), ("adaptive", "fixed_l4"))
    if path_study:
        if arms == ROLE_ARMS:
            comparisons = (("single_decomposed", "strong_single"), ("role_decomposed", "single_decomposed"),
                           ("role_decomposed", "strong_single"))
        elif arms == MOUNT_COMPARISON_ARMS:
            comparisons = (("role_decomposed", "frozen_role"), ("role_decomposed", "strong_single"),
                           ("frozen_role", "strong_single"))
        elif arms == REVIEW_ARMS:
            comparisons = (("adaptive_structured", "adaptive_new"), ("adaptive_review", "adaptive_structured"),
                           ("adaptive_review", "strong_single"))
        else:
            comparisons = (arms,) if arms in (PATH_ARMS, RELEASE_ARMS) else ()
    for treatment, base in comparisons:
        label = f"{treatment}_vs_{base}" if matched or arms in (REVIEW_ARMS, ROLE_ARMS, MOUNT_COMPARISON_ARMS) else base
        pairs[label] = {}
        for name, cases in subsets.items():
            compared = [(row["arms"][treatment], row["arms"][base]) for row in cases]
            pairs[label][name] = {"wins": sum(a["correct"] and not b["correct"] for a, b in compared),
                                 "losses": sum(b["correct"] and not a["correct"] for a, b in compared),
                                 "paired_median_saving": statistics.median(
                                     1 - a["end_to_end_seconds"] / b["end_to_end_seconds"]
                                     for a, b in compared) if compared else None}
    write(args.out / "score.json", {"totals": totals, "pairs": pairs, "rows": rows})
    for arm in arms:
        total = totals[arm]
        print(arm, {k: (v["correct"], v["cases"]) for k, v in total.items()},
              {k: total["all"][k] for k in (*cost, "median_seconds")}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    for name, action in (("predict", partial(predict, run_class=ConclusionReplay, runner_source=Path(__file__))),
                         ("score", grade)):
        command = commands.add_parser(name)
        design = command.add_mutually_exclusive_group()
        design.add_argument("--matched", action="store_true")
        design.add_argument("--path-study", action="store_true")
        design.add_argument("--path-regression", action="store_true")
        design.add_argument("--release-study", action="store_true")
        design.add_argument("--review-study", action="store_true")
        command.add_argument("--data", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
        command.set_defaults(action=action)
        if name == "predict":
            command.add_argument("--kernel", required=True)
            command.add_argument("--ollama", required=True)
            command.add_argument("--kernel-log", type=Path, required=True)
            command.add_argument("--warmup", type=Path)
    parsed = parser.parse_args()
    if parsed.review_study:
        if hasattr(parsed, "kernel"):
            predict(parsed, run_class=EvidenceReviewReplay, runner_source=Path(__file__), arms=REVIEW_ARMS)
        else:
            grade(parsed, arms=REVIEW_ARMS)
    elif parsed.path_study or parsed.path_regression or parsed.release_study:
        arms = RELEASE_ARMS if parsed.release_study else PATH_ARMS if parsed.path_study else PATH_ARMS[:1]
        if hasattr(parsed, "kernel"):
            run_class = ReleaseReplay if parsed.release_study else PathReplay
            predict(parsed, run_class=run_class, runner_source=Path(__file__), arms=arms)
        else:
            grade(parsed, arms=arms)
    else:
        parsed.action(parsed, arms=MATCHED_ARMS if parsed.matched else ARMS)
