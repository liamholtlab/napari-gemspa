"""Shared fixtures: synthetic movies and trajectories, needing no data files."""

import numpy as np
import pandas as pd
import pytest


@pytest.fixture(scope="session")
def synthetic_movie():
    """A short movie of Brownian particles rendered as gaussian spots."""
    rng = np.random.default_rng(0)
    n_frames, size, n_particles = 20, 96, 8

    yy, xx = np.mgrid[0:size, 0:size]
    positions = rng.uniform(20, size - 20, (n_particles, 2))
    movie = np.zeros((n_frames, size, size))
    for frame in range(n_frames):
        for y, x in positions:
            movie[frame] += 200 * np.exp(-((yy - y) ** 2 + (xx - x) ** 2) / 8.0)
        positions = np.clip(
            positions + rng.normal(0, 1.0, positions.shape), 10, size - 10
        )

    movie += rng.normal(30, 3, movie.shape)
    return np.clip(movie, 0, 65535).astype(np.uint16)


@pytest.fixture
def locate_parameters():
    return {
        "frame_start": None,
        "frame_end": None,
        "diameter": 9.0,
        "minmass": 200.0,
        "maxsize": None,
        "separation": None,
        "noise_size": 1.0,
        "smoothing_size": None,
        "threshold": None,
        "percentile": 64.0,
        "topn": None,
        "invert": False,
        "preprocess": True,
        "current_frame": False,
    }


@pytest.fixture
def link_parameters():
    return {"search_range": 5.0, "memory": 0, "min_frames": 3}


@pytest.fixture
def filter_parameters():
    return {
        "min_frames": 5,
        "min_mass": 0.0,
        "max_mass": None,
        "min_size": 0.0,
        "max_size": None,
        "min_ecc": 0.0,
        "max_ecc": None,
    }


@pytest.fixture
def analysis_parameters():
    return {
        "microns_per_pixel": 0.134,
        "time_lag_sec": 0.01,
        "min_len_fit": 8,
        "max_lagtime_fit": 6,
        "error_term_fit": False,
        "batch": True,
        "track_id": None,
    }


@pytest.fixture
def trajectories():
    """A small set of random-walk tracks as a data frame."""
    rng = np.random.default_rng(1)
    rows = []
    for track_id in range(12):
        length = int(rng.integers(6, 25))
        walk = np.cumsum(rng.normal(0, 1.5, (length, 2)), axis=0) + 50
        for frame in range(length):
            rows.append(
                {
                    "track_id": track_id,
                    "frame": frame,
                    "y": walk[frame, 0],
                    "x": walk[frame, 1],
                }
            )
    return pd.DataFrame(rows)


@pytest.fixture
def viewer_model():
    """napari's viewer without the GUI.

    ``ViewerModel`` carries the layer list, the dims and the ``add_*`` methods
    the widgets use, but does not open an OpenGL canvas, so the widget tests run
    anywhere.  ``make_napari_viewer`` is used where a real window is needed.
    """
    from napari.components import ViewerModel

    return ViewerModel()
