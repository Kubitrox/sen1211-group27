"""
Base parameters, seeds and example experiment designs.

Edit this file to define the experiments for your research question. Everything here is
plain data, so the experiment and plotting code does not need to change.

Parameter names are the keyword arguments of WaterAccessModel. Walking distances live
inside the nested ``profiles`` dictionary, so they use a dotted name instead, for example
``"profiles.elderly.walking_distance_m": 500``. experiment.build_model_kwargs() turns
these dotted names into the nested dictionary the model expects.

What is in this file
--------------------
BASE_PARAMETERS     The baseline (equal to the model defaults, with 6-hour steps).
SEEDS               The common random seeds used for every scenario.
EXAMPLE_SCENARIOS   Placeholder scenarios built from base-model parameters only.
OAT_RANGES          Values for the one-factor-at-a-time sensitivity analysis.
LHS_BOUNDS          Ranges for the global (Latin hypercube) sensitivity analysis.
"""

# The baseline. Values match WaterAccessModel's defaults so that results are comparable
# with the supplied notebook. These are teaching assumptions, not calibrated values.
BASE_PARAMETERS = {
    "network_name": "turin_2x2",
    "time_step_hours": 6,
    "simulation_days": 20,
    "people_per_group": 10,
    "broken_pipe_fraction": 0.4,
    "recovery_days": 30,
    "share_information": True,
    "water_points_per_district": 4,
    "nominal_point_flow_litres_per_hour": 900,
    "water_need_litres_per_person_per_day": 15,
    "profiles.elderly.fraction": 0.25,
    "profiles.elderly.walking_distance_m": 300,
    "profiles.elderly.broadcast_reach": 0.25,
    "profiles.elderly.compliance": 1.0,
    "profiles.elderly.priority_weight": 1.0,
    "profiles.other.fraction": 0.75,
    "profiles.other.walking_distance_m": 1000,
    "profiles.other.broadcast_reach": 0.5,
    "profiles.other.compliance": 1.0,
    "profiles.other.priority_weight": 1.0,
    # Group 27: municipality parameters. total_budget = 0 is the base model.
    "total_budget": 0,
    "information_share": 0.5,
    "cost_per_point": 1,
    "cost_per_broadcast_day": 0.4,
    "min_site_supply_fraction": 0.5,
    "setup_delay_days": 1,
    "notice_radius_m": 150,
    "urgency_base_probability": 1.0,
    "tolerance_curve": None,
}

# =========================================================================================
# Group 27: research-question experiments
# =========================================================================================
# RQ: How does a municipality's allocation of a fixed emergency budget between
# broadcasting information on working water points and opening additional water points
# affect total unmet water need (U) and the access gap between elderly and other
# residents (G)?
#
# RQ_BASE is the base model plus the default budget B = 8. Every RQ experiment includes
# the "reference" scenario (B = 0, the base model) so that the effect of the budget can be
# measured per seed (paired, common random numbers).

RQ_BASE = {**BASE_PARAMETERS, "total_budget": 8}
ALPHAS = [0.0, 0.25, 0.5, 0.75, 1.0]  # information_share: 0 = all points, 1 = all broadcasts.


def alpha_label(alpha):
    """Return a scenario label such as 'alpha_0.25'."""
    return f"alpha_{alpha:.2f}"


def _alpha_grid(extra_changes=None, prefix=""):
    """Return {label: changes} for every alpha, each with the same extra changes."""
    extra_changes = extra_changes or {}
    return {
        f"{prefix}{alpha_label(a)}": {"information_share": a, **extra_changes} for a in ALPHAS
    }


# Main experiment: alpha in {0, 0.25, 0.5, 0.75, 1} with B = 8, c_point = 1, c_day = 0.4.
# M1 gives (points, broadcast days) = (8, 0), (6, 5), (4, 10), (2, 15), (0, 20).
RQ_SCENARIOS = {"reference": {"total_budget": 0}, **_alpha_grid()}

# Robustness: the best alpha may depend on the relative cost of a point and a broadcast
# day (cost_ratio = c_point / c_day; an assumption without a source). c_point stays 1.
COST_RATIOS = [1.25, 2.5, 5.0]
RQ_COST_RATIO_SCENARIOS = {"reference": {"total_budget": 0}}
for _ratio in COST_RATIOS:
    RQ_COST_RATIO_SCENARIOS.update(
        _alpha_grid({"cost_per_broadcast_day": 1 / _ratio}, prefix=f"ratio_{_ratio}_")
    )

# Proposed (Dargin & Mostafavi 2020): weight elderly residents more in the site choice.
ELDERLY_WEIGHTS = [1.0, 2.0, 4.0]
RQ_ELDERLY_WEIGHT_SCENARIOS = {"reference": {"total_budget": 0}}
for _weight in ELDERLY_WEIGHTS:
    RQ_ELDERLY_WEIGHT_SCENARIOS.update(
        _alpha_grid({"profiles.elderly.priority_weight": _weight}, prefix=f"weight_{_weight}_")
    )

