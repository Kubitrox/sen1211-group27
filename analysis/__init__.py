"""
Experiment, sensitivity-analysis and plotting tools for the water-access model.

This package does not change the model. It only creates models, runs them and
analyses the recorded results, so it keeps working when the model in model/ is extended.

Modules
-------
scenarios.py    Base parameters, the seed list and example scenario / sensitivity designs.
experiment.py   Run named scenarios with common seeds (optionally in parallel) and
                collect one tidy table of all runs.
kpis.py         Per-run key performance indicators and per-scenario statistics.
sensitivity.py  One-factor-at-a-time and Latin-hypercube designs and sensitivity indices.
plots.py        Figures for reports: time series with confidence bands, box plots,
                sensitivity plots.
"""
