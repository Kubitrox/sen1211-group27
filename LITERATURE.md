# Literature → model rules → code

This file maps every source in `Kopia SEN1211 project_ literature for agent rules.xlsx` and in the
"Proposed additions" rows of `Formalization ABM.xlsx` to the rule or parameter it grounds and to the
code that implements it.

Content about the sources comes from our spreadsheets. **The code author did not read the papers.**
Check each claim against the paper before citing it in the report.

**Research question.** How does a municipality's allocation of a fixed emergency budget between
broadcasting information on working water points and opening additional water points affect total
unmet water need, and the access gap between elderly and other residents?

## Status legend

| Status | Meaning |
|---|---|
| **Agreed, implemented** | In the formalisation table (Blad1) and in the code; on by default. |
| **Proposed, implemented, off** | In the code, but the default reproduces the agreed rule. Switch it on with the parameter shown. |
| **Proposed, needs data** | Code exists, but it needs values from the paper that are not filled in. |
| **Validation only** | Used to check results, not to drive behaviour. |
| **Assumption** | No source; covered by a sensitivity analysis instead. |

## 1. Sources and how the model uses them

| # | Source | Rule / parameter | How it becomes a rule | Code | Status |
|---|---|---|---|---|---|
| 1 | Lindell & Perry (2012), Protective Action Decision Model | R5 compliance: `profiles.<p>.compliance` (p_comply) | A reached group acts on the broadcast only with probability `compliance × p_act`. The PADM chain is receive → heed → believe → act. `broadcast_reach` covers "receive" and `compliance` covers the rest. | `agent_functions.respond_to_broadcast`, `DEFAULT_PROFILES` in `model.py` | Proposed, implemented, off (compliance = 1). Experiment `rq_compliance` sweeps {0.5, 0.75, 1}. |
| 2 | Esmalian, Dong & Mostafavi (2021), tolerance (survival) curves | Urgency: `days_short`, `p_act = p_base + (1 − p_base)(1 − S(days_short))` | Readiness to act rises as the group's tolerance of the water outage runs out. S(d) is the share of households still tolerating after d days. | `agent_functions.update_days_short`, `tolerance_share`, `readiness_to_act`; parameters `urgency_base_probability`, `tolerance_curve` | **Proposed, needs data.** Fill `ESMALIAN_WATER_TOLERANCE_CURVE` in `analysis/scenarios.py` from the paper's water curve; `rq_urgency` then runs. The data come from Houston (Hurricane Harvey), so state the transfer to Turin as an assumption. |
| 3 | Katz & Lazarsfeld (1955), two-step flow | R5 reach + R6 | A broadcast reaches only a share of groups directly (`broadcast_reach`). Those groups pass the point on to contacts through the existing R6 once they have collected water there. | `respond_to_broadcast` (reach draw), `learn_from_contacts` (R6) | Agreed, implemented. **The values 0.25 / 0.5 are assumptions:** the spreadsheet notes that Wireless RERC (2013) does not give reach probabilities. They are swept in the OAT (`profiles.*.broadcast_reach`) and LHS designs. |
| 4 | Church & ReVelle (1974), maximal covering location problem | M2 site choice | The greedy maximal-covering rule: open one point at a time at the junction that newly covers the most residents who have no working point within their walking distance. | `model_functions.choose_sites_greedy` (called by `agent_functions.plan_sites`) | Agreed, implemented. The greedy heuristic, not the exact optimum, is our modelling choice; say so in the report. |
| 5 | Dargin & Mostafavi (2020), well-being risk disparity | M2 elderly priority: `profiles.elderly.priority_weight` (w_e) | The coverage score weights elderly residents by w_e. | `choose_sites_greedy` | Proposed, implemented, off (w_e = 1). Experiment `rq_elderly_weight` sweeps {1, 2, 4}. |
| 6 | Sphere Association (2018), water supply standard 2.1 | Validation KPIs: ≤ 250 people per tap; ≤ 500 m to a point | Reported, not used in decisions: "Max people per point", "Points over 250 people", "Residents beyond 500 m, \<profile\> (%)". | `SPHERE_MAX_PEOPLE_PER_TAP`, `SPHERE_MAX_DISTANCE_M`, `accumulate_water_kpis`, `update_coverage_kpis` in `model_functions.py` | Validation only. **The spreadsheet says to check both figures in the handbook.** |
| 7 | Kammouh, Cimellaro & Mahin (2018), lifeline downtime / restoration curves | Validation of the recovery pattern | Compare the shape of "Water need met (%)" over time in the reference run (B = 0) with the recorded water-lifeline restoration curves. | Figure `need_met_over_time.png` from `run_experiments.py scenarios --set rq` | Validation only (face validation; done by eye, no code comparison). |
| 8 | WHO (n.d.), Humanitarian emergencies; Sphere (2018) standard 2.1 | `water_need_litres_per_person_per_day = 15` | Existing base-model parameter. | `model.py` | Assumption justified. Cite one or both consistently. |
| 9 | Città di Torino, Ufficio di Statistica (2025) | `people_per_group = 10` ≈ 5 households (1.88 persons per household) | Existing base-model parameter, kept. | `model.py` | Assumption justified. The spreadsheet also mentions `people_per_group = 2` (one household per agent) as an option; not done. |
| – | Assumption (no source) | `cost_per_point`, `cost_per_broadcast_day` (cost ratio), `total_budget`, `setup_delay_days`, `notice_radius_m`, `min_site_supply_fraction` | – | `model.py` parameters | Assumption. `rq_cost_ratio` sweeps c_point / c_day ∈ {1.25, 2.5, 5}. The OAT covers B, delay, notice radius and minimum supply. |

