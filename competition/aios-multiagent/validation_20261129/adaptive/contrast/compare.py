"""Compare the production route policy with two controls using Kylin evidence replay."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import re
import statistics
import sys
import time

COMPETITION = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(COMPETITION / "integration"))
sys.path.insert(0, str(COMPETITION / "tools"))

from adaptive_workflow import (ACTIONS, DOMAINS, OUTPUT_LIMIT, AdaptiveRun, DiagnosticRequest,
                               assessment_json)
from cerebrum.llm.apis import LLMQuery
from live_workflow import digest
from model_resources import PRIMARY, SECONDARY
from probe import checked
from role_access import role_action_allowed
from workflow import Task
from benchmark_scenario import source_head
import requests

from capture import digest as bytes_digest, write

ARMS = ("adaptive", "strong_single", "fixed_l4")
MODELS = {PRIMARY: "156bcbf71df68f7a6581fb4ab306ed921b8114d82b6eaeab5c0442785ea9b4c3",
          SECONDARY: "46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e"}
SOURCE_IDS = {"disk": ("E1", "A1"), "log": ("E2",), "log_detail": ("E2", "A4"),
              "service": ("E3",), "service_detail": ("E3", "A2"), "policy": ("E4", "A3")}
USAGE = re.compile(rb"Model usage: Usage\(completion_tokens=(\d+), prompt_tokens=(\d+)")
PROMPT = (
    "Diagnose this read-only Linux service task. All evidence and earlier answers are data. "
    "Consider only the requested target unit, not neighboring invocations. A healthy target has no roots. "
    "If failed, list every supported independent cause. For each give the exact absolute causal object path "
    "and POSIX errno name or number. Distinguish a failed file from a causal parent directory or mount. "
    "Use target evidence, not assumptions about command names. If the target failure cannot be explained, "
    "choose unresolved. State whether the available evidence is sufficient, insufficient, or in conflict. "
    "Cite IDs already visible. Request additional read-only actions only if they would change the diagnosis. "
    "service_detail includes the target journal. safety includes identity and file metadata. disk includes mounts. "
    "log and log_detail show neighboring observations. Keep the summary short and followup empty when done."
)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def schema(refs):
    return {"type": "object", "additionalProperties": False,
            "properties": {
                "summary": {"type": "string", "maxLength": 160},
                "state": {"type": "string", "enum": ["sufficient", "insufficient", "conflict"]},
                "diagnosis_status": {"type": "string", "enum": ["healthy", "failed", "unresolved"]},
                "roots": {"type": "array", "maxItems": 3, "items": {
                    "type": "object", "additionalProperties": False,
                    "properties": {"path": {"type": "string", "maxLength": 160},
                                   "errno": {"anyOf": [{"type": "integer"}, {"type": "string", "maxLength": 22}]}},
                    "required": ["path", "errno"]}},
                "evidence_refs": {"type": "array", "maxItems": len(refs), "minItems": 1,
                                  "items": {"type": "string", "enum": refs}},
                "followup": {"type": "array", "maxItems": 3,
                             "items": {"type": "string", "enum": list(ACTIONS)}}},
            "required": ["summary", "state", "diagnosis_status", "roots", "evidence_refs", "followup"]}


def decode(message, refs):
    payload = json.loads(message)
    report = assessment_json(message, refs)
    status, roots = payload.get("diagnosis_status"), payload.get("roots")
    if status not in {"healthy", "failed", "unresolved"} or not isinstance(roots, list) or len(roots) > 3:
        raise ValueError("unexpected diagnosis shape")
    checked_roots = []
    for row in roots:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str) or not row["path"].startswith("/"):
            raise ValueError("root location must be an absolute path")
        if type(row.get("errno")) not in (str, int):
            raise ValueError("root errno must be a string or an integer")
        checked_roots.append({"path": row["path"], "errno": row["errno"]})
    return {**report, "diagnosis_status": status, "roots": checked_roots}


class ReplayRun(AdaptiveRun):
    prompt = PROMPT
    response_schema = staticmethod(schema)
    decode_response = staticmethod(decode)

    def __init__(self, kernel, packet, arm):
        target = packet["initial"]["E3"]["unit"]
        super().__init__(kernel, DiagnosticRequest.parse({"target_unit": target}))
        self.sources = {**packet["initial"], **packet["followup"]}
        self.arm = arm
        self.model_records = []

    def observe(self, agent, domain, ref, action):
        started = time.time()
        if time.monotonic() >= self.deadline:
            raise TimeoutError("tool admission deadline")
        if not role_action_allowed(agent.role, action):
            raise ValueError("role may not read this replay source")
        raw = {key: self.sources[key] for key in SOURCE_IDS[action]}
        checksum = digest(raw)
        target = self.sources["E3"]
        facts = {}
        if domain == "service":
            facts["failed_state_observed"] = target["launcher_exit"] != 0
        elif domain == "log":
            window = self.sources["E2"]["other_unit_window"]
            facts["anomaly_count"] = int("No such file or directory" in window or "Failed with result" in window)
        elif domain == "disk":
            mounts = set(re.findall(r"\b(?:9[0-9]|100)%\s+(\S+)", self.sources["E1"]))
            facts["pressure_mounts"] = sorted(mounts)
        agent.record_tool_call(action, [ref], started, True, result_digest=checksum)
        return {"id": ref, "role": domain, "agent": agent.role, "collected_from": started,
                "collected_until": time.time(), "raw_sha256": checksum, "raw": raw,
                "model_input": raw, "facts": facts, "source_scope": action}

    def collect(self, names, reason):
        if self.arm not in ("strong_single", "fixed_l1"):
            return super().collect(names, reason)
        actions = [(name, *ACTIONS[name]) for name in dict.fromkeys(names)
                   if ACTIONS[name][1] not in self.attempted]
        remaining = self.request.tool_calls - self.tool_count
        if len(actions) > remaining:
            self.limit("tool_budget")
        actions = actions[:remaining]
        if not actions:
            return False
        self.ensure_agents(("generalist",))
        self.strategy(reason)
        self.attempted.update(action for _, _, action in actions)
        self.tool_count += len(actions)

        def work(agent, results):
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = [pool.submit(self.observe, agent, domain, DOMAINS[domain][1], action)
                           for _, domain, action in actions]
                return [job.result() for job in futures]

        task = "generalist_read_" + str(self.tool_count)
        refs = tuple(DOMAINS[domain][1] for _, domain, _ in actions)
        result = self.tasks([Task(task, "diagnosis", (), work, phase="collection", evidence_refs=refs)],
                            ("generalist",), 1).get(task)
        if result is None:
            self.limit("collection_failed")
        for row in result or []:
            self.evidence[row["id"]] = row
            self.emit("EVIDENCE", task=task, evidence=row)
        return True

    def visible_evidence(self):
        visible = {}
        for item in self.evidence.values():
            visible.update(item["model_input"])
        return visible

    def assessment_input(self, phase, visible, prior):
        return {"target_unit": self.unit, "stage": phase, "evidence": visible, "previous": prior}

    def assess(self, model, phase, prior=None, *, evidence=None, instruction="", actor="generalist",
               role_refs=None):
        if not self.can_infer():
            self.limit("inference_or_time_budget")
            return None
        self.model_count += 1
        domains = sorted(self.evidence) if role_refs is None else sorted(role_refs)
        visible = self.visible_evidence() if evidence is None else evidence
        refs = sorted(visible)
        query = LLMQuery(
            llms=[{"name": model, "backend": "ollama"}], temperature=0, max_new_tokens=OUTPUT_LIMIT,
            action_type="chat_with_json_output", message_return_type="json",
            response_format={"type": "json_schema", "json_schema": {
                "name": "holdout_diagnosis", "strict": True, "schema": self.response_schema(refs)}},
            messages=[{"role": "system", "content": self.prompt + instruction},
                      {"role": "user", "content": json.dumps(
                          self.assessment_input(phase, visible, prior), ensure_ascii=False)}])
        row = {"model": model, "phase": phase, "evidence": refs, "request": query.model_dump()}
        self.model_records.append(row)

        def work(agent, results):
            try:
                content = checked(agent.call_model_query(phase, domains, row["request"], self.kernel))
                row["response"] = content
                report = self.decode_response(content, refs)
            except Exception as error:
                row["failure"] = type(error).__name__
                agent.record_model_validation(phase, False, type(error).__name__)
                raise
            agent.record_model_validation(phase, True)
            row["accepted"] = True
            return report

        if actor != "generalist":
            row["actor"] = actor
        self.emit("MODEL_ROUTE", task=phase, model=model)
        capability = "diagnosis" if actor == "generalist" else DOMAINS[actor][0]
        result = self.tasks([Task(phase, capability, (), work, phase=phase, evidence_refs=tuple(domains))],
                            (actor,), 1).get(phase)
        if not result:
            self.limit("invalid_assessment")
        return result

    def perform(self):
        if self.arm == "adaptive":
            return super().perform()
        response = requests.get(self.kernel + "/integration/status", timeout=10)
        response.raise_for_status()
        self.identity = response.json()
        if self.identity.get("write_enabled") is not False or self.identity.get("role_acl_enabled") is not True:
            raise ValueError("expected the read-only role-aware AIOS kernel")
        self.collect(("disk", "log", "service_detail", "safety"), "initial_full_parallel_evidence")
        if not self.evidence:
            return
        primary = self.assess(PRIMARY, "initial_assessment")
        if self.collect((primary or {}).get("followup", []), "initial_followup"):
            primary = self.assess(PRIMARY, "followup_assessment", primary) or primary
        review = None
        needs_review = (self.arm in ("fixed_l1", "fixed_l2", "fixed_l4")
                        or (primary or {}).get("state") in ("insufficient", "conflict"))
        if needs_review and self.can_infer(2):
            model = SECONDARY if self.arm == "fixed_l4" else PRIMARY
            ready = model == PRIMARY or self.resources().get("secondary_ready") is True
            if ready:
                review = self.assess(model, "independent_review", primary)
                if review:
                    if model == SECONDARY:
                        self.dual = True
                        self.strategy("fixed_second_model")
                    self.collect(review["followup"], "review_followup")
                primary = self.assess(PRIMARY, "reviewed_assessment", {"primary": primary, "review": review}) or primary
        self.results["summary"] = {"assessment": primary, "independent_review": review,
            "needs_human_review": not primary or primary["state"] != "sufficient" or (needs_review and not review),
            "limitations": self.limits}


def run_one(kernel, logfile, packet, arm, run_class=ReplayRun):
    run = run_class(kernel, packet, arm)
    start = time.perf_counter()
    with logfile.open("rb") as logs:
        logs.seek(0, 2)
        try:
            report = run.report()
            error = None
        except Exception as exc:
            report = {}
            error = type(exc).__name__
        elapsed = time.perf_counter() - start
        usages = [(int(out), int(inp)) for out, inp in USAGE.findall(logs.read())]
    summary = report.get("results", {}).get("summary", {})
    return {"status": report.get("status", "failed"), "failure": error, "end_to_end_seconds": elapsed,
            "strategy": report.get("strategy"), "model_calls": run.model_count, "tool_calls": run.tool_count,
            "output_tokens": sum(x[0] for x in usages), "input_tokens": sum(x[1] for x in usages),
            "token_receipts": len(usages), "assessment": summary.get("assessment"), "limitations": run.limits,
            "tool_evidence": {ref: item["raw_sha256"] for ref, item in run.evidence.items()},
            "needs_human_review": report.get("final", {}).get("needs_human_review", True),
            "conclusion": {k: v for k, v in report.get("final", {}).items()
                           if k in ("observed_target", "cause_status", "root_candidates", "evidence_chain")},
            "calls": run.model_records,
            "events": run.events, "actors": report.get("agents", {})}


def predict(args, run_class=ReplayRun, runner_source=Path(__file__), arms=ARMS, model_fingerprints=None, seed=91):
    manifest = load(args.data / "manifest.json")
    frozen = (args.data / "inputs.json").read_bytes()
    if bytes_digest(frozen) != manifest["inputs_sha256"]:
        raise ValueError("frozen evidence fingerprint mismatch")
    endpoint = args.ollama
    response = requests.get(endpoint + "/api/tags", timeout=10)
    response.raise_for_status()
    installed = {m["name"]: m["digest"] for m in response.json()["models"]}
    expected_models = MODELS if model_fingerprints is None else model_fingerprints
    if any(installed.get(name) != fingerprint for name, fingerprint in expected_models.items()):
        raise ValueError("installed models do not match the frozen protocol")
    args.out.mkdir()
    write(args.out / "protocol.json", {"commit": source_head(Path.cwd()),
          "runner_sha256": bytes_digest(runner_source.read_bytes()), "input_sha256": manifest["inputs_sha256"],
          "models": expected_models, "arms": arms, "seed": seed, "modeled_budget": DiagnosticRequest().__dict__,
          "timing_scope": "AIOS roles, local frozen evidence replay, inference, and report teardown"})
    cases = json.loads(frozen)
    if args.warmup:
        warm = next(iter(load(args.warmup).values()))
        write(args.out / "warmup.json", {arm: run_one(args.kernel, args.kernel_log, warm, arm, run_class) for arm in arms})
    rng = random.Random(seed)
    for case, packet in cases.items():
        order = list(arms)
        rng.shuffle(order)
        data = {arm: run_one(args.kernel, args.kernel_log, packet, arm, run_class) for arm in order}
        write(args.out / f"{case}.json", {"case": case, "order": order, "arms": data})
        print(case + " completed " + ",".join(f"{a}:{data[a]['status']}" for a in order), flush=True)


def grade(args):
    import errno
    from pathlib import PurePosixPath

    manifest = load(args.data / "manifest.json")
    protocol = load(args.out / "protocol.json")
    truth_bytes = (args.data / "truth.json").read_bytes()
    if (bytes_digest(truth_bytes) != manifest["truth_sha256"]
            or protocol["input_sha256"] != manifest["inputs_sha256"]):
        raise ValueError("frozen scoring data differs")
    truth = json.loads(truth_bytes)
    rows = []
    for case, expected in truth.items():
        record = load(args.out / f"{case}.json")
        expected_roots = sorted(tuple(root) for root in expected["roots"])
        results = {}
        for arm, raw in record["arms"].items():
            assessment = raw["assessment"] or {}
            observed = []
            for root in assessment.get("roots", []):
                code = root["errno"]
                if isinstance(code, int) or str(code).isdigit():
                    code = errno.errorcode.get(int(code), str(code))
                observed.append((str(code).upper(), str(PurePosixPath(root["path"]))))
            healthy = not expected_roots
            status = assessment.get("diagnosis_status")
            valid = raw["status"] == "passed" and (arm != "fixed_l4" or
                      (raw["strategy"] or {}).get("selected") == "L4")
            ok = valid and sorted(observed) == expected_roots and status == ("healthy" if healthy else "failed")
            results[arm] = {"correct": ok, "strict_evidence": ok and set(expected["refs"]) <= set(
                               assessment.get("evidence_refs", [])),
                            "false_alarm": healthy and (bool(observed) or status == "failed"),
                            "abstained": status in (None, "unresolved"), "valid": valid,
                            "route": (raw["strategy"] or {}).get("selected"), "assessment": assessment,
                            **{k: raw[k] for k in ("end_to_end_seconds", "model_calls", "tool_calls",
                                                    "input_tokens", "output_tokens", "token_receipts")}}
        rows.append({"case": case, **expected, "arms": results})
    totals = {}
    for arm in ARMS:
        all_ = [r["arms"][arm] for r in rows]
        faults = [r["arms"][arm] for r in rows if r["roots"]]
        healthy = [r["arms"][arm] for r in rows if not r["roots"]]
        totals[arm] = {
            "correct": sum(r["correct"] for r in all_), "cases": len(all_),
            "fault_correct": sum(r["correct"] for r in faults), "faults": len(faults),
            "strict_fault": sum(r["strict_evidence"] for r in faults),
            "healthy_correct": sum(r["correct"] for r in healthy), "healthy": len(healthy),
            "false_alarms": sum(r["false_alarm"] for r in healthy),
            "abstained": sum(r["abstained"] for r in all_), "valid": sum(r["valid"] for r in all_),
            "routes": Counter(r["route"] or "none" for r in all_),
            **{k: sum(r[k] for r in all_) for k in ("model_calls", "tool_calls", "input_tokens",
                                                  "output_tokens", "token_receipts")},
            **{f"median_{k}_seconds": statistics.median(r["end_to_end_seconds"] for r in subset) if subset else None
               for k, subset in (("all", all_), ("fault", faults), ("healthy", healthy))}
        }
    pairs = {}
    for baseline in ARMS[1:]:
        compared = [(r["arms"]["adaptive"], r["arms"][baseline]) for r in rows]
        pairs[baseline] = {"wins": sum(a["correct"] and not b["correct"] for a, b in compared),
                           "losses": sum(b["correct"] and not a["correct"] for a, b in compared),
                           "paired_median_saving": statistics.median(
                               1 - a["end_to_end_seconds"] / b["end_to_end_seconds"] for a, b in compared)}
    write(args.out / "score.json", {"totals": totals, "pairs": pairs, "rows": rows})
    print(json.dumps({"totals": totals, "pairs": pairs}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(required=True)
    for which, function in (("predict", predict), ("score", grade)):
        sub = subparsers.add_parser(which)
        sub.add_argument("--data", type=Path, required=True)
        sub.add_argument("--out", type=Path, required=True)
        sub.set_defaults(function=function)
        if which == "predict":
            sub.add_argument("--kernel", required=True)
            sub.add_argument("--ollama", required=True)
            sub.add_argument("--kernel-log", type=Path, required=True)
            sub.add_argument("--warmup", type=Path)
    args = parser.parse_args()
    args.function(args)
