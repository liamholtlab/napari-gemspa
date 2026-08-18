"""Batch processing step.

Defines: GEMspaBatchWidget
"""

from __future__ import annotations

from pathlib import Path

from qtpy.QtCore import QThread
from qtpy.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ._batch_processor import BatchProcessorWorker, find_movie_files
from ._parameters import ParameterManager
from ._utils import show_error


class GEMspaBatchWidget(QWidget):
    """Applies the settings from the other tabs to a whole folder of movies.

    There are no duplicate parameter fields here: the values come straight from
    the Locate, Link, Filter and Analyze tabs, so whatever was tuned on a single
    movie is exactly what the batch run uses.
    """

    name = "GEMspaBatchWidget"

    def __init__(self, napari_viewer, step_widgets: dict):
        super().__init__()

        self.viewer = napari_viewer
        self.step_widgets = step_widgets
        self.param_manager = ParameterManager()

        self.worker = None
        self.worker_thread = None
        self.log_widget = None

        self._input_folder = QLineEdit()
        self._output_folder = QLineEdit()
        self._recursive = QCheckBox("Include subfolders")
        self._recursive.setChecked(True)
        self._save_points = QCheckBox("Save detected particles as well as tracks")
        self._save_points.setChecked(True)
        self._run_analysis = QCheckBox(
            "Run MSD analysis using the settings in the Analyze tab"
        )
        self._run_analysis.setChecked(True)

        self._run_btn = QPushButton("Run batch processing")
        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setEnabled(False)
        self._progress = QProgressBar()
        self._progress.setVisible(False)

        self._save_params_btn = QPushButton("Save parameters...")
        self._load_params_btn = QPushButton("Load parameters...")

        self.init_ui()

    # ------------------------------------------------------------------ ui ---
    def init_ui(self):
        layout = QVBoxLayout()

        info = QLabel(
            "Every movie in the input folder is processed with the settings "
            "from the Locate, Link, Filter and Analyze tabs. Results are "
            "written as CSV files named after each movie."
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        folders = QGroupBox("Folders")
        folders_layout = QVBoxLayout()
        folders_layout.addLayout(
            self._folder_row("Input folder (movies):", self._input_folder, False)
        )
        folders_layout.addLayout(
            self._folder_row("Output folder:", self._output_folder, True)
        )
        folders_layout.addWidget(self._recursive)
        folders.setLayout(folders_layout)
        layout.addWidget(folders)

        options = QGroupBox("Options")
        options_layout = QVBoxLayout()
        options_layout.addWidget(self._save_points)
        options_layout.addWidget(self._run_analysis)
        options.setLayout(options_layout)
        layout.addWidget(options)

        params = QGroupBox("Parameter files")
        params_layout = QHBoxLayout()
        params_layout.addWidget(self._save_params_btn)
        params_layout.addWidget(self._load_params_btn)
        params.setLayout(params_layout)
        layout.addWidget(params)

        run_layout = QHBoxLayout()
        run_layout.addWidget(self._run_btn)
        run_layout.addWidget(self._cancel_btn)
        layout.addLayout(run_layout)
        layout.addWidget(self._progress)

        layout.addStretch()
        self.setLayout(layout)

        self._run_btn.clicked.connect(self.run_batch)
        self._cancel_btn.clicked.connect(self._cancel)
        self._save_params_btn.clicked.connect(self._save_parameters)
        self._load_params_btn.clicked.connect(self._load_parameters)

    def _folder_row(self, label, line_edit, is_output):
        row = QHBoxLayout()
        row.addWidget(QLabel(label))
        row.addWidget(line_edit)
        browse = QPushButton("Browse...")
        title = "Select output folder" if is_output else "Select input folder"
        browse.clicked.connect(
            lambda: self._browse(line_edit, title)
        )
        row.addWidget(browse)
        return row

    def _browse(self, line_edit, title):
        folder = QFileDialog.getExistingDirectory(self, title)
        if folder:
            line_edit.setText(folder)

    # ------------------------------------------------------- parameter i/o ---
    def _save_parameters(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save GEMspa parameters",
            ParameterManager.DEFAULT_FILENAME,
            "JSON (*.json);;YAML (*.yaml *.yml);;All files (*)",
        )
        if not path:
            return
        try:
            self.param_manager.collect(self.step_widgets)
            self.param_manager.save(path)
        except Exception as exc:
            show_error(f"Could not save parameters: {exc}")
            return
        self._log(f"Parameters saved to {path}")

    def _load_parameters(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Load GEMspa parameters",
            "",
            "JSON (*.json);;YAML (*.yaml *.yml);;All files (*)",
        )
        if not path:
            return
        try:
            self.param_manager.load(path)
            self.param_manager.apply(self.step_widgets)
        except Exception as exc:
            show_error(f"Could not load parameters: {exc}")
            return
        self._log(f"Parameters loaded from {path}")

    # -------------------------------------------------------------- run ---
    def batch_parameters(self) -> dict:
        """Collect the settings from the other tabs into one dictionary."""
        params = {
            "locate": self.step_widgets["locate"].tracking_parameters(),
            "link": self.step_widgets["link"].tracking_parameters(),
            "filter": self.step_widgets["filter"].tracking_parameters(),
            "save_points": self._save_points.isChecked(),
        }
        # a batch run always processes the whole movie
        params["locate"]["current_frame"] = False

        if self._run_analysis.isChecked():
            analyze = self.step_widgets["analyze"].analysis_parameters()
            analyze["batch"] = True
            params["analyze"] = analyze
        return params

    def run_batch(self):
        if self.worker_thread is not None:
            show_error("A batch run is already in progress.")
            return

        input_folder = self._input_folder.text().strip()
        output_folder = self._output_folder.text().strip()

        if not input_folder or not Path(input_folder).is_dir():
            show_error("Please choose a valid input folder containing movies.")
            return
        if not output_folder:
            show_error("Please choose an output folder.")
            return

        for key in ("locate", "link", "analyze"):
            widget = self.step_widgets[key]
            if key == "analyze" and not self._run_analysis.isChecked():
                continue
            if not widget.check_inputs():
                return

        movie_files = find_movie_files(input_folder, self._recursive.isChecked())
        if not movie_files:
            show_error(f"No movie files were found in {input_folder}.")
            return

        parameters = self.batch_parameters()
        parameters["input_folder"] = input_folder

        self._progress.setVisible(True)
        self._progress.setValue(0)
        self._run_btn.setEnabled(False)
        self._cancel_btn.setEnabled(True)

        self.worker_thread = QThread()
        self.worker = BatchProcessorWorker(movie_files, output_folder, parameters)
        self.worker.moveToThread(self.worker_thread)

        self.worker_thread.started.connect(self.worker.run)
        self.worker.log.connect(self._log)
        self.worker.error.connect(self._log_error)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished.connect(self.worker_thread.quit)
        self.worker_thread.finished.connect(self._on_finished)

        self.worker_thread.start()

    def _cancel(self):
        if self.worker is not None:
            self.worker.cancel()
            self._log("Cancelling after the current movie...")

    def _on_progress(self, percent, filename):
        self._progress.setValue(percent)
        self._progress.setFormat(f"{percent}% - {filename}" if filename else "%p%")

    def _on_finished(self):
        self._progress.setVisible(False)
        self._run_btn.setEnabled(True)
        self._cancel_btn.setEnabled(False)
        if self.worker is not None:
            self.worker.deleteLater()
        self.worker_thread.deleteLater()
        self.worker = None
        self.worker_thread = None

    # ------------------------------------------------------------- logging ---
    def _log(self, message):
        if self.log_widget is not None:
            self.log_widget.add_log(message)
        else:
            print(message)

    def _log_error(self, message):
        if self.log_widget is not None:
            self.log_widget.add_error(message)
        else:
            print(f"ERROR: {message}")
