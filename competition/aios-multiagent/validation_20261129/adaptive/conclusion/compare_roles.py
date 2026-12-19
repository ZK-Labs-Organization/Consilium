"""Matched study of whole-context diagnosis, decomposition, and actual role dispatch."""
import argparse
import errno
import json
import os
import re
from pathlib import Path

from compare_conclusion import (
    COOPERATIVE_ARM, FULL_ROLE_ARMS, ROLE_ARMS, EvidenceReviewReplay, failed_operations, grade, predict, scope_to_operation,
)
from model_resources import PRIMARY


def review_scope(evidence, operation):
    scoped = scope_to_operation(evidence, operation)
    if operation["errno"] == errno.EROFS:
        scoped.pop("A3", None)
        scoped.pop("E4", None)
        return (scoped, "service", ("E1", "E3"),
                " Review only this failed operation as a service and mount specialist. "
                "Check the observed mount target and mount options for that operation.")
    scoped.pop("A1", None)
    return (scoped, "safety", ("E3", "E4"),
            " Review only this failed operation as a path and permissions specialist. "
            "Identify the affected object from the path metadata and effective user.")


def commit_candidates(reviews, operations):
    """Copy one model-proposed candidate per operation; the caller validates the complete chain."""
    candidates = {}
    complete = len(reviews) == len(operations)
    for report, operation in zip(reviews, operations):
        proposals = (report or {}).get("root_candidates", [])
        admissible = (report and report["state"] == "sufficient" and not report["followup"]
                      and len(proposals) == 1 and proposals[0]["errno"] == operation["errno"])
        if not admissible:
            complete = False
            continue
        candidate = proposals[0]
        candidates.setdefault((candidate["path"], candidate["errno"]), candidate.copy())
    return list(candidates.values()), complete


class MatchedRoleReplay(EvidenceReviewReplay):
    def __init__(self, kernel, packet, arm):
        super().__init__(kernel, packet, "adaptive_structured")
        self.arm = arm if arm in ("role_independent", "role_cooperative") else "strong_single"
        self.treatment = arm

    def perform(self):
        super().perform()
        if self.treatment == "strong_single":
            return
        evidence = self.visible_evidence()
        operations = failed_operations(evidence)
        summary = self.results.get("summary")
        if len(operations) != 2 or not summary or not summary["assessment"]:
            return
        if not self.can_infer(len(operations)):
            self.limit("operation_review_budget")
            summary["needs_human_review"] = True
            return

        use_roles = self.treatment in ("role_decomposed", "role_independent", "role_cooperative")
        use_messages = self.treatment in ("role_decomposed", "role_cooperative")
        prior_candidates = summary["assessment"]["root_candidates"]
        reviews = []
        for index, operation in enumerate(operations, 1):
            scoped, specialist, refs, instruction = review_scope(evidence, operation)
            phase = f"operation_review_{index}"
            actor = specialist if use_roles else "generalist"
            if use_roles:
                self.ensure_agents((actor,))
                self.multi = True
                self.strategy("specialist_operation_review")
            prior = None
            if self.treatment == "role_cooperative":
                relevant = [item for item in prior_candidates if item["path"] in operation["paths"]]
                prior = {"hypotheses_for_this_operation": relevant}
            if use_messages:
                self.exchange("generalist", actor, phase, "E3", "question",
                              {"operation": operation["operation"], "prior": prior})
            report = self.assess(
                PRIMARY, phase, prior, evidence=scoped, actor=actor, role_refs=refs,
                instruction=(instruction + " Give at most one supported cause. "
                             "Use an empty followup list when the supplied evidence suffices."),
            )
            if use_messages:
                self.exchange(actor, "generalist", phase, "E3", "reply", {"assessment": report})
            reviews.append(report)

        candidates, complete = commit_candidates(reviews, operations)
        refs = {ref for report in reviews if report for ref in report["evidence_refs"]}
        summary.update(assessment={
            "summary": "逐项复核候选已汇总，证据链另行校验。" if complete else "存在未解决的逐项复核。",
            "state": "sufficient" if complete else "insufficient",
            "evidence_refs": sorted(refs),
            "followup": [],
            "root_candidates": candidates,
        }, independent_review=reviews, needs_human_review=not complete)
        self.emit("OPERATION_CANDIDATE_MERGE", complete=complete, root_candidates=candidates)


def summarize_repeats(root, numbers, arms):
    count = len(numbers)
    score_paths = [f"repeat-{number:02d}/score.json" for number in numbers]
    runs = [json.loads((root / path).read_bytes()) for path in score_paths]
    cases = {row["case"] for row in runs[0]["rows"]}
    if any({row["case"] for row in report["rows"]} != cases for report in runs):
        raise ValueError("repeats must use the same case set")
    per_case = {case: {arm: 0 for arm in arms} for case in sorted(cases)}
    for report in runs:
        for row in report["rows"]:
            for arm in arms:
                per_case[row["case"]][arm] += int(row["arms"][arm]["correct"])
    result = {"unique_cases": len(cases), "repetitions": count,
              "total_runs": count * len(cases) * len(arms), "correct_repeats_per_case": per_case,
              "strict_correct": {arm: sum(row[arm] for row in per_case.values()) for arm in arms},
              "all_repeats_correct_cases": {
                  arm: sum(row[arm] == count for row in per_case.values()) for arm in arms},
              "score_paths": score_paths}
    with (root / "summary.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for verb in ("predict", "score"):
        command = commands.add_parser(verb)
        command.add_argument("--data", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
        study = command.add_mutually_exclusive_group()
        study.add_argument("--full", action="store_true", help="use the four-arm decomposition and interaction study")
        study.add_argument("--cooperative-only", action="store_true",
                           help="save cooperative model outputs for before/after root verification")
        command.add_argument("--repeats", type=int, choices=range(1, 11), default=1)
        command.add_argument("--first-repeat", type=int, choices=range(1, 11), default=1)
        if verb == "predict":
            command.add_argument("--kernel", required=True)
            command.add_argument("--ollama", required=True)
            command.add_argument("--kernel-log", type=Path, required=True)
            command.add_argument("--warmup", type=Path)
    args = parser.parse_args()
    arms = COOPERATIVE_ARM if args.cooperative_only else FULL_ROLE_ARMS if args.full else ROLE_ARMS
    if args.command == "predict":
        digest = os.environ.get("CONSILIUM_EXPECTED_PRIMARY_DIGEST")
        if os.environ.get("CONSILIUM_PRIMARY_ONLY") == "1":
            if not digest or not re.fullmatch(r"[a-f0-9]{64}", digest):
                parser.error("set CONSILIUM_EXPECTED_PRIMARY_DIGEST for the primary-only trial")
            models = {PRIMARY: digest}
        else:
            models = None
    root = args.out
    grouped = args.repeats > 1 or args.first_repeat > 1
    numbers = range(args.first_repeat, args.first_repeat + args.repeats)
    if grouped and args.command == "predict":
        root.mkdir()
    for number in numbers:
        if grouped:
            args.out = root / f"repeat-{number:02d}"
        if args.command == "predict":
            predict(args, run_class=MatchedRoleReplay, runner_source=Path(__file__), arms=arms,
                    model_fingerprints=models, seed=90 + number)
        else:
            grade(args, arms=arms)
    if args.command == "score" and grouped:
        summarize_repeats(root, numbers, arms)
