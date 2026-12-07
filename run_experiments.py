"""
Run experiments and sensitivity analyses from the command line.

Examples (run from the repository folder, with sen1211-env active):

    python run_experiments.py scenarios                       # main RQ experiment (alpha)
    python run_experiments.py scenarios --set rq_cost_ratio   # robustness to c_point / c_day
    python run_experiments.py scenarios --set rq_elderly_weight
    python run_experiments.py scenarios --set rq_compliance
    python run_experiments.py scenarios --set examples        # the original placeholders
    python run_experiments.py oat --seeds 5                   # one-factor-at-a-time SA
    python run_experiments.py lhs --samples 50 --seeds 3      # global SA
    python run_experiments.py scenarios --quick               # 2 days, 2 seeds: smoke test

Each run writes to results/<experiment>_<time>/:
    runs.csv              every step of every run (scenario, seed, step, reporters)
    kpis.csv              one row of KPIs per run, with the scenario's parameters
    summary.csv           mean, std, n and 95% CI of every KPI per scenario
    paired_<kpi>.csv      RQ sets: scenario minus reference per seed, with 95% CI
    parameters.csv        the full parameters of every scenario
    *.png                 figures

The experiment definitions are in analysis/scenarios.py. The ``if __name__ ==
"__main__":`` guard is required for parallel runs (--processes > 1) on Windows.
"""

import argparse
import os
from datetime import datetime

import matplotlib

matplotlib.use("Agg")  # Save figures to files without opening windows.
import matplotlib.pyplot as plt  # noqa: E402

from analysis import experiment, kpis, plots, scenarios, sensitivity  # noqa: E402

# For each RQ experiment set: which parameter separates its lines in the alpha figures.
GROUP_BY = {
    "rq": None,
    "rq_cost_ratio": "cost_per_broadcast_day",
    "rq_elderly_weight": "profiles.elderly.priority_weight",
    "rq_compliance": "profiles.elderly.compliance",
    "rq_urgency": None,
}
# The two primary KPIs of the research question.
RQ_KPIS = ["total_unmet_m3", "access_gap_pp"]


