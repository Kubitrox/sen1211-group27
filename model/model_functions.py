"""
The set-up steps and helpers of the model.

This file defines the longer set-up tasks and calculations used by WaterAccessModel
in model.py. Keeping them here lets model.py show the parameters, set-up order and step
sequence. Edit these functions to change how groups are created and linked, or which
results the model records.


What is in this file, from top to bottom
----------------------------------------
check_parameters()                        Stops the model if an input would produce invalid results.
create_groups()                           Splits the residents into profiles and groups.
link_social_network()                     Links the groups in an assumed social network.
set_up_data_collection()                  Tells Mesa which results to record.
calculate_groups_without_point_percent()  Returns the percentage of groups without a point.
calculate_water_need_met_percent()        Returns the percentage of one profile's need met.
open_water_point()                        Adds a public water point during a run.

Group 27 additions
------------------
read_dict_value()             Reporter helper: reads one entry of a model dictionary.
check_tolerance_curve()       Validates the urgency tolerance curve.
prepare_spatial_data()        Arrays of home junctions and group data, built once.
nearest_point_distances_m()   Distance from each home junction to the nearest given point.
working_points()              Points that currently have water.
choose_sites_greedy()         M2: greedy maximal-covering choice of new-point sites.
initialise_kpis()             Starting values of the research-question KPIs.
accumulate_water_kpis()       Adds each step's water results to the run totals (U, M_p, G).
update_coverage_kpis()        Coverage of working points per profile; municipality status.

Each function receives the model as model. Lines that use Mesa have comments starting
with "Mesa:".
"""

import networkx as nx  # NetworkX creates the social network.
import numpy as np  # Group 27: arrays for fast distance and coverage calculations.
from scipy import sparse  # Group 27: coverage matrix for the site choice (M2).
from scipy.spatial import cKDTree  # Group 27: nearest-point and within-distance queries.

from mesa.datacollection import DataCollector  # Mesa: DataCollector records results in tables.

from model.agents import ResidentGroup  # ResidentGroup is the agent defined in agents.py.


def check_parameters(model):
    """Stop with a clear message if an input would produce invalid results."""
    # The supplied tests cover step lengths of 1, 6 and 24 hours.
    if model.time_step_hours not in (1, 6, 24):
        raise ValueError("time_step_hours must be 1, 6 or 24.")
    # A whole number of days gives a whole number of steps.
    if model.simulation_days <= 0 or model.simulation_days != int(model.simulation_days):
        raise ValueError("simulation_days must be a positive whole number.")
    if model.people_per_group <= 0:  # The model divides by the group size.
        raise ValueError("people_per_group must be larger than 0.")
    if not 0 <= model.broken_pipe_fraction <= 1:
        raise ValueError("broken_pipe_fraction must be between 0 and 1.")
    # The recovery time must be greater than 0 because the repair schedule divides by it.
    if model.recovery_days is not None and model.recovery_days <= 0:
        raise ValueError("recovery_days must be larger than 0, or None.")
    # Each district must have at least 1 water point, with a whole number of points.
    if model.water_points_per_district < 1 or model.water_points_per_district != int(
        model.water_points_per_district
    ):
        raise ValueError("water_points_per_district must be a whole number of 1 or more.")
    # A switch must be True or False. The text "False" would count as True.
    for parameter_name, value in (
        ("share_information", model.share_information),
        ("collect_group_data", model.collect_group_data),
    ):
        if not isinstance(value, bool):
            raise ValueError(f"{parameter_name} must be True or False.")
    # A negative flow or water need would create water from nothing.
    if model.nominal_point_flow_litres_per_hour < 0:
        raise ValueError("nominal_point_flow_litres_per_hour must be 0 or larger.")
    if model.water_need_litres_per_person_per_day <= 0:  # step() divides by the total need.
        raise ValueError("water_need_litres_per_person_per_day must be larger than 0.")
    # Group 27: the municipality's budget and costs.
    if model.total_budget < 0:
        raise ValueError("total_budget must be 0 or larger.")
    if not 0 <= model.information_share <= 1:
        raise ValueError("information_share must be between 0 and 1.")
    if model.cost_per_point <= 0:  # M1 divides by the cost.
        raise ValueError("cost_per_point must be larger than 0.")
    if model.cost_per_broadcast_day <= 0:  # M1 divides by the cost.
        raise ValueError("cost_per_broadcast_day must be larger than 0.")
    if not 0 <= model.min_site_supply_fraction <= 1:
        raise ValueError("min_site_supply_fraction must be between 0 and 1.")
    # Daily events happen at whole days, so the points open on a whole day.
    if model.setup_delay_days < 0 or model.setup_delay_days != int(model.setup_delay_days):
        raise ValueError("setup_delay_days must be a whole number of 0 or more.")
    if model.notice_radius_m < 0:
        raise ValueError("notice_radius_m must be 0 or larger.")
    if not 0 <= model.urgency_base_probability <= 1:
        raise ValueError("urgency_base_probability must be between 0 and 1.")
    if model.urgency_base_probability < 1:
        check_tolerance_curve(model.tolerance_curve)
    # Profile fractions must add up to 1 so that every resident belongs to a profile.
    total_fraction = 0
    for profile_name in model.profiles:
        settings = model.profiles[profile_name]
        if not 0 <= settings["fraction"] <= 1:
            raise ValueError(f"profiles: the fraction of {profile_name!r} must be between 0 and 1.")
        if settings["walking_distance_m"] < 0:
            raise ValueError(f"profiles: the walking distance of {profile_name!r} must be 0 or larger.")
        # Group 27: optional profile settings; their defaults reproduce the agreed rules.
        for key in ("broadcast_reach", "compliance"):
            if not 0 <= settings.get(key, 0) <= 1:
                raise ValueError(f"profiles: {key} of {profile_name!r} must be between 0 and 1.")
        if settings.get("priority_weight", 1) <= 0:
            raise ValueError(f"profiles: priority_weight of {profile_name!r} must be larger than 0.")
        # A broadcast budget without a reach value would silently reach nobody.
        if model.total_budget > 0 and model.information_share > 0 and (
            "broadcast_reach" not in settings
        ):
            raise ValueError(f"profiles: {profile_name!r} needs a broadcast_reach.")
        total_fraction += settings["fraction"]
    if abs(total_fraction - 1) > 0.000001:
        raise ValueError("profiles must have fractions that add up to 1.")


