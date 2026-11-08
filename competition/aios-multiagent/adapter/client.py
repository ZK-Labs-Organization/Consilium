"""Compatibility import for pre-migration scripts; implementation lives in consilium.adapter.client."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from consilium.adapter.client import *  # noqa: F401,F403
