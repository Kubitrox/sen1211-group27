"""
The behaviour rules of the resident groups.

This file defines what a group does during a step. Edit these functions to change its
decisions. ResidentGroup in agents.py calls one function per rule. The model in model.py
calls the rules in the order shown below during each step.


What is in this file, from top to bottom
----------------------------------------
find_nearest_point()  Returns the nearest water point within walking distance.
choose_water_point()  The group uses home water and walks to its known point if it needs more.
collect_water()       The group takes water at the point and forgets the point if it was empty.
learn_from_contacts() A group without a known point learns about one from a social contact.

Group 27 additions (see Formalization ABM.xlsx and LITERATURE.md)
-----------------------------------------------------------------
update_days_short()         Daily count of consecutive days with unmet need (urgency).
tolerance_share()           S(d) from a tolerance curve (Esmalian et al. 2021).
readiness_to_act()          p_act, the urgency-dependent readiness (proposed rule).
respond_to_broadcast()      R5: a reached group switches to its nearest working point.
notice_new_point()          R7: groups near a newly opened point notice it.
observe_city()              The municipality records the share of groups without a point.
allocate_budget()           M1: split the budget into new points and broadcast days.
plan_sites()                M2: greedy maximal-covering choice of new-point sites.
open_planned_points()       M3: open the planned points.
find_working_points()       M4: points that currently have water.
broadcast_working_points()  M5: broadcast the working points.
act_daily()                 M3-M5 in the order of the Step order tab.

The rules are deliberately naive. A group knows one point and accepts every contact
report. It cannot see queues and forgets a point after one visit without water.

Each function receives the group as group. The attribute group.model refers to the shared
model. Lines that use Mesa have comments starting with "Mesa:".
"""

import math


def find_nearest_point(point_distances_m):
    """Return the nearest point from {point: metres}, or None if the dictionary is empty."""
    nearest_point = None
    shortest_distance_m = None
    for point_name in point_distances_m:
        distance_m = point_distances_m[point_name]
        # This point is closer.
        if shortest_distance_m is None or distance_m < shortest_distance_m:
            shortest_distance_m = distance_m
            nearest_point = point_name
    return nearest_point


def choose_water_point(group):
    """Use home water first, then walk to the known point if more water is needed."""
    group.move_to(group.home_cell)  # Mesa: The group starts every step at home.

    # Water need is people * litres per person per day * hours / 24.
    # For example, 10 people need 10 * 15 * 6 / 24 = 37.5 litres in a six-hour step.
    group.water_need_litres = (
        group.population
        # Mesa: group.model gives access to the shared model.
        * group.model.water_need_litres_per_person_per_day
        * group.model.time_step_hours
        / 24
    )
    # The group receives its water need multiplied by its home junction's supply fraction.
    # For example, a fraction of 0.6 supplies 37.5 * 0.6 = 22.5 litres at home.
    group.home_water_litres = (
        group.water_need_litres
        * group.model.infrastructure.home_supply_fraction[group.home_junction]
    )
    # In this example, 37.5 - 22.5 litres remain unmet.
    group.unmet_water_litres = group.water_need_litres - group.home_water_litres
    group.collected_water_litres = 0.0  # The group clears the previous step's visit.
    group.chosen_water_point = None
    group.collection_source = None  # Group 27: set in collect_water when water is collected.
    # Group 27: broadcasts come at the end of a day, so the mark only shows the step in
    # which a broadcast reached the group (it was left on after broadcasts ended).
    group.reached_by_broadcast = False

    # If the group still needs water, it walks to its known point within this step.
    # Amounts below 0.000001 litres count as zero because they result from rounding.
    if group.unmet_water_litres > 0.000001 and group.known_water_point is not None:
        group.chosen_water_point = group.known_water_point
        # Mesa: The group moves to the water point.
        group.move_to(group.model.water_space[group.chosen_water_point])


