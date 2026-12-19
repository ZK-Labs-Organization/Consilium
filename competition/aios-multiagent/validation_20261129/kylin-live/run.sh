#!/usr/bin/env bash
set -euo pipefail
[[ $# -eq 2 ]] || { echo "usage: run.sh NEW_OUTPUT_DIR FULL_COMMIT" >&2; exit 2; }
p=competition/aios-multiagent
out="$(realpath -m "$1")"
mkdir "$out"
python="${AIOS_PYTHON:-$HOME/aios-minimal/.venv/bin/python}"
actual="$("$python" -c 'import sys; from pathlib import Path; sys.path.insert(0, "competition/aios-multiagent/tools"); from benchmark_scenario import source_head; print(source_head(Path.cwd()))')"
[[ "$actual" == "$2" ]] || { echo "source commit mismatch" >&2; exit 2; }
printf "%s
" "$actual" > "$out/source-commit.txt"
gateway="$(ip route show default | awk 'NR==1 {print $3}')"
export NO_PROXY="127.0.0.1,localhost,$gateway" no_proxy="127.0.0.1,localhost,$gateway"
export AIOS_OLLAMA_HOST_OVERRIDE="http://$gateway:${KYLIN_OLLAMA_PORT:-11435}"
export THRESHCORE_INTEGRATION_BASE="${KYLIN_BACKEND_BASE:-https://$gateway:10443/award-log}"
export THRESHCORE_LINUX_MODE=1
cert="${KYLIN_VALIDATION_CA:-/mnt/d/qemu10.2/consilium-kylin-server/kylin-validation-cert.pem}"
export SSL_CERT_FILE="$cert" REQUESTS_CA_BUNDLE="$cert"
export THRESHCORE_LOG_PATH=${THRESHCORE_LOG_PATH:-/home/consiliume2e/threshcore-kylinlive1129/logs/backend.log}
export AIOS_INTEGRATION_PORT="${KYLIN_KERNEL_PORT:-8005}"
case "$AIOS_INTEGRATION_PORT" in
    8004|8005|8006|8007) ;;
    *) echo "KYLIN_KERNEL_PORT must be 8004, 8005, 8006 or 8007" >&2; exit 2 ;;
