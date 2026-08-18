"""Popup windows for plots and result tables.

Defines: GEMspaPlottingWindow, PandasTableModel, GEMspaTableView, GEMspaTableWindow
"""

from __future__ import annotations

import matplotlib as mpl
import numpy as np
import pandas as pd
from matplotlib.backends.backend_qtagg import FigureCanvas
from matplotlib.backends.backend_qtagg import (
    NavigationToolbar2QT as NavigationToolbar,
)
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from qtpy.QtCore import QAbstractTableModel, QModelIndex, QRect, Qt
from qtpy.QtGui import QAction, QKeySequence
from qtpy.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QMainWindow,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ._utils import group_means

TRACK_COLORMAP = "jet"

# defaults for the colour scale of the rainbow track plots
DEFAULT_COLOR_MAX = {"D": 2, "a": 2, "r_sq (lin)": 1}


class GEMspaPlottingWindow(QMainWindow):
    """Window holding one matplotlib figure, with a toolbar and a save button."""

    def __init__(self, napari_viewer, figsize=(8, 3), *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.viewer = napari_viewer

        self.centralWidget = QWidget(self)
        self.setCentralWidget(self.centralWidget)
        self.verticalLayout = QVBoxLayout(self.centralWidget)

        self.canvas = FigureCanvas(Figure(figsize=figsize, layout="tight"))

        self.verticalLayout.addWidget(NavigationToolbar(self.canvas, self))
        self.verticalLayout.addWidget(self.canvas)

        self.save_btn = QPushButton("Save plot...")
        self.save_btn.clicked.connect(self._save_plot)
        self.verticalLayout.addWidget(self.save_btn)

    def _save_plot(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save plot",
            "",
            "PNG (*.png);;PDF (*.pdf);;SVG (*.svg);;All files (*)",
        )
        if path:
            self.canvas.figure.savefig(path, dpi=150, bbox_inches="tight")
            self.setWindowTitle(f"{self.windowTitle()} [saved]")

    # -------------------------------------------------------------- plots ---
    def plot_locate_results(self, df):
        """Mass histogram and sub-pixel bias of the detected particles."""
        self.canvas.figure.clear()
        axs = self.canvas.figure.subplots(1, 3)

        axs[0].hist(df["mass"], bins=20)
        axs[0].set(xlabel="mass", ylabel="count", title="mass")

        axs[1].hist(np.modf(df["x"])[0], bins=20)
        axs[1].set(xlabel="x", ylabel="count", title="sub px bias (x)")

        axs[2].hist(np.modf(df["y"])[0], bins=20)
        axs[2].set(xlabel="y", ylabel="count", title="sub px bias (y)")

        self.canvas.draw_idle()

    def plot_link_results(self, df):
        """Particle appearance versus track length for the linked trajectories."""
        self.canvas.figure.clear()
        axs = self.canvas.figure.subplots(1, 3)

        means = group_means(df, "track_id")

        axs[0].plot(means["mass"], means["size"], "ko", alpha=0.3)
        axs[0].set(xlabel="mass", ylabel="size", title="mass vs size")

        axs[1].plot(means["mass"], means["ecc"], "ko", alpha=0.3)
        axs[1].set(
            xlabel="mass",
            ylabel="eccentricity (0=circular)",
            title="mass vs eccentricity",
        )

        axs[2].hist(df["track_id"].value_counts(sort=False), bins=30)
        axs[2].set(
            xlabel="track length", ylabel="counts", title="Track lengths histogram"
        )

        self.canvas.draw_idle()

    def plot_rainbow_tracks(
        self, df, img_shape=None, color_by="track_id", color_range=None
    ):
        """Draw every track, coloured by one of the analysis results.

        All the line segments go into a single ``LineCollection`` so that the
        drawing cost stays flat as the number of tracks grows.
        """
        self.canvas.figure.clear()
        ax = self.canvas.figure.subplots(1, 1)

        min_val, max_val = self._color_limits(df, color_by, color_range)
        per_step = color_by in ("step_size", "frame", "t")

        segments, values = self._track_segments(df, color_by, per_step)

        if color_by == "track_id" or not segments:
            for _, track in df.groupby("track_id"):
                ax.plot(track["x"], track["y"], "-")
        else:
            norm = mpl.colors.Normalize(vmin=min_val, vmax=max_val)
            collection = LineCollection(
                segments, cmap=TRACK_COLORMAP, norm=norm, linewidths=1.0
            )
            collection.set_array(np.asarray(values))
            ax.add_collection(collection)
            ax.autoscale_view()

            cbar = self.canvas.figure.colorbar(collection, ax=ax)
            if color_by == "t":
                cbar.set_ticks([min_val, max_val])
                cbar.set_ticklabels(["Start", "End"])

        if img_shape is not None and len(img_shape) > 1:
            ax.set_xlim(0, img_shape[1])
            ax.set_ylim(img_shape[0], 0)
        else:
            ax.set_ylim(df["y"].max(), 0)

        self.canvas.draw_idle()

    @staticmethod
    def _color_limits(df, color_by, color_range):
        if color_range is not None:
            low, high = color_range
            if low is not None and high is not None and high > low:
                return low, high
            print("Rainbow tracks: Max/Min are invalid, using defaults...")

        if color_by == "t":
            return 0.0, 1.0
        if color_by in DEFAULT_COLOR_MAX:
            return 0.0, DEFAULT_COLOR_MAX[color_by]
        if color_by in df.columns:
            high = np.nanmax(df[color_by].to_numpy(dtype=float))
            return 0.0, high if np.isfinite(high) and high > 0 else 1.0
        return 0.0, 1.0

    @staticmethod
    def _track_segments(df, color_by, per_step):
        """Build the (segment, value) pairs used by the rainbow track plot."""
        if color_by == "track_id" or color_by not in df.columns:
            return [], []

        segments = []
        values = []
        for _, track in df.groupby("track_id", sort=False):
            xy = track[["x", "y"]].to_numpy(dtype=float)
            if len(xy) < 2:
                continue
            track_segments = np.stack([xy[:-1], xy[1:]], axis=1)

            if color_by == "t":
                # colour runs from the start to the end of each track
                step_values = np.linspace(0.0, 1.0, len(xy))[1:]
            elif per_step:
                step_values = track[color_by].to_numpy(dtype=float)[1:]
            else:
                # one value for the whole track
                value = float(track.iloc[0][color_by])
                if not np.isfinite(value):
                    continue
                step_values = np.full(len(track_segments), value)

            keep = np.isfinite(step_values)
            if not keep.any():
                continue
            segments.extend(track_segments[keep])
            values.extend(step_values[keep])

        return segments, values

    def plot_tracks_info(self, out_data):
        """Track length and radius of gyration summaries."""
        df = out_data["df"]

        self.canvas.figure.clear()
        axs = self.canvas.figure.subplots(1, 3)

        track_lengths = df["track_id"].value_counts(sort=False)

        axs[0].hist(track_lengths, bins=30)
        axs[0].set(
            xlabel="track length", ylabel="counts", title="Track lengths (# frames)"
        )

        # the radius of gyration of the whole track is on its last row
        final = df.drop_duplicates(subset="track_id", keep="last")
        rg = final["radius_gyration"]

        axs[1].hist(rg.dropna(), bins=30)
        axs[1].set(
            xlabel="radius",
            ylabel="counts",
            title="Radius of gyration (microns)",
        )

        axs[2].plot(track_lengths, rg, "ko", alpha=0.3)
        axs[2].set(
            xlabel="Track length", ylabel="Radius of gyration", title="Scatter"
        )

        self.canvas.draw_idle()

    def plot_analyze_results(self, out_data):
        """MSD curves plus a small table of the fitted values."""
        summary = out_data["summary_data"]

        if "ens_fit_results" in summary and "ens_msd" in summary:
            self._add_summary_table(summary["ens_fit_results"])
            self._plot_ensemble_msd(
                summary["ens_msd"], summary["ens_fit_results"]
            )
        elif "fit_results" in summary and "msd" in summary:
            self._add_summary_table(summary["fit_results"])
            self._plot_single_track(
                summary["msd"], summary["fit_results"], out_data["df"]
            )

        self.canvas.draw_idle()

    def _add_summary_table(self, df):
        table = GEMspaTableView()
        table.setModel(PandasTableModel(df))
        table.setMaximumHeight(160)
        self.verticalLayout.addWidget(table)

    def _plot_ensemble_msd(self, msd, fit_df):
        D = fit_df.iloc[0]["D"]
        alpha = fit_df.iloc[0]["a"]

        self.canvas.figure.clear()
        axs = self.canvas.figure.subplots(1, 2)
        for ax in axs:
            ax.scatter(msd[:, 0], msd[:, 1])
        axs[1].set_xscale("log", base=10)
        axs[1].set_yscale("log", base=10)
        axs[0].set(
            xlabel=r"$\tau$ $(s)$",
            ylabel=r"$MSD$ ($\mu m^{2}$)",
            title=f"ens-avg MSD (2d)\nD = {D} " + r"$\mu m^{2}$/s",
        )
        axs[1].set(
            xlabel=r"$log_{10}$ $\tau$ $(s)$",
            ylabel=r"$log_{10}$ $MSD$ ($\mu m^{2}$)",
            title="ens-avg log-log MSD (2d)\n" + r"$\alpha$ = " + f"{alpha}",
        )

    def _plot_single_track(self, msd, fit_df, df):
        summary_row = fit_df[fit_df["dim"] == "sum"].iloc[0]
        D = summary_row["D"]
        alpha = summary_row["a"]
        track_id = int(fit_df.iloc[0]["track_id"])

        self.canvas.figure.clear()
        axs = self.canvas.figure.subplots(1, 4)
        for ax in axs[:2]:
            ax.scatter(msd[:, 0], msd[:, 1])
        axs[1].set_xscale("log", base=10)
        axs[1].set_yscale("log", base=10)
        axs[0].set(
            xlabel=r"$\tau$ $(s)$",
            ylabel=r"$MSD$ ($\mu m^{2}$)",
            title=f"track {track_id} MSD (2d)\nD = {D} " + r"$\mu m^{2}$/s",
        )
        axs[1].set(
            xlabel=r"$log_{10}$ $\tau$ $(s)$",
            ylabel=r"$log_{10}$ $MSD$ ($\mu m^{2}$)",
            title=f"track {track_id} log-log MSD (2d)\n"
            + r"$\alpha$ = "
            + f"{alpha}",
        )

        axs[2].plot(df["t"], df["radius_gyration"])
        axs[2].set(
            xlabel="t (s)",
            ylabel="radius gyration " + r"($\mu m$)",
            title=f"track {track_id}",
        )

        x = df["x (microns)"].to_numpy()
        y = df["y (microns)"].to_numpy()
        axs[3].plot(x - x.min(), y - y.min())
        axs[3].plot(x[0] - x.min(), y[0] - y.min(), ".", color="green")
        axs[3].plot(x[-1] - x.min(), y[-1] - y.min(), ".", color="red")
        axs[3].set(
            xlabel=r"x ($\mu m$)",
            ylabel=r"y ($\mu m$)",
            title=f"track {track_id}",
        )


class PandasTableModel(QAbstractTableModel):
    """Read-only Qt model over a pandas data frame.

    Qt asks the model only for the cells it is about to paint, so tables with
    hundreds of thousands of rows open instantly and use no extra memory.
    """

    def __init__(self, df: pd.DataFrame, parent=None):
        super().__init__(parent)
        self._df = df.reset_index(drop=True)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._df)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._df.columns)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or role != Qt.DisplayRole:
            return None
        value = self._df.iat[index.row(), index.column()]
        return "" if value is None else str(value)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role != Qt.DisplayRole:
            return None
        if orientation == Qt.Horizontal:
            return str(self._df.columns[section])
        return str(section)

    @property
    def dataframe(self) -> pd.DataFrame:
        return self._df


