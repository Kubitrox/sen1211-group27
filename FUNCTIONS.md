# Function reference: every new or changed function

Use this file to verify the code. Each entry gives:

- **Spec**: the row of `Formalization ABM.xlsx` (Blad1 rules M1–M5, R1–R7; Step order steps 1–13) or the source it implements
- **Does**: what goes in, what comes out, what it changes on the agents/model
- **Check**: a quick hand calculation or property you can verify yourself
- **Tests**: the tests that already cover it
- **vs B**: how the friends' version (`new_and_changed_functions.pdf`) differs; the D-numbers refer to `VERIFICATION.md`

Functions not listed here are unchanged from the base model. The sections follow the 50/25/25 split.

Notation used throughout:
- B = `total_budget`, α = `information_share`
- U = total unmet water, M_p = need met per profile, G = access gap

---

## Part 1: Jakub (50%): agent rules, municipality, step order

### 1.1 Resident rules: `model/agent_functions.py`

#### `choose_water_point(group)` (changed)
- **Spec:** R1, R2 (Step order step 3).
- **Does:** Base logic is unchanged: need = population × 15 × hours / 24, home water = need × supply fraction, and the group goes to its known point if water is still missing. **New:** it resets `collection_source = None` and `reached_by_broadcast = False` at the start of every step.
- **Check:** 10 people, 6 h, supply 0.6 → need 37.5 L, home 22.5 L, unmet 15 L.
- **Tests:** base `tests/test_model.py`.
- **vs B:** Same. B also resets `reached_by_broadcast` here. A's missing reset was bug D12, now fixed.

#### `collect_water(group)` (changed)
- **Spec:** R3, R4 (step 4).
- **Does:** Base logic: take min(unmet, remaining at the point); an empty visit makes the group forget its point.
- **New:**
  - `collection_source` = the channel through which the group knew this point (`knowledge_source`), or `"external"` if other code set the point directly.
  - On forgetting, `knowledge_source = None`.
  - `short_today = True` if need is still unmet (urgency input).
- **Check:** Fixing the channel *at collection time* matters, because R5/R7 can relabel `knowledge_source` later in the same step.
- **Tests:**
  - `test_part3::test_no_new_point_water_before_points_have_water` (caught a real bug)
  - `test_part3::test_water_per_channel_adds_up_to_collected_water`
  - `test_part3::test_point_set_directly_counts_as_external`
- **vs B:** B adds the water to the channel dict directly here; A sums it in `accumulate_water_kpis`. Same totals. B has `empty_visits_to_forget` (D8).

#### `learn_from_contacts(group)` (changed)
- **Spec:** R6 (step 9).
- **Does:** Base logic is unchanged. The only new line sets `knowledge_source = "contact"`.
- **Tests:** base tests.
- **vs B:** Same.

#### `respond_to_broadcast(group, working_points)` (new)
- **Spec:** R5 (step 8); reach = Katz & Lazarsfeld two-step flow; compliance = Lindell & Perry PADM (proposed).
- **Does:**
  1. Always draws `reached_by_broadcast = random < broadcast_reach`. If the group is not reached, it stops here.
  2. If the known point is in `working_points`, the group keeps it.
  3. Candidates = reachable points that are working. If there are none, it stops.
  4. Draws `act`. If act < compliance × p_act, the group switches to the nearest candidate, with `knowledge_source = "broadcast"`.
- **Check:**
  - With the defaults (compliance = 1, p_act = 1), every reached group with a non-working or no known point and a reachable working point switches.
  - The share reached ≈ 0.25 for elderly and ≈ 0.5 for other.
- **Tests:** `test_part2::`
  - `test_full_reach_moves_every_eligible_group_to_its_nearest_working_point`
  - `test_no_reach_or_no_compliance_means_no_broadcast_learning`
  - `test_reach_frequency_matches_probability`
  - `test_compliance_does_not_change_reach_draws`
- **vs B:** Same behaviour by default, but B has no `act` draw (no compliance/urgency), so the random streams differ (D7). B has `broadcast_reach_mode = "fixed"`.

