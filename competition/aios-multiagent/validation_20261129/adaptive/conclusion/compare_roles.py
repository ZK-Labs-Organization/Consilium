"""Matched study of whole-context diagnosis, decomposition, and actual role dispatch."""
import argparse
import errno
from pathlib import Path

from compare_conclusion import (
    MOUNT_COMPARISON_ARMS, ROLE_ARMS, EvidenceReviewReplay, failed_operations, grade, predict, scope_to_operation,
)
from model_resources import PRIMARY


FROZEN_MOUNT_PROMPT = (
    " Review only this failed operation as a service and mount specialist. "
    "Check the observed mount target and mount options for that operation."
)

def review_scope(evidence, operation, *, frozen=False):
    scoped = scope_to_operation(evidence, operation)
    if operation["errno"] == errno.EROFS:
        scoped.pop("A3", None)
        scoped.pop("E4", None)
        if frozen:
            return scoped, "service", ("E1", "E3"), FROZEN_MOUNT_PROMPT
        return (scoped, "service", ("E1", "E3"),
                " Review only the failed operation in A2 as a service and mount specialist. "
                "Match its failed path to A1's operation_path and inspect mount_options. "
                "When that observation proves a read-only containing mount, report its mount_point "
                "with errno EROFS and evidence_ref A1. Otherwise leave the cause unresolved.")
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
        self.arm = "strong_single"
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

        use_roles = self.treatment in ("role_decomposed", "frozen_role")
        reviews = []
        for index, operation in enumerate(operations, 1):
            scoped, specialist, refs, instruction = review_scope(
                evidence, operation, frozen=self.treatment == "frozen_role")
            phase = f"operation_review_{index}"
            actor = specialist if use_roles else "generalist"
            if use_roles:
                self.ensure_agents((actor,))
                self.multi = True
                self.strategy("specialist_operation_review")
                self.exchange("generalist", actor, phase, "E3", "question",
                              {"operation": operation["operation"]})
            report = self.assess(
                PRIMARY, phase, evidence=scoped, actor=actor, role_refs=refs,
                instruction=(instruction + " Give at most one supported cause. "
                             "Use an empty followup list when the supplied evidence suffices."),
            )
            if use_roles:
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for verb in ("predict", "score"):
        command = commands.add_parser(verb)
        command.add_argument("--data", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
        command.add_argument("--mount-comparison", action="store_true")
        if verb == "predict":
            command.add_argument("--kernel", required=True)
            command.add_argument("--ollama", required=True)
            command.add_argument("--kernel-log", type=Path, required=True)
            command.add_argument("--warmup", type=Path)
    args = parser.parse_args()
    arms = MOUNT_COMPARISON_ARMS if args.mount_comparison else ROLE_ARMS
    if args.command == "predict":
        predict(args, run_class=MatchedRoleReplay, runner_source=Path(__file__), arms=arms)
    else:
        grade(args, arms=arms)
