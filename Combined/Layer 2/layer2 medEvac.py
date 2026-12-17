import json
import math
from pathlib import Path
import networkx as nx
import numpy as np
# =========================================================
# CONSTANTS
# =========================================================


SCENARIO_LAM = {
    "Baseline": 25,
    "Rush_Hour": 25,
    "Mass_Casualty": 120,
}

TRIAGE_LEVELS = ["Red", "Yellow", "Green"]
TRIAGE_PROBABILITIES = [0.20, 0.45, 0.35]

SERVICE_MEAN_TIMES = {
    "Red": 45.0,
    "Yellow": 20.0,
    "Green": 10.0,
}

RED_CRITICAL_MIN = 25.0
RED_CRITICAL_MAX = 40.0

MIN_VICTIMS = 5

def load_actual_resources(
    hospitals_path: str = "Hospitals.json",
    ambulances_path: str = "Ampulance.json",
) -> dict:
    """
    قراءة بيانات المستشفيات ونقاط الإسعاف الفعلية بنفس أسماء الحقول (Keys)
    الموجودة في ملفات المشروع: IDname, Name, City, Level, ER_Beds, ICU_Beds, Coordinates, Amp_Count.
    """
    with open(Path(hospitals_path), "r", encoding="utf-8") as f:
        hospitals = json.load(f)

    with open(Path(ambulances_path), "r", encoding="utf-8") as f:
        ambulances = json.load(f)

    total_er_beds = sum(int(h.get("ER_Beds", 0)) for h in hospitals)
    total_icu_beds = sum(int(h.get("ICU_Beds", 0)) for h in hospitals)
    total_ambulances = sum(int(a.get("Amp_Count", 0)) for a in ambulances)

    return {
        "hospitals": hospitals,
        "ambulances": ambulances,
        "summary": {
            "hospitals_count": len(hospitals),
            "stations_count": len(ambulances),
            "total_er_beds": total_er_beds,
            "total_icu_beds": total_icu_beds,
            "total_ambulances": total_ambulances,
        },
    }


def create_rng(seed: int) -> np.random.Generator:
    """إنشاء مولد أرقام عشوائية منضبط (CRN) لكل تجربة (Replication)."""
    return np.random.default_rng(seed)


def get_traffic_factor(
    sim_time_mins: float,
    scenario: str = "Baseline",
    is_city_core: bool = False,
) -> float:
    """حساب معامل الازدحام المروري حسب وقت المحاكاة ونوع السيناريو."""
    if scenario == "Rush_Hour":
        return 0.40 if is_city_core else 0.55

    cycle_min = sim_time_mins % 1440
    if 60 <= cycle_min <= 180:
        return 0.50 if is_city_core else 0.70

    return 0.90 if is_city_core else 1.0

def get_dynamic_travel_time(
    G: nx.Graph,
    source: str,
    target: str,
    sim_time_mins: float,
    scenario: str = "Baseline",
) -> float:
    """تحديث أزمنة الطرق لحظياً وإرجاع أقصر زمن رحلة بالدقائق بين نقطتين."""
    if source == target:
        return 0.0

    def dynamic_weight(u, v, data):
        base_t = float(data.get("time_min", 1.0))
        is_city = bool(
            data.get("is_short",
                     float(data.get("distance_km", 5.0)) < 2.5)
        )
        tf = get_traffic_factor(sim_time_mins, scenario, is_city_core=is_city)
        if tf <= 0:
            return float("inf")
        return base_t / tf

    try:
        return float(
            nx.shortest_path_length(
                G,
                source=source,
                target=target,
                weight=dynamic_weight,
            )
        )
    except nx.NetworkXNoPath:
        return float("inf")
    except nx.NetworkXNoPath:
        return float("inf")


def generate_incident(
    G: nx.Graph,
    rng: np.random.Generator,
    scenario: str = "Baseline",
    incident_time: float = 5.0,
    hospitals_path: str = "Hospitals.json",
    ambulances_path: str = "Ampulance.json",
) -> dict:
    """توليد حادث عشوائي كامل مع ربطه بالبيانات الفعلية للمستشفيات والإسعاف."""
    road_nodes = [n for n, d in G.nodes(data=True) if d.get("node_type") == "road"]
    candidate_nodes = (
        road_nodes
        if road_nodes
        else [n for n, d in G.nodes(data=True)
              if d.get("node_type") not in ("hospital", "ambulance")]
    )
    if not candidate_nodes:
        raise ValueError("No candidate nodes found for incident location.")
    incident_node = str(rng.choice(candidate_nodes))

    lam = SCENARIO_LAM.get(scenario, 25)
    num_victims = max(MIN_VICTIMS, int(rng.poisson(lam=lam)))

    victims = []
    for vid in range(1, num_victims + 1):
        triage = str(rng.choice(TRIAGE_LEVELS, p=TRIAGE_PROBABILITIES))
        t_crit = (
            float(rng.uniform(RED_CRITICAL_MIN, RED_CRITICAL_MAX))
            if triage == "Red" else float("inf")
        )
        service_time = float(rng.exponential(scale=SERVICE_MEAN_TIMES[triage]))

        victims.append({
            "victim_id": f"VIC_{vid}",
            "incident_time": incident_time,
            "incident_node": incident_node,
            "initial_triage": triage,
            "final_triage": triage,
            "t_crit_mins": round(t_crit, 2) if math.isfinite(t_crit) else float("inf"),
            "service_time_mins": round(max(3.0, service_time), 2),
        })

    resources = load_actual_resources(hospitals_path, ambulances_path)

    return {
        "incident_node": incident_node,
        "incident_time": incident_time,
        "scenario": scenario,
        "num_victims": num_victims,
        "hospitals": resources["hospitals"],
        "ambulances": resources["ambulances"],
        "resources_summary": resources["summary"],
        "victims": victims,
    }