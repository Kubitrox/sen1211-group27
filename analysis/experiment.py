"""
Run named scenarios with common seeds and collect all results in one table.

Mesa's batch_run builds a full-factorial grid and treats a dictionary value (such as
``profiles``) as a list of options, so it cannot run named scenarios with nested
parameters. This module runs each (scenario, seed) pair itself and can use several
processes.

On Windows and macOS, parallel runs start new Python processes. Call run_experiment()
with processes > 1 only from a script guarded by ``if __name__ == "__main__":``
(see run_experiments.py), not from a notebook cell.

What is in this file
--------------------
build_model_kwargs()   Turns flat parameters with dotted names into model keyword arguments.
make_scenarios()       Combines BASE_PARAMETERS with per-scenario changes.
run_single()           Runs one model to the end and returns its model-level results.
run_experiment()       Runs every scenario with every seed and returns one tidy table.
save_results()         Writes the result tables to CSV.
"""

import copy
import os
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

from model.model import WaterAccessModel

# Columns added to every result row to identify the run.
ID_COLUMNS = ["scenario", "seed", "step"]


def build_model_kwargs(parameters):
    """Return model keyword arguments, nesting dotted names such as profiles.elderly.fraction.

    A name "profiles.<profile>.<setting>" is stored as profiles[<profile>][<setting>].
    All other names are passed to the model unchanged.
    """
    kwargs = {}
    profiles = {}
    for name, value in parameters.items():
        if name.startswith("profiles."):
            parts = name.split(".")
            if len(parts) != 3:
                raise ValueError(f"Use profiles.<profile>.<setting>, not {name!r}.")
            _, profile_name, setting = parts
            profiles.setdefault(profile_name, {})[setting] = value
        else:
            kwargs[name] = copy.deepcopy(value)
    if profiles:
        kwargs["profiles"] = profiles
    return kwargs


def make_scenarios(base_parameters, scenario_changes):
    """Return {scenario name: full flat parameters} by applying each change set to the base."""
    scenarios = {}
    for scenario_name, changes in scenario_changes.items():
        unknown = set(changes) - set(base_parameters)
        if unknown:
            raise ValueError(
                f"Scenario {scenario_name!r} changes parameters not in the base: {sorted(unknown)}"
            )
        scenarios[scenario_name] = {**base_parameters, **changes}
    return scenarios


def run_single(parameters, seed, model_class=WaterAccessModel):
    """Run one model to its last step and return its model-level results as a DataFrame.

    Row 0 is the starting state recorded before any water is used. Each later row is
    one step. A column "step" numbers the rows.
    """
    model = model_class(**build_model_kwargs(parameters), rng=seed)
    while model.running:
        model.step()
    results = model.datacollector.get_model_vars_dataframe().reset_index(drop=True)
    results.insert(0, "step", range(len(results)))
    return results


def _run_job(job):
    """Run one (scenario, seed) job. Defined at module level so worker processes can import it."""
    scenario_name, parameters, seed, model_class = job
    results = run_single(parameters, seed, model_class)
    results.insert(0, "seed", seed)
    results.insert(0, "scenario", scenario_name)
    return results


def run_experiment(scenarios, seeds, processes=1, model_class=WaterAccessModel, progress=True):
    """Run every scenario with every seed and return one tidy DataFrame of all steps.

    scenarios   {name: flat parameters}, for example from make_scenarios().
    seeds       The same seed list is used for every scenario (common random numbers).
    processes   Number of worker processes; 1 runs everything in this process.

    The returned table has the columns scenario, seed, step, then the model reporters.
    The parameters of each scenario are not repeated in it; use parameter_table() for them.
    """
    jobs = [
        (scenario_name, parameters, seed, model_class)
        for scenario_name, parameters in scenarios.items()
        for seed in seeds
    ]
    tables = []
    if processes == 1:
        for number, job in enumerate(jobs, start=1):
            tables.append(_run_job(job))
            if progress:
                print(f"  run {number}/{len(jobs)} done: {job[0]}, seed {job[2]}")
    else:
        with ProcessPoolExecutor(max_workers=processes) as pool:
            for number, table in enumerate(pool.map(_run_job, jobs), start=1):
                tables.append(table)
                if progress:
                    print(f"  run {number}/{len(jobs)} done")
    return pd.concat(tables, ignore_index=True)


def parameter_table(scenarios):
    """Return one row per scenario with all its parameters, indexed by scenario name."""
    table = pd.DataFrame.from_dict(scenarios, orient="index")
    table.index.name = "scenario"
    return table


def save_results(output_folder, **tables):
    """Write each DataFrame to <output_folder>/<name>.csv and return the file paths."""
    os.makedirs(output_folder, exist_ok=True)
    paths = []
    for name, table in tables.items():
        path = os.path.join(output_folder, f"{name}.csv")
        table.to_csv(path, index=table.index.name is not None)
        paths.append(path)
    return paths
