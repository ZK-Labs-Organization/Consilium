"""Compatibility import for pre-migration scripts; implementation lives in consilium.role_access."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from consilium.role_access import *  # noqa: F401,F403
