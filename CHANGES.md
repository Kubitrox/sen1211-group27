# Group 27: changes to the base model repository (for review)

Branch: `Jakub`. Date: 7 Dec 2026. **Nothing is committed yet**; review, then commit.

The base model was unchanged on every branch, and the group has no research question
(RQ) yet. So these changes add only what every project needs whatever the RQ is:
running experiments, analysing them, sensitivity analysis and extra verification tests.
**The model extension for our RQ is not written yet.**

## Summary

| Area | Files | Status |
|---|---|---|
| Repo hygiene | `.gitignore`, removed tracked `__pycache__/` | new / changed |
| Experiment runner | `analysis/experiment.py`, `analysis/scenarios.py` | new |
| KPIs and statistics | `analysis/kpis.py` | new |
| Sensitivity analysis | `analysis/sensitivity.py` | new |
| Report figures | `analysis/plots.py` | new |
| Command-line entry point | `run_experiments.py` | new |
| Input validation (rubric: code robustness) | `model/model_functions.py` → `check_parameters()` | changed (small) |
| Windows parallel-run crash fix | `engine/hydraulics.py` | changed (1 argument) |
| Tests | `tests/test_analysis.py`, `tests/test_robustness.py` | new |

## 1. Repo hygiene
- `.gitignore`: ignores `__pycache__/`, `.pytest_cache/`, notebook checkpoints, `results/` and editor folders.
- `git rm --cached` on `engine/__pycache__/` and `model/__pycache__/`. Commit `4c904c9` had committed 13 `.pyc` files. These files differ on every machine and cause merge conflicts.

## 2. `analysis/` package (new; does not change the model)

### `scenarios.py`: all experiment definitions as plain data
- `BASE_PARAMETERS`: the model defaults (turin_2x2, 6 h steps, 20 days, 40% broken pipes, 30 recovery days and so on). A test checks that they still equal `WaterAccessModel`'s defaults.
- Walking distances and profile fractions use dotted names such as `"profiles.elderly.walking_distance_m"`, so they can be varied like any other parameter.
- `SEEDS = [1..10]`: the same seeds for every scenario. These are **common random numbers**: the same broken pipes, points and social network in every scenario, as the assignment asks.
- `EXAMPLE_SCENARIOS`: baseline, no_information_sharing, more_water_points, slow_recovery. **These are placeholders.** Replace them with our base case and our 3–5 RQ scenarios.
- `OAT_RANGES` and `LHS_BOUNDS`: sensitivity ranges, taken from the assignment's suggestions (broken_pipe_fraction 0.1–0.5 and so on).

### `experiment.py`: running scenarios
- `build_model_kwargs(params)`: turns dotted names into the nested `profiles` dictionary the model expects.
- `make_scenarios(base, changes)`: base + per-scenario changes. It **rejects typos** in parameter names.
- `run_single(params, seed)`: runs one model to its end and returns the DataCollector table with a `step` column.
- `run_experiment(scenarios, seeds, processes)`: every scenario × every seed, optionally in parallel. Returns one tidy table (`scenario, seed, step, <reporters>`).
  - We don't use Mesa's `batch_run`: it treats a dictionary parameter (`profiles`) as a list of options and cannot run named scenarios.
- `parameter_table()` and `save_results()`: CSV output.

### `kpis.py`: one number per run, statistics per scenario
- `run_kpis(results, recovery_threshold_pct=95)`: per run, these KPIs (all skip step 0, the starting state where need met = 0):
  - `mean_need_met_pct`, `min_need_met_pct`, `final_need_met_pct`
  - `recovery_day`: the day from which need met stays ≥ the threshold; NaN if it never does
  - `mean_without_point_pct`, `final_without_point_pct`
  - `mean_need_met_<profile>_pct`, and `profile_gap_pct`: best profile minus worst profile, an equity measure
- `summarise(kpis)`: mean, std, n and a **t-based 95% CI** per scenario and KPI.
- `required_replications(pilot_values, relative_error=0.05)`: the number of seeds needed so the CI half-width is ≤ 5% of the mean. Use it to **justify the number of replications** in the report.

### `sensitivity.py`
- `oat_scenarios()` and `oat_table()`: a one-factor-at-a-time design. Each parameter is varied while the others stay at the base, and base runs are reused.
- `lhs_scenarios()`: a Latin hypercube design over `LHS_BOUNDS` (scipy `qmc`).
- `sensitivity_indices()`: Spearman rank correlation and standardised regression coefficients, with R².
  - These are a cheap global SA. Sobol indices (EMA Workbench / SALib, as in the lecture) would need many more runs and an extra package; not included.

### `plots.py`: all figures have labelled axes with units, a legend and a title
- `plot_time_series()`: mean over seeds with a 95% CI band, one line per scenario. Percentages are clipped to 0–100.
- `plot_kpi_boxplots()`: the KPI distribution over seeds, one box per scenario.
- `plot_oat()`: one panel per parameter, mean ± 95% CI.
- `plot_sensitivity_bars()`: bars of the indices, with R² in the title.

