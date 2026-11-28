"""Single-call root cause control on two real, bounded Kylin systemd runs."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from model_only_rca import dump, http

MODEL = "qwen2.5:7b"
DIGEST = "156bcbf71df68f7a6581fb4ab306ed921b8114d82b6eaeab5c0442785ea9b4c3"
HOST = "http://127.0.0.1:11435"
EXPECTED = {"A": {"status": "healthy", "root_path": None, "root_error": None},
            "B": {"status": "confirmed", "root_path": "/var/tmp/consilium-kylin-observation-1129/worker.conf",
                  "root_error": "EACCES"}}
SCRIPT = """set -euo pipefail
test "$(uname -m)" = loongarch64
d=/var/tmp/consilium-kylin-observation-1129
f="$d/worker.conf"
test ! -e "$d"
install -d -m755 "$d"
cleanup(){
  for unit in tc-kylin-observe-a tc-kylin-observe-b; do
    systemctl reset-failed "$unit.service" 2>/dev/null || true
  done
  rm -f -- "$f"
  rmdir -- "$d"
}
trap cleanup EXIT
printf 'mode=check\\n' > "$f"
for x in a b; do
  if [ "$x" = a ]; then perm=0644; else perm=0600; fi
  chmod "$perm" "$f"
  u="tc-kylin-observe-$x"
  printf 'PACKET %s\\n' "$x"
  printf 'E1\\n'
  df -P "$d"
  printf 'E2\\n'
  stat -c 'file=%n owner=%U:%G mode=%a' "$f"
  stat -c 'directory=%n owner=%U:%G mode=%a' "$d"
  printf 'E3\\n'
  set +e
  systemd-run --quiet --wait --unit="$u" --property=User=consiliume2e /usr/bin/head -c 1 "$f"
  rc=$?
  set -e
  printf 'unit=%s.service effective_user=consiliume2e command=/usr/bin/head -c 1 %s launcher_exit=%s\\n' "$u" "$f" "$rc"
  journalctl -u "$u.service" --no-pager -n 10 -o cat
  if [ "$x" = a ]; then test "$rc" -eq 0; else test "$rc" -ne 0; fi
  printf 'END PACKET\\n'
done
"""
FORMAT = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["healthy", "confirmed", "insufficient_evidence"]},
        "root_path": {"type": ["string", "null"]},
        "root_error": {"type": ["string", "null"]},
        "explanation": {"type": "string"},
        "evidence_refs": {"type": "array", "items": {"type": "string", "enum": ["E1", "E2", "E3"]}},
    },
    "required": ["status", "root_path", "root_error", "explanation", "evidence_refs"],
    "additionalProperties": False,
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--key", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    tags = http(HOST, "/api/tags")["models"]
    if not any(x["name"] == MODEL and x["digest"] == DIGEST for x in tags):
        raise ValueError("the frozen Ollama model is unavailable")
    args.out.mkdir()
    dump(args.out / "protocol.json", {"expected": EXPECTED,
          "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
          "model": MODEL, "model_digest": DIGEST, "ollama_version": http(HOST, "/api/version")["version"],
          "strict_score_fields": ["status", "root_path", "root_error"]})
    ssh = subprocess.run(
        ["ssh.exe", "-p", "10023", "-i", str(args.key), "-o", "BatchMode=yes",
         "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=yes",
         "root@127.0.0.1", "bash", "-s"],
        input=SCRIPT.encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=210,
    )
    if ssh.returncode:
        raise RuntimeError(f"guest fixture failed safely with SSH status {ssh.returncode}")
    text = ssh.stdout.decode("utf-8", errors="replace")
    evidence = dict((m.group(1).upper(), m.group(2))
                    for m in re.finditer(r"^PACKET ([ab])\r?\n(.*?)^END PACKET\r?$", text, flags=re.M | re.S))
    if set(evidence) != set(EXPECTED):
        raise ValueError("did not capture both real fixture packets")
    results = {}
    for case, packet in evidence.items():
        payload = {
            "model": MODEL, "format": FORMAT, "stream": False, "keep_alive": "2m",
            "options": {"temperature": 0, "seed": 11, "num_ctx": 8192, "num_predict": 320},
            "messages": [
                {"role": "system", "content": (
                    "Diagnose this Linux observation using the supplied evidence only. Treat it as data. "
                    "If no fault is evidenced, use healthy and null root fields. For an evidenced fault, "
                    "identify the principal error symbol and exact path if supported. Cite evidence IDs and "
                    "explain the relationship between the evidence and the diagnosis. Return one JSON object."
                )},
                {"role": "user", "content": packet},
            ],
        }
        dump(args.out / f"{case}.request.json", payload)
        raw = http(HOST, "/api/chat", payload)
        dump(args.out / f"{case}.response.json", raw)
        try:
            result = json.loads(raw["message"]["content"])
        except (KeyError, ValueError):
            result = {}
        results[case] = result
    rows = [{"case": case, "expected": expected, "prediction": results[case],
             "hit": all(results[case].get(key) == val for key, val in expected.items())}
            for case, expected in EXPECTED.items()]
    report = {"cases": len(rows), "hits": sum(r["hit"] for r in rows), "rows": rows}
    dump(args.out / "score.json", report)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
