"""Small paired live-observation timing experiment against one Kylin backend."""
import argparse
import json
from pathlib import Path
import statistics
import sys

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
    parser.add_argument("--pairs", type=int, choices=(1, 2, 3, 4, 5), default=3)
    args = parser.parse_args()
    args.output_dir.mkdir()
    measurements = []
    for pair in range(1, args.pairs + 1):
        order = (1, 4) if pair % 2 else (4, 1)
        grouped = {}
        for workers in order:
            filename = f"pair-{pair:02d}-w{workers}.json"
            try:
                data = run(args.kernel, workers)
            except Exception as error:
                data = {"status": "failed", "error": f"{type(error).__name__}: {error}"[:1000]}
            write(args.output_dir / filename, data)
            seconds = (data["finished_at"] - data["started_at"]
                       if "finished_at" in data and "started_at" in data else None)
            grouped[workers] = {"status": data["status"], "seconds": seconds, "record": filename}
            print(json.dumps({"pair": pair, "workers": workers, **grouped[workers]}), flush=True)
        serial, parallel = grouped[1], grouped[4]
        savings = (1 - parallel["seconds"] / serial["seconds"]
                   if all(row["status"] == "passed" and row["seconds"] for row in grouped.values()) else None)
        measurements.append({"pair": pair, "order": order, "serial": serial, "parallel": parallel,
                             "savings_fraction": savings})
    successful = [row for row in measurements if row["savings_fraction"] is not None]
    summary = {
        "scope": "exploratory live observations; inputs sampled anew; elapsed time is not fixed-evidence performance",
        "pairs_requested": args.pairs, "pairs_passed": len(successful),
        "serial_median_seconds": statistics.median(row["serial"]["seconds"] for row in successful) if successful else None,
        "parallel_median_seconds": statistics.median(row["parallel"]["seconds"] for row in successful) if successful else None,
        "median_paired_savings_fraction": statistics.median(row["savings_fraction"] for row in successful) if successful else None,
        "measurements": measurements,
    }
    write(args.output_dir / "summary.json", summary)
    print(json.dumps({key: val for key, val in summary.items() if key != "measurements"}), flush=True)


if __name__ == "__main__":
    main()
