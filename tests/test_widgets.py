"""The napari manifest and the Qt widgets."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

MANIFEST = Path(__file__).parent.parent / "src" / "napari_gemspa_bazley" / "napari.yaml"


@pytest.fixture(autouse=True)
def _application(qapp):
    """Every widget in this module needs a QApplication."""
    return qapp


def test_manifest_is_valid():
    npe2 = pytest.importorskip("npe2")

    manifest = npe2.PluginManifest.from_file(MANIFEST)

    assert manifest.name == "napari-gemspa-bazley"
    assert manifest.contributions.widgets
    assert manifest.contributions.readers
    assert manifest.contributions.writers


def test_manifest_commands_are_importable():
    npe2 = pytest.importorskip("npe2")
    from importlib import import_module

    manifest = npe2.PluginManifest.from_file(MANIFEST)
    for command in manifest.contributions.commands:
        module_name, _, attribute = command.python_name.partition(":")
        assert hasattr(import_module(module_name), attribute), command.python_name


def test_package_exports_are_lazy():
    """Importing the package must not drag in Qt, trackpy or matplotlib."""
    import subprocess
    import sys

    code = (
        "import sys, napari_gemspa_bazley;"
        "heavy = [m for m in ('trackpy', 'matplotlib', 'qtpy', 'napari')"
        " if m in sys.modules];"
        "print(','.join(heavy))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == ""


def test_plugin_widget_builds(viewer_model):
    from napari_gemspa_bazley import GEMspaPlugin

    widget = GEMspaPlugin(viewer_model)

    tabs = [widget.main_tab.tabText(i) for i in range(widget.main_tab.count())]
    assert tabs == ["Import", "Locate", "Link", "Filter", "Analyze", "Batch"]


@pytest.mark.parametrize(
    "index,expected",
    [
        (0, []),
        (1, ["image", "labels"]),
        (2, ["points"]),
        (3, ["tracks"]),
        (4, ["image", "tracks", "labels"]),
        (5, []),
    ],
)
def test_layer_selectors_follow_the_tab(viewer_model, index, expected):
    from napari_gemspa_bazley import GEMspaPlugin

    widget = GEMspaPlugin(viewer_model)
    widget.show()
    widget.main_tab.setCurrentIndex(index)

    visible = [
        name for name, box in widget.layer_widgets.items() if box.isVisible()
    ]
    assert visible == expected


def test_run_button_disabled_for_self_running_tabs(viewer_model):
    from napari_gemspa_bazley import GEMspaPlugin

    widget = GEMspaPlugin(viewer_model)

    widget.main_tab.setCurrentIndex(0)  # Import
    assert not widget.run_btn.isEnabled()

    widget.main_tab.setCurrentIndex(1)  # Locate
    assert widget.run_btn.isEnabled()

    widget.main_tab.setCurrentIndex(5)  # Batch
    assert not widget.run_btn.isEnabled()


def test_layer_selector_tracks_the_viewer(viewer_model):
    from napari_gemspa_bazley._gemspa_plugin import GEMspaLayerInput

    viewer = viewer_model
    selector = GEMspaLayerInput(viewer, "image")
    assert selector.num_layers() == 0

    layer = viewer.add_image(np.zeros((4, 8, 8)), name="movie")
    assert selector.num_layers() == 1
    assert selector.layer_name() == "movie"

    viewer.layers.remove(layer)
    assert selector.num_layers() == 0
    assert selector.layer_name() is None


def test_parameters_round_trip_through_widgets(viewer_model, tmp_path):
    from napari_gemspa_bazley import GEMspaPlugin
    from napari_gemspa_bazley._parameters import ParameterManager

    widget = GEMspaPlugin(viewer_model)
    widget.step_widgets["locate"]._input_values["Diameter"].setText("21")
    widget.step_widgets["locate"]._check_boxes["Invert"].setChecked(True)

    path = tmp_path / "params.json"
    manager = ParameterManager()
    manager.collect(widget.step_widgets)
    manager.save(path)

    widget.step_widgets["locate"]._input_values["Diameter"].setText("5")
    manager.load(path)
    manager.apply(widget.step_widgets)

    assert widget.step_widgets["locate"]._input_values["Diameter"].text() == "21"
    assert widget.step_widgets["locate"]._check_boxes["Invert"].isChecked()


def test_batch_parameters_come_from_the_other_tabs(viewer_model):
    from napari_gemspa_bazley import GEMspaPlugin

    widget = GEMspaPlugin(viewer_model)
    widget.step_widgets["locate"]._input_values["Diameter"].setText("15")
    widget.step_widgets["link"]._input_values["Link range"].setText("7")

    params = widget.batch_widget.batch_parameters()

    assert params["locate"]["diameter"] == 15.0
    assert params["link"]["search_range"] == 7.0
    # a batch run always covers the whole movie
    assert params["locate"]["current_frame"] is False


def test_locate_widget_rejects_non_numeric_input(viewer_model, monkeypatch):
    from napari_gemspa_bazley import _gemspa_widget
    from napari_gemspa_bazley._gemspa_locate_widget import GEMspaLocateWidget

    errors = []
    monkeypatch.setattr(_gemspa_widget, "show_error", errors.append)

    widget = GEMspaLocateWidget(viewer_model)
    widget._input_values["Diameter"].setText("wide")

    assert widget.check_inputs() is False
    assert errors


def test_locate_widget_accepts_blank_optional_fields(viewer_model):
    from napari_gemspa_bazley._gemspa_locate_widget import GEMspaLocateWidget

    widget = GEMspaLocateWidget(viewer_model)
    widget._input_values["Max size"].setText("")

    assert widget.check_inputs() is True
    assert widget.tracking_parameters()["maxsize"] is None


def test_worker_reports_errors_instead_of_raising():
    from napari_gemspa_bazley._gemspa_widget import GEMspaWorker

    class Failing(GEMspaWorker):
        def _run(self):
            raise RuntimeError("boom")

    worker = Failing()
    errors, finished = [], []
    worker.signals.error.connect(errors.append)
    worker.signals.finished.connect(lambda: finished.append(True))

    worker.run()

    assert errors == ["RuntimeError: boom"]
    assert finished


def test_table_window_shows_a_dataframe(qtbot, tmp_path):
    from napari_gemspa_bazley._gemspa_data_views import GEMspaTableWindow

    df = pd.DataFrame({"a": [1, 2, 3], "b": [4.0, 5.0, 6.0]})
    window = GEMspaTableWindow(None)
    qtbot.addWidget(window)
    window.reload_from_pandas(df)

    from qtpy.QtCore import Qt

    model = window.tableView.model()
    assert model.rowCount() == 3
    assert model.columnCount() == 2
    assert model.headerData(1, Qt.Horizontal) == "b"
    assert model.data(model.index(0, 0)) == "1"


def test_plot_windows_render(qtbot, trajectories):
    from napari_gemspa_bazley._gemspa_data_views import GEMspaPlottingWindow

    df = trajectories.copy()
    df["mass"] = 100.0
    df["size"] = 2.0
    df["ecc"] = 0.5
    df["D"] = 1.0
    df["radius_gyration"] = 0.5

    window = GEMspaPlottingWindow(None)
    qtbot.addWidget(window)

    window.plot_locate_results(df)
    window.plot_link_results(df)
    window.plot_tracks_info({"df": df})
    for column in ["track_id", "D", "frame"]:
        window.plot_rainbow_tracks(df, (100, 100), column)

    assert window.canvas.figure.axes
