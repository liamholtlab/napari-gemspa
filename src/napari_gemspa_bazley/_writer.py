"""napari writers for GEMspa points and tracks layers.

https://napari.org/stable/plugins/guides.html#writers
"""

from __future__ import annotations

import os
from typing import Any

import numpy as np
import pandas as pd

FIT_COLUMNS = ["D", "E", "r_sq (lin)", "K", "a", "r_sq (log)"]


def _save_data(df, path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".csv":
        sep = ","
    elif ext in (".txt", ".tsv"):
        sep = "\t"
    else:
        raise ValueError(f"{path}: file extension is invalid")

    df.to_csv(path, sep=sep, index=False)


def write_points(path: str, data: Any, meta: dict) -> list[str]:
    """Write a single points layer.

    GEMspa points data is expected in the order ``[y, x]``, ``[t, y, x]`` or
    ``[t, z, y, x]``.
    """
    data = np.asarray(data)
    if data.ndim != 2 or data.shape[1] < 2:
        raise ValueError("Points layer data cannot be saved with GEMspa.")

    df = pd.DataFrame()
    if data.shape[1] == 2:
        i = 0
    elif data.shape[1] == 3:
        df["frame"] = data[:, 0]
        i = 1
    else:  # data.shape[1] >= 4
        df["frame"] = data[:, 0]
        df["z"] = data[:, 1]
        i = 2
    df["y"] = data[:, i]
    df["x"] = data[:, i + 1]

    for col, values in (meta.get("properties") or {}).items():
        df[col] = values

    _save_data(df, path)
    return [path]


def write_tracks(path: str, data: Any, meta: dict) -> list[str]:
    """Write a single tracks layer.

    GEMspa tracks data is expected in the order ``[track_id, t, y, x]`` or
    ``[track_id, t, z, y, x]``.
    """
    data = np.asarray(data)
    if data.ndim != 2 or data.shape[1] < 4:
        raise ValueError("Tracks layer data cannot be saved with GEMspa.")

    df = pd.DataFrame()
    df["track_id"] = data[:, 0]
    df["frame"] = data[:, 1]
    if data.shape[1] == 4:
        i = 2
    else:  # data.shape[1] >= 5
        df["z"] = data[:, 2]
        i = 3
    df["y"] = data[:, i]
    df["x"] = data[:, i + 1]

    for col, values in (meta.get("properties") or {}).items():
        df[col] = values

    # the first frame of a track has no displacement, so blank those cells
    # rather than writing the zeros napari needed for its properties
    if "frame_start" in df.columns:
        for col in ["msd", "step_size", "radius_gyration"]:
            if col in df.columns:
                df[col] = df[col].where(df["frame"] > df["frame_start"], np.nan)

    # blank the fit results for tracks that were too short to fit
    if "MSD_fitted" in df.columns and set(FIT_COLUMNS).issubset(df.columns):
        df[FIT_COLUMNS] = df[FIT_COLUMNS].where(df["MSD_fitted"] == 1, np.nan)

    _save_data(df, path)
    return [path]
