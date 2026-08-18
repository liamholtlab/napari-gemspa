Track single particles through a time-lapse movie and measure how they move.

Open a movie in napari and work through the panel one tab at a time: find the
particles in each frame, join those detections into trajectories, drop the
trajectories you do not want, then fit the mean squared displacement to get a
diffusion coefficient and an anomalous exponent for every track and for the
dataset as a whole. When the settings look right on one movie, the Batch tab
applies exactly those settings to a whole folder and writes the results as CSV.

Particle detection and linking are done with trackpy. The mean squared
displacement fitting uses gemspa-spt. Everything runs inside napari, so no
separate program or command line step is needed.

Measured for each track: mean squared displacement against time lag, diffusion
coefficient, anomalous exponent, R-squared for both fits, step size, radius of
gyration, and track length. Tracks can be drawn coloured by any of these, over a
colour range you choose, so several movies can be compared directly.

Reads TIFF, ND2, LSM and STK movies, and trajectory files from GEMspa, Mosaic,
TrackMate and trackpy. Analysis settings can be saved to a JSON or YAML file and
reloaded, so an analysis can be repeated exactly or handed to someone else.

Written for GEM (genetically encoded multimeric nanoparticle) experiments, but
it works for any single particle tracking movie.

This is a personal fork of napari-gemspa by Andrew Bazley. The original is at
https://github.com/liamholtlab/napari-gemspa