def create_groups(model):
    """Divide residents at each junction into profiles, then divide each profile into groups."""
    # The number of groups per profile is round(residents / people_per_group), with
    # at least one group. For example, a junction with 47 residents has
    # round(47 * 0.25) = 12 elderly residents and 35 other residents. A target of
    # 10 people per group gives one elderly group of 12 and four other groups of 8.75.
    # Group populations are averages, so they can be decimal numbers. A junction with
    # 3 elderly residents has one elderly group of 3. The last profile receives the
    # remaining residents, keeping the total population unchanged.
    longest_walking_distance_m = 0
    for profile_name in model.profiles:
        walking_distance_m = model.profiles[profile_name]["walking_distance_m"]
        longest_walking_distance_m = max(longest_walking_distance_m, walking_distance_m)
    # The infrastructure lists points within this distance of each junction.
    distances_by_junction = model.infrastructure.distances_to_water_points(
        longest_walking_distance_m
    )

    last_profile_name = list(model.profiles)[-1]
    junction_data = model.infrastructure.resident_data
    for junction, residents, district in zip(
        junction_data["junction"], junction_data["population"], junction_data["district"]
    ):
        remaining_residents = residents
        for profile_name in model.profiles:
            settings = model.profiles[profile_name]
            if profile_name == last_profile_name:
                profile_residents = remaining_residents
            else:
                profile_residents = min(
                    remaining_residents, round(residents * settings["fraction"])
                )
            remaining_residents -= profile_residents

            # No group is created for a profile with no residents at this junction.
            if profile_residents == 0:
                continue

            number_of_groups = max(1, round(profile_residents / model.people_per_group))
            for group_number in range(number_of_groups):
                # Each group stores points within its profile's walking distance in its own
                # dictionary. The function open_water_point can add points to that dictionary later.
                reachable_points = {}
                for point_name in distances_by_junction[junction]:
                    distance_m = distances_by_junction[junction][point_name]
                    if distance_m <= settings["walking_distance_m"]:
                        reachable_points[point_name] = distance_m

                ResidentGroup(  # Mesa: Creating a ResidentGroup adds it to the model.
                    model,
                    cell=model.water_space[junction],  # Mesa: This selects the junction's cell.
                    home_junction=junction,
                    population=profile_residents / number_of_groups,
                    district=district,
                    profile=profile_name,
                    walking_distance_m=settings["walking_distance_m"],
                    reachable_point_distances_m=reachable_points,
                    # Group 27: per-profile broadcast settings (see DEFAULT_PROFILES).
                    broadcast_reach=settings.get("broadcast_reach", 0.0),
                    compliance=settings.get("compliance", 1.0),
                )


