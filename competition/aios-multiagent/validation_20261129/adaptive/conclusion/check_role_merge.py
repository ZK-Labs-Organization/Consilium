from pathlib import Path
from zipfile import ZipFile
import argparse, json
from compare_conclusion import cause_pairs, failed_operations, load
from compare_roles import MatchedRoleReplay, commit_candidates
from path_evidence import path_chain

parser = argparse.ArgumentParser()
parser.add_argument("out", type=Path)
args = parser.parse_args()
base = Path(__file__).resolve().parent
cases = ("hdf3e99d6f4", "h6e80900e78", "h6661c7edb8")
data = load(base / "review-holdout/inputs.json")
old_score = {r["case"]: r for r in load(base / "review-results/comparison/score.json")["rows"]}
rows = []
with ZipFile(base / "review-results/comparison/requests-responses.zip") as archive:
    for case in cases:
        run = json.loads(archive.read(f"{case}.json"))["arms"]["adaptive_review"]
        calls = {row["phase"]: row for row in run["calls"]}
        evidence = json.loads(calls["operation_review_synthesis"]["request"]["messages"][1]["content"])["evidence"]
        replay = MatchedRoleReplay("", data[case], "single_decomposed")
        operations = failed_operations(evidence)
        reviews = [json.loads(calls[f"operation_review_{i}"]["response"]) for i in (1, 2)]
        proposals, complete = commit_candidates(reviews, operations)
        chain = path_chain(proposals, operations,
                           {row["operation_path"]: row["components"] for row in evidence["A3"]},
                           evidence["E3"]["effective_user"], "E3", "A2", "A3",
                           replay.mount_observations(evidence))
        expected = sorted(map(tuple, old_score[case]["roots"]))
        assert complete and len(chain) == len(operations) and cause_pairs(proposals) == expected
        assert not old_score[case]["arms"]["adaptive_review"]["correct"]
        assert not commit_candidates([reviews[0], None], operations)[1]
        rows.append({"case": case, "old_final_correct": False, "candidate_preserving_merge_correct": True,
                     "root_candidates": proposals, "evidence_chain": chain})
args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
print(f"Restored {len(rows)}/{len(cases)} known synthesis regressions using archived model outputs.")
