from pathlib import Path
from zipfile import ZipFile
import argparse
import errno
import json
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
replay = MatchedRoleReplay("", data[cases[0]], "single_decomposed")
target = "/spool/cache/result.log"
readonly = {"operation_path": target, "mount": "/spool /dev/example tmpfs ro,nosuid"}
assert replay.mount_observations({"A1": [readonly]}) == {target: "/spool"}
for conflicting in ("/spool /dev/example tmpfs rw,nosuid", "/spool/cache /dev/example tmpfs ro"):
    other = {**readonly, "mount": conflicting}
    assert not replay.mount_observations({"A1": [readonly, other]})
    assert not replay.mount_observations({"A1": [other, readonly]})
assert not replay.mount_observations({"A1": [{**readonly, "mount": "/spool-other /dev/example tmpfs ro"}]})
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
        assert complete and cause_pairs(proposals) == expected
        verified = len(chain) == len(operations)
        if case == "hdf3e99d6f4":
            # The archived model named the correct mount but cited A3 path components.
            assert any(row["errno"] == errno.EROFS and row["evidence_ref"] == "A3" for row in proposals)
            assert not chain
        else:
            assert verified
        assert not old_score[case]["arms"]["adaptive_review"]["correct"]
        assert not commit_candidates([reviews[0], None], operations)[1]
        rows.append({"case": case, "old_final_correct": False, "candidate_preserving_merge_correct": True,
                     "strict_evidence_chain_verified": verified, "root_candidates": proposals, "evidence_chain": chain})
args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
verified_count = sum(row["strict_evidence_chain_verified"] for row in rows)
print(f"Preserved {len(rows)}/{len(cases)} archived root sets; verified {verified_count}/{len(cases)} evidence chains.")
