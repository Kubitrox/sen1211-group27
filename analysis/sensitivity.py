"""
Sensitivity-analysis designs and indices.

Two designs are provided:

* One factor at a time (OAT): each parameter is varied over a list of values while the
  others stay at the base. Easy to read and plot, but it misses interactions.
* Latin hypercube sampling (LHS): all parameters vary together, spread evenly over their
  ranges. Indices then show how much each parameter explains of a KPI's variation.

Both designs produce ordinary scenarios, so they run with experiment.run_experiment()
and are summarised with kpis.run_kpis(). Sobol indices (as in EMA Workbench / SALib)
need far more runs and an extra package; the rank-correlation and standardised
regression indices here are a cheaper first look.

What is in this file
--------------------
oat_scenarios()          OAT design as named scenarios "parameter=value".
lhs_scenarios()          LHS design as named scenarios "lhs_000", "lhs_001", ...
oat_table()              Adds the varied parameter and its value to a KPI table.
sensitivity_indices()    Spearman rank correlation and standardised regression coefficients.
"""

import numpy as np
import pandas as pd
from scipy import stats
from scipy.stats import qmc


def oat_scenarios(base_parameters, ranges):
    """Return {"parameter=value": parameters} for every value in ranges, plus "base".

    The base scenario is included once, so the base value of each parameter is not
    run twice.
    """
    scenarios = {"base": dict(base_parameters)}
    for name, values in ranges.items():
        if name not in base_parameters:
            raise ValueError(f"{name!r} is not in the base parameters.")
        for value in values:
            if value == base_parameters[name]:
                continue  # Same as the base scenario.
            scenarios[f"{name}={value}"] = {**base_parameters, name: value}
    return scenarios


def lhs_scenarios(base_parameters, bounds, number_of_samples, seed=0):
    """Return {"lhs_###": parameters} sampled by Latin hypercube within bounds.

    bounds maps a parameter name to (low, high, kind), where kind is "float" or "int".
    """
    names = list(bounds)
    for name in names:
        if name not in base_parameters:
            raise ValueError(f"{name!r} is not in the base parameters.")
    sampler = qmc.LatinHypercube(d=len(names), rng=np.random.default_rng(seed))
    unit_samples = sampler.random(number_of_samples)
    lows = np.array([bounds[name][0] for name in names], dtype=float)
    highs = np.array([bounds[name][1] for name in names], dtype=float)
    samples = qmc.scale(unit_samples, lows, highs)

    scenarios = {}
    for index, sample in enumerate(samples):
        parameters = dict(base_parameters)
        for name, value in zip(names, sample):
            kind = bounds[name][2]
            parameters[name] = int(round(value)) if kind == "int" else float(value)
        scenarios[f"lhs_{index:03d}"] = parameters
    return scenarios


def oat_table(kpis, base_parameters, ranges):
    """Return the KPI table with columns "parameter" and "value" for an OAT experiment.

    Rows of the base scenario are repeated once for every parameter, at its base value,
    so each parameter's line in a plot passes through the base case.
    """
    rows = []
    for _, row in kpis.iterrows():
        scenario = row["scenario"]
        if scenario == "base":
            for name in ranges:
                rows.append({**row, "parameter": name, "value": base_parameters[name]})
        else:
            name, _ = scenario.split("=", 1)
            # Read the value back from the range list to keep its original type.
            value = next(v for v in ranges[name] if f"{name}={v}" == scenario)
            rows.append({**row, "parameter": name, "value": value})
    return pd.DataFrame(rows)


def sensitivity_indices(kpis, scenarios, parameter_names, kpi):
    """Return per parameter: Spearman rho with p-value, and standardised regression coefficient.

    kpis        One row per run (from kpis.run_kpis()), with a "scenario" column.
    scenarios   The design used, to look up each run's parameter values.
    kpi         The KPI column to explain.

    The regression R^2 is stored in ``table.attrs["r_squared"]`` of the returned frame.
    When R^2 is low, the model is strongly non-linear or interactive and the standardised
    coefficients should not be trusted on their own.
    """
    x = pd.DataFrame(
        [{name: scenarios[s][name] for name in parameter_names} for s in kpis["scenario"]]
    ).astype(float)
    y = kpis[kpi].astype(float).to_numpy()

    rows = []
    for name in parameter_names:
        rho, p_value = stats.spearmanr(x[name], y)
        rows.append({"parameter": name, "spearman_rho": rho, "spearman_p": p_value})
    table = pd.DataFrame(rows).set_index("parameter")

    # Standardised regression: regress the standardised KPI on standardised parameters.
    x_std = (x - x.mean()) / x.std(ddof=0)
    y_std = (y - y.mean()) / y.std(ddof=0)
    design = np.column_stack([np.ones(len(y_std)), x_std.to_numpy()])
    coefficients, _, _, _ = np.linalg.lstsq(design, y_std, rcond=None)
    predicted = design @ coefficients
    r_squared = 1 - np.sum((y_std - predicted) ** 2) / np.sum(y_std**2)
    table["src"] = coefficients[1:]
    table = table.sort_values("src", key=np.abs, ascending=False)
    table.attrs["r_squared"] = float(r_squared)
    return table