# Proposed (Lindell & Perry 2012, PADM): only part of the reached groups act.
COMPLIANCE_VALUES = [0.5, 0.75, 1.0]
RQ_COMPLIANCE_SCENARIOS = {"reference": {"total_budget": 0}}
for _compliance in COMPLIANCE_VALUES:
    RQ_COMPLIANCE_SCENARIOS.update(
        _alpha_grid(
            {
                "profiles.elderly.compliance": _compliance,
                "profiles.other.compliance": _compliance,
            },
            prefix=f"compliance_{_compliance}_",
        )
    )

# Proposed (Esmalian, Dong & Mostafavi 2021): urgency. The tolerance curve must be read
# from the paper's water curve before this experiment can run; the values are NOT filled
# in here on purpose. Fill ESMALIAN_WATER_TOLERANCE_CURVE with (day, share still
# tolerating) pairs and choose p_base, then add the experiment to EXPERIMENTS.
ESMALIAN_WATER_TOLERANCE_CURVE = None  # TODO: e.g. [(0, 1.0), (1, ...), (3, ...), (7, ...)]
URGENCY_BASE_PROBABILITY = 0.5  # TODO: p_base, readiness on day 0 (assumption).

# All named experiments for run_experiments.py: name -> (base, scenario changes).
EXPERIMENTS = {
    "rq": (RQ_BASE, RQ_SCENARIOS),
    "rq_cost_ratio": (RQ_BASE, RQ_COST_RATIO_SCENARIOS),
    "rq_elderly_weight": (RQ_BASE, RQ_ELDERLY_WEIGHT_SCENARIOS),
    "rq_compliance": (RQ_BASE, RQ_COMPLIANCE_SCENARIOS),
}
if ESMALIAN_WATER_TOLERANCE_CURVE is not None:
    EXPERIMENTS["rq_urgency"] = (
        {
            **RQ_BASE,
            "tolerance_curve": ESMALIAN_WATER_TOLERANCE_CURVE,
            "urgency_base_probability": URGENCY_BASE_PROBABILITY,
        },
        {"reference": {"total_budget": 0}, **_alpha_grid()},
    )

# Every scenario is run with the same seeds (common random numbers). The same seed gives
# the same broken pipes, water points and social network, so differences between
# scenarios come from the scenario, not from luck. The assignment asks for at least 5
# replications; use kpis.required_replications() to justify the number you choose.
SEEDS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]

# Placeholder scenarios that only use parameters the base model already has.
# Replace them with the base case and the 3-5 scenarios of your own research question.
# Each scenario lists only the parameters that differ from BASE_PARAMETERS.
EXAMPLE_SCENARIOS = {
    "baseline": {},
    "no_information_sharing": {"share_information": False},
    "more_water_points": {"water_points_per_district": 8},
    "slow_recovery": {"recovery_days": 60},
}

# One-factor-at-a-time sensitivity analysis: each parameter is varied over these values
# while all others stay at the base (RQ_BASE in run_experiments.py, alpha = 0.5).
# Ranges follow the assignment's suggestions; Group 27 adds the municipality's assumed
# parameters, which have no source and therefore need a sensitivity analysis.
OAT_RANGES = {
    "broken_pipe_fraction": [0.1, 0.2, 0.3, 0.4, 0.5],
    "water_points_per_district": [2, 4, 6, 8],
    "nominal_point_flow_litres_per_hour": [450, 900, 1350, 1800],
    "recovery_days": [15, 30, 45, 60],
    "profiles.elderly.walking_distance_m": [150, 300, 500, 750],
    "profiles.other.walking_distance_m": [500, 1000, 1500, 2000],
    "total_budget": [4, 8, 12, 16],
    "profiles.elderly.broadcast_reach": [0.1, 0.25, 0.5, 0.75],
    "profiles.other.broadcast_reach": [0.25, 0.5, 0.75],
    "notice_radius_m": [0, 150, 300, 500],
    "setup_delay_days": [0, 1, 2, 4],
    "min_site_supply_fraction": [0.0, 0.25, 0.5, 0.75],
}

# Global sensitivity analysis: every parameter is sampled at once within these bounds.
# The kind "int" rounds the sampled value to a whole number.
LHS_BOUNDS = {
    "information_share": (0.0, 1.0, "float"),
    "broken_pipe_fraction": (0.1, 0.5, "float"),
    "water_points_per_district": (2, 8, "int"),
    "nominal_point_flow_litres_per_hour": (450, 1800, "float"),
    "recovery_days": (15, 60, "float"),
    "profiles.elderly.walking_distance_m": (150, 750, "float"),
    "profiles.other.walking_distance_m": (500, 2000, "float"),
    "profiles.elderly.broadcast_reach": (0.1, 0.75, "float"),
    "profiles.other.broadcast_reach": (0.25, 0.75, "float"),
    "notice_radius_m": (0, 500, "float"),
    "setup_delay_days": (0, 4, "int"),
}
