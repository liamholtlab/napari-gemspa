"""Particle localization step.

Defines: GEMspaLocateWidget, GEMspaLocateWorker
"""

from __future__ import annotations

from qtpy.QtWidgets import QCheckBox, QLineEdit

from ._gemspa_widget import GEMspaWidget, GEMspaWorker, quiet_trackpy
from ._utils import (
    convert_to_float,
    convert_to_int,
    fix_frame_limits,
    remove_outside_mask,
    show_error,
)


def locate_features(image, parameters, log=None):
    """Run trackpy's feature finder over an image or movie.

    ``parameters`` uses the keys produced by :meth:`GEMspaLocateWidget.state`.
    Returns a data frame with one row per detected particle.

    trackpy's multiprocessing pool is left switched off: starting one from a Qt
    worker thread is unsafe on macOS, and the per-frame work is already handed
    to the numba engine when numba is installed.
    """
    import trackpy as tp

    params = dict(parameters)
    current_frame = params.pop("current_frame", False)
    frame = params.pop("frame", 0)
    frame_start = params.pop("frame_start", None)
    frame_end = params.pop("frame_end", None)
    diameter = params.pop("diameter")
    params = {key: value for key, value in params.items() if value is not None}

    with quiet_trackpy():
        if current_frame:
            df = tp.locate(image[frame], diameter, **params)
            if "frame" not in df.columns:
                df["frame"] = frame
            if log is not None:
                log(f"Processed frame {frame}, number of particles: {len(df)}")
        else:
            frame_offset = 0
            if image.ndim >= 3:
                frame_start, frame_end = fix_frame_limits(
                    frame_start, frame_end, len(image)
                )
                image = image[frame_start : frame_end + 1]
                frame_offset = frame_start
                df = tp.batch(image, diameter, processes=1, **params)
                if "frame" in df.columns and frame_offset:
                    df["frame"] = df["frame"] + frame_offset
            else:
                df = tp.locate(image, diameter, **params)
                if "frame" not in df.columns:
                    df["frame"] = 0
            if log is not None:
                log(
                    f"Processed {len(image) if image.ndim >= 3 else 1} frame(s), "
                    f"number of particles: {len(df)}"
                )

    return df


class GEMspaLocateWorker(GEMspaWorker):
    """Background worker for the Locate step."""

    def _run(self):
        state = self.state
        input_params = state["inputs"]
        parameters = dict(state["parameters"])
        parameters["frame"] = input_params["frame"]

        df = locate_features(
            input_params["image_layer_data"],
            parameters,
            log=self.signals.log.emit,
        )

        if "labels_layer_data" in input_params:
            df = remove_outside_mask(df, input_params["labels_layer_data"])
            self.signals.log.emit(
                f"Removed particles outside of mask region, "
                f"number of particles: {len(df)}"
            )

        self.signals.update_data.emit(
            {
                "df": df,
                "scale": input_params["image_layer_scale"],
                "diameter": state["parameters"]["diameter"],
            }
        )


class GEMspaLocateWidget(GEMspaWidget):
    """Widget for the Locate step."""

    name = "GEMspaLocateWidget"

    def __init__(self, napari_viewer, title="Locate features with trackpy:"):
        super().__init__(napari_viewer, title)

        self._input_values = {
            "Frame start": QLineEdit(""),
            "Frame end": QLineEdit(""),
            "Diameter": QLineEdit("11"),
            "Min mass": QLineEdit("125"),
            "Max size": QLineEdit(""),
            "Separation": QLineEdit(""),
            "Noise size": QLineEdit("1"),
            "Smoothing size": QLineEdit(""),
            "Threshold": QLineEdit(""),
            "Percentile": QLineEdit("64"),
            "Top n": QLineEdit(""),
        }
        self._check_boxes = {
            "Process only current frame": QCheckBox("Process only current frame"),
            "Invert": QCheckBox("Invert"),
            "Preprocess": QCheckBox("Preprocess"),
        }
        self._check_boxes["Preprocess"].setChecked(True)

        # trackpy has no default diameter, so the user has to supply one
        self._required_inputs = ["Diameter"]

        self.init_ui()

    def start_task(self, layer_names, log_widget):
        self._start_worker(GEMspaLocateWorker(self.state(layer_names)), log_widget)

    def state(self, layer_names) -> dict:
        image_layer = self.viewer.layers[layer_names["image"]]
        inputs_dict = {
            "image_layer_name": layer_names["image"],
            "image_layer_data": image_layer.data,
            "image_layer_scale": image_layer.scale,
            "frame": self.viewer.dims.current_step[0],
        }
        if "labels" in layer_names:
            inputs_dict["labels_layer_name"] = layer_names["labels"]
            inputs_dict["labels_layer_data"] = self.viewer.layers[
                layer_names["labels"]
            ].data

        return {
            "name": self.name,
            "inputs": inputs_dict,
            "parameters": self.tracking_parameters(),
        }

    def tracking_parameters(self) -> dict:
        """Localization settings as trackpy keyword arguments."""
        text = {key: widget.text() for key, widget in self._input_values.items()}
        return {
            "frame_start": convert_to_int(text["Frame start"]),
            "frame_end": convert_to_int(text["Frame end"]),
            "diameter": convert_to_float(text["Diameter"]),
            "minmass": convert_to_float(text["Min mass"]),
            "maxsize": convert_to_float(text["Max size"]),
            "separation": convert_to_float(text["Separation"]),
            "noise_size": convert_to_float(text["Noise size"]),
            "smoothing_size": convert_to_float(text["Smoothing size"]),
            "threshold": convert_to_float(text["Threshold"]),
            "percentile": convert_to_float(text["Percentile"]),
            "topn": convert_to_int(text["Top n"]),
            "invert": self._check_boxes["Invert"].isChecked(),
            "preprocess": self._check_boxes["Preprocess"].isChecked(),
            "current_frame": self._check_boxes[
                "Process only current frame"
            ].isChecked(),
        }

    def update_data(self, out_dict):
        if "df" not in out_dict:
            return

        df = out_dict["df"]
        if len(df) == 0:
            show_error("No particles were located!")
            return

        layer = self._add_napari_layer(
            "points",
            df,
            scale=out_dict["scale"],
            size=out_dict["diameter"],
            name="Feature Locations",
            face_color="transparent",
            border_color="magenta",
        )

        plots_viewer = self._new_plots_viewer(layer.name)
        plots_viewer.plot_locate_results(df)
        plots_viewer.show()

        if self.display_table_view:
            df.insert(0, "frame", df.pop("frame"))
            properties_viewer = self._new_properties_viewer(layer.name)
            properties_viewer.reload_from_pandas(df)
            properties_viewer.show()
