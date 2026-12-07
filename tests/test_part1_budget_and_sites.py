"""
Verification part 1: the budget split (M1), site choice (M2), opening (M3) and R7.

Also checks that total_budget = 0 leaves the base model unchanged.
Run with: python -m pytest tests/test_part1_budget_and_sites.py -q
"""

from types import SimpleNamespace

import numpy as np
import pytest

from model import agent_functions, model_functions
from model.model import WaterAccessModel


def run_to_end(model):
    """Step the model until it stops and return it."""
    while model.running:
        model.step()
    return model


def fake_municipality(budget, alpha, cost_point=1, cost_day=0.4):
    """Return an object with just what allocate_budget reads."""
    model = SimpleNamespace(
        total_budget=budget,
        information_share=alpha,
        cost_per_point=cost_point,
        cost_per_broadcast_day=cost_day,
    )
    return SimpleNamespace(model=model)


# ---------------------------------------------------------------------------------------
# M1: budget split
# ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "alpha, points, days",
    [(0.0, 8, 0), (0.25, 6, 5), (0.5, 4, 10), (0.75, 2, 15), (1.0, 0, 20)],
)
def test_budget_split_matches_formalisation_table(alpha, points, days):
    """B = 8, c_point = 1, c_day = 0.4 gives the (points, days) listed in the spec."""
    municipality = fake_municipality(8, alpha)
    agent_functions.allocate_budget(municipality)
    assert (municipality.points_to_open, municipality.broadcast_days) == (points, days)
    assert municipality.broadcast_days_left == days


def test_budget_split_rounds_before_floor():
    """0.3 / 0.1 is 2.9999... in floating point; the spec says it must give 3."""
    municipality = fake_municipality(0.3, 1.0, cost_day=0.1)
    agent_functions.allocate_budget(municipality)
    assert municipality.broadcast_days == 3


def test_budget_split_never_overspends():
    """Points and days bought never cost more than the budget."""
    for budget in (0, 1, 3.7, 8, 13):
        for alpha in np.linspace(0, 1, 11):
            for cost_day in (0.2, 0.4, 0.8):
                m = fake_municipality(budget, alpha, cost_day=cost_day)
                agent_functions.allocate_budget(m)
                spent = m.points_to_open * 1 + m.broadcast_days * cost_day
                assert spent <= budget + 1e-9


# ---------------------------------------------------------------------------------------
# B = 0 is the base model
# ---------------------------------------------------------------------------------------


def test_zero_budget_does_nothing_and_alpha_is_irrelevant():
    """With B = 0 no points open, no broadcast is sent, and alpha changes nothing."""
    runs = [
        run_to_end(WaterAccessModel(total_budget=0, information_share=a, simulation_days=2, rng=5))
        for a in (0.0, 1.0)
    ]
    for model in runs:
        assert model.municipality.planned_sites == []
        assert model.municipality.broadcast_days == 0
        assert all(g.knowledge_source != "broadcast" for g in model.groups)
    series = [m.datacollector.get_model_vars_dataframe()["Water need met (%)"].tolist() for m in runs]
    assert series[0] == series[1]


# ---------------------------------------------------------------------------------------
# M2: site choice
# ---------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def planned_model():
    """A model with 8 new points planned (alpha = 0), not yet stepped."""
    return WaterAccessModel(total_budget=8, information_share=0.0, simulation_days=3, rng=11)


def test_sites_are_valid_candidates(planned_model):
    """Planned sites are distinct, populated, without a point, with enough supply."""
    model = planned_model
    sites = model.municipality.planned_sites
    assert 0 < len(sites) <= 8
    assert len(set(sites)) == len(sites)
    data = model.infrastructure.resident_data
    population = dict(zip(data["junction"], data["population"]))
    initial_points = {p for p, origin in model.point_origin.items() if origin == "initial"}
    for site in sites:
        assert population[site] > 0
        assert site not in initial_points
        assert model.infrastructure.home_supply_fraction[site] >= model.min_site_supply_fraction


def brute_force_first_site(model):
    """Recompute M2's first choice with plain loops, independent of the sparse code."""
    infra = model.infrastructure
    working = [p for p in infra.water_points if infra.current_point_flow_litres_per_hour[p] > 1e-6]
    uncovered = [
        g for g in model.groups
        if not any(infra.distance_m(g.home_junction, p) <= g.walking_distance_m for p in working)
    ]
    data = infra.resident_data
    candidates = sorted(
        j for j, pop in zip(data["junction"], data["population"])
        if pop > 0 and j not in infra.water_points
        and infra.home_supply_fraction[j] >= model.min_site_supply_fraction
    )
    coordinates = np.array([infra.coordinates[j] for j in candidates])
    scores = np.zeros(len(candidates))
    for g in uncovered:
        home = np.array(infra.coordinates[g.home_junction])
        within = np.hypot(*(coordinates - home).T) <= g.walking_distance_m
        weight = model.profiles[g.profile].get("priority_weight", 1.0)
        scores[within] += g.population * weight
    return candidates[int(np.argmax(scores))], scores.max()