class GEMspaTableView(QTableView):
    """Table view that copies the selection as tab separated text."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectItems)

    def copy_selection_to_clipboard(self, sep="\t"):
        indexes = sorted(
            self.selectedIndexes(), key=lambda i: (i.row(), i.column())
        )
        if not indexes:
            return

        lines = []
        row = []
        current_row = indexes[0].row()
        for index in indexes:
            if index.row() != current_row:
                lines.append(sep.join(row))
                row = []
                current_row = index.row()
            row.append(str(index.data() or ""))
        lines.append(sep.join(row))

        QApplication.clipboard().setText("\n".join(lines))

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Copy):
            self.copy_selection_to_clipboard()
            return
        super().keyPressEvent(event)


class GEMspaTableWindow(QMainWindow):
    """Window showing one results table, with copy and save actions."""

    def __init__(self, napari_viewer):
        super().__init__()
        self.viewer = napari_viewer

        self.setGeometry(QRect(100, 100, 700, 300))

        self.centralWidget = QWidget(self)
        layout = QVBoxLayout(self.centralWidget)
        layout.setContentsMargins(0, 0, 0, 0)
        self.tableView = GEMspaTableView(self.centralWidget)
        # size the columns from a sample of rows, not the whole table
        self.tableView.horizontalHeader().setResizeContentsPrecision(50)
        layout.addWidget(self.tableView)
        self.setCentralWidget(self.centralWidget)

        file_menu = self.menuBar().addMenu("&File")
        edit_menu = self.menuBar().addMenu("&Edit")

        save_as = QAction("Save As...", self)
        save_as.triggered.connect(self.save_as)
        file_menu.addAction(save_as)

        close = QAction("Close", self)
        close.setShortcut(QKeySequence.Close)
        close.triggered.connect(self.close)
        file_menu.addAction(close)

        copy = QAction("&Copy", self)
        copy.setShortcut(QKeySequence.Copy)
        copy.triggered.connect(self.tableView.copy_selection_to_clipboard)
        edit_menu.addAction(copy)

        select_all = QAction("Select &All", self)
        select_all.setShortcut(QKeySequence.SelectAll)
        select_all.triggered.connect(self.tableView.selectAll)
        edit_menu.addAction(select_all)

    def reload_from_pandas(self, df):
        """Show the contents of a data frame."""
        self.tableView.setModel(PandasTableModel(df))
        self.tableView.resizeColumnsToContents()

    def save_as(self):
        model = self.tableView.model()
        if model is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save table...",
            "",
            "Comma separated (*.csv);;Tab delimited (*.txt *.tsv)",
        )
        if not path:
            return
        sep = "," if path.lower().endswith(".csv") else "\t"
        model.dataframe.to_csv(path, sep=sep, index=False)
