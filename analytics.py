"""MedEvac Layer 5 analytics runner.

Runs matched-seed replications for every scenario/dispatch strategy, collects
Layer 3 victim logs, calculates per-replication KPIs and 95% confidence
intervals, and validates the resulting datasets.

Run from any working directory:
    python analytics.py

Optional example:
    python analytics.py --replications 30 --base-seed 2026
"""
from __future__ import annotations

import argparse
import copy
import importlib.util
import math
import sys
from pathlib import Path
from typing import Any

import pandas as pd


# Resolve paths from this file, not from the shell's current directory.
LAYER5_DIR = Path(__file__).resolve().parent
PROJECT_DIR = LAYER5_DIR / "Combined"
LAYER1_DIR = PROJECT_DIR / "Layer 1"
LAYER2_DIR = PROJECT_DIR / "Layer 2"
LAYER3_DIR = PROJECT_DIR / "Layer 3"
LAYER4_DIR = PROJECT_DIR / "Layer 4"
LAYER5_DIR = PROJECT_DIR / "Layer 5"

KML_FILE = LAYER1_DIR / "MED_EVAC_Project.kml"
HOSPITALS_FILE = LAYER1_DIR / "Hospitals.json"
AMBULANCES_FILE = LAYER1_DIR / "Ampulance.json"
RAW_FILE = LAYER5_DIR / "layer5_raw_results.csv"
METRICS_FILE = LAYER5_DIR / "layer5_replication_metrics.csv"
SUMMARY_FILE = LAYER5_DIR / "layer5_summary.csv"
RUNS_DIR = LAYER5_DIR / "_replication_logs"

SCENARIOS = ("Baseline", "Rush_Hour", "Mass_Casualty")
STRATEGIES = ("Nearest", "Load_Balanced", "Triage_Aware")
DEFAULT_REPLICATIONS = 30