def parse_arguments():
    """Read the command-line options."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("experiment", choices=["scenarios", "oat", "lhs"])
    parser.add_argument(
        "--set",
        default="rq",
        choices=sorted(scenarios.EXPERIMENTS) + ["examples"],
        help="Scenario set for 'scenarios' (default rq).",
    )
    parser.add_argument("--seeds", type=int, help="Use the first N seeds of SEEDS.")
    parser.add_argument("--samples", type=int, default=30, help="LHS samples (default 30).")
    parser.add_argument("--network", help="Override network_name, e.g. turin_4x4.")
    parser.add_argument("--days", type=int, help="Override simulation_days.")
    parser.add_argument("--processes", type=int, default=1, help="Parallel processes.")
    parser.add_argument("--threshold", type=float, default=95.0, help="Recovery threshold (%%).")
    parser.add_argument("--out", default="results", help="Output folder (default results).")
    parser.add_argument("--quick", action="store_true", help="2 days and 2 seeds: smoke test.")
    return parser.parse_args()


def apply_overrides(base, args):
    """Return a copy of base with the command-line overrides applied."""
    base = dict(base)
    if args.network:
        base["network_name"] = args.network
    if args.days:
        base["simulation_days"] = args.days
    if args.quick:
        base["simulation_days"] = 2
    return base


def build_design(args):
    """Return (name, base parameters, {scenario: full parameters}) for the chosen experiment."""
    if args.experiment == "scenarios":
        if args.set == "examples":
            base, changes = scenarios.BASE_PARAMETERS, scenarios.EXAMPLE_SCENARIOS
        else:
            base, changes = scenarios.EXPERIMENTS[args.set]
        base = apply_overrides(base, args)
        return args.set, base, experiment.make_scenarios(base, changes)
    base = apply_overrides(scenarios.RQ_BASE, args)  # Sensitivity around the RQ base case.
    if args.experiment == "oat":
        return "oat", base, sensitivity.oat_scenarios(base, scenarios.OAT_RANGES)
    return "lhs", base, sensitivity.lhs_scenarios(base, scenarios.LHS_BOUNDS, args.samples)


def research_question_outputs(name, design, run_kpis, results, folder):
    """Return (KPI table with parameters, figures) for an RQ scenario set; also save CSVs."""
    run_kpis = kpis.add_budget_effect(run_kpis, design)
    parameter_names = ["total_budget", "information_share"]
    if GROUP_BY.get(name):
        parameter_names.append(GROUP_BY[name])
    run_kpis = kpis.attach_parameters(run_kpis, design, parameter_names)
    for kpi in RQ_KPIS:
        kpis.paired_differences(run_kpis, kpi).to_csv(
            os.path.join(folder, f"paired_{kpi}.csv"), index=False
        )
    with_budget = run_kpis[run_kpis["total_budget"] > 0]
    reference = run_kpis[run_kpis["scenario"] == "reference"]
    figures = {}
    for kpi in RQ_KPIS + ["unmet_avoided_per_budget_unit"]:
        figures[f"{kpi}_vs_alpha"] = plots.plot_kpi_vs_parameter(
            with_budget,
            "information_share",
            kpi,
            group_by=GROUP_BY.get(name),
            reference_kpis=None if kpi == "unmet_avoided_per_budget_unit" else reference,
            x_label="Share of budget spent on broadcasts, α (0 = only new points)",
        )
    if name == "rq":  # Time series only for the main set (one line per alpha).
        figures["need_met_over_time"] = plots.plot_time_series(results)
        figures["unmet_over_time"] = plots.plot_time_series(
            results, column="Total unmet water (m3)", skip_start=False
        )
    return run_kpis, figures


def main():
    """Build the design, run it, compute KPIs and save tables and figures."""
    args = parse_arguments()
    name, base, design = build_design(args)
    seeds = list(scenarios.SEEDS)
    if args.seeds:
        seeds = seeds[: args.seeds]
    if args.quick:
        seeds = seeds[:2]

    print(f"{name}: {len(design)} scenarios x {len(seeds)} seeds = "
          f"{len(design) * len(seeds)} runs on {base['network_name']}, "
          f"{base['simulation_days']} days")
    results = experiment.run_experiment(design, seeds, processes=args.processes)
    run_kpis = kpis.run_kpis(results, recovery_threshold_pct=args.threshold)

    folder = os.path.join(args.out, f"{name}_{datetime.now():%Y%m%d_%H%M%S}")
    os.makedirs(folder, exist_ok=True)
    figures = {}
    if args.experiment == "scenarios" and name in scenarios.EXPERIMENTS:
        run_kpis, figures = research_question_outputs(name, design, run_kpis, results, folder)
    elif args.experiment == "scenarios":
        figures["need_met_over_time"] = plots.plot_time_series(results)
        figures["mean_need_met_boxplot"] = plots.plot_kpi_boxplots(run_kpis)
    elif args.experiment == "oat":
        table = sensitivity.oat_table(run_kpis, base, scenarios.OAT_RANGES)
        for kpi in RQ_KPIS:
            figures[f"oat_{kpi}"] = plots.plot_oat(table, kpi=kpi)
    else:
        names = list(scenarios.LHS_BOUNDS)
        for kpi in RQ_KPIS:
            indices = sensitivity.sensitivity_indices(run_kpis, design, names, kpi)
            indices.to_csv(os.path.join(folder, f"sensitivity_indices_{kpi}.csv"))
            figures[f"lhs_indices_{kpi}"] = plots.plot_sensitivity_bars(
                indices, title=f"Sensitivity of {kpi}"
            )

    summary = kpis.summarise(run_kpis.drop(columns=list(base), errors="ignore"))
    experiment.save_results(
        folder,
        runs=results,
        kpis=run_kpis,
        summary=summary,
        parameters=experiment.parameter_table(design),
    )
    for figure_name, figure in figures.items():
        figure.savefig(os.path.join(folder, f"{figure_name}.png"), dpi=200, bbox_inches="tight")
        plt.close(figure)

    print(f"Saved results to {folder}")
    columns = [c for c in ["total_unmet_m3", "access_gap_pp", "mean_need_met_pct"]
               if c in summary.columns.get_level_values(0)]
    print(summary.xs("mean", axis=1, level="statistic")[columns].round(2).to_string())


if __name__ == "__main__":
    main()
