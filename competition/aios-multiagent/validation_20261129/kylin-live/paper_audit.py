"""Verify frozen evidence, experimental budgets, and archived final inputs."""
import argparse
import json
from pathlib import Path

from active_rca import EXTRA, METHODS, MODEL, ROLES, sha
from matched_rca import load


def require(condition, message):
    if not condition:
        raise ValueError(message)


def audit(data, run):
    manifest = load(data / "manifest.json")
    protocol = load(run / "protocol.json")
    score = load(run / "score.json")
    for key, filename in (("input_sha256", "inputs.json"), ("truth_sha256", "truth.json")):
        require(sha((data / filename).read_bytes()) == manifest[key], f"{filename}: frozen digest mismatch")
    require(protocol["input_sha256"] == manifest["input_sha256"], "run references different inputs")
    inputs = load(data / "inputs.json")
    truth = load(data / "truth.json")
    expected_calls = dict(zip(METHODS, (2, 9, 6, 9), strict=True))
    require(protocol["cases"] == [row["case"] for row in score["rows"]], "scored case list differs from protocol")
    if "verification_sha256" in manifest:
        file = data / "interventions.json"
        require(sha(file.read_bytes()) == manifest["verification_sha256"], "changed intervention records")
        interventions = load(file)
        require(set(protocol["cases"]) == set(inputs) == set(truth) == set(interventions),
                "holdout must include all frozen cases")
        for case, repairs in interventions.items():
            packet = inputs[case]
            roots = truth[case]["roots"]
            errors = {row["operation"] for row in packet["followup"]["A2"]["operation_results"] if "errno" in row}
            require(len(errors) == len(roots) and packet["initial"]["E3"]["launcher_exit"] == int(bool(errors)),
                    f"{case}: inconsistent initial result")
            require(not repairs[-1]["remaining"] and repairs[-1]["exit"] == 0, f"{case}: missing recovery")
            if len(roots) == 2:
                isolated = {remaining[0][0] for row in repairs[:-1] if len(remaining := row["remaining"]) == 1
                            and row["exit"] == 1}
                require(isolated == errors, f"{case}: double-root interventions incomplete")
    model_calls = 0
    for case in protocol["cases"]:
        packet = inputs[case]
        shared_final_contract = None
        for method in METHODS:
            directory = run / case / method
            trace = load(directory / "trace.json")
            plan = load(directory / "plan.request.json")
            final = load(directory / "final.request.json")
            visible = json.loads(final["messages"][1]["content"])
            plans = json.loads(plan["messages"][1]["content"])
            scheduled = trace["followup"]
            require(trace["initial"] == list(ROLES) and len(scheduled) <= 3
                    and len(scheduled) == len(set(scheduled)) and set(scheduled) <= set(EXTRA),
                    f"{case}/{method}: evidence budget or catalog violation")
            require(plans["initial"] == packet["initial"] and plans["tools"] == EXTRA
                    and plans["target_invocation"] == packet["initial"]["E3"],
                    f"{case}/{method}: mismatched initial evidence")
            expected_evidence = {**packet["initial"], **{key: packet["followup"][key] for key in scheduled}}
            require(visible["evidence"] == expected_evidence
                    and visible["target_invocation"] == packet["initial"]["E3"],
                    f"{case}/{method}: final prompt does not match actual retrieval")
            contract = (final["options"], final["format"], final["messages"][0])
            if shared_final_contract is None:
                shared_final_contract = contract
            require(contract == shared_final_contract, f"{case}/{method}: final inference contract differs")
            requests = {p.name.removesuffix(".request.json") for p in directory.glob("*.request.json")}
            responses = {p.name.removesuffix(".response.json") for p in directory.glob("*.response.json")}
            require(final["model"] == MODEL and len(requests) == trace["model_calls"] == expected_calls[method]
                    and requests == responses, f"{case}/{method}: model identity or call archive mismatch")
            model_calls += len(requests)
    return {"cases": len(protocol["cases"]), "conditions": len(METHODS), "request_response_pairs": model_calls}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit(args.data, args.run)))
