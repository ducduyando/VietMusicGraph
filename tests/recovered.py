"""Optional read-only access to preserved artifacts for offline regressions."""

import os
from pathlib import Path


def recovered_root():
    return Path(os.environ.get("VMG_RECOVERED_ROOT", Path(__file__).resolve().parents[1]))
