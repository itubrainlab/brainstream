"""The g.HIamp's data viewer: its raw view without offset or drift (issue
#46) and its Auto scaling (issue #45)."""
import numpy as np

from brainstream.ui.multi_scope import (AUTO_STEPS, auto_scale,
                                        detrend_sweep)


def _sweep(signal, capacity):
    """A sweep buffer that has seen ``signal`` (samples x channels)."""
    buffer = np.zeros((capacity, signal.shape[1]))
    for i, row in enumerate(signal):
        buffer[i % capacity] = row
    return buffer, len(signal)


def test_drift_is_taken_off_a_full_sweep():
    fs, capacity = 256, 2560
    t = np.arange(4000) / fs
    alpha = 20 * np.sin(2 * np.pi * 10 * t)
    # A large offset and a steep drift, as on a raw channel.
    drifting = 30000 + 400 * t + alpha
    buffer, total = _sweep(np.column_stack([drifting, alpha, alpha]),
                           capacity)
    detrend_sweep(buffer, total, [0, 1])
    assert np.abs(buffer[:, 0]).max() < 25
    # The 10 Hz is kept, and the column not shown is left as it was.
    assert np.std(buffer[:, 0]) > 10
    assert np.abs(buffer[:, 1] - buffer[:, 2]).max() < 1


def test_drift_is_taken_off_a_sweep_still_filling():
    t = np.arange(500, dtype=float)
    buffer, total = _sweep(np.column_stack([1000 + 5 * t]), 2560)
    detrend_sweep(buffer, total, [0])
    assert np.abs(buffer[:500, 0]).max() < 1e-6
    assert not buffer[500:].any()


def test_auto_scale_fits_the_channels():
    rng = np.random.default_rng(0)
    quiet = rng.normal(0, 10, (2560, 8))
    scale = auto_scale(quiet, 2560, list(range(8)))
    assert scale in AUTO_STEPS and 20 <= scale <= 50
    loud = quiet * 20
    assert auto_scale(loud, 2560, list(range(8))) > scale
    # One channel off the head does not set the range for the others.
    quiet[:, 0] *= 1000
    assert auto_scale(quiet, 2560, list(range(8))) == scale
    assert auto_scale(quiet, 0, list(range(8))) == 50.0
