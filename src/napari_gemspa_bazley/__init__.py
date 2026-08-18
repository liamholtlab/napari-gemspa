"""napari-gemspa-bazley: single particle tracking and diffusion analysis for napari."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("napari-gemspa-bazley")
except PackageNotFoundError:  # running from a source tree without an install
    __version__ = "0.0.0.dev0"

__all__ = (
    "GEMspaPlugin",
    "ParameterManager",
    "napari_get_reader",
    "write_points",
    "write_tracks",
)

# Names are resolved on first use rather than at import time.  napari imports
# this package as soon as it inspects the reader or writer contributions, and
# pulling in Qt, matplotlib and trackpy there would add seconds to startup.
_LAZY_IMPORTS = {
    "GEMspaPlugin": "._gemspa_plugin",
    "ParameterManager": "._parameters",
    "napari_get_reader": "._reader",
    "write_points": "._writer",
    "write_tracks": "._writer",
}


def __getattr__(name):
    module_name = _LAZY_IMPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    from importlib import import_module

    value = getattr(import_module(module_name, __name__), name)
    globals()[name] = value
    return value


def __dir__():
    return sorted({*globals(), *__all__})
