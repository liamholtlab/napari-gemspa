"""Batch processing of a folder of movies.

The same trackpy and gemspa-spt code that runs behind the GUI steps is applied
to every movie in a folder, so a set of parameters tuned on one movie gives the
same result on the rest of the experiment.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

import pandas as pd
from qtpy.QtCore import QObject, Signal

from ._analysis import summarize_per_track, tracks_dataframe
from ._gemspa_filter_links_widget import filter_tracks
from ._gemspa_link_widget import link_features
from ._gemspa_locate_widget import locate_features

MOVIE_EXTENSIONS = (".tif", ".tiff", ".nd2", ".lsm", ".stk")

TRACK_COLUMN_ORDER = ["track_id", "frame", "z", "y", "x"]


def find_movie_files(folder, recursive: bool = True) -> list[Path]:
    """List the movie files in ``folder``, sorted by path."""
    folder = Path(folder)
    pattern = "**/*" if recursive else "*"
    files = [
        path
        for path in folder.glob(pattern)
        if path.is_file() and path.suffix.lower() in MOVIE_EXTENSIONS
    ]
    return sorted(files)


def _output_stem(movie_path: Path, input_folder: Path) -> str:
    """Name results after the movie, keeping subfolder names to avoid clashes."""
    try:
        relative = movie_path.relative_to(input_folder)
    except ValueError:
        relative = Path(movie_path.name)
    return "_".join(relative.with_suffix("").parts)


def _ordered_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Put the track/position columns first so the file reads back into napari."""
    leading = [c for c in TRACK_COLUMN_ORDER if c in df.columns]
    trailing = [c for c in df.columns if c not in leading]
    return df[leading + trailing]


def process_movie(movie_path, parameters: dict, log=None) -> dict[str, pd.DataFrame]:
    """Run one movie through locate, link, filter and optionally the MSD fit.

    Returns the tables produced, keyed by output name.
    """
    from ._gemspa_file_import_widget import read_image_file

    if log is not None:
        log(f"Loading {os.path.basename(str(movie_path))}...")
    image = read_image_file(movie_path)

    points = locate_features(image, parameters["locate"], log=log)
    results = {"points": points}
    if len(points) == 0:
        if log is not None:
            log("No particles were located.")
        results["tracks"] = pd.DataFrame()
        return results

    tracks = link_features(points, parameters["link"], log=log)
    tracks = filter_tracks(
        tracks, parameters["filter"], log=log, id_column="track_id"
    )
    results["tracks"] = _ordered_columns(tracks.reset_index(drop=True))

    analyze_params = parameters.get("analyze")
    if analyze_params and len(tracks) > 0:
        from ._analysis import analyze_all_tracks

        track_columns = ["track_id", "frame", "y", "x"]
        if "z" in tracks.columns:
            track_columns.insert(2, "z")
        track_data, has_z = tracks_dataframe(
            tracks[track_columns].to_numpy()
        )
        analysis = analyze_all_tracks(track_data, has_z, analyze_params, log=log)
        results["msd_results"] = summarize_per_track(analysis["df"])
        results["ensemble_fit"] = analysis["summary_data"]["ens_fit_results"]

    return results


class BatchProcessorWorker(QObject):
    """Runs :func:`process_movie` over a list of files on a background thread."""

    finished = Signal()
    progress = Signal(int, str)  # percent complete, current file name
    log = Signal(str)
    error = Signal(str)
    file_complete = Signal(str)

    def __init__(self, movie_files: Sequence, output_folder, parameters: dict):
        super().__init__()
        self.movie_files = [Path(p) for p in movie_files]
        self.input_folder = Path(parameters.get("input_folder", ""))
        self.output_folder = Path(output_folder)
        self.parameters = parameters
        self.cancel_requested = False

    def cancel(self):
        """Ask the worker to stop after the current file."""
        self.cancel_requested = True

    def run(self):
        try:
            self.output_folder.mkdir(parents=True, exist_ok=True)
            total = len(self.movie_files)
            self.log.emit(f"Found {total} movie file(s) to process")

            for index, movie_path in enumerate(self.movie_files):
                if self.cancel_requested:
                    self.log.emit("Batch processing cancelled.")
                    break

                name = movie_path.name
                self.progress.emit(int(index / total * 100), name)
                self.log.emit(f"Processing {name}...")

                try:
                    results = process_movie(
                        movie_path, self.parameters, log=self.log.emit
                    )
                    self._save(results, movie_path)
                    self.file_complete.emit(str(movie_path))
                    self.log.emit(f"Completed {name}")
                except Exception as exc:
                    self.error.emit(f"{name}: {type(exc).__name__}: {exc}")

            if not self.cancel_requested:
                self.progress.emit(100, "")
                self.log.emit(
                    f"Batch processing complete. Results saved to "
                    f"{self.output_folder}"
                )
        except Exception as exc:
            self.error.emit(f"Batch processing failed: {type(exc).__name__}: {exc}")
        finally:
            self.finished.emit()

    def _save(self, results: dict[str, pd.DataFrame], movie_path: Path):
        stem = _output_stem(movie_path, self.input_folder)
        save_points = self.parameters.get("save_points", True)

        for key, table in results.items():
            if key == "points" and not save_points:
                continue
            path = self.output_folder / f"{stem}_{key}.csv"
            table.to_csv(path, index=False)