#### `notice_new_point(group, junction_name)` (new)
- **Spec:** R7 (step 6).
- **Does:** Nothing happens if the point is not within the group's walking distance or is farther than `notice_radius_m` (150 m). Otherwise the group switches if it knows no point or the new one is closer; `knowledge_source = "new_point"`.
- **Check:** A group 120 m from the new point that knows a point 200 m away switches. A group at 160 m does not.
- **Tests:** `test_part1::test_notice_rule_r7`, `test_part1::test_manually_opened_point_stays_unknown`.
- **vs B:** Same.

#### `update_days_short(group)` (new, proposed urgency rule, off by default)
- **Spec:** Step order step 5; Esmalian, Dong & Mostafavi (2021).
- **Does:** Runs once a day. `days_short += 1` if `short_today`, otherwise it resets to 0; then `short_today = False`.
- **Tests:** `test_part2::test_days_short_counts_consecutive_days`.
- **vs B:** Not in B (D9).

#### `tolerance_share(curve, days)` (new, proposed)
- **Does:** S(days) from a list of (day, share) pairs, interpolated linearly and clamped at both ends.
- **Check:** curve [(0, 1), (2, 0.6), (4, 0.2)] → S(1) = 0.8, S(3) = 0.4, S(10) = 0.2.
- **Tests:** `test_part2::test_tolerance_share_interpolates_and_clamps`.
- **vs B:** Not in B.

#### `readiness_to_act(group)` (new, proposed)
- **Does:** p_act = p_base + (1 − p_base)(1 − S(days_short)). Returns 1 when p_base = 1, which is the default and gives the agreed R5.
- **Check:** p_base 0.5, S = 0.6 → 0.5 + 0.5 × 0.4 = 0.7.
- **Tests:** `test_part2::test_readiness_to_act_formula`, `test_part2::test_urgency_model_runs_with_a_curve`.
- **vs B:** Not in B.

### 1.2 Municipality rules: `model/agent_functions.py`

#### `allocate_budget(municipality)` (new)
- **Spec:** M1 (set-up). Eq.: points = ⌊(1−α)B / c_point⌋, days = ⌊αB / c_day⌋.
- **Does:** Sets `points_to_open`, `broadcast_days`, `broadcast_days_left`. The ratio is rounded to 9 decimals before the floor, so 0.3 / 0.1 = 2.999… gives 3. Leftover budget is lost.
- **Check:** B = 8, c_point = 1, c_day = 0.4: α 0 → (8, 0), 0.25 → (6, 5), 0.5 → (4, 10), 0.75 → (2, 15), 1 → (0, 20).
- **Tests:** `test_part1::`
  - `test_budget_split_matches_formalisation_table`
  - `test_budget_split_rounds_before_floor`
  - `test_budget_split_never_overspends`
- **vs B:** `calculate_budget_split` uses `floor(x + 1e-6)`. Same results.

#### `plan_sites(municipality)` (new)
- **Spec:** M2 (set-up); Church & ReVelle (1974).
- **Does:** If `points_to_open > 0`, sets `planned_sites = choose_sites_greedy(model, points_to_open)` (see 1.3).
- **vs B:** `choose_sites`; see 1.3.

#### `open_planned_points(municipality)` (new)
- **Spec:** M3 + R7 (step 6).
- **Does:** For each planned site, in order:
  1. `model.open_water_point(site, "new")`, which reruns EPANET
  2. adds the site to `opened_points`
  3. runs `notice_new_point` for every group
- **Check:** A new point has 0 L in the step it opens and flow × 6 L in the next step.
- **Tests:** `test_part1::`
  - `test_points_open_on_the_setup_day`
  - `test_setup_delay_zero_opens_at_setup_and_new_point_has_water_next_step`
  - `test_notice_rule_r7`
- **vs B:** `open_new_points` also skips a site that already has a point and uses a `points_opened` flag. Same effect.

#### `find_working_points(municipality)` (new)
- **Spec:** M4 (step 7).
- **Does:** Returns the points with current flow > 1e-6 L/h.
- **Tests:** `test_part2::test_working_points_are_points_with_flow`.
- **vs B:** Same rule. **But it is computed at a different time**: in B at the start of each step, in A just before each broadcast (D1).

