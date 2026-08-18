# napari-gemspa-bazley

A napari plugin for single particle tracking and diffusion analysis.

This is a personal fork of [liamholtlab/napari-gemspa](https://github.com/liamholtlab/napari-gemspa),
rewritten and maintained by Andrew Bazley. It is published under a separate name
so it can be installed and tested alongside the original. The intention is to
merge these changes back into the lab package once they have been reviewed. See
[CHANGELOG.md](CHANGELOG.md) for what differs from the original.

You open a time-lapse movie in napari, find the particles in every frame, join
those detections into trajectories, remove the trajectories you do not want, and
measure how far the particles moved. The plugin then reports a diffusion
coefficient and an anomalous exponent for each track and for the dataset as a
whole. Once the settings work on one movie, the same settings can be applied to
a folder of movies without further input.

It was written for GEM (genetically encoded multimeric nanoparticle) experiments
but works for any single particle tracking movie.

## What it does

Particle detection and linking use [trackpy](https://soft-matter.github.io/trackpy/).
The mean squared displacement fitting uses
[gemspa-spt](https://pypi.org/project/gemspa-spt/). Everything runs inside
napari; no other program or command line tool is needed.

Measurements produced for each track:

- Mean squared displacement against time lag
- Diffusion coefficient (D) from a straight-line fit of MSD against time lag
- Anomalous exponent (alpha) and generalised coefficient (K) from a log-log fit
- R-squared for both fits, so you can tell a good fit from a bad one
- Step size between consecutive frames
- Radius of gyration
- Track length and the frames it spans

The same fits are also applied to the ensemble-averaged MSD across all tracks.

## Installation

Requires Python 3.10 or later and napari 0.5 or later.

```bash
pip install napari-gemspa-bazley
```

Or straight from this repository, which does not require a PyPI release:

```bash
pip install git+https://github.com/andrewbazley/napari-gemspa
```

To install from a local checkout:

```bash
pip install -e .
```

The optional `speed` extra installs numba, which trackpy uses to run particle
refinement faster:

```bash
pip install "napari-gemspa-bazley[speed]"
```

Start napari and open the panel from **Plugins > napari-gemspa-bazley > GEMspa**.

## Using the plugin

The panel has six tabs, in the order you would normally work through them. The
drop-down menus above the tabs choose which napari layer each step reads from;
only the ones the current step needs are shown.

### Import

Opens movies (TIFF, ND2, LSM, STK), labelled masks, and trajectory files saved
by GEMspa, Mosaic, TrackMate or trackpy. Movies can also be opened through
napari's own **File > Open** menu.

A labelled mask restricts the analysis to a region of the image. The Import tab
can create a blank mask layer for the selected movie, which you then paint using
napari's label tools.

### Locate

Finds particles in every frame and adds them as a points layer.

- **Diameter** is the only required setting. Give the particle diameter in
  pixels, rounded up to the nearest odd number.
- **Min mass** rejects dim detections. Raise it if noise is being picked up.
- **Frame start** and **Frame end** limit the analysis to part of the movie.
  Leave both blank to use all frames.
- **Process only current frame** runs on the frame currently shown in napari,
  which is the quickest way to check whether the settings are right.

A plot of the mass histogram and the sub-pixel bias opens with the results. If
the sub-pixel histograms have a strong peak at 0 or 0.5, the diameter is
probably wrong.

### Link

Joins detections into trajectories and adds them as a tracks layer.

- **Link range** is the furthest a particle may move between frames, in pixels.
  Too large a value produces incorrect links in crowded images.
- **Memory** is how many frames a particle may go missing and still be
  reconnected to the same track.
- **Min frames** discards trajectories shorter than this.

### Filter

Removes trajectories using the appearance of their particles, averaged over the
whole track: mass, size and eccentricity, plus a minimum track length. A track
is kept or removed as a whole, never partly.

### Analyze

Fits the MSD and adds an analyzed tracks layer, a results table and plots.

- **Microns per px** and **Time lag (sec)** are the pixel size and the frame
  interval. Both are required, and the diffusion coefficients are meaningless
  without them.
- **Min track len for fit (frames)** ignores tracks that are too short to fit
  reliably.
- **Max time lag for fit (frames)** is how much of the MSD curve to fit. The
  early part of the curve is the best determined, so this is normally a small
  number.
- **Fit with error term** adds a localisation-error offset to the linear fit.
- **Process all tracks** analyses the whole dataset. Turn it off and give a
  **Track id** to inspect one trajectory in detail.

The checkboxes at the bottom draw the tracks coloured by a chosen result, such
as the diffusion coefficient. For D and alpha you can set the range the colour
scale covers, which makes several movies comparable with each other.

### Batch

Applies the settings from the Locate, Link, Filter and Analyze tabs to every
movie in a folder. There are no separate settings to fill in here, so what you
tuned on a single movie is exactly what the batch run uses.

Choose an input folder and an output folder, then run. For each movie the plugin
writes CSV files named after that movie:

| File | Contents |
| --- | --- |
| `<movie>_points.csv` | Every detected particle |
| `<movie>_tracks.csv` | The filtered trajectories |
| `<movie>_msd_results.csv` | One row per track with D, alpha and the other measurements |
| `<movie>_ensemble_fit.csv` | The ensemble-averaged fit for that movie |

Movies in subfolders keep the subfolder name in their output files, so results
from different conditions cannot overwrite each other. If one movie fails, the
error is written to the log and the rest are still processed. **Cancel** stops
after the movie currently being processed.

### Saving and reusing settings

**Save parameters** in the Batch tab writes every field from all four analysis
tabs to a JSON or YAML file. **Load parameters** puts them back. The file uses
the same labels as the GUI, so it is readable and can be edited by hand, kept
alongside the results, or shared with a colleague to reproduce an analysis.

## Saving results

Layers can be saved from napari's **File > Save Selected Layers** menu. Points
and tracks layers are written as CSV, tab-delimited text or TSV, chosen by the
file extension.

Two columns are deliberately left blank in saved track files: measurements that
need a previous frame are blank on the first frame of each track, and the fit
results are blank for tracks that were too short to fit. This is so the file
does not report zeros that could be mistaken for measurements.

Result tables and plots opened by the plugin have their own save buttons.

## Notes on performance

- Particle detection is the slowest step. Use **Process only current frame**
  while choosing settings, and restrict the frame range on long movies.
- Installing numba (the `speed` extra) makes trackpy noticeably faster.
- Analysis runs on a background thread, so napari stays usable while it works.
- Result tables load only the rows on screen, so tables with hundreds of
  thousands of rows open immediately.

## Development

```bash
pip install -e ".[dev]"
pytest
```

The tests build their own synthetic movies and trajectories, so no sample data
files are needed. Widget tests use napari's GUI-free `ViewerModel` and run
headless.

Repository layout:

```
src/napari_gemspa_bazley/
  _analysis.py                  MSD and diffusion maths, no GUI code
  _batch_processor.py           folder processing
  _gemspa_analyze_widget.py     Analyze tab
  _gemspa_batch_widget.py       Batch tab
  _gemspa_data_views.py         plot and table windows
  _gemspa_file_import_widget.py Import tab and file reading
  _gemspa_filter_links_widget.py Filter tab
  _gemspa_link_widget.py        Link tab
  _gemspa_locate_widget.py      Locate tab
  _gemspa_plugin.py             the dock widget napari shows
  _gemspa_widget.py             shared widget and worker base classes
  _parameters.py                parameter files
  _reader.py, _writer.py        napari reader and writer contributions
  napari.yaml                   plugin manifest
tests/                          test suite
CHANGELOG.md                    development history
```

## License

BSD-3-Clause. See [LICENSE](LICENSE).

## Authors

Andrew Bazley and Sarah Keegan, NYU Langone Health.
