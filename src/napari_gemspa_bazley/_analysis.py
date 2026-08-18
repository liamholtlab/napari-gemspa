"""Mean squared displacement and diffusion analysis.

These functions hold the analysis maths on their own, without any GUI code, so
that the Analyze tab and the batch processor produce identical results.  All of
the numerical work is done by the ``gemspa-spt`` package.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

ROUNDING = {
    "D": 4,
    "E": 4,
    "r_sq (lin)": 2,
    "K": 4,
    "a": 4,
    "r_sq (log)": 2,
}

FIT_COLUMNS = ["D", "E", "r_sq (lin)", "K", "a", "r_sq (log)"]


def tracks_dataframe(tracks_layer_data):
    """Turn napari tracks layer data into a data frame.

    Returns the data frame and a flag saying whether it carries a z column.
    """
    tracks_layer_data = np.asarray(tracks_layer_data)
    if tracks_layer_data.shape[1] == 5:
        columns = ["track_id", "frame", "z", "y", "x"]
        has_z = True
    elif tracks_layer_data.shape[1] == 4:
        columns = ["track_id", "frame", "y", "x"]
        has_z = False
    else:
        raise ValueError(
            f"Tracks data has {tracks_layer_data.shape[1]} columns; "
            "expected 4 (2D) or 5 (3D)."
        )
    return pd.DataFrame(tracks_layer_data, columns=columns), has_z


def _particle_tracks(track_data_df, has_z, microns_per_pixel, time_lag_sec):
    """Build the gemspa-spt object, adding a zero z column for 2D data."""
    from gemspa_spt import ParticleTracks

    array = track_data_df.to_numpy()
    if not has_z:
        # ParticleTracks always expects a z column
        array = np.insert(array, 2, 0, axis=1)

    tracks = ParticleTracks(array)
    tracks.microns_per_pixel = microns_per_pixel
    tracks.time_lag_sec = time_lag_sec
    return tracks


def fit_all_tracks(tracks, linear_fit, min_len, max_lagtime, err):
    """Fit the summed MSD of every track long enough to be fitted.

    This does what ``ParticleTracks.fit_msd_all_tracks`` does, but in the
    calling thread.  That method starts a ``multiprocessing.Pool`` even for the
    single dimension used here, which is unsafe to do from a Qt worker thread
    and, on macOS, re-imports the host process for no gain.

    Returns the same ``(n_tracks, 5)`` array of
    ``[track_id, dim, D or K, E or alpha, r_squared]`` and stores it on
    ``tracks`` so the rest of the gemspa-spt API keeps working.
    """
    from gemspa_spt import ParticleTracks

    msds = tracks.msds
    if msds is None:
        raise ValueError("MSD data is empty: call msd_all_tracks() first.")

    lengths = tracks.track_lengths
    track_ids = lengths[lengths[:, 1] >= min_len, 0]
    msd_column = ParticleTracks.dim_columns["sum"]

    # locate each track's rows once instead of scanning the table per track
    order = np.argsort(msds[:, 0], kind="stable")
    sorted_ids = msds[order, 0]
    starts = np.searchsorted(sorted_ids, track_ids, side="left")
    stops = np.searchsorted(sorted_ids, track_ids, side="right")

    results = np.zeros((len(track_ids), 5))
    for i, (track_id, start, stop) in enumerate(zip(track_ids, starts, stops)):
        rows = order[start:stop]
        # the first row of every track is the zero time lag
        lag = msds[rows, 1][1:]
        msd = msds[rows, msd_column][1:]
        if linear_fit:
            first, second, r_squared = tracks.fit_msd_linear(
                lag, msd, tracks.dimension, max_lagtime=max_lagtime, err=err
            )
        else:
            first, second, r_squared = tracks.fit_msd_loglog(
                lag, msd, tracks.dimension, max_lagtime=max_lagtime
            )
        results[i] = (track_id, msd_column, first, second, r_squared)

    if linear_fit:
        tracks.linear_fit_results = results
    else:
        tracks.loglog_fit_results = results
    return results


def _add_micron_columns(track_data_df, has_z, microns_per_pixel):
    if has_z:
        track_data_df["z (microns)"] = track_data_df["z"] * microns_per_pixel
    track_data_df["y (microns)"] = track_data_df["y"] * microns_per_pixel
    track_data_df["x (microns)"] = track_data_df["x"] * microns_per_pixel
    return track_data_df


def analyze_all_tracks(track_data_df, has_z, parameters, log=None):
    """Fit the MSD of every track and of the ensemble average.

    ``parameters`` needs ``microns_per_pixel``, ``time_lag_sec``,
    ``min_len_fit``, ``max_lagtime_fit`` and ``error_term_fit``.

    Returns a dict with ``df`` (per-frame table merged with the fit results) and
    ``summary_data`` (the ensemble fit and its MSD curve).
    """
    microns_per_pixel = parameters["microns_per_pixel"]
    time_lag_sec = parameters["time_lag_sec"]
    min_len_fit = parameters["min_len_fit"]
    max_lagtime_fit = parameters["max_lagtime_fit"]
    error_term_fit = parameters["error_term_fit"]

    track_data_df = track_data_df.copy()
    tracks = _particle_tracks(
        track_data_df, has_z, microns_per_pixel, time_lag_sec
    )
    track_data_df = _add_micron_columns(track_data_df, has_z, microns_per_pixel)

    msds = tracks.msd_all_tracks()
    step_sizes = tracks.step_size_all_tracks()
    r_of_g = tracks.r_of_g_all_tracks()
    ens_msds, _ = tracks.ensemble_avg_msd(min_len=min_len_fit)

    # ensemble-averaged fit
    D, E, r_squared_lin = tracks.fit_msd_linear(
        t=ens_msds[1:, 0],
        msd=ens_msds[1:, 4],
        dim=2,
        max_lagtime=max_lagtime_fit,
        err=error_term_fit,
    )
    K, alpha, r_squared_log = tracks.fit_msd_loglog(
        t=ens_msds[1:, 0],
        msd=ens_msds[1:, 4],
        dim=2,
        max_lagtime=max_lagtime_fit,
    )
    ens_fit_data = pd.DataFrame(
        [["sum", D, E, r_squared_lin, K, alpha, r_squared_log]],
        columns=["dim", *FIT_COLUMNS],
    ).round(ROUNDING)

    summary_data = {
        "ens_fit_results": ens_fit_data,
        "ens_msd": ens_msds[1 : max_lagtime_fit + 1, [0, 4]],
    }

    # per-track fits, linear and log-log
    fit_all_tracks(
        tracks,
        linear_fit=True,
        min_len=min_len_fit,
        max_lagtime=max_lagtime_fit,
        err=error_term_fit,
    )
    fit_all_tracks(
        tracks,
        linear_fit=False,
        min_len=min_len_fit,
        max_lagtime=max_lagtime_fit,
        err=error_term_fit,
    )

    if log is not None:
        log(
            f"Total number of tracks: {len(tracks.track_ids)}\n"
            f"After length filter, number of tracks: "
            f"{len(tracks.linear_fit_results)}"
        )

    all_fit_data = pd.DataFrame(
        np.concatenate(
            [tracks.linear_fit_results, tracks.loglog_fit_results[:, 2:]], axis=1
        ),
        columns=["track_id", "dim", *FIT_COLUMNS],
    )
    all_fit_data = all_fit_data.drop("dim", axis=1).round(ROUNDING)

    # per-frame values; the first frame of each track has no displacement yet
    msd_df = pd.DataFrame(msds[:, [1, 5]], columns=["tau", "msd"])
    msd_df["msd"] = msd_df["msd"].where(msd_df["tau"] > 0, other=np.nan).round(4)

    step_df = pd.DataFrame(step_sizes[:, [1, 5]], columns=["t", "step_size"])
    step_df["step_size"] = (
        step_df["step_size"].where(step_df["t"] > 0, other=np.nan).round(4)
    )

    rg_df = pd.DataFrame(r_of_g[:, 1:], columns=["t", "radius_gyration"])
    rg_df["radius_gyration"] = (
        rg_df["radius_gyration"].where(rg_df["t"] > 0, other=np.nan).round(4)
    )
    rg_df = rg_df.drop("t", axis=1)  # t is already supplied by the step sizes

    track_lengths = pd.DataFrame(
        tracks.track_lengths, columns=["track_id", "track_length"]
    )

    merged = pd.concat([track_data_df, msd_df, step_df, rg_df], axis=1)
    merged = merged.merge(track_lengths, how="left", on="track_id")
    merged = merged.merge(
        all_fit_data, how="left", on="track_id", indicator="_merge"
    )
    merged["MSD_fitted"] = (merged["_merge"] == "both").astype(int)
    merged = merged.drop("_merge", axis=1)

    frames = merged.groupby("track_id", as_index=False).agg(
        frame_start=("frame", "min"), frame_end=("frame", "max")
    )
    merged = frames.merge(merged, how="right", on="track_id")

    return {"df": merged, "summary_data": summary_data}


def analyze_single_track(track_data_df, has_z, parameters, track_id, log=None):
    """Fit the MSD of one track, per dimension.

    Returns ``None`` when the requested track id is not present.
    """
    microns_per_pixel = parameters["microns_per_pixel"]
    time_lag_sec = parameters["time_lag_sec"]
    max_lagtime_fit = parameters["max_lagtime_fit"]
    error_term_fit = parameters["error_term_fit"]

    track_data_df = track_data_df.copy()
    tracks = _particle_tracks(
        track_data_df, has_z, microns_per_pixel, time_lag_sec
    )
    track_data_df = _add_micron_columns(track_data_df, has_z, microns_per_pixel)

    if track_id not in tracks.track_lengths[:, 0]:
        if log is not None:
            log(f"Track id {track_id} not found.")
        return None

    msds = tracks.msd(track_id, fft=True)
    step_sizes = tracks.step_size(track_id)
    r_of_g = tracks.r_of_g(track_id)
    frames = tracks.tracks[tracks.tracks[:, 0] == track_id, 1]

    rows = []
    for dim, column in tracks.dim_columns.items():
        if not has_z and dim == "z":
            continue
        # the msd array has no track id column, so shift the index by one
        column -= 1
        n_dims = tracks.dimension if dim == "sum" else 1

        D, E, r_squared_lin = tracks.fit_msd_linear(
            t=msds[1:, 0],
            msd=msds[1:, column],
            dim=n_dims,
            max_lagtime=max_lagtime_fit,
            err=error_term_fit,
        )
        K, alpha, r_squared_log = tracks.fit_msd_loglog(
            t=msds[1:, 0],
            msd=msds[1:, column],
            dim=n_dims,
            max_lagtime=max_lagtime_fit,
        )
        rows.append(
            [
                track_id,
                frames.min(),
                frames.max(),
                dim,
                D,
                E,
                r_squared_lin,
                K,
                alpha,
                r_squared_log,
            ]
        )

    fit_results = pd.DataFrame(
        rows, columns=["track_id", "start", "end", "dim", *FIT_COLUMNS]
    )

    # the radius of gyration is only defined for the whole track
    fit_results["radius_gyration"] = np.where(
        fit_results["dim"] == "sum", tracks.r_of_g(track_id, full=False), 0
    )
    fit_results = fit_results.round({**ROUNDING, "radius_gyration": 4})

    summary_data = {
        "fit_results": fit_results,
        "msd": msds[1 : max_lagtime_fit + 1, [0, 4]],
    }

    track_data_df = track_data_df[track_data_df["track_id"] == track_id]
    track_data_df.index = range(len(track_data_df))

    msd_df = pd.DataFrame(msds[:, [0, 4]], columns=["tau", "msd"]).round({"msd": 4})
    step_df = pd.DataFrame(
        step_sizes[:, [0, 4]], columns=["t", "step_size"]
    ).round({"step_size": 4})
    rg_df = pd.DataFrame(r_of_g[:, 1:], columns=["radius_gyration"]).round(
        {"radius_gyration": 4}
    )

    track_data_df = pd.concat([track_data_df, msd_df, step_df, rg_df], axis=1)

    return {"df": track_data_df, "summary_data": summary_data}


def summarize_per_track(df):
    """One row per successfully fitted track, without the per-frame columns.

    Used for the results table and for the CSV written by the batch processor.
    """
    # keep the last row so the radius of gyration is the whole-track value
    summary = df.drop_duplicates(subset="track_id", keep="last")
    summary = summary[summary["MSD_fitted"] == 1]

    drop = [
        "frame",
        "y",
        "x",
        "y (microns)",
        "x (microns)",
        "z",
        "z (microns)",
        "tau",
        "msd",
        "t",
        "step_size",
        "MSD_fitted",
    ]
    return summary.drop(columns=[c for c in drop if c in summary.columns])