def collect_water(group):
    """Collect the water still needed, up to the amount left at the chosen point."""
    if group.chosen_water_point is None:  # A group staying home does not collect water at a point.
        # Group 27: remember that the group went short today (urgency input).
        if group.unmet_water_litres > 0.000001:
            group.short_today = True
        return

    point_name = group.chosen_water_point
    # The point records all requested water, even if requests exceed its supply.
    # This total resets to zero each step and appears in the water-point figure.
    group.model.requested_water_litres[point_name] += group.unmet_water_litres

    # The group collects the water it still needs, up to the amount left at the point.
    # For example, min(15, 8) = 8 litres. Groups collect in a random order. If the point is
    # overcrowded, groups later in the order may get no water.
    group.collected_water_litres = min(
        group.unmet_water_litres, group.model.remaining_water_litres[point_name]
    )
    # Collection reduces both the water left at the point and the group's unmet need.
    group.model.remaining_water_litres[point_name] -= group.collected_water_litres
    group.unmet_water_litres -= group.collected_water_litres
    # Group 27: the channel through which the group knew this point, fixed now because
    # R5 and R7 may change knowledge_source later in the same step.
    group.collection_source = group.knowledge_source or "external"

    # After an empty visit, the group forgets the point. It stays home until a contact
    # reports another point.
    if group.collected_water_litres <= 0.000001:
        group.known_water_point = None
        group.knowledge_source = None  # Group 27: the group no longer knows a point.
    # Group 27: remember that the group went short today (urgency input).
    if group.unmet_water_litres > 0.000001:
        group.short_today = True


def learn_from_contacts(group):
    """Let a group without a known point learn about one from a social contact."""
    # A group with a known point does not ask contacts for another.
    if group.known_water_point is not None:
        return

    # Each contact reports where it collected water in the last step. A group cannot
    # pass on a newly learned point in the same exchange because it has not visited it.
    reported_points = []
    for contact in group.contacts:
        # The contact collected water in the last step.
        if contact.collected_water_litres > 0.000001:
            point_name = contact.chosen_water_point
            if point_name in group.reachable_point_distances_m:  # The group can walk there.
                reported_points.append(point_name)

    # The group accepts one randomly chosen report, without information about queues.
    # Two reports of the same point make it twice as likely to be chosen as one report.
    if len(reported_points) > 0:
        # Mesa: group.random uses the model's random-number generator. The seed therefore
        # determines this choice.
        group.known_water_point = group.random.choice(reported_points)
        group.knowledge_source = "contact"  # Group 27: R6 is the information channel.


# =========================================================================================
# Group 27: resident rules for the municipality's information and new points
# =========================================================================================


def update_days_short(group):
    """Once a day: add 1 to days_short if the group went short today, otherwise reset it.

    Proposed urgency rule (Esmalian, Dong & Mostafavi 2021): the input for p_act.
    """
    group.days_short = group.days_short + 1 if group.short_today else 0
    group.short_today = False


def tolerance_share(curve, days):
    """Return S(days): the share of households still tolerating a water outage.

    curve is a list of (day, share) pairs with increasing days, read from the water
    tolerance (survival) curve in Esmalian, Dong & Mostafavi (2021). Between listed days
    the share is interpolated linearly; before the first and after the last day it
    stays at the first and last value.
    """
    if days <= curve[0][0]:
        return curve[0][1]
    for (day_a, share_a), (day_b, share_b) in zip(curve, curve[1:]):
        if days <= day_b:
            return share_a + (share_b - share_a) * (days - day_a) / (day_b - day_a)
    return curve[-1][1]


def readiness_to_act(group):
    """Return p_act = p_base + (1 - p_base) * (1 - S(days_short)).

    With urgency_base_probability = 1 (the default) p_act is always 1, which gives the
    agreed rule R5. A lower p_base makes groups that have gone short for longer more
    ready to act on new information.
    """
    p_base = group.model.urgency_base_probability
    if p_base >= 1:
        return 1.0
    survival = tolerance_share(group.model.tolerance_curve, group.days_short)
    return p_base + (1 - p_base) * (1 - survival)


def respond_to_broadcast(group, working_points):
    """R5: the broadcast reaches the group with probability broadcast_reach.

    A reached group without a working known point switches to its nearest reachable
    working point, with probability compliance * p_act (both 1 in the agreed rule).
    Two-step flow (Katz & Lazarsfeld 1955): reached groups then pass the point on to
    contacts through learn_from_contacts (R6) once they have collected water there.
    Random draws are made the same way in every scenario, so that compliance values
    can be compared with common random numbers.
    """
    # Mesa: group.random is the model's seeded generator.
    group.reached_by_broadcast = group.random.random() < group.broadcast_reach
    if not group.reached_by_broadcast:
        return
    if group.known_water_point is not None and group.known_water_point in working_points:
        return  # The group already knows a point with water.

    candidates = {}
    for point_name, distance_m in group.reachable_point_distances_m.items():
        if point_name in working_points:
            candidates[point_name] = distance_m
    if not candidates:
        return  # No announced point is within walking distance.

    act_draw = group.random.random()
    if act_draw < group.compliance * readiness_to_act(group):
        group.known_water_point = find_nearest_point(candidates)
        group.knowledge_source = "broadcast"