def link_social_network(model):
    """Create the assumed social network and assign contacts to each group."""
    # The social network is independent of the pipes and grows one group at a time.
    # Each new group links to two existing groups, favouring those with more contacts.
    # This is called preferential attachment and gives a few groups many contacts.
    # These contacts are not measured data.
    # Mesa: NetworkX uses Mesa's random generator, so the same seed gives the same network.
    numbered_graph = nx.barabasi_albert_graph(len(model.groups), 2, seed=model.random)
    # The model replaces node numbers 0, 1, 2 and so on with the groups themselves.
    group_list = list(model.groups)  # The list() function turns the set into a numbered list.
    node_to_group = {}
    for node_number in range(len(group_list)):
        node_to_group[node_number] = group_list[node_number]
    model.social_graph = nx.relabel_nodes(numbered_graph, node_to_group)
    # Each group's neighbours in the social network become its contacts.
    for group in model.groups:  # Mesa: The loop visits every group in the set.
        group.contacts = list(model.social_graph.neighbors(group))


def set_up_data_collection(model):
    """Return a Mesa DataCollector for model results and optional group records."""
    # Each key names a column. Its value names the attribute to read.
    # Mesa calls each entry a reporter.
    model_reporters = {
        "Time (days)": "elapsed_days",
        "Water need met (%)": "water_need_met_percent",
        "Groups without a point (%)": "groups_without_point_percent",
        "Broken pipes": "broken_pipe_count",
    }
    # Each profile gets a result column showing the percentage of its water need met.
    # Mesa: A reporter can use [function, [values]] to call a function with those values.
    # Here, the call is calculate_water_need_met_percent(model, "elderly").
    for profile_name in model.profiles:
        model_reporters[f"Water need met, {profile_name} (%)"] = [
            calculate_water_need_met_percent,
            [model, profile_name],
        ]

    # Group 27: KPIs of the research question (Formalization ABM.xlsx, KPI rows).
    # Cumulative values (total unmet, need met over run, collected via ...) cover the
    # run so far, so the last row holds the value for the whole run.
    model_reporters["Total unmet water (m3)"] = "total_unmet_water_m3"  # KPI U
    model_reporters["Access gap (pp)"] = "access_gap_pp"  # KPI G = M_other - M_elderly
    for profile_name in model.profiles:
        model_reporters[f"Need met over run, {profile_name} (%)"] = [  # KPI M_p
            read_dict_value, [model, "need_met_over_run_percent", profile_name]
        ]
        model_reporters[f"Residents without working point, {profile_name} (%)"] = [
            read_dict_value, [model, "residents_without_working_point_percent", profile_name]
        ]
        model_reporters[f"Residents beyond 500 m, {profile_name} (%)"] = [
            read_dict_value, [model, "residents_beyond_sphere_distance_percent", profile_name]
        ]
    model_reporters["Turned-away water (litres)"] = "turned_away_water_litres"
    model_reporters["Unused point water (litres)"] = "unused_water_litres"
    for source in KNOWLEDGE_SOURCES:
        model_reporters[f"Collected via {source} (litres)"] = [
            read_dict_value, [model, "collected_by_source_litres", source]
        ]
    model_reporters["Max people per point"] = "max_people_per_point"
    model_reporters["Points over 250 people"] = "points_over_sphere_limit"
    model_reporters["Working points"] = "working_point_count"
    model_reporters["New points open"] = "new_points_open"
    model_reporters["Broadcast days left"] = "broadcast_days_left"

    # Mesa: agenttype_reporters record one row per group at each step.
    # Use get_agenttype_vars_dataframe(ResidentGroup) to read these records.
    group_reporters = {}
    if model.collect_group_data:
        group_reporters = {
            "Home junction": "home_junction",
            "Profile": "profile",
            "Population": "population",
            "Chosen point": "chosen_water_point",
            "Need (litres)": "water_need_litres",
            "Home water (litres)": "home_water_litres",
            "Collected water (litres)": "collected_water_litres",
            "Unmet water (litres)": "unmet_water_litres",
            "Known point": "known_water_point",
            "Knowledge source": "knowledge_source",  # Group 27
            "Reached by broadcast": "reached_by_broadcast",  # Group 27
            "Days short": "days_short",  # Group 27
        }
    # Mesa: DataCollector reads these values whenever collect() is called.
    return DataCollector(
        model_reporters=model_reporters,
        agenttype_reporters={ResidentGroup: group_reporters},
    )


