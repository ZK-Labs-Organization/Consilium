import hashlib, json, sys, zipfile
from pathlib import Path
sys.path[:0] = [str(Path.cwd()/"competition/aios-multiagent"/part) for part in
                 ("integration", "tools", "validation_20261129/adaptive/conclusion")]
from verify_operation_roots import verified_conclusion
base=Path("competition/aios-multiagent/validation_20261208/root-verification/fresh")
checked=0; changed=0
with zipfile.ZipFile(base/"original-predictions.zip") as originals, zipfile.ZipFile(base/"verified-predictions.zip") as expected:
    for name in originals.namelist():
        case=json.loads(originals.read(name)); result=json.loads(expected.read(name))
        for arm, run in case["arms"].items():
            verified=verified_conclusion(run)
            after=verified[0] if verified else run["conclusion"]
            assert after == result["arms"][arm]["conclusion"], name
            changed += bool(verified)
            checked += 1
summary={"archived_predictions_checked":checked,"conclusions_updated":changed,
         "matches_frozen_verified_conclusions":True,"additional_model_calls":0,
         "shared_verifier_sha256":hashlib.sha256(Path("competition/aios-multiagent/integration/evidence_verifier.py").read_bytes()).hexdigest()}
print(json.dumps(summary))
Path(sys.argv[1]).write_text(json.dumps(summary,indent=2)+"\n")
