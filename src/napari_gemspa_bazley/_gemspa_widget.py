"""Base classes shared by the GEMspa step widgets.

Defines: GEMspaSignals, GEMspaWorker, GEMspaWidget, GEMspaLogWidget
"""

from __future__ import annotations

import warnings
from contextlib import contextmanager

import numpy as np
import pandas as pd
from qtpy.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from qtpy.QtWidgets import (
    QGridLayout,
    QLabel,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ._utils import show_error


@contextmanager
def quiet_trackpy():
    """Silence trackpy's progress logging and warnings for the current block.

    trackpy logs per-frame progress and raises warnings from worker threads.
    On macOS that output can stall the Qt event loop, so it is turned off while
    an analysis step runs and restored afterwards.
    """
    import trackpy as tp

    tp.quiet(True)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", module="trackpy")
        try:
            yield
        finally:
            tp.quiet(False)


class GEMspaSignals(QObject):
    """Signals emitted by a GEMspa worker thread."""

    finished = Signal()
    error = Signal(str)
    log = Signal(str)
    update_data = Signal(dict)


class GEMspaWorker(QRunnable):
    """Base class for the background workers.

    Input and output are passed as plain dictionaries so that nothing but data
    crosses the thread boundary.
    """

    def __init__(self, state=None):
        super().__init__()
        self.signals = GEMspaSignals()
        self.state = state

    @staticmethod
    def _make_trackpy_table(layer_type, data, props):
        """Rebuild a trackpy data frame from napari layer data and properties."""
        req_cols = ["mass", "size", "ecc", "signal", "raw_mass", "ep"]
        for col in req_cols:
            if col not in props:
                return None

        df = pd.DataFrame()
        if layer_type == "points":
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
            for col in props:
                df[col] = props[col]
        elif layer_type == "tracks":
            df["particle"] = data[:, 0]
            df["frame"] = data[:, 1]
            if data.shape[1] == 4:
                i = 2
            else:  # data.shape[1] >= 5
                df["z"] = data[:, 2]
                i = 3
            df["y"] = data[:, i]
            df["x"] = data[:, i + 1]
            for col in props:
                if col != "track_id":
                    df[col] = props[col]
        else:
            raise ValueError(f"Invalid layer type: {layer_type}")

        return df

    @Slot()
    def run(self):
        """Run the step. Subclasses implement ``_run``; errors are reported here."""
        try:
            self._run()
        except Exception as exc:  # surfaced in the log area instead of crashing napari
            self.signals.error.emit(f"{type(exc).__name__}: {exc}")
        finally:
            self.signals.finished.emit()

    def _run(self):
        """Do the work. Implemented by each subclass."""


class GEMspaWidget(QWidget):
    """Base class for the GEMspa step widgets.

    Subclasses fill ``_input_values`` (label -> QLineEdit) and ``_check_boxes``
    (label -> QCheckBox); the base class builds the form, validates the inputs
    and reads/writes the values for the parameter files.
    """

    name = "GEMspaWidget"

    def __init__(self, napari_viewer, title=None):
        super().__init__()

        self.viewer = napari_viewer
        self.title = title
        self.threadpool = QThreadPool()
        self.worker = None

        # popup windows for tables and plots
        self.properties_viewers = []
        self.plots_viewers = []

        self.display_table_view = False

        self._input_values = {}
        self._check_boxes = {}
        self._required_inputs = []

    # ---------------------------------------------------------------- ui ---
    def init_ui(self):
        layout = QVBoxLayout()

        grid_layout = QGridLayout()
        grid_layout.setContentsMargins(0, 0, 0, 0)
        i = 0

        if self.title is not None:
            grid_layout.addWidget(QLabel(self.title), i, 0)
            i += 1

        for key, widget in self._input_values.items():
            grid_layout.addWidget(QLabel(key), i, 0)
            grid_layout.addWidget(widget, i, 1)
            i += 1

        for check_box in self._check_boxes.values():
            grid_layout.addWidget(check_box, i, 0, 1, 2)
            i += 1

        layout.addLayout(grid_layout)
        layout.addStretch()
        self.setLayout(layout)

    def closeEvent(self, event):
        self._delete_viewers()
        event.accept()

    # -------------------------------------------------------- parameters ---
    def get_parameters(self) -> dict:
        """Current values of this step, keyed by the labels shown in the GUI."""
        params = {key: widget.text() for key, widget in self._input_values.items()}
        params.update(
            {key: box.isChecked() for key, box in self._check_boxes.items()}
        )
        return params

    def set_parameters(self, params: dict):
        """Apply values previously returned by :meth:`get_parameters`."""
        for key, value in params.items():
            if key in self._input_values:
                self._input_values[key].setText("" if value is None else str(value))
            elif key in self._check_boxes:
                self._check_boxes[key].setChecked(bool(value))

    def check_inputs(self):
        """Return True when every required field holds a number."""
        valid = True
        for key, widget in self._input_values.items():
            text = widget.text()
            if key in self._required_inputs or text:
                try:
                    float(text)
                except ValueError:
                    show_error(f"{key} input must be a number")
                    valid = False
        return valid

    # ------------------------------------------------------------- views ---
    def _delete_viewers(self):
        while self.plots_viewers:
            viewer = self.plots_viewers.pop()
            viewer.close()
            viewer.deleteLater()

        while self.properties_viewers:
            viewer = self.properties_viewers.pop()
            viewer.close()
            viewer.deleteLater()

    def _new_plots_viewer(self, title="Plot view", figsize=(8, 3), close_last=True):
        from ._gemspa_data_views import GEMspaPlottingWindow

        if close_last and self.plots_viewers:
            viewer = self.plots_viewers.pop()
            viewer.close()
            viewer.deleteLater()

        viewer = GEMspaPlottingWindow(self.viewer, figsize=figsize)
        viewer.setWindowTitle(title)
        self.plots_viewers.append(viewer)
        return viewer

    def _new_properties_viewer(self, title="Table view", close_last=True):
        from ._gemspa_data_views import GEMspaTableWindow

        if close_last and self.properties_viewers:
            viewer = self.properties_viewers.pop()
            viewer.close()
            viewer.deleteLater()

        viewer = GEMspaTableWindow(self.viewer)
        viewer.setWindowTitle(title)
        self.properties_viewers.append(viewer)
        return viewer

    # ------------------------------------------------------------ tasks ---
    def start_task(self, layer_names, log_widget):
        """Start the background worker. Implemented by each subclass."""

    def _start_worker(self, worker, log_widget):
        """Wire a worker's signals to the log area and run it on the thread pool."""
        self.worker = worker
        worker.signals.log.connect(log_widget.add_log)
        worker.signals.error.connect(log_widget.add_error)
        worker.signals.update_data.connect(self.update_data)
        self.threadpool.start(worker)

    def update_data(self, out_dict):
        """Put the worker's output into the viewer. Implemented by subclasses."""

    def _add_napari_layer(self, layer_type, df, **kwargs):
        """Add a points or tracks layer built from a trajectory data frame."""
        if layer_type == "points":
            data_cols = ["frame", "y", "x"]
            if "z" in df.columns:
                data_cols.insert(1, "z")
        elif layer_type == "tracks":
            data_cols = ["track_id", "frame", "y", "x"]
            if "z" in df.columns:
                data_cols.insert(2, "z")
        else:
            raise ValueError(
                f"Unrecognized layer type: {layer_type}. Expected points or tracks."
            )

        data = df[data_cols].to_numpy()

        # napari properties cannot hold NaN, so they are replaced with zeros
        props = {
            col: np.nan_to_num(df[col].to_numpy())
            for col in df.columns
            if col not in data_cols
        }

        add_layer = getattr(self.viewer, f"add_{layer_type}")
        return add_layer(data, properties=props, **kwargs)


class GEMspaLogWidget(QWidget):
    """Read-only text area showing progress messages from the analysis steps."""

    def __init__(self):
        super().__init__()

        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        self.log_area = QTextEdit()
        self.log_area.setReadOnly(True)
        self.log_area.setMinimumHeight(80)
        layout.addWidget(self.log_area)
        self.setLayout(layout)

    def add_log(self, value: str):
        self.log_area.append(str(value))

    def add_error(self, value: str):
        self.log_area.append(f"ERROR: {value}")

    def clear_log(self):
        self.log_area.clear()
