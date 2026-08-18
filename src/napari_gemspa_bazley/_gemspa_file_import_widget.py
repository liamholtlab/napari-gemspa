"""File import step.

Defines: GEMspaFileImport, GEMspaFileImportWidget, read_image_file
"""

from __future__ import annotations

import os

import numpy as np
import pandas as pd
from qtpy.QtWidgets import (
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QLabel,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ._utils import show_error

IMAGE_EXTENSIONS = (".tif", ".tiff", ".nd2", ".lsm", ".stk", ".ome.tif", ".ome.tiff")


def read_image_file(path):
    """Read a movie or image stack into a numpy array.

    ND2 files go through the ``nd2`` package; everything else is handed to
    ``tifffile`` and then to ``scikit-image`` as a fallback.
    """
    lower = str(path).lower()
    if lower.endswith(".nd2"):
        import nd2

        with nd2.ND2File(path) as reader:
            return reader.asarray()

    if lower.endswith((".tif", ".tiff", ".lsm", ".stk")):
        import tifffile

        return tifffile.imread(path)

    from skimage import io

    return io.imread(path)


class GEMspaFileImport:
    """Read a delimited trajectory or feature file into napari layer data."""

    def __init__(self, path, data_format):
        from gemspa_spt import ParticleTracks

        if data_format not in ParticleTracks.file_columns:
            raise ValueError(
                f"Unexpected file format: {data_format} when importing file."
            )

        self.file_path = path
        self.file_format = data_format
        self.columns_for_format = ParticleTracks.file_columns[data_format]

        file_ext = os.path.splitext(self.file_path)[1].lower()
        if file_ext == ".csv":
            self.file_sep = ","
        elif file_ext in (".txt", ".tsv"):
            self.file_sep = "\t"
        else:
            print(
                f"Unknown extension found for '{self.file_path}'. "
                "Attempting to open as a tab-delimited text file."
            )
            self.file_sep = "\t"

        self.file_df = pd.read_csv(
            self.file_path,
            sep=self.file_sep,
            header=0,
            skiprows=ParticleTracks.skip_rows[data_format],
        )

    def find_col(self, target_string):
        """Find a column by name, ignoring case."""
        lower_target = target_string.lower()
        for col in self.file_df.columns:
            if col.lower() == lower_target:
                return col
        return None

    def get_layer_data(self):
        """Return a napari layer data tuple: ``(data, add_kwargs, layer_type)``."""
        all_cols = self.columns_for_format
        orig_cols = []

        # x and y are required
        for index in (4, 3):
            col = self.find_col(all_cols[index])
            if col is None:
                raise ValueError(
                    f"Error in importing file: required column "
                    f"{all_cols[index]} is missing."
                )
            orig_cols.insert(0, col)

        # z is optional
        col = self.find_col(all_cols[2])
        if col:
            orig_cols.insert(0, col)

        # frame is optional
        frame_col = self.find_col(all_cols[1])
        if frame_col:
            orig_cols.insert(0, frame_col)

        # a track id column means the file holds tracks rather than points
        track_id_col = self.find_col(all_cols[0])
        if track_id_col:
            if frame_col is None:
                raise ValueError(
                    "Error in importing file data: data appears to be a tracks "
                    "layer but the frame column is missing."
                )
            orig_cols.insert(0, track_id_col)
            layer_type = "tracks"
        else:
            layer_type = "points"

        data = self.file_df[orig_cols].to_numpy()

        # napari properties cannot hold NaN, so they are replaced with zeros
        props = {
            col: np.nan_to_num(self.file_df[col].to_numpy())
            for col in self.file_df.columns
            if col not in orig_cols
        }

        add_kwargs = {
            "properties": props,
            "name": os.path.split(self.file_path)[1],
        }
        if layer_type == "points":
            add_kwargs["face_color"] = "transparent"
            add_kwargs["border_color"] = "red"
        else:
            add_kwargs["blending"] = "translucent"
            add_kwargs["tail_length"] = int(data[:, 1].max())

        return data, add_kwargs, layer_type


class GEMspaFileImportWidget(QWidget):
    """Widget for the Import step."""

    name = "GEMspaFileImportWidget"

    def __init__(self, napari_viewer):
        super().__init__()

        self.viewer = napari_viewer

        self._track_file_format_rbs = [
            QRadioButton("GEMspa", self),
            QRadioButton("Mosaic", self),
            QRadioButton("Trackmate", self),
            QRadioButton("Trackpy", self),
        ]

        self._open_tracks_file_btn = QPushButton("Open file...", self)
        self._open_image_file_btn = QPushButton("Open file...", self)
        self._open_labels_file_btn = QPushButton("Open file...", self)
        self._new_labels_layer_btn = QPushButton("Add layer", self)

        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()

        group = QGroupBox("Add image layer")
        group_layout = QVBoxLayout()
        group_layout.addWidget(
            QLabel("Open image file (nd2/tif time-lapse movie):")
        )
        group_layout.addWidget(self._open_image_file_btn)
        group.setLayout(group_layout)
        layout.addWidget(group)

        group = QGroupBox("Add labels layer")
        group_layout = QGridLayout()
        group_layout.addWidget(
            QLabel("Create blank 2D labels layer for selected image:"), 0, 0
        )
        group_layout.addWidget(self._new_labels_layer_btn, 0, 1)
        group_layout.addWidget(QLabel("Open labels file:"), 1, 0)
        group_layout.addWidget(self._open_labels_file_btn, 1, 1)
        group.setLayout(group_layout)
        layout.addWidget(group)

        group = QGroupBox("Add points or tracks layer")
        group_layout = QVBoxLayout()
        group_layout.addWidget(QLabel("File format:"))
        for rb in self._track_file_format_rbs:
            group_layout.addWidget(rb)
        group_layout.addWidget(self._open_tracks_file_btn)
        group.setLayout(group_layout)
        layout.addWidget(group)

        layout.addStretch()

        self._track_file_format_rbs[0].setChecked(True)
        self._open_tracks_file_btn.clicked.connect(self._load_tracks_file)
        self._open_image_file_btn.clicked.connect(self._load_image_file)
        self._open_labels_file_btn.clicked.connect(self._load_labels_file)
        self._new_labels_layer_btn.clicked.connect(self._new_labels_layer)

        self.setLayout(layout)

    def _new_labels_layer(self):
        """Add an empty 2D labels layer matching the selected image layer."""
        import napari

        for layer in self.viewer.layers.selection:
            if isinstance(layer, napari.layers.Image):
                dims = layer.data.shape[-2:]
                self.viewer.add_labels(np.zeros(dims, dtype="int64"))
                return

        show_error("Cannot create labels layer: no selected image layer found.")

    def _load_image_file(self):
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Open time-lapse movie",
            "",
            "Time-lapse movies (*.tif *.tiff *.nd2 *.lsm *.stk);;All files (*)",
        )
        if not filename:
            return
        try:
            images = read_image_file(filename)
        except Exception as exc:
            show_error(f"Could not open {os.path.basename(filename)}: {exc}")
            return
        self.viewer.add_image(images, name=os.path.split(filename)[1])

    def _load_labels_file(self):
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Open labelled image",
            "",
            "Images with integer labels "
            "(*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.jp2);;All files (*)",
        )
        if not filename:
            return
        try:
            from skimage import io

            labeled_image = io.imread(filename)
        except Exception as exc:
            show_error(f"Could not open {os.path.basename(filename)}: {exc}")
            return
        self.viewer.add_labels(labeled_image, name=os.path.split(filename)[1])

    def _load_tracks_file(self):
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Open trajectory file",
            "",
            "Tab or comma delimited text files (*.txt *.tsv *.csv);;All files (*)",
        )
        if not filename:
            return

        data_format = "gemspa"
        for rb in self._track_file_format_rbs:
            if rb.isChecked():
                data_format = rb.text().lower()
                break

        try:
            data, add_kwargs, layer_type = GEMspaFileImport(
                filename, data_format
            ).get_layer_data()
        except Exception as exc:
            show_error(f"Could not open {os.path.basename(filename)}: {exc}")
            return

        if layer_type == "points":
            self.viewer.add_points(data, **add_kwargs)
        else:
            self.viewer.add_tracks(data, **add_kwargs)