#### `broadcast_working_points(municipality)` (new)
- **Spec:** M4 + M5 (steps 7–8).
- **Does:** If `broadcast_days_left > 0`, runs `respond_to_broadcast` for every group with the current working points, then `broadcast_days_left -= 1`.
- **Check:** α = 1, B = 8 → 20 days: day 0 at set-up, then days 1–19. `broadcast_days_left` = 19 after set-up, 18 after day 1, …, 0 from day 19 on.
- **Tests:** `test_part2::test_one_broadcast_per_day_until_days_run_out`.
- **vs B:** `broadcast` (same).

#### `act_daily(municipality)` (new)
- **Spec:** Step order steps 6–8.
- **Does:** Runs once a day. On `elapsed_days == setup_delay_days`, it opens the planned points if any exist and none are open yet. Then it broadcasts.
- **vs B:** **Different order (D1):** B broadcasts → R6 → opens. Group decision.

### 1.3 Spatial helpers and M2 core: `model/model_functions.py`

#### `choose_sites_greedy(model, number_of_sites)` (new)
- **Spec:** M2.
- **Does:**
  1. Candidates are populated junctions without a point whose supply fraction is at least `min_site_supply_fraction` (0.5), sorted alphabetically.
  2. A group is *uncovered* if no working point lies within its own walking distance.
  3. For each candidate and profile, a sparse matrix lists the homes within that profile's walking distance.
  4. Each round:
     - score = Σ population × `priority_weight` over the uncovered groups the candidate covers
     - pick the argmax; ties go to the alphabetically first candidate
     - mark the groups it covers as covered
  5. **If the best score is ≤ 0 it stops**: the rest of the budget is not spent.
- **Check:** `test_part1::brute_force_first_site` recomputes the first site with plain loops.
- **Tests:** `test_part1::`
  - `test_sites_are_valid_candidates`
  - `test_first_site_maximises_uncovered_population`
  - `test_elderly_weight_never_lowers_elderly_coverage`
- **vs B:**
  - B keeps opening when nobody is left uncovered, using total residents as a second criterion (D3, recommended).
  - Tie-break differs (D4).
  - B allows zero-population candidates (D5).
  - B has `siting_distance_m`; A has `priority_weight` (D6).

#### `prepare_spatial_data(model)` (new)
- **Does:** Runs once at set-up and stores arrays used by the distance calculations:
  - the home junctions and their coordinates
  - per group: the index of its home, its population and its walking distance
  - one mask per profile
- **Tests:** indirect (coverage and site tests).
- **vs B:** B uses `calculate_distances_m` with plain NumPy instead.

#### `nearest_point_distances_m(model, points)` (new)
- **Does:** For every home junction, the distance to the nearest of `points` (inf if there are none), via a cKDTree. The result is cached per set of points.
- **Tests:** `test_part3::test_coverage_percentages_by_brute_force` (indirect).

#### `working_points(model)` (new)
- **Does:** The same test as M4 (flow > 1e-6), callable without a municipality.

#### `open_water_point(model, junction_name, origin="new")` (changed); also the wrapper `WaterAccessModel.open_water_point`
- **Does:** Base logic: add the point, rerun EPANET, give it 0 L this step, add it to each group's reachable points within walking distance. **New:** records `point_origin[junction] = origin`. It deliberately does **not** run R7: only the municipality's M3 does.
- **Tests:** `test_part1::test_manually_opened_point_stays_unknown`; base `test_groups_use_a_new_point_only_after_they_are_told`.
- **vs B:** Same (B has no `origin` argument).

### 1.4 Agents and model: `model/agents.py`, `model/model.py`

#### `ResidentGroup.__init__` (changed)
- **New arguments:** `broadcast_reach`, `compliance`.
- **New attributes:**
  - `reached_by_broadcast`, `collection_source`, `days_short`, `short_today`
  - `knowledge_source`: `"initial"` if the group starts with a point, else None
- **New wrappers:** `respond_to_broadcast`, `notice_new_point`, `update_days_short`. Each only calls the function in `agent_functions.py`.

#### `Municipality` (changed)
- **`__init__`:** sets `points_to_open`, `broadcast_days`, `broadcast_days_left`, `planned_sites`, `opened_points` and `working_points`, then runs M1 (`allocate_budget`) and M2 (`plan_sites`).
- **New wrappers:** `open_planned_points`, `act_daily`, `broadcast`.
- **vs B:** B passes the policy parameters to the municipality. A reads them from the model.

