"""Report safe scheduling signals for the configured local Ollama backend."""
from pathlib import Path
import shutil
import subprocess

import requests

PRIMARY = "qwen2.5:7b"
SECONDARY = "llama3.1:8b"
SECONDARY_MIN_FREE_MIB = 6144


def llm_queue_workers(mode, *, isolated, context_manager):
    """Use independent queue consumers only on the isolated stateless route."""
    if mode not in {"auto", "1", "4"}:
        raise ValueError("AIOS_INTEGRATION_LLM_WORKERS must be auto, 1 or 4")
    eligible = isolated and not context_manager
    if mode == "4" and not eligible:
        raise ValueError("Concurrent LLM dispatch requires isolated Ollama and stateless AIOS")
    return 4 if mode == "4" or (mode == "auto" and eligible) else 1


def gpu_free_mib():
    wsl_binary = Path("/usr/lib/wsl/lib/nvidia-smi")
    binary = shutil.which("nvidia-smi") or (str(wsl_binary) if wsl_binary.is_file() else None)
    if binary:
        try:
            output = subprocess.check_output(
                [binary, "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                text=True, timeout=2, stderr=subprocess.DEVNULL)
            return max(int(line.strip()) for line in output.splitlines())
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return None


def resource_snapshot(endpoint, enabled):
    snapshot = {"primary_model": PRIMARY, "secondary_model": SECONDARY if enabled else None,
                "secondary_ready": False, "secondary_resident": False,
                "free_vram_mib": None, "reason": "secondary_not_configured"}
    if not enabled or not endpoint:
        return snapshot
    try:
        with requests.Session() as session:
            session.trust_env = False

            def models(path):
                response = session.get(endpoint + path, timeout=(2, 2), allow_redirects=False)
                response.raise_for_status()
                return response.json()["models"]

            if not any(row.get("name") == SECONDARY for row in models("/api/tags")):
                return {**snapshot, "reason": "secondary_not_installed"}
            secondary = next((row for row in models("/api/ps") if row.get("name") == SECONDARY), {})
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        return {**snapshot, "reason": "ollama_telemetry_unavailable"}
    resident = secondary.get("size", 0) > 0 and secondary.get("size") == secondary.get("size_vram")
    free = gpu_free_mib()
    ready = resident or (free is not None and free >= SECONDARY_MIN_FREE_MIB)
    reason = ("secondary_on_gpu" if resident else "vram_headroom" if ready else
              "vram_unknown" if free is None else "vram_budget")
    return {**snapshot, "secondary_ready": ready, "secondary_resident": resident,
            "free_vram_mib": free, "reason": reason}
