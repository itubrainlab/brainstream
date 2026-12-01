"""Measure how late OBS's NDI frames are: the value for the Screen Capture's
Delay setting in brAInStream.

    python validation/screen_delay.py [--psychopy PATH] [--flashes 20]
        [--project PROJECT.brainstream]

PsychoPy shows the screen dark and light in turn, once a second, sending
an LSL marker stamped at each flip. Meanwhile this receives OBS's NDI
stream as brAInStream does (frames placed by their sender time stamps,
with no delay taken off) and finds the first frame showing each change.
The median time from flip to frame is OBS's delay: capture, rendering and
NDI. With ``--project``, it is written into the project's Screen Capture
(close the project in brAInStream first).

The flashes must be on the screen OBS captures. On one computer, run this
with brAInStream's Python; PsychoPy (the standalone app's Python, or this
Python if it has PsychoPy) does the flashing. In the lab, OBS captures
the stimulus computer's screen, so the flashes go there:

    recording computer:  python validation/screen_delay.py --remote \
                             --project <lab project>.brainstream
    stimulus computer:   python screen_delay.py --flash --screen 1

(on the stimulus computer, in the procedure's environment, which has
PsychoPy and pylsl; copy this file there as you did face_validation.py).
Start the recording computer's side first. Keep OBS capturing the screen
the flashes are on, and don't touch anything while it runs (about half a
minute).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

STREAM = "brAInStreamScreenDelay"
PSYCHOPY_APP = "/Applications/PsychoPy.app/Contents"
#: The standalone PsychoPy's Python on Windows.
PSYCHOPY_WINDOWS = (r"C:\Program Files\PsychoPy\python.exe",
                    r"C:\Program Files\PsychoPy3\python.exe")
#: How long the flasher waits for this side to listen, and this side for
#: the flasher, in seconds: in the lab, they are started by hand on two
#: computers.
WAIT_S = 120

#: The flasher, run by PsychoPy's Python.
FLASHER = r'''
import sys
from psychopy import core, visual, event
from pylsl import StreamInfo, StreamOutlet, local_clock
n, screen, wait = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3])
outlet = StreamOutlet(StreamInfo("%s", "Markers", 1, 0, "string",
                                 "brainstream-screen-delay"))
print("Waiting for screen_delay.py to listen...", flush=True)
if not outlet.wait_for_consumers(wait):
    sys.exit("Nobody listened: start screen_delay.py first.")
print("Flashing...", flush=True)
win = visual.Window(fullscr=True, screen=screen, color=(-0.6,) * 3,
                    units="norm", allowGUI=False, waitBlanking=True)
win.mouseVisible = False
rate = win.getActualFrameRate(nIdentical=20, nMaxFrames=120) or 60.0
for _ in range(int(rate * 2)):
    win.flip()
for k in range(n):
    level = 0.6 if k %% 2 == 0 else -0.6
    win.color = (level,) * 3
    win.callOnFlip(lambda k=k, level=level: outlet.push_sample(
        ["%%s %%d" %% ("light" if level > 0 else "dark", k)], local_clock()))
    for _ in range(int(round(rate))):
        win.flip()
        if event.getKeys(["escape"]):
            break
outlet.push_sample(["end"], local_clock())
core.wait(0.5)
win.close()
''' % STREAM


def psychopy_python(path: str) -> tuple[list[str], dict]:
    """The Python that runs the flasher: the one given, the standalone
    PsychoPy's (macOS or Windows), or this one if it has PsychoPy."""
    env = dict(os.environ)
    if path:
        return [path], env
    app = Path(PSYCHOPY_APP)
    if (app / "MacOS" / "python").exists():
        env["PYTHONHOME"] = str(app / "Resources")
        return [str(app / "MacOS" / "python")], env
    for candidate in PSYCHOPY_WINDOWS:
        if Path(candidate).exists():
            return [candidate], env
    try:
        import importlib.util
        if importlib.util.find_spec("psychopy") is not None:
            return [sys.executable], env
    except (ImportError, ValueError):
        pass
    sys.exit("PsychoPy was not found. Give its Python with --psychopy, or, "
             "with OBS on another computer, run this with --remote here "
             "and with --flash there.")


def flash(flashes: int, screen: int) -> int:
    """Show the flashes here, with this Python's PsychoPy."""
    script = Path(tempfile.mkdtemp()) / "flasher.py"
    script.write_text(FLASHER)
    return subprocess.call([sys.executable, str(script), str(flashes),
                            str(screen), str(WAIT_S)])