def calculate_groups_without_point_percent(model):
    """Return the percentage of groups without a known water point."""
    # For example, 300 groups without a point out of 3,000 groups give 10%.
    without_point = 0
    for group in model.groups:  # Mesa: The loop visits every group in the set.
        if group.known_water_point is None:
            without_point += 1
    return 100 * without_point / len(model.groups)


def calculate_water_need_met_percent(model, profile_name):
    """Return the percentage of water need met for one resident profile."""
    # For example, elderly groups that need 400 litres and lack 100 litres give
    # 100 * (1 - 100 / 400) = 75%.
    needed = 0.0
    unmet = 0.0
    for group in model.groups:  # Mesa: The loop visits every group in the set.
        if group.profile == profile_name:
            needed += group.water_need_litres
            unmet += group.unmet_water_litres
    if needed == 0:  # No water is needed before the first step, so the model reports 0.
        return 0.0
    return 100 * (1 - unmet / needed)


def open_water_point(model, junction_name, origin="new"):
    """Add a public water point during a run.

    Group 27: records the point's origin ("initial" or "new"). Groups near a point opened
    by the municipality notice it through R7, which M3 triggers (agent_functions.py);
    a point opened by this function alone stays unknown, as in the base model.
    """
    # The infrastructure adds the point and calculates the water supply again.
    model.infrastructure.open_water_point(junction_name)
    model.point_origin[junction_name] = origin
    # The new point starts supplying water next step. It has no water in this step.
    model.available_water_litres[junction_name] = 0.0
    model.remaining_water_litres[junction_name] = 0.0
    model.requested_water_litres[junction_name] = 0.0
    # The point becomes reachable for each group within walking distance.
    # The supplied rules do not announce new points. Contacts report only points they
    # have visited. Your agent must set known_water_point for the groups it informs,
    # for example group.known_water_point = junction_name.
    for group in model.groups:  # Mesa: The loop visits every group in the set.
        distance_m = model.infrastructure.distance_m(group.home_junction, junction_name)
        if distance_m <= group.walking_distance_m:
            group.reachable_point_distances_m[junction_name] = distance_m


# =========================================================================================
# Group 27: spatial helpers, site choice (M2) and the research-question KPIs
# =========================================================================================

# Information channels through which a group can know its point (knowledge_source).
# "external": the point was set directly by other code (group.known_water_point = ...),
# as the base model allows, so no rule recorded how the group learned about it.
KNOWLEDGE_SOURCES = ("initial", "contact", "broadcast", "new_point", "external")
# Sphere Association (2018), water supply standard 2.1: at most 250 people per tap and at
# most 500 m from a household to the nearest water point. Used for validation only.
SPHERE_MAX_PEOPLE_PER_TAP = 250
SPHERE_MAX_DISTANCE_M = 500


def read_dict_value(model, attribute_name, key):
    """Return model.<attribute_name>[key]; used by DataCollector reporters."""
    return getattr(model, attribute_name)[key]


def check_tolerance_curve(curve):
    """Stop if the urgency tolerance curve is missing or invalid.

    The curve is a list of (day, share still tolerating) pairs with increasing days and
    shares between 0 and 1, read from Esmalian, Dong & Mostafavi (2021).
    """
    if not curve:
        raise ValueError(
            "tolerance_curve is needed when urgency_base_probability < 1: give "
            "(day, share) pairs from Esmalian et al. (2021)."
        )
    days = [day for day, _ in curve]
    if any(b <= a for a, b in zip(days, days[1:])):
        raise ValueError("tolerance_curve days must increase.")
    if any(not 0 <= share <= 1 for _, share in curve):
        raise ValueError("tolerance_curve shares must be between 0 and 1.")


