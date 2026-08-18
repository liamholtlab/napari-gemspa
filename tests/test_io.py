"""Reader, writer, parameter files and the small utility helpers."""

import numpy as np
import pandas as pd
import pytest

from napari_gemspa_bazley._parameters import ParameterManager
from napari_gemspa_bazley._reader import napari_get_reader
from napari_gemspa_bazley._utils import (
    convert_to_float,
    convert_to_int,
    filter_short_tracks,
    fix_frame_limits,
    remove_outside_mask,
)
from napari_gemspa_bazley._writer import write_points, write_tracks


# ------------------------------------------------------------------ utils ---
@pytest.mark.parametrize(
    "text,expected", [("", None), (None, None), ("1.5", 1.5), ("3", 3.0)]
)
def test_convert_to_float(text, expected):
    assert convert_to_float(text) == expected


@pytest.mark.parametrize(
    "text,expected", [("", None), (None, None), ("4", 4), ("4.0", 4)]
)
def test_convert_to_int(text, expected):
    assert convert_to_int(text) == expected


@pytest.mark.parametrize(
    "start,end,n,expected",
    [
        (None, None, 10, (0, 9)),
        (-5, 100, 10, (0, 9)),
        (3, 7, 10, (3, 7)),
        (3, 1, 10, (3, 9)),
        (20, 25, 10, (0, 9)),
    ],
)
def test_fix_frame_limits(start, end, n, expected):
    assert fix_frame_limits(start, end, n) == expected


def test_remove_outside_mask_2d():
    df = pd.DataFrame({"y": [1, 5, 1], "x": [1, 5, 8], "frame": [0, 0, 0]})
    mask = np.zeros((10, 10), dtype=int)
    mask[0:3, 0:3] = 1

    kept = remove_outside_mask(df, mask)

    assert len(kept) == 1
    assert kept.iloc[0]["x"] == 1


def test_remove_outside_mask_drops_whole_track():
    df = pd.DataFrame(
        {"track_id": [0, 0, 1, 1], "y": [1, 9, 1, 1], "x": [1, 9, 1, 2], "frame": 0}
    )
    mask = np.zeros((10, 10), dtype=int)
    mask[0:3, 0:3] = 1

    kept = remove_outside_mask(df, mask, id_column="track_id")

    # track 0 leaves the mask, so all of it goes
    assert set(kept["track_id"]) == {1}


def test_remove_outside_mask_out_of_bounds_counts_as_outside():
    df = pd.DataFrame({"y": [1, 500], "x": [1, 500], "frame": [0, 0]})
    mask = np.ones((10, 10), dtype=int)

    assert len(remove_outside_mask(df, mask)) == 1


def test_remove_outside_mask_rejects_4d():
    df = pd.DataFrame({"y": [1], "x": [1], "frame": [0]})
    with pytest.raises(ValueError):
        remove_outside_mask(df, np.ones((2, 2, 2, 2)))


def test_filter_short_tracks():
    df = pd.DataFrame({"particle": [0, 0, 0, 1, 1], "frame": [0, 1, 2, 0, 1]})

    assert set(filter_short_tracks(df, 3)["particle"]) == {0}
    assert len(filter_short_tracks(df, None)) == 5


# ----------------------------------------------------------------- reader ---
@pytest.mark.parametrize("suffix", [".csv", ".txt", ".tsv"])
def test_reader_accepts_tables(suffix):
    assert napari_get_reader(f"tracks{suffix}") is not None


def test_reader_accepts_nd2():
    assert napari_get_reader("movie.nd2") is not None


@pytest.mark.parametrize("path", ["movie.tif", "notes.pdf", []])
def test_reader_declines_other_files(path):
    assert napari_get_reader(path) is None


def test_reader_declines_mixed_list():
    assert napari_get_reader(["a.csv", "b.nd2"]) is None


def test_reader_round_trip(tmp_path):
    path = tmp_path / "tracks.csv"
    pd.DataFrame(
        {
            "track_id": [0, 0, 1, 1],
            "frame": [0, 1, 0, 1],
            "y": [1.0, 2.0, 3.0, 4.0],
            "x": [5.0, 6.0, 7.0, 8.0],
            "mass": [10.0, 11.0, 12.0, 13.0],
        }
    ).to_csv(path, index=False)

    (data, add_kwargs, layer_type), = napari_get_reader(str(path))(str(path))

    assert layer_type == "tracks"
    assert data.shape == (4, 4)
    assert "mass" in add_kwargs["properties"]


