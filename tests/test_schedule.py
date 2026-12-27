"""The timer's schedule, as systemd itself reads it."""

import shutil
import subprocess
from pathlib import Path

import pytest

TIMER = Path(__file__).parents[1] / "deploy" / "throughline.timer"


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="needs systemd")
def test_runs_at_0520_and_1720():
    schedules = [line.removeprefix("OnCalendar=")
                 for line in TIMER.read_text(encoding="utf-8").splitlines()
                 if line.startswith("OnCalendar=")]
    read = subprocess.run(["systemd-analyze", "calendar", *schedules], check=True,
                          capture_output=True, text=True).stdout
    normalized = [line.split(": ", 1)[1] for line in read.splitlines() if "Normalized form" in line]
    # "05:20,17:20" would mean 05:17:20 and 05:20:20, both in the morning.
    assert normalized == ["*-*-* 05,17:20:00 UTC"]
