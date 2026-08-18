# Changelog

Development history for napari-gemspa-bazley. This file replaces the earlier
`IMPLEMENTATION_SUMMARY.md`, `INSTALLATION_GUIDE.md`, `MIGRATION_SUMMARY.md`,
`MOVIE_ANALYSIS_GUIDE.md`, `PLUGIN_NOT_SHOWING.md` and `UPDATES_SUMMARY.md`,
whose content is either folded in below or moved into the README.

## 2.0.0 - 2026-08-18

Released from the fork at
[andrewbazley/napari-gemspa](https://github.com/andrewbazley/napari-gemspa) as
`napari-gemspa-bazley`, a separate distribution name so it can be installed next
to the original while these changes are reviewed. The plugin, its widgets and
its behaviour are otherwise unrelated to the name.

The 2.0 work started as an attempt to bolt GEMspa-CLI onto the 0.0.4 plugin.
That approach is abandoned here: everything the plugin needs is now inside the
package itself, so it installs and runs from PyPI with no external checkout.
This release also fixes the reasons the plugin would not appear in napari, and
several bugs that were silently corrupting results.

### Removed the GEMspa-CLI dependency

The 2.0 draft imported GEMspa-CLI by inserting hard-coded paths into
`sys.path`, including `~/python-microscopy/envs/GEMspa-CLI/GEMspa-CLI`. That
worked on one machine and nowhere else, and it made the plugin impossible to
publish. Anyone else installing it got `Warning: GEMspa-CLI not found` at import
and a plugin whose Analyze and Batch tabs did nothing.

The analysis it was reaching for is available from `gemspa-spt`, which is on
PyPI and is now a declared dependency. `_gemspa_workflow_widget.py` and the
GEMspa-CLI batch processor were deleted, and their working parts rebuilt against
trackpy and gemspa-spt directly.

### Fixed: the plugin did not appear in the Plugins menu

The reported error was:

```
ERROR : napari.manifest -> 'napari-gemspa' could not be imported:
`PluginManifest` is not fully defined; you should define `Draft06JsonSchema` ...
```

This is an npe2 incompatibility with Pydantic 2.11 and affects every npe2
plugin, not just this one. The previous fix pinned `pydantic>=2.2,<2.11` in the
plugin's own dependencies. That worked at the time but was the wrong lever: it
held the whole environment back and blocked Pydantic 2.12 and later, which npe2
supports.

npe2 now declares `pydantic!=2.11.*` itself, so the plugin requires
`npe2>=0.7.9` and does not constrain Pydantic at all. Verified against
Pydantic 2.13.4 with npe2 0.8.3. No manual `pip install "pydantic<2.11"` step is
needed any more, and the manual workaround documented in `PLUGIN_NOT_SHOWING.md`
is obsolete.

### Fixed: `multiprocessing.Pool` started from a GUI thread

`gemspa_spt.ParticleTracks.fit_msd_all_tracks` unconditionally opens a
`multiprocessing.Pool`, even for the single dimension this plugin fits, where
the pool holds exactly one worker. Starting a pool from a Qt worker thread is
unsafe, and on macOS the spawned child re-imports the host process. This is the
most likely cause of the freezes and of the
`__THE_PROCESS_HAS_FORKED_AND_YOU_CANNOT_USE_THIS_COREFOUNDATION_FUNCTIONALITY__`
messages that earlier notes blamed on trackpy warnings.

`_analysis.fit_all_tracks` now does the same fits in the calling thread using
the public `fit_msd_linear` and `fit_msd_loglog` methods. Results are identical;
a test asserts this against the gemspa-spt implementation.

`trackpy.batch` has the same problem: its default `processes='auto'` starts a
pool per call. It is now called with `processes=1`. Speed comes from trackpy's
numba engine instead, available through the `speed` extra.

### Fixed: results silently discarded by pandas chained assignment

Three places used the pattern `df[col].where(cond, other=x, inplace=True)`. That
assigns to a temporary copy. Under pandas 2 it emits a `FutureWarning` and
happens to work; under pandas 3 it does nothing at all and the values are lost
without any error. Affected:

- `MSD_fitted`, the flag marking which tracks were successfully fitted
- `radius_gyration` on the single-track results
- blanking the first frame of each track when writing a tracks file

All three are now plain assignments, and each is covered by a test.

### Other fixes

- `napari.utils.io.imread`, used by the batch processor to load movies, was
  removed in napari 0.5. Image reading now goes through `nd2`, `tifffile` and
  `scikit-image` in `read_image_file`.
- The batch processor treated any folder holding more than five images as an
  image sequence and added its first file to the work list, which duplicated
  ordinary TIFF movies. Files are now matched by extension only.
- Workers called `warnings.resetwarnings()`, which clears the warning filters
  for the whole process, including napari's. Replaced with a `catch_warnings`
  block plus `trackpy.quiet()`.
- `remove_outside_mask` raised `IndexError` on points outside the image bounds.
  Out-of-bounds points now count as outside the mask.
- `groupby(...).mean()` raised on trajectory tables carrying non-numeric
  columns from an imported file. Now uses `numeric_only=True`.
- The Max eccentricity field defaulted to 1, which is the maximum possible
  value, so the filter always ran and always kept everything. A value of 1 is
  now treated as no upper limit.
- Unhandled exceptions in a worker killed the thread with no message. Workers
  now catch them and write them to the log area.
- Layer drop-downs rebuilt themselves on every layer event, including opacity
  and colormap changes. They now listen only to insert, remove and reorder.
- `QAction` is imported from `QtGui`, and `exec_()` is `exec()`, for Qt 6.

### Behaviour change to check

The ensemble-averaged MSD was fitted using gemspa-spt's default minimum track
length of 11 frames, ignoring the **Min track len for fit (frames)** field,
while the per-track fits used the field. The field now controls both. With the
default of 11 nothing changes; if you had lowered or raised it, the ensemble
numbers will differ from before, and the new numbers are the ones the field
describes.

### Interface

The half-finished stepwise workflow widget is gone. Its tab layout was kept,
since walking through the analysis in order is the right shape, and applied to
the original working widgets:

**Import - Locate - Link - Filter - Analyze - Batch**

- The Batch tab reads its settings from the other four tabs rather than
  duplicating the fields. In the old workflow widget the batch fields were a
  second set of controls that could disagree with the ones actually used.
- Parameter files hold every field from all four tabs, keyed by the labels shown
  in the GUI, so they are readable and cannot drift out of step with the
  interface. The previous `ParameterManager` had its own list of parameter names
  which had already diverged from the widgets.
- The panel is inside a scroll area. The Analyze tab is taller than most napari
  dock widgets and its lower controls were being cut off.
- Batch processing reports progress, logs each file, and can be cancelled.
- The Import tab reports file errors in a dialog instead of raising.

### Performance

- Importing the package took 1.76 s, because `__init__.py` imported the
  whole plugin, and napari imports the package as soon as it inspects the reader
  or writer contributions. Exports are now resolved lazily on first use, and the
  import takes 0.07 s. Qt, trackpy, matplotlib and napari are no longer pulled
  in at that point; a test asserts this.
- Result tables were `QTableWidget`s filled cell by cell, which means one
  `QTableWidgetItem` object per cell. A 200,000-row table is 2.4 million
  objects. Replaced with a `QTableView` over a `QAbstractTableModel`, which only
  asks for the cells being painted; the same table now opens in well under a
  second.
- The rainbow track plots drew one matplotlib line per track, or per step for
  the per-step colourings. All segments now go into a single `LineCollection`.
- `remove_outside_mask` looped over `DataFrame.iterrows()`; it is now vectorised
  with numpy indexing.
- Minimum track length filtering used `trackpy.filter_stubs`, which groups with
  a Python callback. Replaced with a `groupby.transform("size")` comparison.
- `fit_all_tracks` locates each track's rows with a sorted index rather than
  rescanning the MSD table once per track.

### Packaging

- `setup.cfg` removed; `pyproject.toml` is the only source of metadata. The two
  had drifted apart, listing different descriptions, classifiers and
  dependencies.
- Dependencies that the code imports but never declared are now declared:
  `gemspa-spt`, `nd2`, `matplotlib`, `pyyaml`. `nd2reader` was declared but the
  code imports `nd2`, which is a different package.
- Upper pins removed. The old `numpy<2.0`, `scikit-image<0.22`,
  `tifffile<2025.0.0` and similar caps conflict with current napari. Resolution
  from PyPI now gives napari 0.7.1, numpy 2.2.6 and trackpy 0.7.
- `requires-python` raised to 3.10, which is what napari itself requires. The
  package claimed 3.8 support that could not have worked.
- Licence declared with PEP 639 (`license` plus `license-files`).
- Manifest `display_name` changed from `Napari-GEMspa-2.0` to `GEMspa`. napari
  shows this under the plugin name, so the old value read as
  "napari-gemspa > Napari-GEMspa-2.0". Writer contributions gained display names
  and their file extensions now include the leading dot.
- `__version__` is read from the installed package metadata instead of being a
  second hard-coded copy of the version number.
- Tests moved from `src/_tests/` to `tests/`. Under `src/` they were installed
  as a top-level `_tests` package in every user's environment.
- The two installer scripts were deleted. They ran a fixed list of `pip install`
  commands with absolute paths from one machine, and `pip install`
  now does the job.
- Removed: stale generated `PKG-INFO`, the checked-in `egg-info` directory, and
  `.DS_Store` files. Added `.gitignore`.
- `sdist` and `wheel` both pass `twine check`.

### Tests

The old test suite did not run: it called `worker.run(state_dict)` and
`worker.update_data`, an API the plugin had already moved away from, and it
needed an `example_data/` folder that is not in the repository.

The suite is now 78 tests that generate their own synthetic movies and
trajectories:

- `tests/test_pipeline.py` - locate, link, filter and both analysis modes,
  including the check that the in-thread fit matches gemspa-spt
- `tests/test_io.py` - reader, writer, parameter files, utility helpers
- `tests/test_batch.py` - folder processing, output naming, error recovery,
  cancellation
- `tests/test_widgets.py` - manifest validity, lazy imports, widget behaviour

Run them with `pytest`. They take about 8 seconds and need no data files or
display.

## 0.0.4 and earlier

The original plugin by Sarah Keegan: a tabbed napari widget wrapping trackpy for
particle localization, linking and filtering, with MSD and diffusion analysis
via gemspa-spt, plus readers and writers for GEMspa, Mosaic, TrackMate and
trackpy trajectory files. The analysis code in this release still descends
directly from that work.

## Notes for maintainers

- This fork is distributed as `napari-gemspa-bazley`, with the import package
  `napari_gemspa_bazley`, so that it can be installed and tested alongside the
  original `napari-gemspa` without the two colliding. To merge back into the lab
  package, four things change together: `name` in `pyproject.toml`, `name` and
  the command id prefix in `napari.yaml`, the `napari.manifest` entry point, and
  the `src/napari_gemspa_bazley/` directory name. The manifest name must always
  equal the distribution name or napari will not find the plugin. Nothing else
  in the code depends on the name; all imports inside the package are relative.
- To list the plugin on the napari hub, push the repository to GitHub and follow
  https://napari.org/stable/plugins/index.html. The manifest already validates
  with `npe2 validate src/napari_gemspa_bazley/napari.yaml`.
- `gemspa-spt` is pinned at `>=0.0.3` and is a small package with a private API
  this plugin no longer relies on. If it gains a version where
  `fit_msd_all_tracks` no longer opens a pool, `_analysis.fit_all_tracks` can go
  back to calling it.
