# CLAUDE.md

Context for Claude sessions working in this repository. Every statement here
was checked against the code at commit `3cda89a` (main, 2026-12-01). When the
code and this file disagree, the code wins: fix this file.

## What this is

**brAInStream** (package `brainstream`, version in `src/brainstream/__init__.py`,
currently `0.5.1`) is a PySide6 desktop app for the ITU brAIn lab that records
several devices at once into one **BIDS** dataset, on Windows, macOS and Linux.
Formerly "brAIn dump" (and "brAIn stream" in 0.5.0); old names still appear in
migration code (`paths.py`, `project.py`'s `.braindump`) and must keep working.

Devices (`TYPE` key → class, in `src/brainstream/devices/__init__.py`
`DEVICE_TYPES`, which is also the order the device column lists them):

| key | device | how |
|---|---|---|
| `hiamp` | g.tec g.HIamp (EEG, up to 256 ch) | g.Pype `GHIamp` + g.tec `gtec-gds` driver, USB |
| `unicorn` | g.tec Unicorn Hybrid Black (EEG) | g.Pype `HybridBlack` + `gtec-unicorn`, Bluetooth |
| `gp3` | Gazepoint GP3 / GP3 HD (eye tracking), or a webcam | OpenGP3: local USB, remote over the Open Gaze API, or simulated (`gp3_backends.py`) |
| `polar` | Polar H10 (ECG, HR, RR) | bleak (BLE) |
| `shimmer` | Shimmer3 GSR+ (GSR, PPG) | pyshimmer over a Bluetooth serial port (optional extra, GPL-3.0) |
| `lsl` | LSL streams → BIDS events | pylsl, into a g.Pype `PushSource` |
| `webcam` | "Video Stream": any camera | OpenCV |
| `obs` | "Screen Capture": OBS over NDI (DistroAV) | ndi-python |

## Architecture (read before changing devices or recording)

- **One g.Pype 4.2 pipeline** (`pipeline/session.py`, `SessionPipeline`) carries
  every connected device. Each device adds its nodes in `Device.build()`
  (`devices/base.py`). A running g.Pype pipeline cannot gain or lose nodes, so
  connecting/disconnecting any device **restarts the whole pipeline** (not
  allowed while recording), and one device failing stops all of them.
- Amplifiers are g.Pype's own sources (they own the master timeline); every
  other device is a `PushSource` (`pipeline/sources.py`) fed by the device's own
  thread, first channel = acquisition time.
- BIDS output is g.Pype sinks: `BidsWriter`s (`pipeline/writers.py`) that open and
  close files on the g.Pype actions `begin`/`end`, invoked via
  `Pipeline.invoke_action` when **Record** starts/stops (`recording.py`, `Session`).
  Layout and sidecars: `bids.py`.
- **Clock**: `clock.py` — `perf_counter` shifted once to Unix seconds. All
  timestamps use it; never use `time.time()` for sample times.
- **Timing**: EEG first-sample time and real rate are fitted from per-sample
  acquisition times (`devices/eeg.py`, `RecordingTiming` in `_eeg.json`);
  other streams' `StartTime`s and event onsets are expressed in EEG time
  (`Timeline` in `devices/base.py`). Devices with a `latency_ms` setting
  (amplifiers, Polar, Shimmer, video) have it taken off their timestamps.
- View filters (`pipeline/views.py`, `ViewFilter`) only affect display; recording
  filters are separate (Unicorn: g.Pype GenericFilters; g.HIamp: the
  amplifier's own hardware filters).
- Video is BIDS BEP047 behavioural video in `beh/` (`…_recording-<label>_video.mp4`
  + per-frame times in `…_physio.tsv.gz`), listed in `.bidsignore`.
- **Projects**: one JSON file `<name>.brainstream` (`project.py`), saved on every
  change. Device configs are dataclasses (`DeviceConfig.from_dict`): missing
  keys take defaults, unknown keys are ignored. So **changing a config default
  only affects projects that don't already store that key.**
- App settings/recent projects live in `paths.config_dir()`; `BRAINSTREAM_HOME`
  overrides it (the tests set it in `tests/conftest.py`).

## Layout

```
src/brainstream/
  app.py            entry point: brainstream [--project FILE] [--simulate] [--version]
  devices/          one module per device (+ base.py, eeg.py, gp3_backends.py, unicorn_sim.py)
  pipeline/         session.py, sources.py, writers.py, views.py
  ui/               PySide6: main_window.py, device_column.py, project_dialog.py, *_page.py per device
  bids.py clock.py project.py recording.py presets.py paths.py macos.py
tests/              pytest; slow tests marked @pytest.mark.slow
validation/         lab validation: face_validation.py (PsychoPy), make_project.py,
                    analyse.py, screen_delay.py, LAB.md (the lab booth), README.md, faces/
packaging/          macos/ linux/ windows/ build scripts, bootstrap.py, smoke_test.py
docs/releases/      vX.Y.Z.md release notes (used as the GitHub release body)
.github/workflows/  check.yml (push/PR), build.yml (v* tag release)
```

## Running and testing

Requires Python ≥ 3.10. Extras: `test`, `shimmer`, `validation` (matplotlib).

```bash
python -m venv .venv
pip install -e ".[test,shimmer,validation]"   # inside the venv
brainstream --simulate                        # every device simulated, no hardware
python -m pytest -n 4 -m "not slow"           # quick tests (what CI runs on every push/PR)
python -m pytest -n 4                         # all tests (release workflow, all 3 OSes)
```

- Use `.venv\Scripts\python` on Windows, `.venv/bin/python` elsewhere. Headless
  Qt: `QT_QPA_PLATFORM=offscreen` (conftest sets it by default).
- `tests/test_bids_validator.py` runs only if `BIDS_VALIDATOR` points to the
  `bids-validator-deno` executable (installed by the `test` extra); skipped otherwise.
- One Shimmer test does `importorskip("pyshimmer")`; one video test `importorskip("NDIlib")`.
- `slow` tests are mostly real-time recordings through the simulated devices
  (plus the heavier `test_validation_analysis.py` cases).
- A `.venv` set up by LAB.md's steps (`pip install -e ".[validation]"`, as on
  the lab's Windows checkout, Python 3.10) has **no pytest**. Install the
  `test` extra before running tests.
- CI (`check.yml`) uses uv, Python 3.12, Ubuntu, and skips `docs/**` and `**.md`
  changes.

## Releasing

Write `docs/releases/v<version>.md`, set `__version__` in
`src/brainstream/__init__.py`, commit, push a `v<version>` tag. `build.yml` then
runs every test on Linux/Windows/macOS, builds and installs the three packages,
runs `packaging/smoke_test.py`, and publishes only if all pass. Packages do
**not** bundle g.Pype or g.tec's drivers (licences); first launch downloads them.

## Lab-specific defaults (issue #41, #48; commit 402dbc1)

The lab booth is two computers (see `validation/LAB.md`): a **recording
computer** (brAInStream, g.HIamp over USB, a camera) and a **stimulus computer**
at **10.0.0.2** (PsychoPy, `opengp3 server` with the GP3 HD, OBS + DistroAV/NDI).

| Default | Value | Where |
|---|---|---|
| Device column order | g.HIamp first, then Unicorn | `devices/__init__.py` `DEVICE_TYPES` |
| New project devices | all ticked except the Unicorn | `ui/project_dialog.py` `NOT_IN_NEW_PROJECTS = {"unicorn"}` |
| GP3 remote host | `10.0.0.2`, port `4242` | `GP3Config.host` (mode itself still defaults to `"local"`) |
| g.HIamp amplifier filters | 0.1–100 Hz band-pass and the notch around 50 Hz | `hiamp.py` `DEFAULT_BANDPASS_HZ`, `DEFAULT_NOTCH_HZ`, `default_bandpass()`, `default_notch()` |
| g.HIamp USB delay | 10 ms | `hiamp.py` `DEFAULT_LATENCY_MS` → `HIampConfig.latency_ms` |
| Screen Capture (OBS) delay | 50 ms | `ObsConfig.latency_ms` (measure with `screen_delay.py`) |
| Video Stream delay | 100 ms | `WebcamConfig.latency_ms` |
| Mains | 50 Hz | `Project.power_line_frequency` |
| Institution | IT University of Copenhagen, brAIn lab | `Project` fields |
| New project folder | `~/brAInStream` | `ui/project_dialog.py` |

Gotchas about these defaults:

- The g.HIamp filter defaults are applied in `HIampConfig.learn_filters()` **only
  the first time filters are listed for a sampling rate, and only if no
  band-pass/notch is chosen yet**, and only if the amplifier offers a filter that
  matches. An existing project that already knows a rate keeps its old choice.
  If 0.1–100 Hz isn't offered, `default_bandpass()` falls back to a 0.1 Hz
  high-pass with no low-pass, then to the 0.1 Hz band-pass with the highest low-pass.
- `HIampConfig.sampling_rate` defaults to **256** Hz; the lab records at **512**
  Hz, which `validation/make_project.py --lab` sets (`--rate` default 512).
  `HIampConfig.reference` defaults to `"64"`.
- `make_project.py --lab` = `--eeg hiamp --channels 64 --rate 512
  --channel-type 64=EOG --bandpass 0.1-100 --notch 50 --gp3-host 10.0.0.2
  --webcam` (`--stimulus-host` overrides the host). Before #41 it used
  0.01–100 Hz; the v0.5.0 release notes still say 0.01–100 Hz.
- Clicking a supported (not-yet-added) device's card does nothing; only its
  **+** button adds it (#43, `ui/device_column.py`).
- g.HIamp viewer: Scaling has an **Auto** entry (#45); the Raw view removes each
  channel's offset and linear drift (`detrend_sweep`, #46) — display only.
- On Windows, a failing g.HIamp connection may mean the "g.tec Device Service
  (GDS)" hung; the main window offers to restart it (`hiamp.restart_windows_service`).

## Validation (validation/)

- `make_project.py` builds the validation project; `face_validation.py` runs the
  PsychoPy procedure (LSL marker stream `brAInStreamValidation`);
  `analyse.py <bids> --sub 01` writes `bids/derivatives/validation/sub-01/report.md`
  and exits non-zero on any failed check. It expands `~` in paths (#47).
- `screen_delay.py` measures OBS's NDI delay. In the lab it runs in **two
  halves** (#42): `--remote [--project <file>.brainstream]` on the recording
  computer first (waits up to 120 s), then `--flash --screen N` on the stimulus
  computer. `--project` writes the rounded delay into the project's `obs`
  device `latency_ms`; close the project in brAInStream first. Without
  `--remote`/`--flash` it starts PsychoPy's Python itself and does both on one
  computer.
- PsychoPy needs Python 3.10–3.12 and `psychopy>=2025.1` (older PsychoPy pins
  numpy < 1.24, clashing with numpy 2).
- `validation/data/` (PsychoPy marker logs) is git-ignored.

Known doc inconsistencies (don't "fix" code to match them; ask or fix the docs):

- README.md still says the g.HIamp's first-load default is a 0.1 Hz high-pass
  with no low-pass; the code now prefers 0.1–100 Hz + 50 Hz notch.
- `validation/faces/` (36 PNGs, plus a committed `.DS_Store`) was added in
  7085e8e, but LAB.md and validation/README.md still say the repo includes no
  face images.
- `screen_delay.py`'s docstring shows `--flash --screen 1`; LAB.md shows
  `--screen 0` (PsychoPy's screen index for the participant's screen). LAB.md
  also says `opengp3 server --display 1` on the stimulus computer.
- `make_project.py`'s docstring uses `--electrodes validation/cap64.txt`; no
  such file is in the repo. LAB.md has the user write `cap64.txt` (64 names,
  last `HEOG`).

## Conventions

- Every module starts with a prose docstring explaining *why*; attributes are
  documented with `#:` comments; `from __future__ import annotations` in every module with code.
- Comments cite the GitHub issue a behaviour comes from, e.g. `(issue #41)`.
- Documentation and UI text: short plain sentences, British spelling
  ("synchronisation", "licence", "behavioural"), the product name spelled
  **brAInStream**.
- New behaviour gets a test in `tests/`; anything that records in real time (or is
  otherwise slow) is `@pytest.mark.slow`.
- Keep project files backward compatible (config fields are loaded leniently;
  don't rename keys without migration).
- Every device must work with `simulate` (the UI's `--simulate` and the tests
  depend on it).
- Licences: brAInStream is MIT; g.Pype is under the g.tec Non-Commercial
  License; pyshimmer is GPL-3.0 and must stay an optional extra.
