#!/usr/bin/env bash
set -euo pipefail
[[ $# == 2 ]] || { echo "usage: run.sh FROZEN_DATA NEW_OUTPUT" >&2; exit 2; }
data="$(realpath "$1")"
out="$(realpath -m "$2")"
mkdir "$out"
here="$(dirname -- "$0")"
project=competition/aios-multiagent
runner="${CONSILIUM_BENCHMARK_RUNNER:-$here/compare.py}"
warmup="${CONSILIUM_BENCHMARK_WARMUP:-$project/validation_20261129/kylin-live/paper-holdout-input-05/inputs.json}"
design=()
if [[ "${CONSILIUM_ROOT_VERIFICATION_STUDY:-0}" == 1 ]]; then design+=(--cooperative-only); fi
if [[ "${CONSILIUM_FULL_ROLE_STUDY:-0}" == 1 ]]; then
    design+=(--full --repeats "${CONSILIUM_STUDY_REPEATS:-3}"
                  --first-repeat "${CONSILIUM_STUDY_FIRST_REPEAT:-1}")
fi
if [[ "${CONSILIUM_BENCHMARK_MATCHED:-0}" == 1 ]]; then design+=(--matched); fi
if [[ "${CONSILIUM_PATH_STUDY:-0}" == 1 ]]; then design+=(--path-study); fi
if [[ "${CONSILIUM_PATH_REGRESSION:-0}" == 1 ]]; then design+=(--path-regression); fi
if [[ "${CONSILIUM_RELEASE_STUDY:-0}" == 1 ]]; then design+=(--release-study); fi
if [[ "${CONSILIUM_REVIEW_STUDY:-0}" == 1 ]]; then design+=(--review-study); fi
python="${AIOS_PYTHON:-$HOME/aios-minimal/.venv/bin/python}"
gateway="$(ip route show default | awk 'NR==1 {print $3}')"
export NO_PROXY="127.0.0.1,localhost,$gateway" no_proxy="127.0.0.1,localhost,$gateway"
export AIOS_OLLAMA_HOST_OVERRIDE="${AIOS_OLLAMA_HOST_OVERRIDE:-http://$gateway:11436}"
# The replay broker reads frozen packets. The live tool endpoint is never invoked in this run.
export THRESHCORE_INTEGRATION_BASE=http://127.0.0.1:8098/award-log THRESHCORE_LINUX_MODE=1
export AIOS_INTEGRATION_PORT=8005 AIOS_RUN_DIR="$out/kernel"
export AIOS_ROLE_REGISTRATION_TOKEN="$("$python" -c 'import secrets; print(secrets.token_urlsafe(32))')"
export LITELLM_LOCAL_MODEL_COST_MAP=True
export CONSILIUM_PRIMARY_ONLY="${CONSILIUM_PRIMARY_ONLY:-0}"
if [[ "$CONSILIUM_PRIMARY_ONLY" == 1 ]]; then
  [[ "$(realpath "$runner")" == "$(realpath "$here/../conclusion/compare_roles.py")" ]] || {
    echo "Primary-only mode is supported by the matched-role study" >&2; exit 2;
  }
  unset AIOS_CONSILIUM_SECONDARY_MODEL
else
  export AIOS_CONSILIUM_SECONDARY_MODEL=llama3.1:8b
fi
"$python" - "$out/preflight.json" <<'PY'
import hashlib, json, os, platform, socket, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests

address=os.environ["AIOS_OLLAMA_HOST_OVERRIDE"]
with socket.socket() as sock:
    sock.settimeout(1)
    if sock.connect_ex(("127.0.0.1", 8005)) == 0:
        raise RuntimeError("port 8005 is already in use")
def warm(model):
    r=requests.post(address+"/api/generate", json={"model":model, "keep_alive":"30m",
                    "options":{"num_ctx":4096}},timeout=120)
    r.raise_for_status()
required=("qwen2.5:7b",) if os.environ["CONSILIUM_PRIMARY_ONLY"]=="1" else ("qwen2.5:7b","llama3.1:8b")
with ThreadPoolExecutor(max_workers=len(required)) as pool:
    list(pool.map(warm, required))
r=requests.get(address+"/api/ps",timeout=10)
r.raise_for_status()
models={m["name"]:{"digest":m["digest"],"size":m["size"],"size_vram":m["size_vram"],
                     "context_length":m["context_length"]} for m in r.json()["models"]}
expected=set(required)
if not expected <= models.keys() or any(models[m]["size_vram"] != models[m]["size"] for m in expected):
    raise RuntimeError("required models must be GPU resident before running this comparison")
source=Path(os.environ.get("AIOS_SOURCE_DIR") or Path.home()/"aios-minimal/src/AIOS")
sdk=Path(os.environ.get("CEREBRUM_SOURCE_DIR") or source.parent/"Cerebrum")
fingerprints={label:hashlib.sha256(file.read_bytes()).hexdigest() for label,file in {
    "aios-launch":source/"runtime/launch.py", "aios-fifo":source/"aios/scheduler/fifo_scheduler.py",
    "aios-model-adapter":source/"aios/llm_core/adapter.py", "cerebrum-llm":sdk/"cerebrum/llm/apis.py"}.items()}
v=requests.get(address+"/api/version",timeout=10)
v.raise_for_status()
Path(sys.argv[1]).write_text(json.dumps({"platform":platform.platform(),"python":platform.python_version(),
    "gpu_models":models, "ollama_version":v.json()["version"], "source_sha256":fingerprints},indent=2)+"\n")
PY
bash "$project/integration/start_kernel_validation.sh" > "$out/kernel-launch.log" 2>&1 &
pid=$!
cleanup(){ kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; }
trap cleanup EXIT
for _ in $(seq 1 90); do
  kill -0 "$pid"
  if curl -fsS --max-time 2 http://127.0.0.1:8005/integration/status > "$out/kernel-status.json" 2>/dev/null; then break; fi
  sleep 1
done
[[ -s "$out/kernel-status.json" ]]
"$python" "$runner" predict "${design[@]}" --data "$data" --out "$out/comparison" \
  --kernel http://127.0.0.1:8005 --ollama "$AIOS_OLLAMA_HOST_OVERRIDE" --kernel-log "$out/kernel/kernel.log" \
  --warmup "$warmup"
"$python" "$runner" score "${design[@]}" --data "$data" --out "$out/comparison"
