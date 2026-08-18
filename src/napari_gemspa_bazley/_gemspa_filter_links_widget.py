"""Track filtering step.

Defines: GEMspaFilterLinksWidget, GEMspaFilterLinksWorker
"""

from __future__ import annotations

from qtpy.QtWidgets import QLineEdit

from ._gemspa_widget import GEMspaWidget, GEMspaWorker
from ._utils import (
    convert_to_float,
    convert_to_int,
    filter_short_tracks,
    group_means,
    show_error,
)


def filter_tracks(tracks_df, parameters, log=None, id_column="particle"):
    """Drop trajectories that are too short or whose particles fail the cutoffs.

    Mass, size and eccentricity are averaged over each track before comparison,
    so a track is kept or dropped as a whole.
    """
    min_frames = parameters.get("min_frames")

    if log is not None:
        log(f"Number of particles: {tracks_df[id_column].nunique()}")

    if min_frames is not None and min_frames > 1:
        tracks_df = filter_short_tracks(tracks_df, min_frames, id_column=id_column)
        if log is not None:
            log(
                f"After filter for Min frames, number of particles: "
                f"{tracks_df[id_column].nunique()}"
            )

    cutoffs = [
        ("mass", parameters.get("min_mass"), parameters.get("max_mass")),
        ("size", parameters.get("min_size"), parameters.get("max_size")),
        ("ecc", parameters.get("min_ecc"), parameters.get("max_ecc")),
    ]
    if any(low or high for _, low, high in cutoffs):
        means = group_means(tracks_df, id_column)
        for column, low, high in cutoffs:
            if column not in means.columns:
                continue
            if low is not None and low > 0:
                means = means[means[column] >= low]
            if high is not None:
                means = means[means[column] <= high]

        tracks_df = tracks_df[tracks_df[id_column].isin(means.index)]
        if log is not None:
            log(
                f"After filter for mass/size/eccentricity, number of particles: "
                f"{tracks_df[id_column].nunique()}"
            )

    tracks_df.index.name = "index"
    return tracks_df.sort_values(by=[id_column, "frame"], ascending=True)


class GEMspaFilterLinksWorker(GEMspaWorker):
    """Background worker for the Filter step."""

    def _run(self):
        state = self.state
        input_params = state["inputs"]

        tracks_df = self._make_trackpy_table(
            "tracks",
            input_params["tracks_layer_data"],
            input_params["tracks_layer_props"],
        )
        if tracks_df is None:
            self.signals.log.emit(
                "Error: The tracks layer properties do not contain the required "
                "columns for filtering."
            )
            self.signals.update_data.emit({})
            return

        tracks_df = filter_tracks(
            tracks_df, state["parameters"], log=self.signals.log.emit
        )
        tracks_df = tracks_df.rename(columns={"particle": "track_id"})

        self.signals.update_data.emit(
            {"df": tracks_df, "scale": input_params["tracks_layer_scale"]}
        )


class GEMspaFilterLinksWidget(GEMspaWidget):
    """Widget for the Filter step."""

    name = "GEMspaFilterLinksWidget"

    def __init__(self, napari_viewer, title="Filter links with trackpy:"):
        super().__init__(napari_viewer, title)

        self._input_values = {
            "Min frames": QLineEdit("3"),
            "Min mass": QLineEdit("0"),
            "Max mass": QLineEdit(""),
            "Min size": QLineEdit("0"),
            "Max size": QLineEdit(""),
            "Min eccentricity": QLineEdit("0"),
            "Max eccentricity": QLineEdit("1"),
        }
        self._required_inputs = []

        self.init_ui()

    def start_task(self, layer_names, log_widget):
        self._start_worker(GEMspaFilterLinksWorker(self.state(layer_names)), log_widget)

    def state(self, layer_names) -> dict:
        tracks_layer = self.viewer.layers[layer_names["tracks"]]
        return {
            "name": self.name,
            "inputs": {
                "tracks_layer_name": layer_names["tracks"],
                "tracks_layer_data": tracks_layer.data,
                "tracks_layer_scale": tracks_layer.scale,
                "tracks_layer_props": tracks_layer.properties,
            },
            "parameters": self.tracking_parameters(),
        }

    def tracking_parameters(self) -> dict:
        """Filter cutoffs, ready to pass to :func:`filter_tracks`."""
        text = {key: widget.text() for key, widget in self._input_values.items()}
        max_ecc = convert_to_float(text["Max eccentricity"])
        return {
            "min_frames": convert_to_int(text["Min frames"]),
            "min_mass": convert_to_float(text["Min mass"]),
            "max_mass": convert_to_float(text["Max mass"]),
            "min_size": convert_to_float(text["Min size"]),
            "max_size": convert_to_float(text["Max size"]),
            "min_ecc": convert_to_float(text["Min eccentricity"]),
            # an upper bound of 1 keeps every particle, so treat it as unset
            "max_ecc": None if max_ecc is not None and max_ecc >= 1 else max_ecc,
        }

    def update_data(self, out_dict):
        if "df" not in out_dict:
            return

        df = out_dict["df"]
        if len(df) == 0:
            show_error("No tracks passed the filter!")
            return

        layer = self._add_napari_layer(
            "tracks",
            df,
            scale=out_dict["scale"],
            blending="translucent",
            tail_length=int(df["frame"].max()),
            name="Linked features (filtered)",
        )

        plots_viewer = self._new_plots_viewer(layer.name)
        plots_viewer.plot_link_results(df)
        plots_viewer.show()

        if self.display_table_view:
            df.insert(0, "frame", df.pop("frame"))
            df.insert(0, "track_id", df.pop("track_id"))
            properties_viewer = self._new_properties_viewer(layer.name)
            properties_viewer.reload_from_pandas(df)
            properties_viewer.show()
