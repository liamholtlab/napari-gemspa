"""Saving and loading the analysis settings.

Parameters are stored exactly as they appear in the GUI: one section per step,
and inside each section the labels shown next to the fields.  That keeps the
files readable and means the GUI and the saved file can never drift apart.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _is_yaml(path) -> bool:
    return str(path).lower().endswith((".yaml", ".yml"))


class ParameterManager:
    """Read and write parameter files in JSON or YAML."""

    DEFAULT_FILENAME = "gemspa_parameters.json"

    def __init__(self, params: dict[str, Any] | None = None):
        self.params: dict[str, Any] = params or {}

    # ----------------------------------------------------------- storage ---
    def save(self, path) -> None:
        """Write the current parameters to ``path``."""
        path = Path(path)
        with path.open("w", encoding="utf-8") as handle:
            if _is_yaml(path):
                import yaml

                yaml.safe_dump(self.params, handle, default_flow_style=False)
            else:
                json.dump(self.params, handle, indent=2)

    def load(self, path) -> dict[str, Any]:
        """Read parameters from ``path`` and return them."""
        path = Path(path)
        with path.open(encoding="utf-8") as handle:
            if _is_yaml(path):
                import yaml

                loaded = yaml.safe_load(handle)
            else:
                loaded = json.load(handle)

        if not isinstance(loaded, dict):
            raise ValueError(f"{path}: expected a mapping of parameter sections.")

        self.params = loaded
        return self.params

    # ------------------------------------------------------------ widgets ---
    def collect(self, widgets: dict[str, Any]) -> dict[str, Any]:
        """Read the current values out of the step widgets."""
        self.params = {
            name: widget.get_parameters()
            for name, widget in widgets.items()
            if hasattr(widget, "get_parameters")
        }
        return self.params

    def apply(self, widgets: dict[str, Any]) -> None:
        """Push the loaded values back into the step widgets."""
        for name, widget in widgets.items():
            section = self.params.get(name)
            if section and hasattr(widget, "set_parameters"):
                widget.set_parameters(section)
