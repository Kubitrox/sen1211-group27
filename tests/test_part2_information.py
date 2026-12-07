"""
Verification part 2: working points (M4), broadcasts (M5), the resident response (R5)
and the proposed compliance and urgency rules.

Run with: python -m pytest tests/test_part2_information.py -q
"""

from types import SimpleNamespace

import pytest

from model import agent_functions
from model.model import DEFAULT_PROFILES, WaterAccessModel


def profiles_with(reach=None, compliance=None):
    """Return DEFAULT_PROFILES with the same reach and/or compliance for both profiles."""
    profiles = {name: dict(settings) for name, settings in DEFAULT_PROFILES.items()}
    for settings in profiles.values():
        if reach is not None:
            settings["broadcast_reach"] = reach
        if compliance is not None:
            settings["compliance"] = compliance
    return profiles


def test_working_points_are_points_with_flow():
    """M4 lists exactly the points with a flow above 0.000001 L/h."""
    model = WaterAccessModel(simulation_days=1, rng=1)
    flows = model.infrastructure.current_point_flow_litres_per_hour
    working = agent_functions.find_working_points(model.municipality)
    assert set(working) == {p for p, f in flows.items() if f > 0.000001}


def test_one_broadcast_per_day_until_days_run_out():
    """alpha = 1, B = 8: 20 broadcast days = day 0 at set-up, then days 1-19."""
    model = WaterAccessModel(total_budget=8, information_share=1.0, simulation_days=20,
                             time_step_hours=24, rng=2)
    assert model.municipality.broadcast_days == 20
    assert model.municipality.broadcast_days_left == 19  # Day 0 used at set-up.
    left = []
    while model.running:
        model.step()
        left.append(model.municipality.broadcast_days_left)
    assert left[:3] == [18, 17, 16]
    assert left[18] == 0 and left[-1] == 0


def test_full_reach_moves_every_eligible_group_to_its_nearest_working_point():
    """reach = 1, compliance = 1: after the day-0 broadcast, every group that can reach a
    working point knows the nearest one, unless it already knew a working point."""
    reference = WaterAccessModel(simulation_days=1, rng=3)  # Same seed, no broadcast.
    model = WaterAccessModel(total_budget=8, information_share=1.0, simulation_days=1,
                             profiles=profiles_with(reach=1.0), rng=3)
    working = set(agent_functions.find_working_points(model.municipality))
    before = {g.unique_id: g.known_water_point for g in reference.groups}
    for group in model.groups:
        reachable_working = {p: d for p, d in group.reachable_point_distances_m.items()
                             if p in working}
        if before[group.unique_id] in working:
            assert group.known_water_point == before[group.unique_id]  # Unchanged.
        elif reachable_working:
            assert group.known_water_point == agent_functions.find_nearest_point(reachable_working)
            assert group.knowledge_source == "broadcast"
        else:
            assert group.known_water_point == before[group.unique_id]


@pytest.mark.parametrize("reach, compliance", [(0.0, 1.0), (1.0, 0.0)])
def test_no_reach_or_no_compliance_means_no_broadcast_learning(reach, compliance):
    """Nobody learns from a broadcast that reaches nobody or that nobody acts on."""
    model = WaterAccessModel(total_budget=8, information_share=1.0, simulation_days=2,
                             profiles=profiles_with(reach, compliance), rng=4)
    while model.running:
        model.step()
        assert all(g.knowledge_source != "broadcast" for g in model.groups)


def test_reach_frequency_matches_probability():
    """Over many groups the share reached is close to broadcast_reach (elderly 0.25, other 0.5)."""
    model = WaterAccessModel(total_budget=8, information_share=1.0, simulation_days=1, rng=5)
    for profile_name, expected in (("elderly", 0.25), ("other", 0.5)):
        groups = [g for g in model.groups if g.profile == profile_name]
        share = sum(g.reached_by_broadcast for g in groups) / len(groups)
        assert share == pytest.approx(expected, abs=0.05)


def test_compliance_does_not_change_reach_draws():
    """Reach draws are the same with any compliance (common random numbers)."""
    reached = []
    for compliance in (0.5, 1.0):
        model = WaterAccessModel(total_budget=8, information_share=1.0, simulation_days=1,
                                 profiles=profiles_with(compliance=compliance), rng=6)
        reached.append([g.reached_by_broadcast for g in model.groups])
    assert reached[0] == reached[1]


# ---------------------------------------------------------------------------------------
# Proposed urgency rule (off by default)
# ---------------------------------------------------------------------------------------


def test_tolerance_share_interpolates_and_clamps():
    curve = [(0, 1.0), (2, 0.6), (4, 0.2)]
    assert agent_functions.tolerance_share(curve, 0) == 1.0
    assert agent_functions.tolerance_share(curve, 1) == pytest.approx(0.8)
    assert agent_functions.tolerance_share(curve, 3) == pytest.approx(0.4)
    assert agent_functions.tolerance_share(curve, 10) == 0.2


def test_readiness_to_act_formula():
    """p_act = p_base + (1 - p_base) * (1 - S(days_short)); p_base = 1 gives 1."""
    curve = [(0, 1.0), (4, 0.2)]
    group = SimpleNamespace(days_short=2, model=SimpleNamespace(
        urgency_base_probability=0.5, tolerance_curve=curve))
    assert agent_functions.readiness_to_act(group) == pytest.approx(0.5 + 0.5 * (1 - 0.6))
    group.model.urgency_base_probability = 1.0
    assert agent_functions.readiness_to_act(group) == 1.0


def test_days_short_counts_consecutive_days():
    group = SimpleNamespace(days_short=0, short_today=True)
    agent_functions.update_days_short(group)
    assert (group.days_short, group.short_today) == (1, False)
    group.short_today = True
    agent_functions.update_days_short(group)
    assert group.days_short == 2
    agent_functions.update_days_short(group)  # A day without shortage resets the count.
    assert group.days_short == 0


def test_urgency_needs_a_tolerance_curve():
    with pytest.raises(ValueError, match="tolerance_curve"):
        WaterAccessModel(urgency_base_probability=0.5)
    with pytest.raises(ValueError, match="tolerance_curve"):
        WaterAccessModel(urgency_base_probability=0.5, tolerance_curve=[(0, 1.0), (0, 0.5)])


def test_urgency_model_runs_with_a_curve():
    """A placeholder curve (not from the paper) only checks that the rule runs."""
    model = WaterAccessModel(total_budget=8, information_share=1.0, simulation_days=2,
                             urgency_base_probability=0.3,
                             tolerance_curve=[(0, 1.0), (3, 0.5), (7, 0.1)], rng=7)
    while model.running:
        model.step()
    assert max(g.days_short for g in model.groups) >= 1
