"""MedEvac Layer 5 - data and simulation-result validation."""
from __future__ import annotations
import pandas as pd

REQUIRED_COLUMNS = {
    "Victim_ID", "Initial_Triage", "Final_Triage", "Outcome",
    "Incident_Time", "Hospital_Wait_Time", "Ambulance_Wait_Time",
    "Scene_To_Hospital_Time", "Scenario", "Replication", "Seed", "Strategy"
}


def validate_results(raw: pd.DataFrame, replication_metrics: pd.DataFrame) -> dict:
    errors, warnings = [], []
    missing = REQUIRED_COLUMNS - set(raw.columns)
    if missing:
        errors.append(f"Missing required columns: {sorted(missing)}")

    if raw.empty:
        errors.append("Raw results are empty.")
    else:
        allowed_triage = {"Red", "Yellow", "Green"}
        for col in ("Initial_Triage", "Final_Triage"):
            bad = sorted(set(raw[col].dropna().astype(str)) - allowed_triage) if col in raw else []
            if bad:
                errors.append(f"Unexpected values in {col}: {bad}")

        key = [c for c in ("Scenario", "Replication", "Strategy", "Victim_ID") if c in raw]
        if len(key) == 4 and raw.duplicated(key).any():
            errors.append("Duplicate victim rows found within a scenario/replication/strategy.")

        if "Outcome" in raw:
            known = {"Treated", "Deceased", "Unreachable_Incident", "Unreachable_Hospital"}
            unknown = sorted(set(raw["Outcome"].dropna().astype(str)) - known)
            if unknown:
                warnings.append(f"Unrecognized outcome labels: {unknown}")

        for col in ("Hospital_Wait_Time", "Ambulance_Wait_Time", "Scene_To_Hospital_Time"):
            if col in raw:
                values = pd.to_numeric(raw[col], errors="coerce").dropna()
                if (values < 0).any():
                    errors.append(f"Negative time values detected in {col}.")

        if {"Initial_Triage", "Final_Triage"}.issubset(raw.columns):
            aging = ((raw.Initial_Triage == "Yellow") & (raw.Final_Triage == "Red")).sum()
            if aging == 0:
                warnings.append("No Yellow-to-Red aging transitions found in these runs; verify the scenarios and waiting-time behavior.")

    if not replication_metrics.empty:
        required_rep = {"Scenario", "Replication", "Strategy", "Survival_Rate", "Mean_Hospital_Wait"}
        missing_rep = required_rep - set(replication_metrics.columns)
        if missing_rep:
            errors.append(f"Replication metrics missing columns: {sorted(missing_rep)}")
        else:
            survival = pd.to_numeric(replication_metrics.Survival_Rate, errors="coerce").dropna()
            if ((survival < 0) | (survival > 1)).any():
                errors.append("Survival rate must be between 0 and 1.")

    return {"passed": not errors, "errors": errors, "warnings": warnings}


if __name__ == "__main__":
    df = pd.read_csv("layer5_raw_results.csv")
    metrics = pd.read_csv("layer5_replication_metrics.csv")
    print(validate_results(df, metrics))