## 2. Which experiment answers which part of the RQ

| Experiment (`run_experiments.py scenarios --set …`) | Varies | Answers |
|---|---|---|
| `rq` | α ∈ {0, 0.25, 0.5, 0.75, 1} at B = 8, plus the reference B = 0 | The RQ itself: U and G against α. The reference run gives the budget effect `unmet_avoided_per_budget_unit`. |
| `rq_cost_ratio` | α × c_point/c_day ∈ {1.25, 2.5, 5} | Does the best α depend on the assumed costs? |
| `rq_elderly_weight` | α × w_e ∈ {1, 2, 4} (Dargin & Mostafavi) | Can site choice close the access gap? |
| `rq_compliance` | α × compliance ∈ {0.5, 0.75, 1} (PADM) | How fragile is the broadcast's value if not everyone acts on it? |
| `rq_urgency` | α with the urgency rule (Esmalian et al.) | Only after the curve is filled in. |
| `oat`, `lhs` | Assumed parameters around RQ_BASE | Sensitivity of U and G (assignment step 7). |

## 3. Full citations (from the spreadsheet)

- Church, R., & ReVelle, C. (1974). The maximal covering location problem. *Papers of the Regional Science Association, 32*(1), 101–118.
- Città di Torino, Ufficio di Statistica. (2025). *Nuclei familiari registrati in anagrafe per numero componenti e circoscrizione: Dati al 31/12/2024.* Archivio Anagrafico della Città di Torino.
- Dargin, J. S., & Mostafavi, A. (2020). Human-centric infrastructure resilience: Uncovering well-being risk disparity due to infrastructure disruptions in disasters. *PLOS ONE, 15*(6), e0234381.
- Esmalian, A., Dong, S., & Mostafavi, A. (2021). Susceptibility curves for humans: Empirical survival models for determining household-level disturbances from hazards-induced infrastructure service disruptions. *Sustainable Cities and Society, 66*, 102694.
- Kammouh, O., Cimellaro, G. P., & Mahin, S. A. (2018). Downtime estimation and analysis of lifelines after an earthquake. *Engineering Structures, 173*, 393–403.
- Katz, E., & Lazarsfeld, P. F. (1955). *Personal influence: The part played by people in the flow of mass communications.* Free Press. (Reissued 2017 by Routledge.)
- Lindell, M. K., & Perry, R. W. (2012). The Protective Action Decision Model: Theoretical modifications and additional evidence. *Risk Analysis, 32*(4), 616–632.
- Sphere Association. (2018). *The Sphere Handbook: Humanitarian charter and minimum standards in humanitarian response* (4th ed.). Sphere Association, Geneva.
- World Health Organization. (n.d.). *Humanitarian emergencies.* Water, Sanitation and Health team. Retrieved 26 November 2026.
- Wireless RERC. (2013). Survey of US adults with disabilities on media used for alerts. Cited in Blad1 for `broadcast_reach`, but per our own notes it **does not support** the 0.25 / 0.5 values. Full reference not in the spreadsheet.

Also listed in the assignment and possibly useful: Tsioni, Kammouh & Nogal (2026) on water-network recovery after earthquakes, the paper behind the project; and Galaitsi et al. (2016) on intermittent supply.
