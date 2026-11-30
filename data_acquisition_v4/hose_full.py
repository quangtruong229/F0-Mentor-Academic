"""Shared SSI snapshot lane and checksum helpers."""
from datetime import date
from hashlib import file_digest

from data_acquisition_v4 import hose_pilot as pilot
from data_acquisition_v4.runtime_paths import data_root

LANE = data_root() or pilot.ROOT / "data_acquisition_v4" / "hose_full_2020_v1"


FIRST, CUTOFF, PILOT_FIRST = map(date.fromisoformat, ("2020-01-01", "2026-11-20", "2024-11-18"))


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()