#### `WaterAccessModel.__init__` (changed)
- **New parameters** (all checked in `check_parameters`), with their defaults:

  | Parameter | Default |
  |---|---|
  | `total_budget` | **0** (= base model) |
  | `information_share` | 0.5 |
  | `cost_per_point` | 1 |
  | `cost_per_broadcast_day` | 0.4 |
  | `min_site_supply_fraction` | 0.5 |
  | `setup_delay_days` | 1 |
  | `notice_radius_m` | 150 |
  | `urgency_base_probability` | 1.0 |
  | `tolerance_curve` | None |

- **Set-up order:**
  1. `point_origin`, `prepare_spatial_data`, `initialise_kpis`
  2. `Municipality` (M1, M2)
  3. if the delay is 0: `open_planned_points` (M3, R7)
  4. `broadcast()` for day 0 (M4, M5, R5)
  5. `update_coverage_kpis`
- **Check:** With B = 0, no random numbers are drawn, so every run equals the base model. This was checked step by step against the committed base code for 3 seeds.
- **Tests:**
  - `test_part1::test_zero_budget_does_nothing_and_alpha_is_irrelevant`
  - all base tests
- **vs B:**
  - B's default budget is 8 (D10).
  - With a delay of 0, B broadcasts before opening (D2).

#### `WaterAccessModel.step` (changed)
- **Order:**
  1. fill the points
  2. R1/R2 (`choose_water_point`)
  3. R3/R4 (`collect_water`)
  4. **once a day:** `update_days_short`, then `act_daily` (M3/R7 → M4 → M5/R5), then R6 (`learn_from_contacts`)
  5. summary, then `accumulate_water_kpis` and `update_coverage_kpis`
  6. `observe_city`, then repairs, then collect the data
- **Check:** This is the order of the Step order tab, steps 1–13.
- **vs B (D1):**
  - B records M4 at the start of each step.
  - Once a day, B runs M5/R5 → R6 → M3/R7.

### 1.5 Engine: `engine/hydraulics.py` (two fixes, no model logic)
- `calculate_supply_fractions`: `TemporaryDirectory(..., ignore_cleanup_errors=True)`. Windows sometimes locked the report file during cleanup.
- Module level: each process gets its own TMP/TEMP folder before EPANET loads. Otherwise parallel runs failed at random with EPANET error 307: EPANET's scratch-file names collided, and its DLL copies the environment only once, when it loads.
- **Check:** Run `run_experiments.py scenarios --processes 6`; it must finish all 60 runs.

---

## Part 2: Person 2 (25%): parameters, inputs and model KPIs (`model/model.py`, `model/model_functions.py`)

#### `DEFAULT_PROFILES` (changed)

| Profile | fraction | walking | broadcast_reach | compliance | priority_weight |
|---|---|---|---|---|---|
| elderly | 0.25 | 300 m | 0.25 | 1.0 | 1.0 |
| other | 0.75 | 1000 m | 0.5 | 1.0 | 1.0 |

- **Notes:** The reach values have no source (see LITERATURE.md). Compliance and weight = 1 give the agreed rules.

#### `check_parameters(model)` (changed)
- **New checks** (each raises a `ValueError` naming the parameter):
  - nominal flow ≥ 0; water need > 0
  - per profile: fraction in 0–1, walking ≥ 0
  - `total_budget` ≥ 0
  - `information_share` in 0–1
  - both costs > 0
  - `min_site_supply_fraction` in 0–1
  - `setup_delay_days` a whole number ≥ 0
  - `notice_radius_m` ≥ 0
  - `urgency_base_probability` in 0–1; if it is < 1, a valid curve is required
  - per profile: `broadcast_reach` and `compliance` in 0–1, `priority_weight` > 0
  - `broadcast_reach` **required only if B > 0 and α > 0**
- **Tests:**
  - `test_part1::test_invalid_municipality_parameters_fail`
  - `test_part1::test_broadcast_budget_needs_reach_values`
  - `test_part2::test_urgency_needs_a_tolerance_curve`
- **vs B:** B always requires `broadcast_reach` (D11). B checks `siting_distance_m`, `broadcast_reach_mode` and `empty_visits_to_forget`.

#### `check_tolerance_curve(curve)` (new)
- **Does:** The curve must be a non-empty list of (day, share) pairs, with days strictly increasing and shares in 0–1. A single pair is accepted; it gives a constant S.
- **Tests:** `test_part2::test_urgency_needs_a_tolerance_curve`.

