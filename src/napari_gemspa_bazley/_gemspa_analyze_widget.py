"""MSD and diffusion analysis step.

Defines: GEMspaAnalyzeWidget, GEMspaAnalyzeWorker
"""

from __future__ import annotations

from qtpy.QtWidgets import QCheckBox, QGridLayout, QLabel, QLineEdit, QVBoxLayout

from ._analysis import (
    analyze_all_tracks,
    analyze_single_track,
    summarize_per_track,
    tracks_dataframe,
)
from ._gemspa_widget import GEMspaWidget, GEMspaWorker
from ._utils import convert_to_float, convert_to_int, remove_outside_mask, show_error

# checkbox label -> column of the results table used to colour the tracks
COLOR_BY_COLUMNS = {
    "Track id": "track_id",
    "Diffusion coefficient (D)": "D",
    "Anomalous exponent (alpha)": "a",
    "Step size (microns)": "step_size",
    "Goodness-of-fit for D (R-sq)": "r_sq (lin)",
    "Track length (frames)": "track_length",
    "Time (from movie start)": "frame",
    "Time (from track start)": "t",
}


class GEMspaAnalyzeWorker(GEMspaWorker):
    """Background worker for the Analyze step."""

    def _run(self):
        state = self.state
        input_params = state["inputs"]
        parameters = state["parameters"]

        track_data_df, has_z = tracks_dataframe(input_params["tracks_layer_data"])

        # a labels layer keeps only the tracks that stay inside the mask;
        # it is ignored when a single track is analyzed
        if parameters["batch"] and "labels_layer_data" in input_params:
            track_data_df = remove_outside_mask(
                track_data_df,
                input_params["labels_layer_data"],
                id_column="track_id",
            )
            self.signals.log.emit(
                f"Removed particles outside of mask region, number of tracks: "
                f"{track_data_df['track_id'].nunique()}"
            )

        if parameters["batch"]:
            out_data = analyze_all_tracks(
                track_data_df, has_z, parameters, log=self.signals.log.emit
            )
            out_data.update(
                {
                    "batch": True,
                    "tracks_layer_scale": input_params["tracks_layer_scale"],
                    "image_layer_shape": input_params["image_layer_shape"],
                    "color_by": state["color_by"],
                    "color_by_min_max": state["color_by_min_max"],
                }
            )
        else:
            out_data = analyze_single_track(
                track_data_df,
                has_z,
                parameters,
                parameters["track_id"],
                log=self.signals.log.emit,
            )
            if out_data is None:
                self.signals.update_data.emit({})
                return
            out_data["batch"] = False

        self.signals.update_data.emit(out_data)


