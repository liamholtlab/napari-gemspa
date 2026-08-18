"""Small helpers shared by the GEMspa widgets."""

from __future__ import annotations

import numpy as np
import pandas as pd


def convert_to_float(value):
    """Return ``float(value)`` or ``None`` when the text is blank."""
    if value is None or value == "":
        return None
    return float(value)


def convert_to_int(value):
    """Return ``int(value)`` or ``None`` when the text is blank."""
    if value is None or value == "":
        return None
    return int(float(value))


def fix_frame_limits(frame_start, frame_end, num_frames):
    """Clamp a user supplied frame range to the frames actually available."""
    if frame_start is None or frame_start < 0 or frame_start >= num_frames:
        frame_start = 0
    if frame_end is None or frame_end < frame_start or frame_end >= num_frames:
        frame_end = num_frames - 1
    return frame_start, frame_end


def remove_outside_mask(df, labeled_mask, id_column="index"):
    """Drop rows whose ``id_column`` value has any point outside a labelled region.

    With ``id_column='index'`` every row carries its own id, so this removes the
    individual points that fall outside the mask.  With ``id_column='track_id'``
    a whole track is removed as soon as one of its points falls outside.

    The mask may be 2D (``y, x``) or 3D (``frame, y, x``).  Points outside the
    array bounds count as outside the mask.
    """
    df = df.copy()
    if id_column == "index" and "index" not in df.columns:
        df["index"] = df.index
    if id_column not in df.columns:
        raise ValueError(f"Column '{id_column}' not found in the data frame.")

    mask = np.asarray(labeled_mask)
    y = df["y"].to_numpy()
    x = df["x"].to_numpy()

    if mask.ndim == 2:
        coords = (y, x)
    elif mask.ndim == 3:
        # first dimension is the frame
        coords = (df["frame"].to_numpy(), y, x)
    else:
        raise ValueError(
            f"Cannot use mask: it has {mask.ndim} dimensions (expecting 2 or 3)."
        )

    coords = [np.rint(c).astype(np.intp) for c in coords]
    in_bounds = np.ones(len(df), dtype=bool)
    for c, size in zip(coords, mask.shape):
        in_bounds &= (c >= 0) & (c < size)

    inside = np.zeros(len(df), dtype=bool)
    if in_bounds.any():
        sel = tuple(c[in_bounds] for c in coords)
        inside[in_bounds] = mask[sel] != 0

    dropped_ids = pd.unique(df.loc[~inside, id_column])
    df = df[~df[id_column].isin(dropped_ids)]
    df.index = range(len(df))
    return df


def group_means(df, by):
    """Per-group means of the numeric columns only.

    ``DataFrame.groupby(...).mean()`` raises on non-numeric columns in pandas 2,
    which trajectory tables can pick up from imported files.
    """
    return df.groupby(by).mean(numeric_only=True)


def show_error(message):
    """Show an error message in a modal dialog."""
    from qtpy.QtWidgets import QMessageBox

    msg = QMessageBox()
    msg.setIcon(QMessageBox.Critical)
    msg.setText(str(message))
    msg.setWindowTitle("GEMspa error")
    msg.exec()


def filter_short_tracks(df, min_frames, id_column="particle"):
    """Drop trajectories shorter than ``min_frames`` points.

    Same result as ``trackpy.filter_stubs`` but grouped without a Python
    callback, which matters once there are tens of thousands of tracks.
    """
    if min_frames is None or min_frames <= 1:
        return df
    counts = df.groupby(id_column)[id_column].transform("size")
    return df[counts >= min_frames]
