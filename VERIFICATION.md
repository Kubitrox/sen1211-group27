# Verification plan: two independent implementations + 50/25/25 split

We have two implementations of the same formalisation:

- **A** = this repository (`sen1211-group27`, branch `Jakub`).
- **B** = the friends' version, described in `new_and_changed_functions.pdf` (from `SEN1211_model_aangepast.zip`).

They were written independently, so where they agree that is a good sign, and where they
differ one of them is wrong or the spec is ambiguous. Section 1 lists every difference
found. Section 2 divides the verification work.

## 1. Comparison A vs B

### 1a. Same logic (written differently)

| Rule | A | B | Verdict |
|---|---|---|---|
| M1 budget split | `allocate_budget`: `floor(round(x, 9))` | `calculate_budget_split`: `floor(x + 1e-6)` | Same results for all realistic inputs (B = 8 table: 8/0, 6/5, 4/10, 2/15, 0/20). |
| M4 working points | flow > 1e-6 L/h | flow > 1e-6 L/h | Identical. |
| R5 "keep a working known point" | keeps it if the known point is on the list | same | Identical. |
| R5 switch | nearest reachable working point | nearest reachable listed point | Identical. |
| R7 notice | within `notice_radius_m` and reachable; switch if no point or closer | same | Identical. |
| R7 trigger | only from M3, not from `open_water_point` | same | Identical. |
| R6 contacts | base rule, source "contact" | same | Identical. |
| Water per channel | `collection_source` fixed at collection time, summed in `accumulate_water_kpis` | added to the dict directly in `collect_water` | Same totals. Both avoid relabelling by R5/R7 after collection. |
| U, M_p, G | volume-weighted running totals; G = M_other − M_elderly; NaN without these profile names | same | Identical definitions. |
| Turned-away / unused water | per step, `requested − supplied` (no clamp) and `remaining` | same, but clamped with `max(0, …)` | Same up to rounding noise (A can show −1e-9). |
| Residents without a working point | KD-tree distance ≤ walking distance | working ∩ `reachable_point_distances_m` | Equivalent, because the reachable dict holds exactly the points within walking distance, new points included. |
| M2 core | greedy maximal covering of uncovered residents, uncovered = no working point within walking distance | same | Same idea. See the differences below. |

### 1b. Real differences (the group must decide)

| # | Topic | A (this repo) | B (friends) | Effect | Suggestion |
|---|---|---|---|---|---|
| D1 | **Daily order** | Follows the "Step order" tab: collect → M3/R7 → M4 → M5/R5 → R6. | M4 at the *start* of each step; end of day M5/R5 → R6 → M3/R7. | Opening day only. In A, the broadcast that day already lists the new points (they have flow after EPANET reruns); in B they are listed from the next day. In B, R6 runs before R7. | Decide one order, then update the Step order tab or the code. Both are defensible. B's argument: a broadcast should not send groups to a point that has had no water yet. |
| D2 | **Set-up with delay 0** | M3 before the day-0 broadcast | day-0 broadcast before M3 | Only when `setup_delay_days = 0` (not the default). | Follow whatever D1 decides. |
| D3 | **M2 when nobody is left uncovered** | Stops: the leftover points are **not bought** (budget unspent). | Keeps opening at the site that covers the most residents in total (second tie-break). | Matters for large B or α ≈ 0. B spends the full budget. | B is closer to "spend the fixed budget". Recommend switching A to B's rule. This was already an open decision in `CHANGES.md`. |
| D4 | M2 tie-break | Alphabetically first junction | (uncovered, total residents), then the first in `resident_data` order | Different sites when scores tie. | Cosmetic. Agree on one. |
| D5 | M2 candidates | Populated junctions only | All junctions in `resident_data` (may include population 0) | Small. | Check whether `resident_data` contains zero-population junctions. |
| D6 | M2 extras | `profiles.<p>.priority_weight` (Dargin & Mostafavi) | `siting_distance_m` (one distance for everyone, e.g. Sphere 500 m) | Off by default in both. | Could keep both. |
| D7 | R5 random draws | Extra "act" draw (compliance × p_act) whenever a candidate exists | No act draw. Has `broadcast_reach_mode` "fixed" (draw once per run) or "independent" | With defaults, both give the same *behaviour*. Random streams differ, so runs are not bit-identical across A and B. | Keep "fixed" from B as an extra robustness check? |
| D8 | R4 forgetting | Base rule (forget after 1 empty visit) | `empty_visits_to_forget` (default 1) + helper functions `adopt_point`/`forget_point` | None at the default. | Optional sensitivity parameter from B. |
| D9 | Proposed rules | Compliance (PADM) and urgency (Esmalian; curve still TODO) are implemented, off by default | Not implemented | None at the default. | Group decision: report them or drop them. |
| D10 | Default `total_budget` | 0 (the default model = the base model) | 8 (the default model = a policy run) | Only matters for code that relies on defaults. | Keep 0: the reference run and the base tests use the defaults. |
| D11 | `broadcast_reach` check | Required only when a broadcast budget exists | Always required for every profile | B rejects custom profiles without `broadcast_reach` even when B = 0. | A's version keeps the supplied base tests passing. |
| D12 | `reached_by_broadcast` | **Bug in A, now fixed**: the flag was never reset after broadcasts ended | Reset each step in `choose_water_point` | Only affected the group-level reporter. | Fixed in A the same way as in B. |
| D12b | Point set directly by other code | **Bug in A, now fixed**: water collected there crashed the channel KPI (`KeyError: None`); the supplied test `test_groups_use_a_new_point_only_after_they_are_told` caught it | Silently adds a `None` key to the channel dict | A now counts it as channel `"external"` (new test added). | Fixed in A. |
| D13 | Extra KPIs | Sphere KPIs (beyond 500 m, max people per point, points over 250), working/new points, broadcast days left | "Water points" count | Outputs only. | – |
| D14 | Experiment code | `run_experiments.py` + `analysis/` (CRN, paired CIs, OAT/LHS, parallel runs) | `plot_allocation_experiment` + notebook with `mesa.batch_run` | B's figure shows min–max bars; A's shows 95% CIs and the reference band. | Use one pipeline in the report. |

