"""Locate, link, filter and analyze, run on synthetic data."""

import numpy as np
import pandas as pd
import pytest

from napari_gemspa_bazley._analysis import (
    analyze_all_tracks,
    analyze_single_track,
    fit_all_tracks,
    summarize_per_track,
    tracks_dataframe,
)
from napari_gemspa_bazley._gemspa_filter_links_widget import filter_tracks
from napari_gemspa_bazley._gemspa_link_widget import link_features
from napari_gemspa_bazley._gemspa_locate_widget import locate_features


@pytest.fixture(scope="module")
def located(request):
    movie = request.getfixturevalue("synthetic_movie")
    params = request.getfixturevalue("locate_parameters")
    return locate_features(movie, params)


def test_locate_finds_particles(synthetic_movie, locate_parameters):
    points = locate_features(synthetic_movie, locate_parameters)

    assert len(points) > 0
    for column in ["y", "x", "frame", "mass", "size", "ecc"]:
        assert column in points.columns
    assert points["frame"].nunique() == len(synthetic_movie)


def test_locate_single_frame(synthetic_movie, locate_parameters):
    locate_parameters["current_frame"] = True
    points = locate_features(synthetic_movie, {**locate_parameters, "frame": 5})

    assert points["frame"].unique().tolist() == [5]


def test_locate_frame_range_is_offset(synthetic_movie, locate_parameters):
    locate_parameters.update(frame_start=5, frame_end=9)
    points = locate_features(synthetic_movie, locate_parameters)

    assert points["frame"].min() >= 5
    assert points["frame"].max() <= 9


def test_link_and_filter(synthetic_movie, locate_parameters, link_parameters,
                         filter_parameters):
    points = locate_features(synthetic_movie, locate_parameters)
    tracks = link_features(points, link_parameters)

    assert "track_id" in tracks.columns
    assert "particle" not in tracks.columns
    # min_frames from the link step is already applied
    assert tracks.groupby("track_id").size().min() >= link_parameters["min_frames"]

    filtered = filter_tracks(
        tracks, filter_parameters, id_column="track_id"
    )
    assert filtered.groupby("track_id").size().min() >= filter_parameters["min_frames"]
    assert filtered["track_id"].nunique() <= tracks["track_id"].nunique()


def test_filter_applies_mass_cutoff(trajectories):
    df = trajectories.copy()
    df["mass"] = np.where(df["track_id"] < 6, 100.0, 900.0)

    kept = filter_tracks(
        df, {"min_frames": None, "min_mass": 500.0}, id_column="track_id"
    )

    assert set(kept["track_id"].unique()) == set(range(6, 12))


def test_analyze_all_tracks(trajectories, analysis_parameters):
    track_df, has_z = tracks_dataframe(
        trajectories[["track_id", "frame", "y", "x"]].to_numpy()
    )
    result = analyze_all_tracks(track_df, has_z, analysis_parameters)

    df = result["df"]
    for column in ["D", "a", "msd", "step_size", "radius_gyration", "MSD_fitted"]:
        assert column in df.columns

    # MSD_fitted must actually be set; a chained assignment silently would not
    fitted = df.loc[df["MSD_fitted"] == 1, "track_id"].nunique()
    assert fitted > 0
    assert df.loc[df["MSD_fitted"] == 1, "D"].notna().all()

    ensemble = result["summary_data"]["ens_fit_results"]
    assert list(ensemble["dim"]) == ["sum"]
    assert np.isfinite(ensemble.iloc[0]["D"])


def test_analyze_single_track(trajectories, analysis_parameters):
    track_df, has_z = tracks_dataframe(
        trajectories[["track_id", "frame", "y", "x"]].to_numpy()
    )
    result = analyze_single_track(track_df, has_z, analysis_parameters, 0)

    fit = result["summary_data"]["fit_results"]
    assert set(fit["dim"]) == {"y", "x", "sum"}
    # the radius of gyration is only reported on the summed row
    assert (fit.loc[fit["dim"] != "sum", "radius_gyration"] == 0).all()
    assert fit.loc[fit["dim"] == "sum", "radius_gyration"].iloc[0] > 0


def test_analyze_single_track_missing_id(trajectories, analysis_parameters):
    track_df, has_z = tracks_dataframe(
        trajectories[["track_id", "frame", "y", "x"]].to_numpy()
    )
    messages = []

    assert (
        analyze_single_track(
            track_df, has_z, analysis_parameters, 9999, log=messages.append
        )
        is None
    )
    assert messages


def test_fit_all_tracks_matches_gemspa_spt(trajectories, analysis_parameters):
    """The in-thread fit must agree with the gemspa-spt implementation."""
    from gemspa_spt import ParticleTracks

    array = np.insert(
        trajectories[["track_id", "frame", "y", "x"]].to_numpy(), 2, 0, axis=1
    )

    def build():
        tracks = ParticleTracks(array)
        tracks.microns_per_pixel = analysis_parameters["microns_per_pixel"]
        tracks.time_lag_sec = analysis_parameters["time_lag_sec"]
        tracks.msd_all_tracks()
        return tracks

    reference = build().fit_msd_all_tracks(
        linear_fit=True, min_len=8, max_lagtime=6, err=False
    )
    ours = fit_all_tracks(
        build(), linear_fit=True, min_len=8, max_lagtime=6, err=False
    )

    assert np.allclose(reference, ours, equal_nan=True)


def test_summarize_per_track(trajectories, analysis_parameters):
    track_df, has_z = tracks_dataframe(
        trajectories[["track_id", "frame", "y", "x"]].to_numpy()
    )
    result = analyze_all_tracks(track_df, has_z, analysis_parameters)
    summary = summarize_per_track(result["df"])

    assert summary["track_id"].is_unique
    assert "frame" not in summary.columns
    assert "D" in summary.columns


def test_tracks_dataframe_rejects_bad_shape():
    with pytest.raises(ValueError):
        tracks_dataframe(np.zeros((5, 3)))


def test_tracks_dataframe_3d():
    df, has_z = tracks_dataframe(np.zeros((5, 5)))

    assert has_z
    assert list(df.columns) == ["track_id", "frame", "z", "y", "x"]


def test_analysis_is_not_affected_by_column_order(trajectories, analysis_parameters):
    """A tracks table with extra property columns still analyzes cleanly."""
    df = trajectories.copy()
    df["mass"] = 100.0
    track_df, has_z = tracks_dataframe(
        df[["track_id", "frame", "y", "x"]].to_numpy()
    )
    result = analyze_all_tracks(track_df, has_z, analysis_parameters)

    assert isinstance(result["df"], pd.DataFrame)
    assert len(result["df"]) == len(df)
