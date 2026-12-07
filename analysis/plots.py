"""
Report figures for experiments and sensitivity analyses.

Every figure has labelled axes with units, a legend where needed and a title, as the
assignment's rubric asks. Each function returns the matplotlib Figure so you can adjust
it or save it with fig.savefig(path, dpi=200, bbox_inches="tight").

What is in this file
--------------------
plot_time_series()        Mean over seeds with a 95% confidence band, one line per scenario.
plot_kpi_boxplots()       Distribution of one KPI over seeds, one box per scenario.
plot_oat()                OAT sensitivity: KPI mean and 95% CI against each parameter's value.
plot_sensitivity_bars()   Bar chart of sensitivity indices from sensitivity_indices().
plot_kpi_vs_parameter()   Group 27: KPI against information_share (alpha), one line per
                          cost ratio / weight / compliance, with the B = 0 reference.
"""

import math

import matplotlib.pyplot as plt
import numpy as np
from scipy import stats

from analysis.kpis import KPI_LABELS, NEED_MET, TIME


def _confidence_half_width(values, confidence=0.95):
    """Return the t-based half-width of the confidence interval of the mean (0 for n < 2)."""
    n = len(values)
    if n < 2:
        return 0.0
    return stats.t.ppf((1 + confidence) / 2, n - 1) * np.std(values, ddof=1) / math.sqrt(n)


def plot_time_series(results, column=NEED_MET, scenarios=None, title=None, skip_start=True):
    """Plot column over time: mean over seeds and 95% confidence band per scenario."""
    if scenarios is None:
        scenarios = list(dict.fromkeys(results["scenario"]))
    data = results[results["step"] > 0] if skip_start else results
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for scenario in scenarios:
        by_time = data[data["scenario"] == scenario].groupby(TIME)[column]
        mean = by_time.mean()
        half_width = by_time.apply(lambda v: _confidence_half_width(v.to_numpy()))
        low, high = (mean - half_width).to_numpy(), (mean + half_width).to_numpy()
        if "(%)" in column:  # A percentage cannot leave 0-100, so clip the drawn band.
            low, high = np.clip(low, 0, 100), np.clip(high, 0, 100)
        ax.plot(mean.index, mean.to_numpy(), label=scenario)
        ax.fill_between(mean.index, low, high, alpha=0.2)
    n_seeds = results.groupby("scenario")["seed"].nunique().min()
    ax.set_xlabel("Time (days)")
    ax.set_ylabel(column)
    ax.set_title(title or f"{column} over time (mean and 95% CI, {n_seeds} seeds)")
    ax.grid(alpha=0.3)
    ax.legend(title="Scenario")
    fig.tight_layout()
    return fig


def plot_kpi_boxplots(kpis, kpi="mean_need_met_pct", scenarios=None, title=None):
    """Plot the distribution of one KPI over seeds as one box per scenario."""
    if scenarios is None:
        scenarios = list(dict.fromkeys(kpis["scenario"]))
    values = [kpis.loc[kpis["scenario"] == s, kpi].dropna().to_numpy() for s in scenarios]
    fig, ax = plt.subplots(figsize=(max(6, 1.3 * len(scenarios)), 4.5))
    ax.boxplot(values, showmeans=True)
    ax.set_xticks(range(1, len(scenarios) + 1), scenarios, rotation=20, ha="right")
    ax.set_xlabel("Scenario")
    ax.set_ylabel(KPI_LABELS.get(kpi, kpi))
    ax.set_title(title or f"{KPI_LABELS.get(kpi, kpi)} per scenario")
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    return fig


def plot_oat(oat_kpis, kpi="mean_need_met_pct", title=None):
    """Plot an OAT table (from sensitivity.oat_table): one panel per varied parameter."""
    parameters = list(dict.fromkeys(oat_kpis["parameter"]))
    columns = min(3, len(parameters))
    rows = math.ceil(len(parameters) / columns)
    fig, axes = plt.subplots(rows, columns, figsize=(4.2 * columns, 3.4 * rows), squeeze=False)
    for ax, parameter in zip(axes.flat, parameters):
        grouped = oat_kpis[oat_kpis["parameter"] == parameter].groupby("value")[kpi]
        means = grouped.mean()
        errors = grouped.apply(lambda v: _confidence_half_width(v.dropna().to_numpy()))
        ax.errorbar(means.index, means.to_numpy(), yerr=errors.to_numpy(), marker="o", capsize=3)
        ax.set_xlabel(parameter)
        ax.set_ylabel(KPI_LABELS.get(kpi, kpi), fontsize=8)
        ax.grid(alpha=0.3)
    for ax in list(axes.flat)[len(parameters):]:
        ax.set_visible(False)
    fig.suptitle(title or f"One-factor-at-a-time sensitivity of {kpi} (mean and 95% CI)")
    fig.tight_layout()
    return fig


def plot_kpi_vs_parameter(
    kpis, x, kpi, group_by=None, reference_kpis=None, x_label=None, title=None
):
    """Plot a KPI's mean and 95% CI against a parameter, one line per value of group_by.

    kpis            KPI table with parameter columns (kpis.attach_parameters()).
    reference_kpis  Optional KPI rows of the reference run (B = 0); its mean is drawn as
                    a dashed horizontal line with a shaded 95% CI.
    For the RQ: x = "information_share", kpi = "total_unmet_m3" or "access_gap_pp",
    group_by = "cost_per_broadcast_day" (or a weight/compliance column).
    """
    fig, ax = plt.subplots(figsize=(7, 4.5))
    groups = [(None, kpis)] if group_by is None else list(kpis.groupby(group_by, sort=True))
    for value, data in groups:
        by_x = data.groupby(x)[kpi]
        means = by_x.mean()
        errors = by_x.apply(lambda v: _confidence_half_width(v.dropna().to_numpy()))
        label = None if group_by is None else f"{group_by} = {value:g}"
        ax.errorbar(means.index, means.to_numpy(), yerr=errors.to_numpy(), marker="o",
                    capsize=3, label=label)
    if reference_kpis is not None and len(reference_kpis):
        values = reference_kpis[kpi].dropna().to_numpy()
        mean, half_width = values.mean(), _confidence_half_width(values)
        ax.axhline(mean, color="grey", linestyle="--", label="reference (B = 0)")
        ax.axhspan(mean - half_width, mean + half_width, color="grey", alpha=0.15)
    ax.set_xlabel(x_label or x)
    ax.set_ylabel(KPI_LABELS.get(kpi, kpi))
    n_seeds = kpis["seed"].nunique()
    ax.set_title(title or f"{KPI_LABELS.get(kpi, kpi)} (mean and 95% CI, {n_seeds} seeds)",
                 fontsize=10)
    ax.grid(alpha=0.3)
    if group_by is not None or reference_kpis is not None:
        ax.legend()
    fig.tight_layout()
    return fig


def plot_sensitivity_bars(indices, column="src", title=None):
    """Plot sensitivity indices (from sensitivity_indices) as horizontal bars."""
    fig, ax = plt.subplots(figsize=(7, 0.5 * len(indices) + 1.5))
    ax.barh(indices.index[::-1], indices[column].to_numpy()[::-1])
    ax.axvline(0, color="black", linewidth=0.8)
    names = {"src": "Standardised regression coefficient", "spearman_rho": "Spearman rank correlation"}
    ax.set_xlabel(names.get(column, column))
    r_squared = indices.attrs.get("r_squared")
    subtitle = f" (regression R² = {r_squared:.2f})" if r_squared is not None else ""
    ax.set_title((title or "Sensitivity indices") + subtitle)
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    return fig
