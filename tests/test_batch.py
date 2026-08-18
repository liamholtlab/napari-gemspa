"""Batch processing over a folder of movies."""

import pandas as pd
import pytest
import tifffile

from napari_gemspa_bazley._batch_processor import (
    BatchProcessorWorker,
    find_movie_files,
    process_movie,
)


@pytest.fixture
def movie_folder(tmp_path, synthetic_movie):
    (tmp_path / "condition_a").mkdir()
    tifffile.imwrite(tmp_path / "movie1.tif", synthetic_movie)
    tifffile.imwrite(tmp_path / "condition_a" / "movie2.tif", synthetic_movie)
    (tmp_path / "notes.txt").write_text("not a movie")
    return tmp_path


@pytest.fixture
def batch_parameters(
    movie_folder, locate_parameters, link_parameters, filter_parameters,
    analysis_parameters,
):
    return {
        "input_folder": str(movie_folder),
        "save_points": True,
        "locate": locate_parameters,
        "link": link_parameters,
        "filter": filter_parameters,
        "analyze": analysis_parameters,
    }


def test_find_movie_files(movie_folder):
    files = find_movie_files(movie_folder)

    assert [f.name for f in files] == ["movie2.tif", "movie1.tif"]


def test_find_movie_files_without_subfolders(movie_folder):
    files = find_movie_files(movie_folder, recursive=False)

    assert [f.name for f in files] == ["movie1.tif"]


def test_process_movie(movie_folder, batch_parameters):
    results = process_movie(movie_folder / "movie1.tif", batch_parameters)

    assert set(results) == {"points", "tracks", "msd_results", "ensemble_fit"}
    assert len(results["points"]) > 0
    assert list(results["tracks"].columns)[:4] == ["track_id", "frame", "y", "x"]
    assert results["msd_results"]["track_id"].is_unique


def test_process_movie_without_analysis(movie_folder, batch_parameters):
    batch_parameters["analyze"] = None
    results = process_movie(movie_folder / "movie1.tif", batch_parameters)

    assert set(results) == {"points", "tracks"}


def test_batch_worker_writes_one_set_of_files_per_movie(
    movie_folder, tmp_path, batch_parameters
):
    output = tmp_path / "results"
    logs, errors = [], []

    worker = BatchProcessorWorker(
        find_movie_files(movie_folder), output, batch_parameters
    )
    worker.log.connect(logs.append)
    worker.error.connect(errors.append)
    worker.run()

    assert not errors
    written = sorted(p.name for p in output.glob("*.csv"))
    assert "movie1_tracks.csv" in written
    # a movie in a subfolder keeps the folder name so results cannot collide
    assert "condition_a_movie2_tracks.csv" in written
    assert len(written) == 8
    assert any("complete" in message for message in logs)


def test_batch_worker_can_skip_points(movie_folder, tmp_path, batch_parameters):
    batch_parameters["save_points"] = False
    output = tmp_path / "results"

    worker = BatchProcessorWorker(
        find_movie_files(movie_folder), output, batch_parameters
    )
    worker.run()

    assert not list(output.glob("*_points.csv"))
    assert list(output.glob("*_tracks.csv"))


def test_batch_worker_reports_errors_and_keeps_going(
    movie_folder, tmp_path, batch_parameters
):
    broken = movie_folder / "broken.tif"
    broken.write_bytes(b"not a tiff")
    output = tmp_path / "results"
    errors = []

    worker = BatchProcessorWorker(
        find_movie_files(movie_folder), output, batch_parameters
    )
    worker.error.connect(errors.append)
    worker.run()

    assert any("broken.tif" in message for message in errors)
    # the good movies were still processed
    assert (output / "movie1_tracks.csv").exists()


def test_batch_worker_cancel(movie_folder, tmp_path, batch_parameters):
    logs = []
    worker = BatchProcessorWorker(
        find_movie_files(movie_folder), tmp_path / "results", batch_parameters
    )
    worker.log.connect(logs.append)
    worker.cancel()
    worker.run()

    assert any("cancelled" in message.lower() for message in logs)


def test_batch_results_are_readable_as_csv(movie_folder, tmp_path, batch_parameters):
    output = tmp_path / "results"
    worker = BatchProcessorWorker(
        find_movie_files(movie_folder), output, batch_parameters
    )
    worker.run()

    tracks = pd.read_csv(output / "movie1_tracks.csv")
    assert {"track_id", "frame", "y", "x"}.issubset(tracks.columns)
