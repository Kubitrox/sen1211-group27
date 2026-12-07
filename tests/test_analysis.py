"""
Tests for the analysis package: experiment runner, KPIs, sensitivity designs and plots.

Most tests use small hand-made tables so the expected answer is known exactly. One
test runs a real two-scenario experiment of one day to check the whole pipeline.

Run from the repository folder with: python -m pytest tests/test_analysis.py -q
"""

import math

import matplotlib

matplotlib.use("Agg")
import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from analysis import experiment, kpis, plots, scenarios, sensitivity  # noqa: E402


def fake_results():
    """Return a hand-made results table: two scenarios x two seeds x three steps."""
    rows = []
    need_met = {"a": [0, 50, 100], "b": [0, 80, 90]}
    for scenario, values in need_met.items():
        for seed, offset in ((1, 0), (2, -10)):
            for step, value in enumerate(values):
                met = max(0, value + offset) if step else 0
                rows.append({
                    "scenario": scenario, "seed": seed, "step": step,
                    "Time (days)": step * 0.25,
                    "Water need met (%)": met,
                    "Groups without a point (%)": 10.0 * (2 - step),
                    "Water need met, elderly (%)": met - 5 if step else 0,
                    "Water need met, other (%)": met,
                })
    return pd.DataFrame(rows)


def test_build_model_kwargs_nests_profile_settings():
    kwargs = experiment.build_model_kwargs({
        "simulation_days": 3,
        "profiles.elderly.fraction": 0.3, "profiles.elderly.walking_distance_m": 200,
        "profiles.other.fraction": 0.7, "profiles.other.walking_distance_m": 900,
    })
    assert kwargs == {
        "simulation_days": 3,
        "profiles": {
            "elderly": {"fraction": 0.3, "walking_distance_m": 200},
            "other": {"fraction": 0.7, "walking_distance_m": 900},
        },
    }


def test_make_scenarios_rejects_unknown_parameters():
    with pytest.raises(ValueError, match="typo"):
        experiment.make_scenarios({"a": 1}, {"s": {"typo": 2}})


def test_base_parameters_match_model_defaults():
    """The baseline must reproduce WaterAccessModel's defaults (with 6-hour steps)."""
    import inspect

    from model.model import DEFAULT_PROFILES, WaterAccessModel

    defaults = {
        name: p.default for name, p in inspect.signature(WaterAccessModel).parameters.items()
    }
    kwargs = experiment.build_model_kwargs(scenarios.BASE_PARAMETERS)
    for name, value in kwargs.items():
        expected = DEFAULT_PROFILES if name == "profiles" else defaults[name]
        assert value == expected, name


def test_recovery_day():
    times = [1, 2, 3, 4]
    assert kpis.recovery_day(times, [90, 96, 94, 97], 95) == 4
    assert kpis.recovery_day(times, [96, 97, 98, 99], 95) == 1
    assert math.isnan(kpis.recovery_day(times, [90, 96, 97, 94], 95))


def test_run_kpis_skip_the_starting_state():
    table = kpis.run_kpis(fake_results(), recovery_threshold_pct=95)
    a1 = table[(table["scenario"] == "a") & (table["seed"] == 1)].iloc[0]
    assert a1["mean_need_met_pct"] == pytest.approx(75)  # mean of 50 and 100, step 0 skipped
    assert a1["min_need_met_pct"] == 50
    assert a1["final_need_met_pct"] == 100
    assert a1["recovery_day"] == 0.5
    assert a1["mean_without_point_pct"] == pytest.approx(5)
    assert a1["profile_gap_pct"] == pytest.approx(5)
    assert len(table) == 4


def test_summarise_gives_t_confidence_interval():
    summary = kpis.summarise(kpis.run_kpis(fake_results()))
    a = summary.loc["a", "mean_need_met_pct"]
    assert a["mean"] == pytest.approx(70)  # seeds give 75 and 65
    assert a["n"] == 2
    # t(0.975, 1) = 12.706; std = 7.071; half-width = 12.706 * 7.071 / sqrt(2) = 63.53
    assert a["ci_high"] - a["mean"] == pytest.approx(63.53, rel=1e-3)


def test_required_replications():
    assert kpis.required_replications([50, 50, 50]) == 1
    noisy = kpis.required_replications([40, 60, 45, 55], relative_error=0.05)
    precise = kpis.required_replications([49, 51, 50, 50], relative_error=0.05)
    assert noisy > precise >= 2


def test_oat_design_and_table():
    base = {"x": 1, "y": 10}
    design = sensitivity.oat_scenarios(base, {"x": [0, 1, 2], "y": [10, 20]})
    assert set(design) == {"base", "x=0", "x=2", "y=20"}
    assert design["x=2"] == {"x": 2, "y": 10}
    fake_kpis = pd.DataFrame({"scenario": list(design), "seed": 1, "k": [1, 2, 3, 4]})
    table = sensitivity.oat_table(fake_kpis, base, {"x": [0, 1, 2], "y": [10, 20]})
    assert sorted(table.loc[table["parameter"] == "x", "value"]) == [0, 1, 2]
    assert sorted(table.loc[table["parameter"] == "y", "value"]) == [10, 20]


def test_lhs_design_stays_in_bounds_and_is_reproducible():
    base = {"x": 0.0, "n": 1, "fixed": "keep"}
    bounds = {"x": (0.1, 0.5, "float"), "n": (2, 8, "int")}
    first = sensitivity.lhs_scenarios(base, bounds, 20, seed=1)
    assert first == sensitivity.lhs_scenarios(base, bounds, 20, seed=1)
    for parameters in first.values():
        assert 0.1 <= parameters["x"] <= 0.5
        assert isinstance(parameters["n"], int) and 2 <= parameters["n"] <= 8
        assert parameters["fixed"] == "keep"


def test_sensitivity_indices_find_the_driving_parameter():
    design = {f"s{i}": {"x": float(i), "z": float((i * 7) % 5)} for i in range(20)}
    fake_kpis = pd.DataFrame({"scenario": list(design), "seed": 1,
                              "k": [3 * design[s]["x"] for s in design]})
    indices = sensitivity.sensitivity_indices(fake_kpis, design, ["x", "z"], "k")
    assert indices.index[0] == "x"
    assert indices.loc["x", "spearman_rho"] == pytest.approx(1)
    assert indices.attrs["r_squared"] == pytest.approx(1)


def test_plots_return_figures():
    results = fake_results()
    run_kpis = kpis.run_kpis(results)
    assert plots.plot_time_series(results) is not None
    assert plots.plot_kpi_boxplots(run_kpis) is not None


def test_small_real_experiment_uses_common_seeds():
    """Run two one-day scenarios with two seeds through the whole pipeline."""
    base = {**scenarios.BASE_PARAMETERS, "simulation_days": 1}
    design = experiment.make_scenarios(base, {"baseline": {}, "no_sharing": {"share_information": False}})
    results = experiment.run_experiment(design, seeds=[1, 2], progress=False)
    # 2 scenarios x 2 seeds x (1 start row + 4 six-hour steps)
    assert len(results) == 2 * 2 * 5
    # Same seed => same starting state in both scenarios (common random numbers).
    start = results[results["step"] == 0].set_index(["scenario", "seed"])
    assert start.loc[("baseline", 1), "Broken pipes"] == start.loc[("no_sharing", 1), "Broken pipes"]
    run_kpis = kpis.run_kpis(results)
    assert set(run_kpis["scenario"]) == {"baseline", "no_sharing"}
    assert run_kpis["mean_need_met_pct"].between(0, 100).all()