class GEMspaAnalyzeWidget(GEMspaWidget):
    """Widget for the Analyze step."""

    name = "GEMspaAnalyzeWidget"

    def __init__(self, napari_viewer, title="Analyze tracks with GEMspa:"):
        super().__init__(napari_viewer, title)

        self._input_values = {
            "Track id": QLineEdit(""),
            "Microns per px": QLineEdit("0.134"),
            "Time lag (sec)": QLineEdit("0.010"),
            "Min track len for fit (frames)": QLineEdit("11"),
            "Max time lag for fit (frames)": QLineEdit("10"),
        }
        self._required_inputs = [
            "Microns per px",
            "Time lag (sec)",
            "Min track len for fit (frames)",
            "Max time lag for fit (frames)",
        ]

        self._check_boxes = {
            "Process all tracks": QCheckBox("Process all tracks"),
            "Fit with error term": QCheckBox("Fit with error term"),
        }
        self._check_boxes["Process all tracks"].setChecked(True)

        self._color_by_checks = {
            label: QCheckBox(label) for label in COLOR_BY_COLUMNS
        }
        self._color_by_checks["Track id"].setChecked(True)
        self._color_by_checks["Diffusion coefficient (D)"].setChecked(True)
        self._check_boxes.update(self._color_by_checks)

        self._color_range_inputs = {
            "D": (QLineEdit("0"), QLineEdit("2")),
            "a": (QLineEdit("0"), QLineEdit("2")),
        }

        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        row = 0

        if self.title is not None:
            grid.addWidget(QLabel(self.title), row, 0)
            row += 1

        grid.addWidget(self._check_boxes["Process all tracks"], row, 0, 1, 2)
        row += 1

        for key, widget in self._input_values.items():
            grid.addWidget(QLabel(key), row, 0)
            widget.setFixedWidth(60)
            grid.addWidget(widget, row, 1)
            row += 1

        grid.addWidget(self._check_boxes["Fit with error term"], row, 0, 1, 2)
        row += 1

        grid.addWidget(QLabel("Show plot of tracks colored by:"), row, 0)
        row += 1

        range_for_label = {
            "Diffusion coefficient (D)": "D",
            "Anomalous exponent (alpha)": "a",
        }
        for label, check_box in self._color_by_checks.items():
            grid.addWidget(check_box, row, 0, 1, 2)
            key = range_for_label.get(label)
            if key is not None:
                low, high = self._color_range_inputs[key]
                low.setFixedWidth(50)
                high.setFixedWidth(50)
                grid.addWidget(QLabel("Min"), row, 1)
                grid.addWidget(low, row, 2)
                grid.addWidget(QLabel("Max"), row, 3)
                grid.addWidget(high, row, 4)
            row += 1

        layout.addLayout(grid)
        layout.addStretch()
        self.setLayout(layout)

    # -------------------------------------------------------- parameters ---
    def get_parameters(self) -> dict:
        params = super().get_parameters()
        for key, (low, high) in self._color_range_inputs.items():
            params[f"Color range {key} min"] = low.text()
            params[f"Color range {key} max"] = high.text()
        return params

    def set_parameters(self, params: dict):
        super().set_parameters(params)
        for key, (low, high) in self._color_range_inputs.items():
            if f"Color range {key} min" in params:
                low.setText(str(params[f"Color range {key} min"]))
            if f"Color range {key} max" in params:
                high.setText(str(params[f"Color range {key} max"]))

    def check_inputs(self):
        keys = list(self._input_values)
        required = list(self._required_inputs)
        if self._check_boxes["Process all tracks"].isChecked():
            keys.remove("Track id")
        else:
            required.append("Track id")

        valid = True
        for key in keys:
            text = self._input_values[key].text()
            if key in required or text:
                try:
                    float(text)
                except ValueError:
                    show_error(f"{key} input must be a number")
                    valid = False

        for low, high in self._color_range_inputs.values():
            for widget in (low, high):
                if widget.text():
                    try:
                        float(widget.text())
                    except ValueError:
                        show_error("Min/Max for color by must be a number")
                        valid = False

        return valid

    def analysis_parameters(self) -> dict:
        """Analysis settings, ready to pass to the functions in ``_analysis``."""
        text = {key: widget.text() for key, widget in self._input_values.items()}
        batch = self._check_boxes["Process all tracks"].isChecked()
        return {
            "track_id": None if batch else convert_to_int(text["Track id"]),
            "microns_per_pixel": convert_to_float(text["Microns per px"]),
            "time_lag_sec": convert_to_float(text["Time lag (sec)"]),
            "min_len_fit": convert_to_int(text["Min track len for fit (frames)"]),
            "max_lagtime_fit": convert_to_int(text["Max time lag for fit (frames)"]),
            "batch": batch,
            "error_term_fit": self._check_boxes["Fit with error term"].isChecked(),
        }

    def state(self, layer_names) -> dict:
        tracks_layer = self.viewer.layers[layer_names["tracks"]]
        image_layer = self.viewer.layers[layer_names["image"]]
        inputs_dict = {
            "tracks_layer_name": layer_names["tracks"],
            "image_layer_name": layer_names["image"],
            "tracks_layer_scale": tracks_layer.scale,
            "image_layer_shape": image_layer.data.shape,
            "tracks_layer_data": tracks_layer.data,
            "tracks_layer_props": tracks_layer.properties,
        }
        if "labels" in layer_names:
            inputs_dict["labels_layer_name"] = layer_names["labels"]
            inputs_dict["labels_layer_data"] = self.viewer.layers[
                layer_names["labels"]
            ].data

        return {
            "name": self.name,
            "inputs": inputs_dict,
            "parameters": self.analysis_parameters(),
            "color_by": {
                label: box.isChecked()
                for label, box in self._color_by_checks.items()
            },
            "color_by_min_max": {
                key: [convert_to_float(low.text()), convert_to_float(high.text())]
                for key, (low, high) in self._color_range_inputs.items()
            },
        }

    def start_task(self, layer_names, log_widget):
        self._start_worker(GEMspaAnalyzeWorker(self.state(layer_names)), log_widget)

    # ------------------------------------------------------------ output ---
    def update_data(self, out_dict):
        if "df" not in out_dict:
            return

        df = out_dict["df"]
        title = "Analyzed track"

        if out_dict["batch"]:
            layer = self._add_napari_layer(
                "tracks",
                df,
                scale=out_dict["tracks_layer_scale"],
                blending="translucent",
                tail_length=int(df["frame"].max()),
                name="Analyzed tracks",
            )
            title = layer.name
            self._show_rainbow_tracks(df, out_dict, title)

        if self.display_table_view:
            table_df = summarize_per_track(df) if out_dict["batch"] else df
            properties_viewer = self._new_properties_viewer(title, close_last=False)
            properties_viewer.reload_from_pandas(table_df)
            properties_viewer.show()

        if "summary_data" in out_dict:
            figsize = (8, 3) if out_dict["batch"] else (10, 3)
            plots_viewer = self._new_plots_viewer(
                title, figsize=figsize, close_last=False
            )
            plots_viewer.plot_analyze_results(out_dict)
            plots_viewer.show()

            if out_dict["batch"]:
                plots_viewer = self._new_plots_viewer(title, close_last=False)
                plots_viewer.plot_tracks_info(out_dict)
                plots_viewer.show()

    def _show_rainbow_tracks(self, df, out_dict, title):
        # the first dimension of the image shape is the frame
        img_shape = out_dict["image_layer_shape"][1:]
        aspect_ratio = img_shape[0] / img_shape[1]

        for label, selected in out_dict["color_by"].items():
            if not selected:
                continue
            column = COLOR_BY_COLUMNS[label]
            plots_viewer = self._new_plots_viewer(
                f"{title}: {label}",
                figsize=(6, 6 * aspect_ratio),
                close_last=False,
            )
            plots_viewer.plot_rainbow_tracks(
                df, img_shape, column, out_dict["color_by_min_max"].get(column)
            )
            plots_viewer.show()
