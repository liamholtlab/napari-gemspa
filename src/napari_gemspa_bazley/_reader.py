"""napari reader for GEMspa trajectory files and ND2 movies.

https://napari.org/stable/plugins/guides.html#readers
"""

from __future__ import annotations

import os

TABLE_EXTENSIONS = (".csv", ".txt", ".tsv")


def napari_get_reader(path):
    """Return a reader function when the path is one this plugin can open.

    Handles delimited trajectory or feature tables and ND2 movies.  Anything
    else returns ``None`` so napari can try another reader.
    """
    paths = [path] if isinstance(path, (str, os.PathLike)) else path
    if not paths:
        return None

    lowered = [str(p).lower() for p in paths]

    if all(p.endswith(".nd2") for p in lowered):
        return nd2_reader_function

    if all(p.endswith(TABLE_EXTENSIONS) for p in lowered):
        return reader_function

    return None


def nd2_reader_function(path):
    """Read ND2 file(s) into image layers."""
    from ._gemspa_file_import_widget import read_image_file

    paths = [path] if isinstance(path, (str, os.PathLike)) else path
    return [
        (read_image_file(p), {"name": os.path.basename(str(p))}, "image")
        for p in paths
    ]


def reader_function(path):
    """Read delimited trajectory or feature file(s) into points/tracks layers."""
    from ._gemspa_file_import_widget import GEMspaFileImport

    paths = [path] if isinstance(path, (str, os.PathLike)) else path
    return [GEMspaFileImport(p, "gemspa").get_layer_data() for p in paths]