def notice_new_point(group, junction_name):
    """R7: a group living within notice_radius_m of a new point notices it.

    It switches when the point is within its walking distance and it knows no point or
    the new point is closer than the one it knows.
    """
    distance_m = group.reachable_point_distances_m.get(junction_name)
    if distance_m is None or distance_m > group.model.notice_radius_m:
        return  # Too far to notice, or beyond the group's walking distance.
    known = group.known_water_point
    if known is None or distance_m < group.reachable_point_distances_m[known]:
        group.known_water_point = junction_name
        group.knowledge_source = "new_point"


# =========================================================================================
# Municipality rules
# =========================================================================================


def observe_city(municipality):
    """Let the municipality record the percentage of groups without a known water point."""
    # The model calculates this percentage just before the municipality observes it.
    # Recording the observation does not change the run.
    municipality.observed_groups_without_point_percent = (
        municipality.model.groups_without_point_percent
    )


def allocate_budget(municipality):
    """M1: split the fixed budget B once at t = 0.

    points_to_open = floor((1 - alpha) * B / cost_per_point)
    broadcast_days = floor(alpha * B / cost_per_broadcast_day)
    The ratio is rounded to 9 decimals before floor, so a ratio such as 0.3 / 0.1
    (2.9999...) is not floored to 2. Unspent remainders are lost.
    """
    model = municipality.model
    budget = model.total_budget
    alpha = model.information_share
    municipality.points_to_open = math.floor(
        round((1 - alpha) * budget / model.cost_per_point, 9)
    )
    municipality.broadcast_days = math.floor(
        round(alpha * budget / model.cost_per_broadcast_day, 9)
    )
    municipality.broadcast_days_left = municipality.broadcast_days


def plan_sites(municipality):
    """M2: choose the junctions of the new points by greedy maximal covering.

    Maximal covering location problem (Church & ReVelle 1974), solved greedily: repeat
    points_to_open times: pick the candidate junction that covers the largest weighted
    population of still-uncovered groups, then mark those groups covered. See
    model_functions.choose_sites_greedy for the details.
    """
    # Imported here: model_functions imports agents.py, which imports this file.
    from model import model_functions

    if municipality.points_to_open == 0:
        return
    municipality.planned_sites = model_functions.choose_sites_greedy(
        municipality.model, municipality.points_to_open
    )


def open_planned_points(municipality):
    """M3: open every planned point. Each opening reruns EPANET.

    A new point supplies water from the next step. Groups living within notice_radius_m
    of it may switch to it (R7, run here for every group after each opening).
    """
    model = municipality.model
    for junction_name in municipality.planned_sites:
        model.open_water_point(junction_name, origin="new")
        municipality.opened_points.append(junction_name)
        # Mesa: do() runs R7 for every group.
        model.groups.do("notice_new_point", junction_name)


def find_working_points(municipality):
    """M4: return the points that currently have water (flow above 0.000001 L/h)."""
    infrastructure = municipality.model.infrastructure
    working_points = []
    for point_name in infrastructure.water_points:
        if infrastructure.current_point_flow_litres_per_hour[point_name] > 0.000001:
            working_points.append(point_name)
    return working_points


def broadcast_working_points(municipality):
    """M4 + M5: if broadcast days are left, announce the working points to all groups.

    Each group is reached with its own probability (R5). One broadcast day is used.
    """
    if municipality.broadcast_days_left <= 0:
        return
    municipality.working_points = find_working_points(municipality)
    working_points = set(municipality.working_points)
    # Mesa: do() runs R5 for every group, passing the announced points.
    municipality.model.groups.do("respond_to_broadcast", working_points)
    municipality.broadcast_days_left -= 1


def act_daily(municipality):
    """Daily municipal actions, in the order of the Step order tab (steps 6-8).

    M3 runs on day setup_delay_days (day 0 is handled at set-up). M4 + M5 run after it,
    so the first broadcast after the opening includes the new points.
    """
    model = municipality.model
    if (
        model.elapsed_days == model.setup_delay_days
        and municipality.planned_sites
        and not municipality.opened_points
    ):
        open_planned_points(municipality)
    broadcast_working_points(municipality)