esac
kernel_url="http://127.0.0.1:$AIOS_INTEGRATION_PORT"
export AIOS_RUN_DIR="$out/kernel"
export AIOS_ROLE_REGISTRATION_TOKEN="$("$python" -c 'import secrets; print(secrets.token_urlsafe(32))')"
export KYLIN_PREFLIGHT_ONLY="${KYLIN_PREFLIGHT_ONLY:-0}"
export KYLIN_EXPECTED_MODEL_DIGEST="${KYLIN_EXPECTED_MODEL_DIGEST:-156bcbf71df68f7a6581fb4ab306ed921b8114d82b6eaeab5c0442785ea9b4c3}"
export THRESHCORE_INTEGRATION_USERNAME=$("$python" -c 'import secrets; print("kylin_e2e_"+secrets.token_hex(5))')
export THRESHCORE_INTEGRATION_PASSWORD="$("$python" -c 'import secrets; print(secrets.token_hex(24))')"
"$python" - "$out" <<'PY'
import hashlib, json, os, sys, platform, pathlib, requests
out=pathlib.Path(sys.argv[1])
backend=os.environ["THRESHCORE_INTEGRATION_BASE"]
endpoint=os.environ["AIOS_OLLAMA_HOST_OVERRIDE"]
http=requests.Session()
http.trust_env=False
http.verify=os.environ["REQUESTS_CA_BUNDLE"]
http.headers.update({"X-Requested-With":"XMLHttpRequest"})
def write(name,value):
    (out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def require(condition,message):
    if not condition:
        raise RuntimeError(message)
require(backend.startswith("https://"), "Kylin backend must use HTTPS")
require(pathlib.Path(http.verify).is_file(), "Set KYLIN_VALIDATION_CA to the trusted test certificate")
health=http.get(backend+"/actuator/health",timeout=15)
platform_api=http.get(backend+"/api/platform/acceptance",timeout=15)
tags=http.get(endpoint+"/api/tags",timeout=10)
version=http.get(endpoint+"/api/version",timeout=10)
if any(response.status_code != 200 for response in (health, platform_api, tags, version)):
    write("preflight-http-status.json", {"health": health.status_code, "platform": platform_api.status_code,
                                        "model_tags": tags.status_code, "model_service": version.status_code})
    raise RuntimeError("preflight endpoint did not return HTTP 200; see preflight-http-status.json")
guest=(platform_api.json().get("data") or {}).get("platform") or {}
model=next((row for row in tags.json().get("models",[]) if row.get("name")=="qwen2.5:7b"),{})
aios=pathlib.Path(os.environ.get("AIOS_SOURCE_DIR") or pathlib.Path.home()/"aios-minimal/src/AIOS")
sdk=pathlib.Path(os.environ.get("CEREBRUM_SOURCE_DIR") or aios.parent/"Cerebrum")
source_files={"aios/"+name:aios/name for name in (
    "runtime/launch.py","aios/scheduler/fifo_scheduler.py","aios/llm_core/adapter.py")}
source_files.update({"cerebrum/"+name:sdk/name for name in (
    "cerebrum/llm/apis.py","cerebrum/tool/apis.py")})
source_hashes={name:hashlib.sha256(path.read_bytes()).hexdigest() for name,path in source_files.items()}
write("preflight.json",{"backend":backend,"backend_health":health.json(),"guest_platform":guest,
                        "aios_host":platform.platform(),"model_endpoint":endpoint,"model_digest":model.get("digest"),
                        "ollama_version":version.json().get("version"),
                        "dependency_source_sha256":source_hashes,
                        "python":sys.version.split()[0]})
require(health.status_code==200 and health.json().get("status")=="UP","Kylin backend health failed")
require(guest.get("distributionId")=="kylin" and "loongarch64" in guest.get("osVersion",""),"target kernel is not Kylin LoongArch64")
require(model.get("digest")==os.environ["KYLIN_EXPECTED_MODEL_DIGEST"],"pinned model digest mismatch")
if os.environ["KYLIN_PREFLIGHT_ONLY"] == "1":
    print("guest=Kylin/LoongArch64; backend=UP; model_digest=verified")
    sys.exit(0)
body={"username":os.environ["THRESHCORE_INTEGRATION_USERNAME"],"password":os.environ["THRESHCORE_INTEGRATION_PASSWORD"]}
records=[]
for action in ("register","login"):
    response=http.post(backend+"/admin/user/"+action,json=body,timeout=35,allow_redirects=False)
    try: payload=response.json()
    except ValueError: payload={}
    role=(payload.get("data") or {}).get("role") if isinstance(payload.get("data"),dict) else None
    records.append({"action":action,"http_status":response.status_code,"code":payload.get("code"),
                    **({"role":role,"session_cookie_present":bool(http.cookies)} if action=="login" else {})})
    write("auth-status.json",records)
    require(response.status_code==200 and payload.get("code")==200,action+" failed; see auth-status.json")
require(role==0 and bool(http.cookies),"test account did not log in as a standard user")
catalog=http.get(backend+"/api/mcp/tools",timeout=25,allow_redirects=False)
try: items=catalog.json()
except ValueError: items={}
required={"DiskTool","LogAnalysisTool","SystemdTool"}
tools={row["name"]:{"status":row.get("status"),"operation_permissions_present":isinstance(row.get("operationPermissions"),dict)} for row in (items.get("data") or []) if row.get("name") in required}
write("tool-catalog-status.json",{"http_status":catalog.status_code,"tools":tools})
require(catalog.status_code == 200 and required == tools.keys()
        and all(row["status"] == "online" and row["operation_permissions_present"] for row in tools.values()),
        "Linux read-only tool catalog incomplete; see tool-catalog-status.json")
print("guest=Kylin/LoongArch64; backend=UP; model_digest=verified; test_role=0",flush=True)
PY
[[ "$KYLIN_PREFLIGHT_ONLY" != 1 ]] || exit 0
"$python" -c 'import os, socket; s=socket.socket(); port=int(os.environ["AIOS_INTEGRATION_PORT"]); assert s.connect_ex(("127.0.0.1", port)) != 0, f"kernel port {port} is busy"'
bash "$p/integration/start_kernel_validation.sh" > "$out/kernel-launch.log" 2>&1 &
pid=$!
clean(){ kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; }
trap clean EXIT
for _ in $(seq 1 50); do
  kill -0 "$pid"
  if curl -fsS --max-time 2 "$kernel_url/integration/status" > "$out/kernel-status.json" 2>/dev/null; then break; fi
  sleep 1
done
[[ -s "$out/kernel-status.json" ]]
if [[ -n "${KYLIN_EXPECTED_LLM_WORKERS:-}" ]]; then
  "$python" - "$out/kernel-status.json" <<'PYLLM'
import json, os, sys
status = json.load(open(sys.argv[1]))
assert status["llm_queue_workers"] == int(os.environ["KYLIN_EXPECTED_LLM_WORKERS"]), "unexpected LLM worker policy; skip inference"
PYLLM
fi
if [[ "${KYLIN_LIVE_TIMING:-0}" == 1 && -n "${KYLIN_LIVE_ORACLE:-}" ]]; then
  "$python" "$p/validation_20261216/service_probe.py" --kernel "$kernel_url" --out "$out" --oracle "$KYLIN_LIVE_ORACLE"
fi
if [[ -n "${KYLIN_SERVICE_PROBE:-}" ]]; then
  service_probe_args=(--kernel "$kernel_url" --out "$out" --cases "$KYLIN_SERVICE_PROBE")
  if [[ "${KYLIN_LIVE_TIMING:-0}" == 1 ]]; then service_probe_args+=(--prepare-model); fi
  "$python" "$p/validation_20261216/service_probe.py" "${service_probe_args[@]}"
  [[ "${KYLIN_LIVE_TIMING:-0}" == 1 ]] || exit 0
fi
if [[ -n "${KYLIN_COLLECTION_PROBE:-}" ]]; then
  read -r -a collection_widths <<< "${KYLIN_COLLECTION_WIDTHS:-4 1 2}"
  comparison_args=()
  if [[ "${KYLIN_COMPARE_SERVICE_PRIORITY:-0}" == 1 ]]; then comparison_args+=(--compare-service-priority); fi
  "$python" "$p/validation_20261216/collection_probe.py" --kernel "$kernel_url" --out "$out" --unit "$KYLIN_COLLECTION_PROBE" --workers "${collection_widths[@]}" "${comparison_args[@]}"
elif [[ -n "${KYLIN_CONTEST_CASES:-}" ]]; then
  export CONSILIUM_KERNEL_URL="$kernel_url" CONSILIUM_AUDIT_DIR="$out/dashboard"
  "$python" "$p/validation_20261129/kylin-live/contest_live_check.py" --cases "$KYLIN_CONTEST_CASES" --out "$out"
elif [[ "${KYLIN_LIVE_TIMING:-0}" == 1 ]]; then
  timing_args=(--pairs "${KYLIN_LIVE_PAIRS:-3}")
  if [[ "${KYLIN_PARALLEL_FIRST:-0}" == 1 ]]; then timing_args+=(--parallel-first); fi
  if [[ "${KYLIN_PARALLEL_ONLY:-0}" == 1 ]]; then timing_args+=(--parallel-only); fi
  if [[ "${KYLIN_LIVE_WARMUP:-0}" == 1 ]]; then timing_args+=(--warmup); fi
  if [[ -n "${KYLIN_LIVE_ORACLE:-}" ]]; then timing_args+=(--oracle "$KYLIN_LIVE_ORACLE"); fi
  "$python" "$p/validation_20261129/kylin-live/live_pair_timing.py" --kernel "$kernel_url" --output-dir "$out/pairs" "${timing_args[@]}"
else
  "$python" "$p/integration/live_workflow.py" --kernel "$kernel_url" --workers 4 --output-dir "$out/workflow"
fi