def load_module(module_name: str, file_path: Path):
    """Load a Python module from a path, including filenames with spaces."""
    if not file_path.exists():
        raise FileNotFoundError(f"Required project file not found: {file_path}")

    spec = importlib.util.spec_from_file_location(module_name, file_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load module from: {file_path}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def load_project_modules():
    """Load the explicitly designated Layer 3 core (simulation coreE.py)."""
    try:
        import simpy  # noqa: F401 - dependency check with a useful error
    except ImportError as exc:
        raise RuntimeError(
            "Missing dependency 'simpy'. Install project requirements with: "
            "python -m pip install simpy pandas numpy networkx scipy"
        ) from exc

    layer1 = load_module("medevac_layer1", LAYER1_DIR / "Road Network.py")
    layer2 = load_module("medevac_layer2", LAYER2_DIR / "layer2_scenario.py")
    layer3 = load_module("medevac_layer3", LAYER3_DIR / "simulation coreE.py")
    layer4 = load_module("medevac_layer4", LAYER4_DIR / "strategies.py")
    validation = load_module("medevac_validation", LAYER5_DIR / "validation.py")
    return layer1, layer2, layer3, layer4, validation


def build_road_graph(layer1):
    """Build the road graph using the real Layer 1 data and constructor."""
    for path in (KML_FILE, HOSPITALS_FILE, AMBULANCES_FILE):
        if not path.exists():
            raise FileNotFoundError(f"Required Layer 1 input is missing: {path}")

    hospitals, ambulances = layer1.load_json_data(
        str(HOSPITALS_FILE), str(AMBULANCES_FILE)
    )
    graph = layer1.build_evac_network(
        str(KML_FILE), hospitals, ambulances, avg_speed_kmh=60.0
    )
    if graph.number_of_nodes() == 0 or graph.number_of_edges() == 0:
        raise RuntimeError("Layer 1 returned an empty road network.")
    return graph


def _safe_mean(values: pd.Series) -> float:
    numeric = pd.to_numeric(values, errors="coerce").dropna()
    return float(numeric.mean()) if not numeric.empty else math.nan


def calculate_replication_metrics(raw: pd.DataFrame) -> pd.DataFrame:
    """Calculate one KPI row per Scenario/Replication/Strategy run."""
    required = {"Scenario", "Replication", "Strategy", "Outcome", "Initial_Triage"}
    missing = required - set(raw.columns)
    if missing:
        raise ValueError(f"Cannot calculate KPIs; raw data lacks: {sorted(missing)}")

    data = raw.copy()
    for column in (
        "Incident_Time", "Treatment_Start", "Treatment_End",
        "Hospital_Wait_Time", "Ambulance_Wait_Time", "Scene_To_Hospital_Time",
    ):
        if column in data:
            data[column] = pd.to_numeric(data[column], errors="coerce")

    # Total system time is defined here as Incident_Time -> Treatment_End.
    # It is only defined for records with a recorded treatment completion.
    if {"Incident_Time", "Treatment_End"}.issubset(data.columns):
        data["Total_System_Time"] = data["Treatment_End"] - data["Incident_Time"]
        data.loc[data["Total_System_Time"] < 0, "Total_System_Time"] = math.nan
    else:
        data["Total_System_Time"] = math.nan

    rows: list[dict[str, Any]] = []
    group_columns = ["Scenario", "Replication", "Strategy"]
    for (scenario, replication, strategy), group in data.groupby(
        group_columns, dropna=False, sort=True
    ):
        treated = group["Outcome"].eq("Treated")
        red = group["Initial_Triage"].eq("Red")
        yellow = group["Initial_Triage"].eq("Yellow")
        yellow_to_red = (
            group["Final_Triage"].eq("Red")
            if "Final_Triage" in group
            else pd.Series(False, index=group.index)
        )

        rows.append({
            "Scenario": scenario,
            "Replication": int(replication),
            "Strategy": strategy,
            "Total_Victims": int(len(group)),
            "Survival_Rate": float(treated.mean()) if len(group) else math.nan,
            "Red_Survival_Rate": (
                float(treated[red].mean()) if int(red.sum()) else math.nan
            ),
            "Mean_Hospital_Wait": _safe_mean(group["Hospital_Wait_Time"]),
            "Mean_Ambulance_Wait": _safe_mean(group["Ambulance_Wait_Time"]),
            "Mean_Scene_To_Hospital_Time": _safe_mean(group["Scene_To_Hospital_Time"]),
            "Mean_Total_System_Time": _safe_mean(group["Total_System_Time"]),
            "Aging_Rate": (
                float(yellow_to_red[yellow].mean()) if int(yellow.sum()) else 0.0
            ),
        })

    return pd.DataFrame(rows)


def add_confidence_intervals(metrics: pd.DataFrame) -> pd.DataFrame:
    """Add 95% t-intervals across replications for each scenario/strategy."""
    # The project guide specifies the normal approximation: mean +/- 1.96*SD/sqrt(N).
    # ddof=1 is used for sample standard deviation.
    kpis = (
        "Survival_Rate", "Red_Survival_Rate", "Mean_Hospital_Wait",
        "Mean_Ambulance_Wait", "Mean_Scene_To_Hospital_Time",
        "Mean_Total_System_Time", "Aging_Rate",
    )
    summary_rows: list[dict[str, Any]] = []
    for (scenario, strategy), group in metrics.groupby(
        ["Scenario", "Strategy"], sort=True
    ):
        row: dict[str, Any] = {
            "Scenario": scenario,
            "Strategy": strategy,
            "Replications": int(group["Replication"].nunique()),
        }
        for kpi in kpis:
            values = pd.to_numeric(group[kpi], errors="coerce").dropna()
            n = len(values)
            mean = float(values.mean()) if n else math.nan
            sd = float(values.std(ddof=1)) if n > 1 else math.nan
            margin = 1.96 * sd / math.sqrt(n) if n > 1 else math.nan
            row[f"{kpi}_Mean"] = mean
            row[f"{kpi}_SD"] = sd
            row[f"{kpi}_CI95_Lower"] = mean - margin if n > 1 else math.nan
            row[f"{kpi}_CI95_Upper"] = mean + margin if n > 1 else math.nan
        summary_rows.append(row)
    return pd.DataFrame(summary_rows)


def run_experiments(
    replications: int = DEFAULT_REPLICATIONS,
    base_seed: int = 2026,
    scenarios: tuple[str, ...] = SCENARIOS,
    strategies: tuple[str, ...] = STRATEGIES,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Execute matched-seed runs and write raw/metrics/summary CSV files."""
    if replications < 2:
        raise ValueError("Use at least 2 replications to estimate variability.")

    layer1, layer2, layer3, layer4, validation = load_project_modules()
    graph = build_road_graph(layer1)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)

    # Prevent stale rows from earlier executions from entering this dataset.
    for old_file in RUNS_DIR.glob("*.csv"):
        old_file.unlink()

    all_runs: list[pd.DataFrame] = []
    total_runs = len(scenarios) * len(strategies) * replications
    completed = 0

    for scenario_index, scenario in enumerate(scenarios):
        for replication in range(1, replications + 1):
            # Same generated incident for every strategy in a replication.
            # This paired design makes strategy comparisons fairer.
            seed = int(base_seed + scenario_index * 100_000 + replication)
            incident_data = layer2.run_layer2(
                G=graph,
                scenario=scenario,
                seed=seed,
                incident_time=5.0,
                hospitals_path=str(HOSPITALS_FILE),
                ambulances_path=str(AMBULANCES_FILE),
            )

            for strategy in strategies:
                run_incident = copy.deepcopy(incident_data)
                run_log = RUNS_DIR / (
                    f"{scenario}__{strategy}__rep_{replication:03d}.csv"
                )
                selector = layer4.get_hospital_selector(
                    strategy_name=strategy,
                    travel_time_function=layer2.get_dynamic_travel_time,
                    scenario=scenario,
                )

                layer3.run_simulation(
                    G=graph,
                    incident_data=run_incident,
                    hospitals_path=str(HOSPITALS_FILE),
                    ambulances_path=str(AMBULANCES_FILE),
                    hospital_selector=selector,
                    results_file=str(run_log),
                    travel_time_function=layer2.get_dynamic_travel_time,
                    scenario=scenario,
                )

                if not run_log.exists():
                    raise RuntimeError(
                        f"Layer 3 did not create the expected log: {run_log}"
                    )
                run_df = pd.read_csv(run_log)
                run_df["Scenario"] = scenario
                run_df["Replication"] = replication
                run_df["Seed"] = seed
                run_df["Strategy"] = strategy
                all_runs.append(run_df)

                completed += 1
                print(
                    f"[{completed}/{total_runs}] {scenario} | {strategy} "
                    f"| replication {replication}/{replications} "
                    f"| victims {len(run_df)}"
                )

    raw = pd.concat(all_runs, ignore_index=True) if all_runs else pd.DataFrame()
    metrics = calculate_replication_metrics(raw)
    summary = add_confidence_intervals(metrics)

    # Preserve the column names consumed by app.py and validation.py.
    raw.to_csv(RAW_FILE, index=False, encoding="utf-8-sig")
    metrics.to_csv(METRICS_FILE, index=False, encoding="utf-8-sig")
    summary.to_csv(SUMMARY_FILE, index=False, encoding="utf-8-sig")

    report = validation.validate_results(raw, metrics)
    print("\n========== LAYER 5 VALIDATION ==========")
    print(f"Passed: {report['passed']}")
    for item in report["errors"]:
        print(f"ERROR: {item}")
    for item in report["warnings"]:
        print(f"WARNING: {item}")

    print("\n========== OUTPUT FILES ==========")
    print(f"Raw results: {RAW_FILE}")
    print(f"Replication metrics: {METRICS_FILE}")
    print(f"95% CI summary: {SUMMARY_FILE}")

    if report["errors"]:
        raise RuntimeError(
            "Layer 5 produced output files, but validation found errors. "
            "Review the validation messages above before using the dashboard."
        )

    return raw, metrics, summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run MedEvac Layer 5 experiments.")
    parser.add_argument("--replications", type=int, default=DEFAULT_REPLICATIONS)
    parser.add_argument("--base-seed", type=int, default=2026)
    parser.add_argument(
        "--scenarios", nargs="+", default=list(SCENARIOS), choices=SCENARIOS
    )
    parser.add_argument(
        "--strategies", nargs="+", default=list(STRATEGIES), choices=STRATEGIES
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    run_experiments(
        replications=args.replications,
        base_seed=args.base_seed,
        scenarios=tuple(args.scenarios),
        strategies=tuple(args.strategies),
    )
