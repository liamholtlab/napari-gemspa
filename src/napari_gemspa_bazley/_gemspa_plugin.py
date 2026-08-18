"""The dock widget napari shows for this plugin.

Defines: GEMspaLayerInput, GEMspaPlugin
"""

from __future__ import annotations

from qtpy.QtCore import Qt
from qtpy.QtWidgets import (
    QComboBox,
    QGridLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ._gemspa_analyze_widget import GEMspaAnalyzeWidget
from ._gemspa_batch_widget import GEMspaBatchWidget
from ._gemspa_file_import_widget import GEMspaFileImportWidget
from ._gemspa_filter_links_widget import GEMspaFilterLinksWidget
from ._gemspa_link_widget import GEMspaLinkWidget
from ._gemspa_locate_widget import GEMspaLocateWidget
from ._gemspa_widget import GEMspaLogWidget

# which layer selectors each step needs, and which layers it must have
STEP_LAYERS = {
    "GEMspaFileImportWidget": {"show": (), "require": ()},
    "GEMspaLocateWidget": {"show": ("image", "labels"), "require": ("image",)},
    "GEMspaLinkWidget": {"show": ("points",), "require": ("points",)},
    "GEMspaFilterLinksWidget": {"show": ("tracks",), "require": ("tracks",)},
    "GEMspaAnalyzeWidget": {
        "show": ("image", "tracks", "labels"),
        "require": ("image", "tracks"),
    },
    "GEMspaBatchWidget": {"show": (), "require": ()},
}

# steps that are driven by their own buttons rather than the shared Run button
SELF_RUN_STEPS = ("GEMspaFileImportWidget", "GEMspaBatchWidget")


class GEMspaLayerInput(QWidget):
    """Drop-down listing the viewer's layers of one type, kept up to date."""

    supported_layer_types = ("image", "points", "tracks", "labels")

    def __init__(self, napari_viewer, layer_type="image", allow_none=False):
        super().__init__()

        if layer_type not in self.supported_layer_types:
            raise ValueError(f"Invalid layer type: {layer_type}")

        self.viewer = napari_viewer
        self.layer_type = layer_type
        self.allow_none = allow_none

        layout = QGridLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel(f"{layer_type} layer"), 0, 0)
        self._input_layer_box = QComboBox()
        layout.addWidget(self._input_layer_box, 0, 1)
        self.setLayout(layout)

        self.viewer.layers.events.inserted.connect(self._on_layer_change)
        self.viewer.layers.events.removed.connect(self._on_layer_change)
        self.viewer.layers.events.reordered.connect(self._on_layer_change)
        self._on_layer_change()

    def _layer_class(self):
        import napari

        return {
            "image": napari.layers.Image,
            "points": napari.layers.Points,
            "tracks": napari.layers.Tracks,
            "labels": napari.layers.Labels,
        }[self.layer_type]

    def _matching_layer_names(self):
        layer_class = self._layer_class()
        return [
            layer.name
            for layer in self.viewer.layers
            if isinstance(layer, layer_class)
        ]

    def _on_layer_change(self, event=None):
        """Refresh the list, keeping the current choice when it still exists."""
        names = self._matching_layer_names()
        current = self._input_layer_box.currentText()

        self._input_layer_box.blockSignals(True)
        self._input_layer_box.clear()
        if self.allow_none:
            self._input_layer_box.addItem("")
        self._input_layer_box.addItems(names)
        if current and (current in names or (self.allow_none and current == "")):
            self._input_layer_box.setCurrentText(current)
        self._input_layer_box.blockSignals(False)

    def num_layers(self):
        count = self._input_layer_box.count()
        return count - 1 if self.allow_none else count

    def layer_name(self):
        return self._input_layer_box.currentText() or None


class GEMspaPlugin(QWidget):
    """Single particle tracking and diffusion analysis for napari.

    The tabs follow the order of the analysis: import data, locate particles,
    link them into tracks, filter the tracks, analyze them, and finally repeat
    the whole thing over a folder of movies.
    """

    def __init__(self, napari_viewer):
        super().__init__()
        self.viewer = napari_viewer
        self.title = "GEMspa"

        self.selected_widget = None
        self._init_ui()

    def _init_ui(self):
        outer = QVBoxLayout()
        outer.setContentsMargins(0, 0, 0, 0)

        content = QWidget()
        layout = QVBoxLayout()

        title_label = QLabel(self.title)
        title_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(title_label)

        # layer selectors; shown or hidden depending on the current tab
        self.layer_widgets = {
            "image": GEMspaLayerInput(self.viewer, "image"),
            "points": GEMspaLayerInput(self.viewer, "points"),
            "tracks": GEMspaLayerInput(self.viewer, "tracks"),
            "labels": GEMspaLayerInput(self.viewer, "labels", allow_none=True),
        }
        for widget in self.layer_widgets.values():
            layout.addWidget(widget)

        self.main_tab = QTabWidget()
        layout.addWidget(self.main_tab)

        self.step_widgets = {
            "locate": GEMspaLocateWidget(self.viewer),
            "link": GEMspaLinkWidget(self.viewer),
            "filter": GEMspaFilterLinksWidget(self.viewer),
            "analyze": GEMspaAnalyzeWidget(self.viewer),
        }
        self.step_widgets["analyze"].display_table_view = True

        self.batch_widget = GEMspaBatchWidget(self.viewer, self.step_widgets)

        self.main_tab.addTab(GEMspaFileImportWidget(self.viewer), "Import")
        self.main_tab.addTab(self.step_widgets["locate"], "Locate")
        self.main_tab.addTab(self.step_widgets["link"], "Link")
        self.main_tab.addTab(self.step_widgets["filter"], "Filter")
        self.main_tab.addTab(self.step_widgets["analyze"], "Analyze")
        self.main_tab.addTab(self.batch_widget, "Batch")

        self.run_btn = QPushButton("Run")
        layout.addWidget(self.run_btn)

        self.log_widget = GEMspaLogWidget()
        layout.addWidget(self.log_widget)
        self.batch_widget.log_widget = self.log_widget

        content.setLayout(layout)

        # the Analyze tab is tall, so the whole panel scrolls inside napari's dock
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        self.setLayout(outer)

        self.main_tab.setCurrentIndex(0)
        self.on_current_tab_changed(0)

        self.main_tab.currentChanged.connect(self.on_current_tab_changed)
        self.run_btn.released.connect(self.run)

    def on_current_tab_changed(self, index):
        """Show only the layer selectors the current step needs."""
        self.selected_widget = self.main_tab.currentWidget()
        config = STEP_LAYERS.get(
            getattr(self.selected_widget, "name", ""), {"show": (), "require": ()}
        )

        for layer_type, widget in self.layer_widgets.items():
            widget.setVisible(layer_type in config["show"])

        self.run_btn.setEnabled(
            getattr(self.selected_widget, "name", "") not in SELF_RUN_STEPS
        )

    def run(self):
        """Check the inputs of the current step and start it."""
        widget = self.selected_widget
        if widget is None or not widget.check_inputs():
            return

        config = STEP_LAYERS.get(getattr(widget, "name", ""))
        if config is None:
            return

        missing = [
            layer_type
            for layer_type in config["require"]
            if self.layer_widgets[layer_type].num_layers() == 0
        ]
        if missing:
            widget_names = "/".join(name.capitalize() for name in missing)
            from ._utils import show_error

            show_error(f"No {widget_names} layers.")
            return

        layer_names = {}
        for layer_type in config["show"]:
            name = self.layer_widgets[layer_type].layer_name()
            if name is not None:
                layer_names[layer_type] = name

        widget.start_task(layer_names, self.log_widget)