def prepare_spatial_data(model):
    """Store arrays of home junctions and group data for fast distance calculations.

    Groups never change home or population, so this runs once at set-up.
    """
    model.group_list = list(model.groups)  # A fixed order for the arrays below.
    model.home_junctions = list(dict.fromkeys(g.home_junction for g in model.group_list))
    junction_index = {j: i for i, j in enumerate(model.home_junctions)}
    model.home_coordinates = np.array(
        [model.infrastructure.coordinates[j] for j in model.home_junctions], dtype=float
    )
    model.group_home_index = np.array([junction_index[g.home_junction] for g in model.group_list])
    model.group_population = np.array([g.population for g in model.group_list], dtype=float)
    model.group_walking_m = np.array([g.walking_distance_m for g in model.group_list], dtype=float)
    profiles = np.array([g.profile for g in model.group_list], dtype=object)
    model.profile_masks = {name: profiles == name for name in model.profiles}
    model.nearest_point_cache = {}


def nearest_point_distances_m(model, points):
    """Return, per home junction, the distance to the nearest of points (inf if none)."""
    key = tuple(sorted(points))
    if key not in model.nearest_point_cache:
        if not key:
            distances = np.full(len(model.home_junctions), np.inf)
        else:
            point_coordinates = np.array(
                [model.infrastructure.coordinates[p] for p in key], dtype=float
            )
            distances, _ = cKDTree(point_coordinates).query(model.home_coordinates)
        if len(model.nearest_point_cache) > 64:  # Keep the cache small.
            model.nearest_point_cache.clear()
        model.nearest_point_cache[key] = distances
    return model.nearest_point_cache[key]


def working_points(model):
    """Return the points that currently have water (same test as M4)."""
    flows = model.infrastructure.current_point_flow_litres_per_hour
    return [p for p in model.infrastructure.water_points if flows[p] > 0.000001]


def choose_sites_greedy(model, number_of_sites):
    """M2: return up to number_of_sites junctions chosen by greedy maximal covering.

    Candidates: populated junctions without a point whose supply fraction is at least
    min_site_supply_fraction (so the new point has water). A group is uncovered if no
    working point lies within its own walking distance. Each round picks the candidate
    with the largest sum of population x priority_weight over uncovered groups within
    their walking distance of it; those groups become covered. Ties go to the
    alphabetically first junction. If no candidate covers anyone, the remaining sites are
    not chosen (the money for them is unused).
    Church & ReVelle (1974); priority_weight > 1 for elderly is the proposed rule from
    Dargin & Mostafavi (2020).
    """
    infrastructure = model.infrastructure
    existing = set(infrastructure.water_points)
    resident_data = infrastructure.resident_data
    candidates = sorted(
        junction
        for junction, population in zip(resident_data["junction"], resident_data["population"])
        if population > 0
        and junction not in existing
        and infrastructure.home_supply_fraction[junction] >= model.min_site_supply_fraction
    )
    if not candidates:
        return []
    candidate_coordinates = np.array(
        [infrastructure.coordinates[j] for j in candidates], dtype=float
    )
    home_tree = cKDTree(model.home_coordinates)
    nearest_m = nearest_point_distances_m(model, working_points(model))[model.group_home_index]

    # One coverage matrix (candidates x home junctions) and weight vector per profile.
    coverage = {}
    weights = {}
    for profile_name, settings in model.profiles.items():
        mask = model.profile_masks[profile_name]
        uncovered = mask & (nearest_m > model.group_walking_m)
        weight = np.zeros(len(model.home_junctions))
        np.add.at(
            weight,
            model.group_home_index[uncovered],
            model.group_population[uncovered] * settings.get("priority_weight", 1.0),
        )
        weights[profile_name] = weight
        neighbours = home_tree.query_ball_point(
            candidate_coordinates, r=settings["walking_distance_m"]
        )
        rows = np.repeat(np.arange(len(candidates)), [len(n) for n in neighbours])
        columns = np.concatenate([np.asarray(n, dtype=int) for n in neighbours])
        coverage[profile_name] = sparse.csr_matrix(
            (np.ones(len(rows)), (rows, columns)),
            shape=(len(candidates), len(model.home_junctions)),
        )

    chosen = []
    still_available = np.ones(len(candidates), dtype=bool)
    for _ in range(number_of_sites):
        score = sum(coverage[p] @ weights[p] for p in model.profiles)
        score[~still_available] = -1.0
        best = int(np.argmax(score))
        if score[best] <= 0:
            break
        chosen.append(candidates[best])
        still_available[best] = False
        for profile_name in model.profiles:
            weights[profile_name][coverage[profile_name][best].indices] = 0.0
    return chosen


