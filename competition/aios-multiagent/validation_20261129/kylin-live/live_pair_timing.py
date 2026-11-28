"""Small paired live-observation timing experiment against one Kylin backend."""
import argparse
import json
from pathlib import Path
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "integration"))
from live_workflow import run


def write(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--pairs", type=int, choices=range(1, 13), default=3)
    parser.add_argument("--warmup", action="store_true")
    args = parser.parse_args()
    args.output_dir.mkdir()
    measurements = []
    warmup = None
    for pair in range(0 if args.warmup else 1, args.pairs + 1):
        order = (1, 4) if pair % 2 else (4, 1)
        grouped = {}
        for workers in order:
            filename = f"pair-{pair:02d}-w{workers}.json"
            started = time.perf_counter()
            try:
                data = run(args.kernel, workers)
            except Exception as error:
                data = {"status": "failed", "error": f"{type(error).__name__}: {error}"[:1000]}
            workflow_seconds = time.perf_counter() - started
            data["workflow_wall_seconds"] = workflow_seconds
            write(args.output_dir / filename, data)
            seconds = (data["finished_at"] - data["started_at"]
                       if "finished_at" in data and "started_at" in data else None)
            grouped[workers] = {"status": data["status"], "seconds": seconds,
                                "workflow_wall_seconds": workflow_seconds, "record": filename}
            print(json.dumps({"pair": pair, "workers": workers, **grouped[workers]}), flush=True)
        serial, parallel = grouped[1], grouped[4]
        savings = (1 - parallel["seconds"] / serial["seconds"]
                   if all(row["status"] == "passed" and row["seconds"] for row in grouped.values()) else None)
        measurement = {"pair": pair, "order": order, "serial": serial, "parallel": parallel,
                       "savings_fraction": savings,
                       "wall_savings_fraction": (1 - parallel["workflow_wall_seconds"] / serial["workflow_wall_seconds"]
                                                 if savings is not None else None)}
        if pair == 0:
            warmup = measurement
        else:
            measurements.append(measurement)
    successful = [row for row in measurements if row["savings_fraction"] is not None]
    summary = {
        "scope": "exploratory live observations; inputs sampled anew; elapsed time is not fixed-evidence performance",
        "pairs_requested": args.pairs, "pairs_passed": len(successful),
        "serial_median_seconds": statistics.median(row["serial"]["seconds"] for row in successful) if successful else None,
        "parallel_median_seconds": statistics.median(row["parallel"]["seconds"] for row in successful) if successful else None,
        "median_paired_savings_fraction": statistics.median(row["savings_fraction"] for row in successful) if successful else None,
        "median_paired_wall_savings_fraction": statistics.median(
            row["wall_savings_fraction"] for row in successful) if successful else None,
        "passes_20_percent_gate": len(successful) == args.pairs and all(
            statistics.median(row[key] for row in successful) >= 0.20
            for key in ("savings_fraction", "wall_savings_fraction")
        ),
        "warmup": warmup,
        "measurements": measurements,
    }
    write(args.output_dir / "summary.json", summary)
    print(json.dumps({key: val for key, val in summary.items() if key not in ("measurements", "warmup")}), flush=True)


if __name__ == "__main__":
    main()
