"""
Verification part 3: the research-question KPIs in the model, and the experiment code.

Model KPIs are recomputed from the agent-level records (collect_group_data=True), so the
check does not reuse the code under test.
Run with: python -m pytest tests/test_part3_kpis_and_experiments.py -q
"""

import math

import numpy as np
import pandas as pd
import pytest

from analysis import experiment, kpis, scenarios
from model import agent_functions
from model.agents import ResidentGroup
from model.model import WaterAccessModel


@pytest.fixture(scope="module")
def recorded_run():
    """A 3-day run with budget and agent-level records."""
    model = WaterAccessModel(total_budget=8, information_share=0.5, simulation_days=3,
                             collect_group_data=True, rng=21)
    while model.running:
        model.step()
    model_table = model.datacollector.get_model_vars_dataframe()
    group_table = model.datacollector.get_agenttype_vars_dataframe(ResidentGroup).reset_index()
    group_table = group_table[group_table["Step"] > 0]  # Skip the starting state.
    return model, model_table, group_table


def test_total_unmet_equals_sum_of_group_unmet(recorded_run):
    """U (m3) = sum over steps and groups of unmet litres / 1000."""
    model, model_table, group_table = recorded_run
    expected = group_table["Unmet water (litres)"].sum() / 1000
    assert model_table["Total unmet water (m3)"].iloc[-1] == pytest.approx(expected)
    assert model.total_unmet_water_m3 == pytest.approx(expected)
    assert model_table["Total unmet water (m3)"].is_monotonic_increasing


def test_need_met_per_profile_and_gap(recorded_run):
    """M_p is volume-weighted over the run; G = M_other - M_elderly."""
    _, model_table, group_table = recorded_run
    met = {}
    for profile_name, rows in group_table.groupby("Profile"):
        met[profile_name] = 100 * (
            1 - rows["Unmet water (litres)"].sum() / rows["Need (litres)"].sum()
        )
        assert model_table[f"Need met over run, {profile_name} (%)"].iloc[-1] == pytest.approx(
            met[profile_name]
        )
    assert model_table["Access gap (pp)"].iloc[-1] == pytest.approx(met["other"] - met["elderly"])


def test_water_per_channel_adds_up_to_collected_water(recorded_run):
    """The four 'Collected via' totals add up to all water collected at points."""
    _, model_table, group_table = recorded_run
    by_channel = sum(model_table[f"Collected via {s} (litres)"].iloc[-1]
                     for s in ("initial", "contact", "broadcast", "new_point", "external"))
    assert by_channel == pytest.approx(group_table["Collected water (litres)"].sum())


def test_no_new_point_water_before_points_have_water():
    """New points open at the end of day 1, so no water comes 'via new_point' before step 5.

    This caught a real bug: R7 relabelled groups after they had collected elsewhere.
    """
    model = WaterAccessModel(total_budget=8, information_share=0.0, simulation_days=2, rng=8)
    for _ in range(4):
        model.step()
    assert model.collected_by_source_litres["new_point"] == 0.0
    while model.running:
        model.step()
    assert model.collected_by_source_litres["new_point"] > 0.0


def test_point_water_balance(recorded_run):
    """At every point: supplied + remaining = available; turned-away and unused are >= 0."""
    model, model_table, _ = recorded_run
    for point, available in model.available_water_litres.items():
        supplied = available - model.remaining_water_litres[point]
        assert supplied >= -1e-9
        assert model.requested_water_litres[point] >= supplied - 1e-6
    assert (model_table["Turned-away water (litres)"] >= -1e-6).all()
    assert (model_table["Unused point water (litres)"] >= -1e-6).all()


def test_coverage_percentages_by_brute_force():
    """'Residents without working point' recomputed with plain distance loops."""
    model = WaterAccessModel(total_budget=4, information_share=0.0, setup_delay_days=0,
                             simulation_days=1, rng=9)
    infra = model.infrastructure
    working = agent_functions.find_working_points(model.municipality)
    for profile_name in model.profiles:
        groups = [g for g in model.groups if g.profile == profile_name]
        without = sum(
            g.population for g in groups
            if not any(infra.distance_m(g.home_junction, p) <= g.walking_distance_m for p in working)
        )
        expected = 100 * without / sum(g.population for g in groups)
        assert model.residents_without_working_point_percent[profile_name] == pytest.approx(expected)


# ---------------------------------------------------------------------------------------
# Experiment code
# ---------------------------------------------------------------------------------------


