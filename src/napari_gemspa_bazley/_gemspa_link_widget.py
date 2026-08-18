"""Track linking step.

Defines: GEMspaLinkWidget, GEMspaLinkWorker
"""

from __future__ import annotations

from qtpy.QtWidgets import QLineEdit

from ._gemspa_widget import GEMspaWidget, GEMspaWorker, quiet_trackpy
from ._utils import (
    convert_to_float,
    convert_to_int,
    filter_short_tracks,
    show_error,
)


def link_features(points_df, parameters, log=None):
    """Link detections into trajectories with trackpy.

    Returns a data frame sorted by track and frame, with the trackpy ``particle``
    column renamed to ``track_id`` to match napari's tracks layer.
    """
    import trackpy as tp

    search_range = parameters["search_range"]
    memory = parameters.get("memory") or 0
    min_frames = parameters.get("min_frames")

    with quiet_trackpy():
        tracks = tp.link(points_df, search_range=search_range, memory=memory)
        if log is not None:
            log(f"Number of particles: {tracks['particle'].nunique()}")

    if min_frames is not None and min_frames > 1:
        tracks = filter_short_tracks(tracks, min_frames, id_column="particle")
        if log is not None:
            log(
                f"After filter for Min frames, number of particles: "
                f"{tracks['particle'].nunique()}"
            )

    # pandas objects to a column and the index sharing a name
    tracks.index.name = "index"
    tracks = tracks.sort_values(by=["particle", "frame"], ascending=True)
    return tracks.rename(columns={"particle": "track_id"})


class GEMspaLinkWorker(GEMspaWorker):
    """Background worker for the Link step."""

    def _run(self):
        state = self.state
        input_params = state["inputs"]

        points_layer_data = input_params["points_layer_data"]
        if points_layer_data.ndim <= 1 or points_layer_data.shape[1] < 3:
            self.signals.log.emit("The data does not have a dimension for linking.")
            self.signals.update_data.emit({})
            return

        points_df = self._make_trackpy_table(
            "points", points_layer_data, input_params["points_layer_props"]
        )
        if points_df is None:
            self.signals.log.emit(
                "Error: The points layer properties do not contain the required "
                "columns for linking."
            )
            self.signals.update_data.emit({})
            return

        tracks = link_features(
            points_df, state["parameters"], log=self.signals.log.emit
        )
        self.signals.update_data.emit(
            {"df": tracks, "scale": input_params["points_layer_scale"]}
        )


class GEMspaLinkWidget(GEMspaWidget):
    """Widget for the Link step."""

    name = "GEMspaLinkWidget"

    def __init__(self, napari_viewer, title="Link features with trackpy:"):
        super().__init__(napari_viewer, title)

        self._input_values = {
            "Link range": QLineEdit("5"),
            "Memory": QLineEdit("0"),
            "Min frames": QLineEdit("3"),
        }

        # trackpy has no default search range, so the user has to supply one
        self._required_inputs = ["Link range"]

        self.init_ui()

    def start_task(self, layer_names, log_widget):
        self._start_worker(GEMspaLinkWorker(self.state(layer_names)), log_widget)

    def state(self, layer_names) -> dict:
        points_layer = self.viewer.layers[layer_names["points"]]
        return {
            "name": self.name,
            "inputs": {
                "points_layer_name": layer_names["points"],
                "points_layer_data": points_layer.data,
                "points_layer_scale": points_layer.scale,
                "points_layer_props": points_layer.properties,
            },
            "parameters": self.tracking_parameters(),
        }

    def tracking_parameters(self) -> dict:
        """Linking settings as trackpy keyword arguments."""
        text = {key: widget.text() for key, widget in self._input_values.items()}
        return {
            "search_range": convert_to_float(text["Link range"]),
            "memory": convert_to_int(text["Memory"]),
            "min_frames": convert_to_int(text["Min frames"]),
        }

    def update_data(self, out_dict):
        if "df" not in out_dict:
            return

        df = out_dict["df"]
        if len(df) == 0:
            show_error("No particles were linked!")
            return

        layer = self._add_napari_layer(
            "tracks",
            df,
            scale=out_dict["scale"],
            blending="translucent",
            tail_length=int(df["frame"].max()),
            name="Linked features",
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