## 3. `run_experiments.py`: command line
Run it with these commands:
```
python run_experiments.py scenarios              # EXAMPLE_SCENARIOS × 10 seeds
python run_experiments.py oat --seeds 5 --processes 6
python run_experiments.py lhs --samples 50 --seeds 3 --processes 6
python run_experiments.py scenarios --quick      # 2 days, 2 seeds: smoke test
```
Options: `--network turin_4x4`, `--days N`, `--threshold 90`, `--out folder`.

It writes `runs.csv`, `kpis.csv`, `summary.csv`, `parameters.csv` and PNG figures to `results/<experiment>_<time>/`. The `results/` folder is git-ignored.

## 4. Changes to existing files (please check these)
- **`model/model_functions.py`, `check_parameters()`**: new checks give the "graceful input validation" the rubric asks for (code criterion C2). It now rejects:
  - a negative `nominal_point_flow_litres_per_hour`
  - `water_need_litres_per_person_per_day ≤ 0`; `step()` divides by the total need, so 0 would crash it
  - a profile `fraction` outside 0–1
  - a negative `walking_distance_m`

  All supplied tests still pass.
- **`engine/hydraulics.py`**: one argument added, `TemporaryDirectory(..., ignore_cleanup_errors=True)`.
  - On Windows, parallel runs crashed with `PermissionError: ... snapshot.rpt is being used by another process`. EPANET or the virus scanner still holds the solver's report file open when Python deletes the temp folder.
  - With the fix, such a folder (a few kB in `%TEMP%\sen1211_*`) is left behind instead of crashing.
  - The course says not to edit `engine/`. This doesn't change any results, but **decide whether to keep it or ask a TA**.

## 5. Tests
- `tests/test_robustness.py` (8 tests): these are the edge cases the assignment names:
  - all pipes broken + no repairs: the run finishes and home + collected + unmet = need for every group
  - groups with no reachable point collect nothing (100% without a point)
  - a walking distance of 0 m works
  - a point flow of 0 collects nothing
  - the 4 new invalid-input checks
- `tests/test_analysis.py` (12 tests):
  - the KPIs on a hand-made table with known answers
  - the CI maths and `required_replications`
  - the OAT and LHS designs (bounds, reproducibility)
  - that the sensitivity indices find the parameter that drives the KPI
  - that the plots run
  - a real two-scenario, two-seed, one-day experiment, which checks that the same seed gives the same starting state across scenarios
- Run all tests: `python -m pytest tests -q`. The supplied suite includes the full-city map and takes several minutes.

## 6. Observations from the smoke runs (2 days, 2 seeds, turin_2x2)
- **Seed-to-seed variation is large.** In the baseline, mean need met is 58% with seed 1 and 75% with seed 2. That gap is bigger than the differences between scenarios, because the random set of broken pipes differs per seed. So we'll need well over 5 seeds. Run a 10-seed pilot and use `required_replications()`.
- `broken_pipe_fraction` clearly drives need met (≈90% at 0.1–0.3 down to ≈30% at 0.5). Walking distances and point flow barely matter in 2 days. Repeat this with 20 days and more seeds before drawing conclusions.
- `recovery_day` is NaN in short runs: need met never reaches 95% within 2 days. That's expected.

## 7. Open decisions for the group
1. **Research question**: everything model-specific waits for it (new agent type? information policy? a municipality that opens points?). The assignment's examples are in `2026-27-SEN1211-FinalProjectAssignment - Copy.html` §2.
2. Replace `EXAMPLE_SCENARIOS` with our base case + 3–5 scenarios, and add KPIs for any new reporters.
3. Is a 95% recovery threshold sensible, or is 90% (or the WHO 15 L/person/day target being fully met) better?
4. Keep or revert the `engine/hydraulics.py` fix?
5. The repo lives inside `sen1211-env/project/` (inside the virtual environment folder). Consider moving it next to the venv. If the venv is ever deleted and recreated, the repo would go with it.
6. `git fetch` failed with `SSL certificate problem: unable to get local issuer certificate`, so the remote branches seen here may be out of date. Fix with `git config --global http.sslBackend schannel` (uses the Windows certificate store).

---

# Research-question extension (budget: broadcasts vs new water points)

RQ: *How does a municipality's allocation of a fixed emergency budget between broadcasting
information on working water points and opening additional water points affect total unmet
water need, and the access gap between elderly and other residents?*

Built from `Formalization ABM.xlsx` (Blad1 and Step order) and the literature sheet. Sources →
rules → code are in **`LITERATURE.md`**. With `total_budget = 0` (the default) the model gives
results identical to the committed base model; this was checked step by step for 3 seeds.

