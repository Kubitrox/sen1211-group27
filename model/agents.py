"""
Resident groups and the municipality.

Use this file to change agent attributes. To change how agents make decisions, edit
agent_functions.py. The methods here call the rules defined in that file. Read this file
after model.py and before agent_functions.py.


What is in this file, from top to bottom
----------------------------------------
ResidentGroup         A group of residents who live at the same junction and decide
                      together. A junction is where pipes meet and supply connected homes.
choose_water_point()  Calls agent_functions.choose_water_point.
collect_water()       Calls agent_functions.collect_water.
learn_from_contacts() Calls agent_functions.learn_from_contacts.
Municipality          A placeholder that observes the city. Use it as an example when
                      defining, creating and activating another agent type.
observe_city()        Calls agent_functions.observe_city.

The model in model.py creates the resident groups. During each step, it calls their three
rules in the order listed above. Mesa calls a rule by its method name, so each rule needs
a one-line method in the class.

Each resident group has one profile, such as "elderly". The parameter people_per_group
sets the target number of residents per group. The supplied profiles differ only in how
far they can walk.

In a resident group's methods, self refers to that group. The attribute self.model gives
access to the model shared by all groups. Comments starting with "Mesa:" explain the Mesa
calls. The section "Mesa tools used in the code" in README.md lists the tools used here.
"""

from mesa import Agent  # Mesa: Agent represents an agent without a position in a space.

# Mesa: CellAgent represents an agent that occupies a cell and can move to another.
# Each cell in this model corresponds to one node of the water network.
from mesa.discrete_space import CellAgent

from model import agent_functions  # The agent rules are defined in this module.

# =========================================================================================
# Resident groups and their rules
# =========================================================================================


# Mesa: Using CellAgent gives ResidentGroup the Mesa agent tools and lets it move.
class ResidentGroup(CellAgent):
    """Represent residents who live at one junction and make decisions together."""

    def __init__(
        self,
        model,
        cell,
        home_junction,
        population,
        district,
        profile,
        walking_distance_m,
        reachable_point_distances_m,
        broadcast_reach=0.0,
        compliance=1.0,
    ):
        """Store the group's attributes, place it at home and assign its first water point."""
        super().__init__(model)  # Mesa: This adds the group to the model and assigns its unique_id.

        # ---------------------------------------------------------------------------------
        # Agent attributes supplied when the agent is created
        # ---------------------------------------------------------------------------------

        self.cell = cell  # Mesa: Assigning cell places the group at home.
        self.home_junction = home_junction  # This junction supplies the group's homes.
        self.population = population  # This is an average number of residents, so it can be 8.75.
        self.district = district  # The group lives in this district.
        self.profile = profile  # This names the group's profile, such as "elderly".
        self.walking_distance_m = walking_distance_m  # The group can walk up to this distance.
        # Each entry gives a reachable point and its distance from home: {point: metres}.
        self.reachable_point_distances_m = reachable_point_distances_m
        # Group 27: probability that one municipal broadcast reaches the group (two-step
        # flow, Katz & Lazarsfeld 1955). Set per profile; lower for elderly residents.
        self.broadcast_reach = broadcast_reach
        # Group 27 (proposed, PADM, Lindell & Perry 2012): probability that a reached group
        # acts on the broadcast. 1.0 reproduces the agreed rule R5.
        self.compliance = compliance

        # ---------------------------------------------------------------------------------
        # Agent attributes calculated or initialised by the model
        # ---------------------------------------------------------------------------------

        self.home_cell = cell  # The group returns to this cell at the start of every step.
        self.contacts = []  # The model assigns social contacts once all groups exist.
        self.chosen_water_point = None  # This is the point visited in the current step, or None.
        self.water_need_litres = 0.0  # The group needs this many litres in the current step.
        self.home_water_litres = 0.0  # The homes receive this many litres from the pipes.
        self.collected_water_litres = 0.0  # The group collects this many litres at a public point.
        self.unmet_water_litres = 0.0  # The group still needs this many litres after collection.
        # Group 27: whether today's broadcast reached the group (input for R5).
        self.reached_by_broadcast = False
        # Group 27: knowledge_source at the moment of the last collection (for KPIs).
        self.collection_source = None
        # Group 27: consecutive days with unmet need, and whether today had unmet need
        # (proposed urgency rule, Esmalian, Dong & Mostafavi 2021).
        self.days_short = 0
        self.short_today = False

        # A group knows at most one water point. It starts with the nearest point it can
        # reach on foot, or None if no point is within walking distance.
        self.known_water_point = agent_functions.find_nearest_point(
            self.reachable_point_distances_m
        )
        # Group 27: how the group learned its current point: "initial", "contact",
        # "broadcast" or "new_point"; None when it knows no point.
        self.knowledge_source = "initial" if self.known_water_point is not None else None

    def choose_water_point(self):
        """Use water at home, then visit the known point if the group still needs water."""
        agent_functions.choose_water_point(self)

    def collect_water(self):
        """Collect enough water to meet the remaining need, limited by the point's supply."""
        agent_functions.collect_water(self)

    def learn_from_contacts(self):
        """Learn about a water point from a contact if the group does not know one."""
        agent_functions.learn_from_contacts(self)

    def update_days_short(self):
        """Once a day: count consecutive days with unmet need (urgency input)."""
        agent_functions.update_days_short(self)

    def respond_to_broadcast(self, working_points):
        """R5: maybe receive today's broadcast and switch to the nearest working point."""
        agent_functions.respond_to_broadcast(self, working_points)

    def notice_new_point(self, junction_name):
        """R7: switch to a newly opened point close to home if it is closer than the known one."""
        agent_functions.notice_new_point(self, junction_name)


# =========================================================================================
# Municipality: splits a fixed emergency budget between broadcasts and new points
# =========================================================================================


# Mesa: Municipality uses Agent because it does not occupy a cell in the water network.
class Municipality(Agent):
    """Spend a fixed emergency budget on broadcasting working points and opening new points.

    Rules (Formalization ABM.xlsx): M1 split the budget, M2 plan sites, M3 open the
    points after a set-up delay, M4 find working points, M5 broadcast them daily.
    With total_budget = 0 the municipality only observes, as in the base model.
    """

    def __init__(self, model):
        """Split the budget (M1) and plan the sites of the new points (M2)."""
        super().__init__(model)  # Mesa: This adds the municipality to the model.

        # ---------------------------------------------------------------------------------
        # Agent attributes calculated or initialised by the model
        # ---------------------------------------------------------------------------------

        self.observed_groups_without_point_percent = 0.0  # This is the last observed percentage.
        self.points_to_open = 0  # M1: number of new points bought.
        self.broadcast_days = 0  # M1: number of broadcast days bought.
        self.broadcast_days_left = 0  # M5: broadcast days not yet used.
        self.planned_sites = []  # M2: junctions where the new points will open.
        self.opened_points = []  # M3: new points that are open.
        self.working_points = []  # M4: points with water at the last check.

        agent_functions.allocate_budget(self)  # M1
        agent_functions.plan_sites(self)  # M2

    def observe_city(self):
        """Record the share of groups without a known water point at the end of the step."""
        agent_functions.observe_city(self)

    def open_planned_points(self):
        """M3: open every planned point (and let nearby groups notice them, R7)."""
        agent_functions.open_planned_points(self)

    def act_daily(self):
        """Once a day: open the planned points on the set-up day, then broadcast (M3-M5)."""
        agent_functions.act_daily(self)

    def broadcast(self):
        """M4 + M5: find the working points and broadcast them if broadcast days are left."""
        agent_functions.broadcast_working_points(self)