def test_rq_design_buys_the_specified_points_and_days():
    """Every RQ scenario's M1 result is as in the spec; the reference has no budget."""
    design = experiment.make_scenarios(scenarios.RQ_BASE, scenarios.RQ_SCENARIOS)
    assert design["reference"]["total_budget"] == 0
    expected = {0.0: (8, 0), 0.25: (6, 5), 0.5: (4, 10), 0.75: (2, 15), 1.0: (0, 20)}
    for alpha, (points, days) in expected.items():
        parameters = design[scenarios.alpha_label(alpha)]
        kwargs = experiment.build_model_kwargs(parameters)
        fake = type("M", (), {"model": type("P", (), kwargs)})()
        agent_functions.allocate_budget(fake)
        assert (fake.points_to_open, fake.broadcast_days) == (points, days)


def test_every_experiment_set_is_valid():
    """All experiment sets build without unknown parameters and contain the reference."""
    for name, (base, changes) in scenarios.EXPERIMENTS.items():
        design = experiment.make_scenarios(base, changes)
        assert "reference" in design, name
        assert len(design) == len(changes)


def fake_rq_kpis():
    """Two seeds: reference U = 100/120; alpha 0 U = 90/100; alpha 1 U = 95/125."""
    return pd.DataFrame({
        "scenario": ["reference", "reference", "a0", "a0", "a1", "a1"],
        "seed": [1, 2, 1, 2, 1, 2],
        "total_unmet_m3": [100.0, 120.0, 90.0, 100.0, 95.0, 125.0],
    })


def test_budget_effect_is_paired_by_seed():
    design = {"reference": {"total_budget": 0}, "a0": {"total_budget": 8},
              "a1": {"total_budget": 8}}
    table = kpis.add_budget_effect(fake_rq_kpis(), design)
    effects = table.set_index(["scenario", "seed"])["unmet_avoided_per_budget_unit"]
    assert effects[("a0", 1)] == pytest.approx(10 / 8)
    assert effects[("a0", 2)] == pytest.approx(20 / 8)
    assert effects[("a1", 2)] == pytest.approx(-5 / 8)
    assert math.isnan(effects[("reference", 1)])


def test_paired_differences():
    table = kpis.paired_differences(fake_rq_kpis(), "total_unmet_m3").set_index("scenario")
    assert table.loc["a0", "mean_difference"] == pytest.approx(-15)  # (-10 + -20) / 2
    assert table.loc["a1", "mean_difference"] == pytest.approx(0)  # (-5 + 5) / 2
    assert table.loc["a0", "n"] == 2


def test_research_question_kpis_reduce_reporters_correctly():
    steps = pd.DataFrame({
        "Total unmet water (m3)": [1.0, 3.0],
        "Access gap (pp)": [10.0, 12.0],
        "Turned-away water (litres)": [500.0, 1500.0],
        "Max people per point": [100.0, 300.0],
        "Collected via broadcast (litres)": [0.0, 2000.0],
    })
    values = kpis.research_question_kpis(steps)
    assert values["total_unmet_m3"] == 3.0  # last (cumulative)
    assert values["access_gap_pp"] == 12.0  # last (cumulative)
    assert values["turned_away_m3"] == pytest.approx(2.0)  # sum / 1000
    assert values["max_people_per_point"] == 300.0  # max
    assert values["collected_via_broadcast_m3"] == pytest.approx(2.0)


def test_small_rq_experiment_end_to_end():
    """reference + two alphas, 2 seeds, 1 day: the pipeline produces U and G per run."""
    base = {**scenarios.RQ_BASE, "simulation_days": 1}
    design = experiment.make_scenarios(
        base, {"reference": {"total_budget": 0}, "a0": {"information_share": 0.0},
               "a1": {"information_share": 1.0}}
    )
    results = experiment.run_experiment(design, seeds=[1, 2], progress=False)
    run_kpis = kpis.run_kpis(results)
    for column in ("total_unmet_m3", "access_gap_pp", "need_met_run_elderly_pct"):
        assert run_kpis[column].notna().all()
    # The same seed has the same damage in every scenario (common random numbers).
    start = results[results["step"] == 0].set_index(["scenario", "seed"])["Broken pipes"]
    assert start[("reference", 1)] == start[("a0", 1)] == start[("a1", 1)]
    assert np.isfinite(kpis.add_budget_effect(run_kpis, design)
                       .query("scenario != 'reference'")["unmet_avoided_per_budget_unit"]).all()


def test_point_set_directly_counts_as_external():
    """Code may set known_water_point directly (as the supplied tests do); its water then
    counts as 'external' instead of crashing the per-channel KPI."""
    model = WaterAccessModel(simulation_days=1, rng=13)
    for group in model.groups:
        if group.known_water_point is None and group.reachable_point_distances_m:
            group.known_water_point = next(iter(group.reachable_point_distances_m))
            group.knowledge_source = None
    while model.running:
        model.step()
    assert model.collected_by_source_litres["external"] >= 0.0