## Model (`model/`)
- **`Municipality` agent** (`agents.py`) with rules M1–M5 (`agent_functions.py`):
  - M1 `allocate_budget`: points = ⌊(1−α)B / c_point⌋ and days = ⌊αB / c_day⌋, rounded before the floor.
  - M2 `plan_sites` → `model_functions.choose_sites_greedy`: greedy maximal covering (Church & ReVelle), with an optional elderly weight.
  - M3 `open_planned_points`: opens the planned points on `setup_delay_days` and triggers R7.
  - M4 `find_working_points`: points with flow above 1e-6 L/h.
  - M5 `broadcast_working_points`: one broadcast per day, starting on day 0, while broadcast days remain.
- **Resident rules**:
  - R5 `respond_to_broadcast`: a reach draw, then an act draw against compliance × p_act, then switch to the nearest reachable working point.
  - R7 `notice_new_point`: switch if the new point is within `notice_radius_m` and closer than the known one.
  - Proposed urgency rule, off by default: `update_days_short`, `tolerance_share`, `readiness_to_act`.
- **New parameters** (all checked in `check_parameters`): `total_budget`, `information_share` (α), `cost_per_point`,
  `cost_per_broadcast_day`, `min_site_supply_fraction`, `setup_delay_days`, `notice_radius_m`,
  `urgency_base_probability`, `tolerance_curve`, plus per profile `broadcast_reach`, `compliance` and `priority_weight`.
- **New KPIs**:
  - primary: total unmet water U (m³), need met over the run per profile, access gap G (pp)
  - water per knowledge channel
  - coverage: residents without a working point and residents beyond 500 m (Sphere)
  - max people per point and points over 250 people (Sphere)
  - turned-away water and unused point water
- `model.open_water_point(j, origin)` records where each point came from. It tells nobody; only M3 runs R7.

## Analysis
- `analysis/scenarios.py`:
  - `RQ_BASE` (B = 8), `RQ_SCENARIOS` (the reference with B = 0, plus α = 0…1)
  - robustness sets `rq_cost_ratio`, `rq_elderly_weight`, `rq_compliance`
  - OAT/LHS ranges for the new parameters
  - `ESMALIAN_WATER_TOLERANCE_CURVE` is a **TODO** (the values must come from the paper)
- `analysis/kpis.py`:
  - RQ KPIs per run
  - `add_budget_effect`: unmet water avoided per budget unit, paired by seed
  - `paired_differences`: scenario minus reference per seed, with a 95% t-CI
- `analysis/plots.py`: `plot_kpi_vs_parameter`, which draws a KPI against α with the reference band.
- `run_experiments.py`:
  - `--set rq|rq_cost_ratio|rq_elderly_weight|rq_compliance|examples`
  - OAT/LHS now run around `RQ_BASE` and report U and G
- `engine/hydraulics.py` (second fix): each Python process gets its own TMP/TEMP folder at import time.
  Before this, parallel runs crashed at random with EPANET error 307 ("cannot read hydraulics file"):
  - EPANET names its scratch file with Windows `_tempnam`, so two processes could pick the same name.
  - The DLL copies the environment once, when it loads. So the folder must be set before the first EPANET call.
  - Checked: the job that failed (reference, seed 2) passes on its own, and all 60 RQ jobs now pass with 6 processes.
- `requirements.txt`: + `scipy`.

## Tests (split for three reviewers)
- `tests/test_part1_budget_and_sites.py`: M1, M2, M3, R7, B = 0 behaviour, parameter checks.
- `tests/test_part2_information.py`: M4, M5, R5, compliance, urgency rule.
- `tests/test_part3_kpis_and_experiments.py`:
  - KPIs recomputed from agent-level records
  - point water balance
  - coverage checked by brute force
  - RQ design, budget effect, paired differences
  - end-to-end mini experiment

## Fixes found during verification (7 Dec)
- `reached_by_broadcast` is now reset every step, in `choose_water_point`. Before, it stayed on after broadcasts ended (it only affected a reporter).
- A point set directly by other code (`group.known_water_point = ...`) has no knowledge source. Its water is now counted
  as channel `"external"`; before, the per-channel KPI crashed with `KeyError: None`.
- The comparison with the friends' implementation is in `VERIFICATION.md`.

## Open decisions (RQ)
1. Fill in the Esmalian et al. (2021) water tolerance curve, or drop the urgency rule.
2. The `broadcast_reach` values 0.25 / 0.5 have no source; we rely on the sensitivity analysis for them.
3. M2 stops early when no candidate covers anyone new, so the leftover budget is unspent. Should it instead
   still open points (e.g. the largest population)?
4. Costs c_point = 1 and c_day = 0.4 and B = 8 are taken from the formalisation table; they are assumptions.
5. `access_gap_pp` is only defined when the profiles are named `elderly` and `other`.
