"""Measure the existing read-only service collector, with no AIOS or model calls."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import secrets
import sys
import time

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adapter.client import AdapterConfig, ThreshCoreClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", required=True)
    parser.add_argument("--ca", type=Path, required=True)
    parser.add_argument("--unit", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--samples", type=int, default=2, choices=(1, 2, 3))
    args = parser.parse_args()
    credentials = {"username": "kylin_e2e_" + secrets.token_hex(5), "password": secrets.token_hex(24)}
    with requests.Session() as session:
        session.trust_env = False
        session.verify = str(args.ca)
        session.headers["X-Requested-With"] = "XMLHttpRequest"
        for action in ("register", "login"):
            response = session.post(f"{args.backend}/admin/user/{action}", json=credentials,
                                    allow_redirects=False, timeout=35)
            if response.status_code != 200 or response.json().get("code") != 200:
                raise RuntimeError(f"ordinary test account {action} failed")
        if response.json()["data"]["role"] != 0 or not session.cookies:
            raise RuntimeError("ordinary account required")
        cookie = "; ".join(f"{key}={value}" for key, value in session.cookies.items())
    os.environ["SSL_CERT_FILE"] = str(args.ca.resolve())
    client = ThreshCoreClient(AdapterConfig(args.backend, timeout_seconds=40, session_cookie=cookie))
    rows = []
    for _ in range(args.samples):
        start = time.perf_counter()
        receipt = client.invoke_read("SystemdTool", {"operation": "status", "serviceName": args.unit},
                                     operation="status")
        data = receipt["businessData"]
        row = {
            "elapsed_ms": round((time.perf_counter() - start) * 1000),
            "command_ms": data["commandDurationMs"], "processing_ms": data["processingDurationMs"],
            "path_source": data.get("path_evidence_source"),
            "operation_paths": [(item["operation_path"], item["errno"])
                                for item in data.get("path_evidence", [])],
            "model_calls": 0, "receipt": receipt,
        }
        if (row["path_source"] != "unit_invocation_stderr"
                or {errno for _, errno in row["operation_paths"]} != {2, 20}
                or len(row["operation_paths"]) != 2):
            raise RuntimeError("expected both existing fault observations from the current invocation")
        rows.append(row)
        print(json.dumps({key: value for key, value in row.items() if key != "receipt"}), flush=True)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(rows, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