def test_first_site_maximises_uncovered_population():
    """The first planned site covers the most uncovered residents (checked by brute force).

    Uses a fresh model before any point has opened, because the brute force needs the
    initial set of points.
    """
    model = WaterAccessModel(total_budget=1, information_share=0.0, simulation_days=1, rng=11)
    expected_site, expected_score = brute_force_first_site(model)
    assert expected_score > 0
    assert model.municipality.planned_sites == [expected_site]


def test_elderly_weight_never_lowers_elderly_coverage():
    """A higher elderly priority weight covers at least as many elderly residents."""
    coverage = []
    for weight in (1.0, 4.0):
        profiles = {
            "elderly": {"fraction": 0.25, "walking_distance_m": 300, "broadcast_reach": 0.25,
                        "priority_weight": weight},
            "other": {"fraction": 0.75, "walking_distance_m": 1000, "broadcast_reach": 0.5},
        }
        model = WaterAccessModel(total_budget=4, information_share=0.0, setup_delay_days=0,
                                 profiles=profiles, simulation_days=1, rng=2)
        coverage.append(model.residents_without_working_point_percent["elderly"])
    assert coverage[1] <= coverage[0] + 1e-9


# ---------------------------------------------------------------------------------------
# M3: opening and R7
# ---------------------------------------------------------------------------------------


def test_points_open_on_the_setup_day():
    """With setup_delay_days = 2 the new points open at the end of day 2, not before."""
    model = WaterAccessModel(total_budget=4, information_share=0.0, setup_delay_days=2,
                             simulation_days=3, rng=3)
    planned = list(model.municipality.planned_sites)
    opened_by_day = {}
    while model.running:
        model.step()
        opened_by_day[model.elapsed_days] = len(model.municipality.opened_points)
    assert opened_by_day[1.75] == 0
    assert opened_by_day[2.0] == len(planned)
    assert all(model.point_origin[p] == "new" for p in planned)


def test_setup_delay_zero_opens_at_setup_and_new_point_has_water_next_step():
    """Day-0 opening: the points exist before step 1 and supply water in step 1."""
    model = WaterAccessModel(total_budget=4, information_share=0.0, setup_delay_days=0,
                             simulation_days=1, rng=3)
    new_points = model.municipality.opened_points
    assert new_points and all(p in model.infrastructure.water_points for p in new_points)
    # Copy the flows before the step: repairs at the end of step 1 rerun EPANET.
    flows = dict(model.infrastructure.current_point_flow_litres_per_hour)
    model.step()
    for point in new_points:
        assert model.available_water_litres[point] == pytest.approx(flows[point] * 6)


def test_notice_rule_r7():
    """Groups within notice_radius_m switch when the new point is closer; others do not."""
    model = WaterAccessModel(total_budget=4, information_share=0.0, setup_delay_days=0,
                             notice_radius_m=150, simulation_days=1, rng=3)
    new_points = set(model.municipality.opened_points)
    for group in model.groups:
        if group.knowledge_source == "new_point":
            assert group.known_water_point in new_points
            assert group.reachable_point_distances_m[group.known_water_point] <= 150
    # Some group must have noticed a new point for this test to mean anything.
    assert any(g.knowledge_source == "new_point" for g in model.groups)


def test_manually_opened_point_stays_unknown():
    """R7 belongs to the municipality's M3 only: model.open_water_point alone tells nobody."""
    model = WaterAccessModel(simulation_days=1, rng=4)
    data = model.infrastructure.resident_data
    junction = next(j for j in data["junction"] if j not in model.infrastructure.water_points)
    model.open_water_point(junction)
    assert all(g.known_water_point != junction for g in model.groups)
    assert model.point_origin[junction] == "new"


@pytest.mark.parametrize(
    "parameters",
    [
        {"total_budget": -1},
        {"information_share": 1.5},
        {"cost_per_point": 0},
        {"cost_per_broadcast_day": 0},
        {"min_site_supply_fraction": 2},
        {"setup_delay_days": 1.5},
        {"notice_radius_m": -1},
    ],
)
def test_invalid_municipality_parameters_fail(parameters):
    """Each invalid budget setting stops the model with a message naming it."""
    with pytest.raises(ValueError, match=next(iter(parameters))):
        WaterAccessModel(**parameters)


def test_broadcast_budget_needs_reach_values():
    """A broadcast budget with profiles lacking broadcast_reach is rejected."""
    profiles = {"all": {"fraction": 1.0, "walking_distance_m": 500}}
    with pytest.raises(ValueError, match="broadcast_reach"):
        WaterAccessModel(total_budget=8, information_share=0.5, profiles=profiles)