### 1c. Results of A (main experiment, 10 seeds, 20 days, turin_2x2, B = 8)

The figures are paired differences against the reference (B = 0, same seeds), with 95% CIs.

| α | U (m³), mean | ΔU vs reference | G (pp), mean | ΔG vs reference |
|---|---|---|---|---|
| reference | 1195 | – | 7.5 | – |
| 0.00 (8 points) | 929 | −266 [−348, −184] | 6.9 | −0.6 [−1.6, 0.3] |
| 0.25 | 604 | −591 [−708, −475] | 7.8 | +0.3 [−1.6, 2.3] |
| 0.50 | 558 | −638 [−775, −500] | 7.5 | 0.0 [−2.2, 2.2] |
| 0.75 | 612 | −583 [−694, −472] | 8.2 | +0.6 [−1.5, 2.7] |
| 1.00 (20 days of broadcasting) | 811 | −384 [−497, −271] | 12.0 | **+4.5 [2.8, 6.2]** |

A useful cross-check: run B with the same settings and see whether it shows the same pattern.
That pattern is a U-shaped U with its minimum around α = 0.5, and a gap that widens only at α = 1.
Exact numbers will differ because of D1, D3 and D7.

## 2. Division of the verification work (50 / 25 / 25)

For each function, each person:
1. reads it against the spec (Blad1 / Step order) and against B's version
2. runs the matching tests
3. adds at least one hand-calculated check
4. writes down every disagreement

Run the tests with `python -m pytest tests/<file> -q`.

### Person 1: Jakub (50%): the model's behaviour (agents, rules, step order)
Highest risk, and most of the differences D1–D9 are here.

| File | Functions |
|---|---|
| `model/agent_functions.py` | `choose_water_point` and `collect_water` (changes), `learn_from_contacts` (source label), `respond_to_broadcast` (R5), `notice_new_point` (R7), `allocate_budget` (M1), `plan_sites` (M2), `open_planned_points` (M3), `find_working_points` (M4), `broadcast_working_points` (M5), `act_daily`, `update_days_short`, `tolerance_share`, `readiness_to_act` |
| `model/model_functions.py` | `choose_sites_greedy` (M2 core), `prepare_spatial_data`, `nearest_point_distances_m`, `working_points`, `open_water_point` |
| `model/model.py` | `WaterAccessModel.__init__` (set-up order), `step()` (daily order: **decide D1/D2**) |
| `model/agents.py` | `ResidentGroup` (new attributes + wrappers), `Municipality` |
| `engine/hydraulics.py` | The two Windows fixes (cleanup errors; a TMP folder per process, error 307) |
| Tests | `tests/test_part1_budget_and_sites.py`, `tests/test_part2_information.py`, plus the B = 0 equivalence with the base model |
| Decisions to bring to the group | D1, D2, D3, D4, D5, D7, D8, D9 |

### Person 2 (25%): parameters, inputs and model KPIs
| File | Functions |
|---|---|
| `model/model.py` | `DEFAULT_PROFILES` and the new `__init__` parameters (names, defaults, units) |
| `model/model_functions.py` | `check_parameters` (all new checks), `check_tolerance_curve`, `create_groups` (passes reach/compliance), `initialise_kpis`, `accumulate_water_kpis` (U, M_p, G, turned-away, unused, per channel, people per point), `update_coverage_kpis` (residents without a point / beyond 500 m), `set_up_data_collection` (new reporters), `read_dict_value` |
| Tests | `tests/test_part3_kpis_and_experiments.py`, the model-KPI tests (the first six) |
| Decisions | D10, D11, D13; check the Sphere figures (250 people, 500 m) in the handbook |

### Person 3 (25%): experiments, analysis and literature
| File | Functions |
|---|---|
| `analysis/scenarios.py` | `RQ_BASE`, `RQ_SCENARIOS`, `alpha_label`, the `rq_*` sets, `EXPERIMENTS`, the new OAT/LHS ranges, `ESMALIAN_WATER_TOLERANCE_CURVE` (fill from the paper) |
| `analysis/kpis.py` | `research_question_kpis`, `attach_parameters`, `add_budget_effect`, `paired_differences`, changes to `run_kpis` |
| `analysis/plots.py` | `plot_kpi_vs_parameter`, the % clipping in `plot_time_series` |
| `run_experiments.py` | `build_design`, `research_question_outputs`, `main` |
| `LITERATURE.md` | Check every claim against the papers (the code author did not read them) |
| Tests | `tests/test_part3_kpis_and_experiments.py`, the experiment tests (the last seven) |
| Decisions | D14; rerun B's notebook and compare it with section 1c |
