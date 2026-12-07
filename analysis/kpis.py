"""
Key performance indicators per run, and statistics per scenario.

The model records percentages at every step. A single number per run makes scenarios
easy to compare in a table or box plot. The KPIs below use only the base model's
reporters, so they work for any extension; add your own KPI functions for new reporters.

The first recorded row (step 0) is the starting state before any water is used, where
"Water need met (%)" is 0. All KPIs skip that row.

What is in this file
--------------------
profile_columns()           Finds the per-profile "Water need met, <profile> (%)" columns.
recovery_day()              Day from which a series stays at or above a threshold.
run_kpis()                  One row of KPIs for every (scenario, seed) run.
summarise()                 Mean, standard deviation and 95% confidence interval per scenario.
required_replications()     Number of replications needed for a target precision.

Group 27 additions
------------------
research_question_kpis()    U, G, M_p, water per information channel, crowding, coverage.
attach_parameters()         Adds scenario parameters (e.g. information_share) as columns.
add_budget_effect()         Unmet water avoided per budget unit, paired with the reference.
paired_differences()        Scenario minus reference per seed, with a t confidence interval.
"""

import math
import re

import numpy as np
import pandas as pd
from scipy import stats

NEED_MET = "Water need met (%)"
WITHOUT_POINT = "Groups without a point (%)"
TIME = "Time (days)"
PROFILE_PATTERN = re.compile(r"^Water need met, (.+) \(%\)$")

# Short descriptions of every KPI, for tables and figure labels.
KPI_LABELS = {
    "mean_need_met_pct": "Mean water need met over the run (%)",
    "min_need_met_pct": "Lowest water need met in one step (%)",
    "final_need_met_pct": "Water need met in the last step (%)",
    "recovery_day": "Day from which need met stays at or above the threshold",
    "mean_without_point_pct": "Mean groups without a known point (%)",
    "final_without_point_pct": "Groups without a known point at the end (%)",
    "profile_gap_pct": "Gap in mean need met between best and worst profile (percentage points)",
    # Group 27 research-question KPIs.
    "total_unmet_m3": "Total unmet water need U (m³)",
    "access_gap_pp": "Access gap G = M_other − M_elderly (percentage points)",
    "need_met_run_elderly_pct": "Need met over the run, elderly (%)",
    "need_met_run_other_pct": "Need met over the run, other (%)",
    "unmet_avoided_per_budget_unit": "Unmet water avoided per budget unit (m³)",
    "turned_away_m3": "Water turned away at points (m³)",
    "unused_point_water_m3": "Point water nobody collected (m³)",
    "max_people_per_point": "Most people at one point in one step",
}


def profile_columns(results):
    """Return {profile name: column} for every per-profile need-met column in results."""
    columns = {}
    for column in results.columns:
        match = PROFILE_PATTERN.match(column)
        if match:
            columns[match.group(1)] = column
    return columns


def recovery_day(times, values, threshold):
    """Return the first time from which values stay at or above threshold, or NaN if never.

    Returns times[0] when the series never drops below the threshold.
    """
    times = np.asarray(times, dtype=float)
    values = np.asarray(values, dtype=float)
    below = np.flatnonzero(values < threshold)
    if len(below) == 0:
        return float(times[0])
    last_below = below[-1]
    if last_below == len(values) - 1:
        return math.nan
    return float(times[last_below + 1])


def run_kpis(results, recovery_threshold_pct=95.0):
    """Return one row of KPIs per (scenario, seed) run in a table from run_experiment().

    Per-profile mean need met is added as "mean_need_met_<profile>_pct".
    """
    profiles = profile_columns(results)
    rows = []
    for (scenario, seed), run in results.groupby(["scenario", "seed"], sort=False):
        steps = run[run["step"] > 0]  # Skip the starting state.
        if steps.empty:
            raise ValueError(f"Run {scenario!r}, seed {seed} has no steps after the start.")
        row = {
            "scenario": scenario,
            "seed": seed,
            "mean_need_met_pct": steps[NEED_MET].mean(),
            "min_need_met_pct": steps[NEED_MET].min(),
            "final_need_met_pct": steps[NEED_MET].iloc[-1],
            "recovery_day": recovery_day(steps[TIME], steps[NEED_MET], recovery_threshold_pct),
            "mean_without_point_pct": steps[WITHOUT_POINT].mean(),
            "final_without_point_pct": steps[WITHOUT_POINT].iloc[-1],
        }
        profile_means = {}
        for profile_name, column in profiles.items():
            profile_means[profile_name] = steps[column].mean()
            row[f"mean_need_met_{profile_name}_pct"] = profile_means[profile_name]
        if len(profile_means) > 1:
            row["profile_gap_pct"] = max(profile_means.values()) - min(profile_means.values())
        row.update(research_question_kpis(steps))
        rows.append(row)
    return pd.DataFrame(rows)


# Group 27: research-question KPIs read from the model's own reporters.
# (column pattern, KPI name pattern, how to reduce the steps, scale factor)
_RQ_REDUCTIONS = [
    (r"^Total unmet water \(m3\)$", "total_unmet_m3", "last", 1),  # KPI U
    (r"^Access gap \(pp\)$", "access_gap_pp", "last", 1),  # KPI G
    (r"^Need met over run, (.+) \(%\)$", "need_met_run_{}_pct", "last", 1),  # KPI M_p
    (r"^Collected via (.+) \(litres\)$", "collected_via_{}_m3", "last", 0.001),
    (r"^Turned-away water \(litres\)$", "turned_away_m3", "sum", 0.001),
    (r"^Unused point water \(litres\)$", "unused_point_water_m3", "sum", 0.001),
    (r"^Residents without working point, (.+) \(%\)$", "mean_without_working_point_{}_pct", "mean", 1),
    (r"^Residents beyond 500 m, (.+) \(%\)$", "mean_beyond_500m_{}_pct", "mean", 1),
    (r"^Max people per point$", "max_people_per_point", "max", 1),
    (r"^Points over 250 people$", "mean_points_over_250", "mean", 1),
    (r"^New points open$", "new_points_opened", "last", 1),
]