#### `create_groups(model)` (changed)
- **Does:** Base logic is unchanged. It passes each profile's `broadcast_reach` (default 0) and `compliance` (default 1) to the groups.
- **vs B:** Same, apart from compliance.

#### `initialise_kpis(model)` (new)
- **Does:** Sets every running total to zero before step 1:
  - U, the cumulative need and unmet water per profile, M_p, G
  - turned-away and unused water, water per channel (`KNOWLEDGE_SOURCES` = initial, contact, broadcast, new_point, external)
  - the Sphere counters and coverage percentages
- **vs B:** `set_up_kpis`. B starts G at NaN when the profiles are not named elderly/other; A sets NaN from the first step.

#### `accumulate_water_kpis(model)` (new)
- **Spec:** Step order step 10; KPI definitions in Blad1.
- **Does:** Adds this step's need and unmet water to the totals per profile, then computes:

  | Output | Formula |
  |---|---|
  | **U** (m³) | Σ unmet / 1000 |
  | **M_p** (%) | 100 × (1 − Σunmet_p / Σneed_p), cumulative and volume-weighted |
  | **G** (pp) | M_other − M_elderly (positive means the elderly are worse off; NaN without both profile names) |
  | water per channel | `collection_source` of each group that collected |
  | turned-away (L, this step) | Σ (requested − supplied), no clamp |
  | unused (L, this step) | Σ remaining |
  | `max_people_per_point` | max over points of the population choosing that point |
  | `points_over_sphere_limit` | points with more than 250 people |
- **Check:** need 4000 L and unmet 1000 L → M = 75%. M_other 80 and M_elderly 70 → G = 10.
- **Tests:** `test_part3::`
  - `test_total_unmet_equals_sum_of_group_unmet`
  - `test_need_met_per_profile_and_gap`
  - `test_water_per_channel_adds_up_to_collected_water`
  - `test_point_water_balance`
  - `test_point_set_directly_counts_as_external`
- **vs B:** `update_kpis`. Same formulas. B clamps turned-away water with max(0, …) and has no Sphere counters.

#### `update_coverage_kpis(model)` (new)
- **Does:** Per profile:
  - % of residents whose nearest *working* point is beyond their walking distance (a coverage problem, whether or not they know the point)
  - % beyond 500 m (Sphere)
  - also the number of working points, the number of new points open and the broadcast days left
- **Check:** 1,500 of 6,000 elderly residents without a working point within 300 m → 25%.
- **Tests:** `test_part3::test_coverage_percentages_by_brute_force`, `test_part1::test_elderly_weight_never_lowers_elderly_coverage`.
- **vs B:** `calculate_residents_without_working_point_percent` (equivalent; no 500 m KPI).

#### `set_up_data_collection(model)` (changed) and `read_dict_value` (new)
- **New model columns:**
  - `Total unmet water (m3)`, `Access gap (pp)`
  - per profile: `Need met over run, <p> (%)`, `Residents without working point, <p> (%)`, `Residents beyond 500 m, <p> (%)`
  - `Turned-away water (litres)`, `Unused point water (litres)`
  - `Collected via <channel> (litres)`
  - `Max people per point`, `Points over 250 people`, `Working points`, `New points open`, `Broadcast days left`
- **New group columns:** `Knowledge source`, `Reached by broadcast`, `Days short`.
- **`read_dict_value(model, attr, key)`:** returns `model.<attr>[key]` and is used by the per-profile reporters.
- **vs B:** Column names differ (e.g. B uses `Turned away water (L)`). Agree on names before combining the code.

#### Constants
- `KNOWLEDGE_SOURCES`
- `SPHERE_MAX_PEOPLE_PER_TAP = 250`, `SPHERE_MAX_DISTANCE_M = 500` (check both in the Sphere handbook)

---

## Part 3: Person 3 (25%): experiments, analysis, literature