def test_reader_detects_points(tmp_path):
    path = tmp_path / "points.csv"
    pd.DataFrame(
        {"frame": [0, 1], "y": [1.0, 2.0], "x": [3.0, 4.0], "mass": [5.0, 6.0]}
    ).to_csv(path, index=False)

    (_, add_kwargs, layer_type), = napari_get_reader(str(path))(str(path))

    assert layer_type == "points"
    assert add_kwargs["border_color"] == "red"


# ----------------------------------------------------------------- writer ---
def test_write_points(tmp_path):
    path = str(tmp_path / "points.csv")
    data = np.array([[0.0, 1.0, 2.0], [1.0, 3.0, 4.0]])

    assert write_points(path, data, {"properties": {"mass": [10.0, 20.0]}}) == [path]

    df = pd.read_csv(path)
    assert list(df.columns) == ["frame", "y", "x", "mass"]


def test_write_tracks_blanks_first_frame(tmp_path):
    """The first frame of a track has no displacement, so it must be blank."""
    path = str(tmp_path / "tracks.csv")
    data = np.array([[0.0, 0.0, 1.0, 1.0], [0.0, 1.0, 2.0, 2.0]])
    meta = {
        "properties": {
            "frame_start": [0.0, 0.0],
            "msd": [0.0, 0.5],
            "step_size": [0.0, 0.7],
            "radius_gyration": [0.0, 0.3],
        }
    }

    write_tracks(path, data, meta)

    df = pd.read_csv(path)
    assert df.loc[0, ["msd", "step_size", "radius_gyration"]].isna().all()
    assert df.loc[1, "msd"] == 0.5


def test_write_tracks_blanks_unfitted_rows(tmp_path):
    path = str(tmp_path / "tracks.csv")
    data = np.array([[0.0, 0.0, 1.0, 1.0], [1.0, 0.0, 2.0, 2.0]])
    meta = {
        "properties": {
            "MSD_fitted": [1.0, 0.0],
            "D": [1.5, 0.0],
            "E": [0.1, 0.0],
            "r_sq (lin)": [0.9, 0.0],
            "K": [1.0, 0.0],
            "a": [1.0, 0.0],
            "r_sq (log)": [0.9, 0.0],
        }
    }

    write_tracks(path, data, meta)

    df = pd.read_csv(path)
    assert df.loc[0, "D"] == 1.5
    assert pd.isna(df.loc[1, "D"])


def test_write_tracks_rejects_bad_shape(tmp_path):
    with pytest.raises(ValueError):
        write_tracks(str(tmp_path / "t.csv"), np.zeros((2, 3)), {"properties": {}})


def test_write_rejects_unknown_extension(tmp_path):
    with pytest.raises(ValueError):
        write_points(str(tmp_path / "p.xlsx"), np.zeros((2, 3)), {"properties": {}})


# ------------------------------------------------------------- parameters ---
class FakeStep:
    def __init__(self, params):
        self.params = dict(params)

    def get_parameters(self):
        return dict(self.params)

    def set_parameters(self, params):
        self.params.update(params)


@pytest.mark.parametrize("suffix", [".json", ".yaml"])
def test_parameters_round_trip(tmp_path, suffix):
    widgets = {
        "locate": FakeStep({"Diameter": "11", "Invert": False}),
        "link": FakeStep({"Link range": "5"}),
    }
    path = tmp_path / f"params{suffix}"

    manager = ParameterManager()
    manager.collect(widgets)
    manager.save(path)

    widgets["locate"].params["Diameter"] = "99"
    reloaded = ParameterManager()
    reloaded.load(path)
    reloaded.apply(widgets)

    assert widgets["locate"].params["Diameter"] == "11"
    assert widgets["link"].params["Link range"] == "5"


def test_parameters_reject_non_mapping(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("[1, 2, 3]")

    with pytest.raises(ValueError):
        ParameterManager().load(path)


def test_parameters_ignore_unknown_sections(tmp_path):
    path = tmp_path / "params.json"
    path.write_text('{"locate": {"Diameter": "7"}, "removed_step": {"a": 1}}')

    widgets = {"locate": FakeStep({"Diameter": "11"})}
    manager = ParameterManager()
    manager.load(path)
    manager.apply(widgets)

    assert widgets["locate"].params["Diameter"] == "7"
