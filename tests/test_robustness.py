"""
Extra verification and robustness tests (in addition to the supplied test_model.py).

These cover the edge cases the assignment names for the code-robustness criterion:
no damage, all pipes broken, groups with no reachable water point, and invalid inputs
that the supplied check_parameters() did not catch.

Run from the repository folder with: python -m pytest tests/test_robustness.py -q
"""

from unittest.mock import patch

import pytest

from model.model import WaterAccessModel


def run_to_end(model):
    """Step the model until it stops and return it."""
    while model.running:
        model.step()
    return model


def test_all_pipes_broken_runs_and_conserves_water():
    """With every breakable pipe broken and no repairs, the run must finish and every
    group's home + collected + unmet water must still equal its need."""
    model = run_to_end(
        WaterAccessModel(broken_pipe_fraction=1.0, recovery_days=None, simulation_days=2, rng=3)
    )
    assert 0 <= model.water_need_met_percent <= 100
    for group in model.groups:
        total = group.home_water_litres + group.collected_water_litres + group.unmet_water_litres
        assert total == pytest.approx(group.water_need_litres)


def test_groups_without_a_reachable_point_collect_nothing():
    """A group that knows no point and can reach none collects no water, and the model
    reports 100% of groups without a point when that holds for all groups."""
    model = WaterAccessModel(simulation_days=1, share_information=False, rng=4)
    for group in model.groups:
        group.reachable_point_distances_m = {}
        group.known_water_point = None
    model.step()
    assert all(group.collected_water_litres == 0 for group in model.groups)
    assert model.groups_without_point_percent == pytest.approx(100.0)


def test_zero_walking_distance_still_runs():
    """A walking distance of 0 m is allowed: groups can only use a point at their own junction."""
    profiles = {"all": {"fraction": 1.0, "walking_distance_m": 0}}
    model = run_to_end(WaterAccessModel(profiles=profiles, simulation_days=1, rng=5))
    for group in model.groups:
        assert all(distance == 0 for distance in group.reachable_point_distances_m.values())


def test_zero_point_flow_means_no_collected_water():
    """With a nominal point flow of 0 L/h, no group can collect water at a point."""
    model = WaterAccessModel(nominal_point_flow_litres_per_hour=0, simulation_days=1, rng=6)
    model.step()
    assert sum(group.collected_water_litres for group in model.groups) == 0


@pytest.mark.parametrize(
    "parameters",
    [
        {"nominal_point_flow_litres_per_hour": -1},
        {"water_need_litres_per_person_per_day": 0},
        {"profiles": {"a": {"fraction": 1.5, "walking_distance_m": 300},
                      "b": {"fraction": -0.5, "walking_distance_m": 300}}},
        {"profiles": {"a": {"fraction": 1.0, "walking_distance_m": -10}}},
    ],
)
def test_new_invalid_parameters_fail_before_the_solver(parameters):
    """The added checks reject invalid inputs before EPANET is started."""
    parameter_name = next(iter(parameters))
    with patch("model.model.Infrastructure") as infrastructure_class:
        with pytest.raises(ValueError, match=parameter_name):
            WaterAccessModel(**parameters)
        infrastructure_class.assert_not_called()