### `analysis/scenarios.py`
- **`BASE_PARAMETERS`:** every model default as a flat dict. Dotted names such as `profiles.elderly.broadcast_reach` set profile values.
- **`RQ_BASE`:** `BASE_PARAMETERS` with B = 8.
- **`ALPHAS`:** [0, 0.25, 0.5, 0.75, 1].
- **`alpha_label(α)`:** returns `"alpha_0.25"`. **`_alpha_grid(extra, prefix)`:** one scenario per α with the same extra changes.
- **Scenario sets:**

  | Set | Contents |
  |---|---|
  | `RQ_SCENARIOS` | `reference` (B = 0) + 5 α values |
  | `RQ_COST_RATIO_SCENARIOS` | c_point / c_day ∈ {1.25, 2.5, 5} → c_day = 1 / ratio |
  | `RQ_ELDERLY_WEIGHT_SCENARIOS` | w_e ∈ {1, 2, 4} |
  | `RQ_COMPLIANCE_SCENARIOS` | compliance ∈ {0.5, 0.75, 1} for both profiles |
- **`ESMALIAN_WATER_TOLERANCE_CURVE`:** **TODO**, fill it from the paper. `rq_urgency` only exists once it is filled.
- **`EXPERIMENTS`:** name → (base, scenarios); `run_experiments.py --set` uses it.
- **`OAT_RANGES`, `LHS_BOUNDS`:** extended with B, α, the two reach values, notice radius, delay and minimum supply.
- **Tests:** `test_part3::test_rq_design_buys_the_specified_points_and_days`, `test_part3::test_every_experiment_set_is_valid`.

### `analysis/kpis.py`
- **`research_question_kpis(steps)`:** turns one run's step table into one row:

  | Reduction | Columns |
  |---|---|
  | **last value** (running totals) | U, G, M_p, water per channel, new points opened |
  | **sum** | turned-away and unused water (→ m³) |
  | **mean** | coverage %, points over 250 |
  | **max** | max people per point |

  Tests: `test_research_question_kpis_reduce_reporters_correctly`.
- **`run_kpis(results)`** (changed): adds these to each run's KPI row.
- **`attach_parameters(kpis, design, names)`:** copies the named scenario parameters into the KPI table, for plotting.
- **`add_budget_effect(kpis, design)`:** `unmet_avoided_per_budget_unit` = (U_reference(seed) − U) / B, paired by seed; NaN when B = 0.
  - Check: reference 100, scenario 90, B = 8 → 1.25.
  - Tests: `test_budget_effect_is_paired_by_seed`.
- **`paired_differences(kpis, kpi)`:** per scenario, the mean over seeds of (scenario − reference) with a 95% t-CI and n. A CI that excludes 0 means a significant effect.
  - Check: diffs −10 and −20 → mean −15.
  - Tests: `test_paired_differences`.

### `analysis/plots.py`
- **`plot_kpi_vs_parameter(kpis, x, kpi, group_by, reference_kpis, ...)`:** mean ± 95% CI against α, one line per `group_by` value. The reference is drawn as a dashed line with a grey CI band.
- **`plot_time_series`** (changed): bands of % columns are clipped to 0–100.
- **vs B:** `plot_allocation_experiment` draws min–max bars over the seeds instead of CIs (D14).

### `analysis/experiment.py`, `analysis/sensitivity.py`
- Unchanged in the RQ step; written in the first step, and `tests/test_analysis.py` covers them.
- Same seeds in every scenario (common random numbers): `test_part3::test_small_rq_experiment_end_to_end` checks that the damage is identical per seed.

### `run_experiments.py` (rewritten)
- **`parse_arguments`:** modes `scenarios|oat|lhs`.
  - `--set rq|rq_cost_ratio|rq_elderly_weight|rq_compliance|examples`
  - `--seeds`, `--samples`, `--network`, `--days`, `--processes`, `--threshold`, `--out`, `--quick`
- **`build_design`:** OAT/LHS run around `RQ_BASE`.
- **`research_question_outputs`:**
  - adds the budget effect and the parameters
  - writes `paired_total_unmet_m3.csv` and `paired_access_gap_pp.csv`
  - plots U, G and the budget effect against α
  - for `rq` also plots need met and U over time
- **`main`:** runs, then saves `runs.csv`, `kpis.csv`, `summary.csv`, `parameters.csv` and the PNGs to `results/<set>_<time>/`.
- **Check:** `python run_experiments.py scenarios --quick` should finish in about a minute.

### `LITERATURE.md`
- Check each source → rule → code claim against the papers. Fill in the Esmalian curve. Confirm the Sphere figures 250 / 500 m.