def set_project_delay(path: Path, delay_ms: float) -> None:
    """Write the delay into a project's Screen Capture."""
    from brainstream.project import Project
    project = Project.load(path)
    if "obs" not in project.devices:
        sys.exit(f"{path} has no Screen Capture to set the Delay of.")
    config = dict(project.devices["obs"])
    before = config.get("latency_ms")
    config["latency_ms"] = round(float(delay_ms))
    project.set_device_config("obs", config)
    print(f"{project.name}: the Screen Capture's Delay is now "
          f"{config['latency_ms']} ms (was {before} ms). Reopen the "
          f"project in brAInStream to use it.")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--psychopy", default="",
                   help="PsychoPy's python (default: PsychoPy.app's)")
    p.add_argument("--flashes", type=int, default=20)
    p.add_argument("--screen", type=int, default=0)
    p.add_argument("--source", default="",
                   help="the NDI source (default: the first OBS one)")
    p.add_argument("--remote", action="store_true",
                   help="the flashes are shown on another computer (with "
                        "--flash there): only receive here")
    p.add_argument("--flash", action="store_true",
                   help="only show the flashes, with this Python's "
                        "PsychoPy (on the computer OBS captures)")
    p.add_argument("--project", type=Path, default=None,
                   help="a brAInStream project: set its Screen Capture's "
                        "Delay to the measured one")
    args = p.parse_args(argv)
    if args.flash:
        return flash(args.flashes, args.screen)
    project = None
    if args.project is not None:
        project = Path(os.path.expanduser(str(args.project)))
        if not project.is_file():
            sys.exit(f"No project at {project}.")

    import pylsl
    from brainstream import clock
    from brainstream.devices.video import NdiSource

    source = NdiSource(args.source, 0.0)
    source.open()
    print(f"NDI: {source.info.get('name')}")
    frames: list[tuple[float, float]] = []
    running = True

    def receive():
        while running:
            frame = source.read()
            if frame is not None:
                small = frame.image[::8, ::8]
                frames.append((frame.time, float(small.mean())))
    reader = threading.Thread(target=receive, daemon=True)
    reader.start()

    flasher = None
    if args.remote:
        print(f"Waiting up to {WAIT_S} s for the flashes: on the computer "
              f"OBS captures, run\n    python screen_delay.py --flash "
              f"--screen <the screen OBS captures>")
        found = pylsl.resolve_byprop("name", STREAM, 1, WAIT_S)
        if not found:
            sys.exit("No flasher was found over LSL: is screen_delay.py "
                     "--flash running on the other computer, on the same "
                     "network, with LSL allowed through its firewall?")
    else:
        script = Path(tempfile.mkdtemp()) / "flasher.py"
        script.write_text(FLASHER)
        command, env = psychopy_python(args.psychopy)
        flasher = subprocess.Popen(command + [str(script),
                                              str(args.flashes),
                                              str(args.screen), "30"],
                                   env=env, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.PIPE, text=True)
        found = pylsl.resolve_byprop("name", STREAM, 1, 30)
        if not found:
            error = ""
            if flasher.poll() is not None:
                error = (flasher.stderr.read() or "").strip()[-800:]
            sys.exit("The flasher did not start (is PsychoPy's Python "
                     f"right? {' '.join(command)})"
                     + (f"\n\n{error}" if error else ""))
    print(f"Flasher found; receiving {source.info.get('name')}.")
    inlet = pylsl.StreamInlet(found[0])
    markers: list[tuple[float, str]] = []
    deadline = time.monotonic() + args.flashes + 40
    while time.monotonic() < deadline:
        sample, stamp = inlet.pull_sample(timeout=1.0)
        if sample is None:
            continue
        # LSL's clock onto brAInStream's: both steady, so an offset.
        offset = clock.now() - pylsl.local_clock()
        stamp += inlet.time_correction()
        markers.append((stamp + offset, sample[0]))
        if sample[0] == "end":
            break
    if flasher is not None:
        flasher.wait(timeout=30)
    time.sleep(1.0)
    running = False
    reader.join(timeout=2)
    source.close()

    times = np.array([t for t, _ in frames])
    levels = np.array([v for _, v in frames])
    shown = [m for m in markers if m[1] != "end"]
    print(f"{len(frames)} NDI frames and {len(shown)} flashes received.")
    if not frames:
        print(f"No frames came from {source.info.get('name')}: is OBS "
              "running with Tools > NDI Output Settings > Main Output on, "
              "and does brAInStream's Screen Capture show it?")
        return 1
    if not shown:
        print("No flash markers came from the flasher.")
        return 1
    delays = []
    for onset, text in markers:
        if text == "end":
            continue
        light = text.startswith("light")
        before = levels[(times > onset - 0.6) & (times < onset - 0.1)]
        after = np.flatnonzero((times >= onset - 0.2) & (times <= onset + 0.9))
        if len(before) < 3 or not len(after):
            continue
        base = float(np.median(before))
        other = levels[after].max() if light else levels[after].min()
        half = (base + other) / 2
        changed = after[(levels[after] > half) if light
                        else (levels[after] < half)]
        if len(changed) and abs(other - base) > 20:
            delays.append(times[changed[0]] - onset)
    if len(delays) < len(shown) // 2:
        print(f"Only {len(delays)} of {len(shown)} changes were seen in "
              f"the NDI stream (its brightness ranged "
              f"{levels.min():.0f}-{levels.max():.0f} of 255). OBS must be "
              "capturing the screen the flashes are on: check --screen, "
              "and in the lab run the flashes on the stimulus computer "
              "(--remote here, --flash there).")
        return 1
    d = np.array(delays) * 1000
    q1, q3 = np.percentile(d, [25, 75])
    print(f"{len(d)} changes: median {np.median(d):.0f} ms "
          f"(IQR {q1:.0f}-{q3:.0f} ms, range {d.min():.0f}-{d.max():.0f})")
    print(f"Fps of the stream: {1 / np.median(np.diff(times)):.1f}")
    if project is not None:
        set_project_delay(project, float(np.median(d)))
    else:
        print(f"\nSet the Screen Capture's Delay in brAInStream to "
              f"{np.median(d):.0f} ms (or give --project to set it).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
