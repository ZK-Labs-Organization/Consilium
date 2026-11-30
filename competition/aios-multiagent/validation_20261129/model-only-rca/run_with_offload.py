"""Run the frozen single-model evaluator with explicit CPU/GPU placement."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import model_only_rca as evaluation

BASE_DUMP = evaluation.dump
PLACEMENT = {"num_gpu": 32, "num_batch": 128, "use_mmap": True}


def record_placement(path, document):
    if path.name == "identity.json":
        # The evaluator reuses this options object in each recorded request.
        document["options"].update(PLACEMENT)
        document["placement_wrapper_sha256"] = evaluation.digest(Path(__file__))
    BASE_DUMP(path, document)


if __name__ == "__main__":
    evaluation.dump = record_placement
    evaluation.main()