def initialise_kpis(model):
    """Set the research-question KPIs to their starting values (before step 1)."""
    model.cumulative_unmet_litres = 0.0
    model.total_unmet_water_m3 = 0.0
    model.cumulative_need_by_profile = {p: 0.0 for p in model.profiles}
    model.cumulative_unmet_by_profile = {p: 0.0 for p in model.profiles}
    model.need_met_over_run_percent = {p: 0.0 for p in model.profiles}
    model.access_gap_pp = 0.0
    model.turned_away_water_litres = 0.0
    model.unused_water_litres = 0.0
    model.collected_by_source_litres = {source: 0.0 for source in KNOWLEDGE_SOURCES}
    model.max_people_per_point = 0.0
    model.points_over_sphere_limit = 0
    model.residents_without_working_point_percent = {p: 0.0 for p in model.profiles}
    model.residents_beyond_sphere_distance_percent = {p: 0.0 for p in model.profiles}
    model.working_point_count = 0
    model.new_points_open = 0
    model.broadcast_days_left = 0


def accumulate_water_kpis(model):
    """Add this step's water results to the run totals (step 10 of the Step order tab)."""
    unmet_by_profile = dict.fromkeys(model.profiles, 0.0)
    need_by_profile = dict.fromkeys(model.profiles, 0.0)
    people_at_point = {}
    for group in model.groups:  # Mesa: The loop visits every group in the set.
        need_by_profile[group.profile] += group.water_need_litres
        unmet_by_profile[group.profile] += group.unmet_water_litres
        if group.collected_water_litres > 0:
            model.collected_by_source_litres[group.collection_source] += group.collected_water_litres
        if group.chosen_water_point is not None:
            point = group.chosen_water_point
            people_at_point[point] = people_at_point.get(point, 0.0) + group.population

    for profile_name in model.profiles:
        model.cumulative_need_by_profile[profile_name] += need_by_profile[profile_name]
        model.cumulative_unmet_by_profile[profile_name] += unmet_by_profile[profile_name]
        need = model.cumulative_need_by_profile[profile_name]
        if need > 0:
            model.need_met_over_run_percent[profile_name] = 100 * (
                1 - model.cumulative_unmet_by_profile[profile_name] / need
            )
    model.cumulative_unmet_litres += sum(unmet_by_profile.values())
    model.total_unmet_water_m3 = model.cumulative_unmet_litres / 1000
    # KPI G: positive means elderly residents are worse off. Only defined for the two
    # supplied profile names.
    if "elderly" in model.profiles and "other" in model.profiles:
        model.access_gap_pp = (
            model.need_met_over_run_percent["other"] - model.need_met_over_run_percent["elderly"]
        )
    else:
        model.access_gap_pp = float("nan")

    # Crowding: water requested but not supplied, and water nobody collected.
    model.turned_away_water_litres = 0.0
    model.unused_water_litres = 0.0
    for point in model.available_water_litres:
        supplied = model.available_water_litres[point] - model.remaining_water_litres[point]
        model.turned_away_water_litres += model.requested_water_litres[point] - supplied
        model.unused_water_litres += model.remaining_water_litres[point]
    model.max_people_per_point = max(people_at_point.values(), default=0.0)
    model.points_over_sphere_limit = sum(
        1 for people in people_at_point.values() if people > SPHERE_MAX_PEOPLE_PER_TAP
    )


def update_coverage_kpis(model):
    """Record coverage of working points per profile and the municipality's status."""
    points = working_points(model)
    nearest_m = nearest_point_distances_m(model, points)[model.group_home_index]
    for profile_name in model.profiles:
        mask = model.profile_masks[profile_name]
        population = model.group_population[mask]
        total = population.sum()
        if total == 0:
            continue
        without = population[nearest_m[mask] > model.group_walking_m[mask]].sum()
        beyond = population[nearest_m[mask] > SPHERE_MAX_DISTANCE_M].sum()
        model.residents_without_working_point_percent[profile_name] = 100 * without / total
        model.residents_beyond_sphere_distance_percent[profile_name] = 100 * beyond / total
    model.working_point_count = len(points)
    municipality = model.municipality
    model.new_points_open = len(municipality.opened_points)
    model.broadcast_days_left = municipality.broadcast_days_left
