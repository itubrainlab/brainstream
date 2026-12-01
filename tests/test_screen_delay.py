"""validation/screen_delay.py's parts that need no OBS or PsychoPy: setting
the measured delay in a project (issue #33) and finding PsychoPy."""
import importlib.util
import sys
from pathlib import Path

import pytest

from brainstream.project import Project

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "screen_delay", ROOT / "validation" / "screen_delay.py")
screen_delay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(screen_delay)


def test_sets_the_screen_capture_delay(tmp_path):
    project = Project.create(tmp_path / "p", "P")
    project.add_device("obs", {"latency_ms": 50.0, "source": "OBS"})
    screen_delay.set_project_delay(project.path, 43.4)
    obs = Project.load(project.path).devices["obs"]
    assert obs["latency_ms"] == 43 and obs["source"] == "OBS"


def test_a_project_without_a_screen_capture(tmp_path):
    project = Project.create(tmp_path / "p", "P")
    with pytest.raises(SystemExit, match="no Screen Capture"):
        screen_delay.set_project_delay(project.path, 43)


def test_psychopy_python(monkeypatch, tmp_path):
    monkeypatch.setattr(screen_delay, "PSYCHOPY_APP", str(tmp_path / "no"))
    monkeypatch.setattr(screen_delay, "PSYCHOPY_WINDOWS", ())
    assert screen_delay.psychopy_python("/x/python")[0] == ["/x/python"]
    if importlib.util.find_spec("psychopy") is None:
        with pytest.raises(SystemExit, match="--remote"):
            screen_delay.psychopy_python("")
    exe = tmp_path / "python.exe"
    exe.write_text("")
    monkeypatch.setattr(screen_delay, "PSYCHOPY_WINDOWS", (str(exe),))
    assert screen_delay.psychopy_python("")[0] == [str(exe)]


def test_flasher_compiles():
    compile(screen_delay.FLASHER, "flasher", "exec")
    assert sys.executable