def research_question_kpis(steps):
    """Return the Group 27 KPIs of one run, for the reporter columns that exist.

    Cumulative reporters (U, M_p, G, collected via ...) are read from the last step.
    Per-step reporters are summed, averaged or maximised over the steps.
    """
    values = {}
    for column in steps.columns:
        for pattern, name, reduction, scale in _RQ_REDUCTIONS:
            match = re.match(pattern, column)
            if not match:
                continue
            kpi_name = name.format(*match.groups())
            series = steps[column]
            if reduction == "last":
                value = series.iloc[-1]
            elif reduction == "sum":
                value = series.sum()
            elif reduction == "mean":
                value = series.mean()
            else:
                value = series.max()
            values[kpi_name] = value * scale
    return values


def attach_parameters(kpis, scenarios, parameter_names):
    """Return the KPI table with one column per named parameter, read from the design."""
    table = kpis.copy()
    for name in parameter_names:
        table[name] = [scenarios[s][name] for s in table["scenario"]]
    return table


def add_budget_effect(kpis, scenarios, reference="reference", kpi="total_unmet_m3"):
    """Add unmet_avoided_per_budget_unit = (U_reference - U) / B, paired by seed.

    U_reference is the same seed's value in the reference scenario (B = 0). The value is
    NaN for scenarios without budget.
    """
    reference_values = kpis[kpis["scenario"] == reference].set_index("seed")[kpi]
    table = kpis.copy()
    effects = []
    for _, row in table.iterrows():
        budget = scenarios[row["scenario"]]["total_budget"]
        if budget > 0 and row["seed"] in reference_values.index:
            effects.append((reference_values[row["seed"]] - row[kpi]) / budget)
        else:
            effects.append(math.nan)
    table["unmet_avoided_per_budget_unit"] = effects
    return table


def paired_differences(kpis, kpi, reference="reference", confidence=0.95):
    """Return per scenario the mean of (scenario - reference) over seeds, with a t CI.

    Pairing by seed removes the large seed-to-seed variation (common random numbers), so
    a difference can be significant even when the scenario CIs overlap. The CI excludes
    0 when the difference is significant at the chosen confidence.
    """
    reference_values = kpis[kpis["scenario"] == reference].set_index("seed")[kpi]
    rows = []
    for scenario, group in kpis.groupby("scenario", sort=False):
        if scenario == reference:
            continue
        paired = group.set_index("seed")[kpi]
        differences = (paired - reference_values.reindex(paired.index)).dropna()
        n = len(differences)
        mean = differences.mean() if n else math.nan
        half_width = (
            stats.t.ppf((1 + confidence) / 2, n - 1) * differences.std(ddof=1) / math.sqrt(n)
            if n > 1
            else math.nan
        )
        rows.append({
            "scenario": scenario,
            "kpi": kpi,
            "mean_difference": mean,
            "ci_low": mean - half_width,
            "ci_high": mean + half_width,
            "n": n,
        })
    return pd.DataFrame(rows)


def summarise(kpis, confidence=0.95):
    """Return mean, std, n and confidence-interval bounds of every KPI per scenario.

    The interval uses Student's t distribution, which suits the small number of
    replications typical for this model. Columns are a two-level index (KPI, statistic).
    """
    value_columns = [c for c in kpis.columns if c not in ("scenario", "seed")]
    summaries = {}
    for scenario, group in kpis.groupby("scenario", sort=False):
        row = {}
        for column in value_columns:
            values = group[column].dropna()
            n = len(values)
            mean = values.mean() if n else math.nan
            std = values.std(ddof=1) if n > 1 else math.nan
            half_width = (
                stats.t.ppf((1 + confidence) / 2, n - 1) * std / math.sqrt(n) if n > 1 else math.nan
            )
            row[(column, "mean")] = mean
            row[(column, "std")] = std
            row[(column, "n")] = n
            row[(column, "ci_low")] = mean - half_width
            row[(column, "ci_high")] = mean + half_width
        summaries[scenario] = row
    table = pd.DataFrame.from_dict(summaries, orient="index")
    table.columns = pd.MultiIndex.from_tuples(table.columns, names=["kpi", "statistic"])
    table.index.name = "scenario"
    return table


def required_replications(values, relative_error=0.05, confidence=0.95, max_n=1000):
    """Return the replications needed so the CI half-width is at most relative_error * mean.

    Uses pilot runs in values (at least 2). This is the usual way to justify a number of
    replications: run a pilot of, say, 10 seeds, then check that n is at least this value.
    Returns 1 when the pilot shows no variation.
    """
    values = np.asarray(values, dtype=float)
    values = values[~np.isnan(values)]
    if len(values) < 2:
        raise ValueError("Need at least 2 pilot values.")
    mean = values.mean()
    std = values.std(ddof=1)
    if std == 0:
        return 1
    if mean == 0:
        raise ValueError("Relative error is undefined for a mean of 0.")
    target = relative_error * abs(mean)
    for n in range(2, max_n + 1):
        half_width = stats.t.ppf((1 + confidence) / 2, n - 1) * std / math.sqrt(n)
        if half_width <= target:
            return n
    return max_n
