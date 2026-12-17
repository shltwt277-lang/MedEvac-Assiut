import json
import math
from pathlib import Path

import networkx as nx
import numpy as np


# =========================================================
# 1. CONFIGURATION
# =========================================================

DEFAULT_SCENARIO = "Baseline"

SCENARIO_LAM = {
    "Baseline": 25,
    "Rush_Hour": 25,
    "Mass_Casualty": 120
}

TRIAGE_LEVELS = ["Red", "Yellow", "Green"]

TRIAGE_PROBABILITIES = [0.20, 0.45, 0.35]

SERVICE_MEAN_TIMES = {
    "Red": 45,
    "Yellow": 20,
    "Green": 10
}

RED_CRITICAL_MIN = 25
RED_CRITICAL_MAX = 40

MIN_VICTIMS = 5


# =========================================================
# 2. LOAD JSON DATA
# =========================================================

def load_json_data(file_path):

    file_path = Path(file_path)

    if not file_path.exists():
        raise FileNotFoundError(
            f"File not found: {file_path}"
        )

    with open(file_path, "r", encoding="utf-8") as file:
        return json.load(file)


def get_records(data):
    """
    Convert supported JSON structures into a list of records.
    """

    if isinstance(data, list):
        return data

    if isinstance(data, dict):

        for value in data.values():

            if isinstance(value, list):
                return value

    raise ValueError(
        "Unsupported JSON structure. Expected a list of records."
    )


# =========================================================
# 3. LOAD ACTUAL RESOURCES
# =========================================================

def load_actual_resources(
    hospitals_path="Hospitals.json",
    ambulances_path="Ampulance.json"
):

    hospitals_data = load_json_data(hospitals_path)
    ambulances_data = load_json_data(ambulances_path)

    hospitals = get_records(hospitals_data)
    ambulances = get_records(ambulances_data)

    # Validate hospital records.
    for hospital in hospitals:

        required_fields = [
            "IDname",
            "Name",
            "ER_Beds",
            "ICU_Beds"
        ]

        for field in required_fields:

            if field not in hospital:
                raise ValueError(
                    f"Hospital missing field: {field}"
                )

    # Validate ambulance station records.
    for station in ambulances:

        required_fields = [
            "IDname",
            "Amp_Count"
        ]

        for field in required_fields:

            if field not in station:
                raise ValueError(
                    f"Ambulance station missing field: {field}"
                )

    summary = {

        "hospitals_count": len(hospitals),

        "stations_count": len(ambulances),

        "total_er_beds": sum(
            int(h.get("ER_Beds", 0))
            for h in hospitals
        ),

        "total_icu_beds": sum(
            int(h.get("ICU_Beds", 0))
            for h in hospitals
        ),

        "total_ambulances": sum(
            int(a.get("Amp_Count", 0))
            for a in ambulances
        )
    }

    return {
        "hospitals": hospitals,
        "ambulances": ambulances,
        "summary": summary
    }


# =========================================================
# 4. RANDOM NUMBER GENERATOR
# =========================================================

def create_rng(seed=42):

    return np.random.default_rng(seed)


# =========================================================
# 5. TRAFFIC FACTOR
# =========================================================

def get_traffic_factor(
    sim_time_mins,
    scenario="Baseline",
    is_city_core=False
):

    if scenario not in SCENARIO_LAM:
        raise ValueError(
            f"Unknown scenario: {scenario}"
        )

    # Rush Hour scenario.
    if scenario == "Rush_Hour":

        return 0.40 if is_city_core else 0.55

    # Baseline traffic pattern.
    if 60 <= sim_time_mins <= 180:

        return 0.50 if is_city_core else 0.70

    return 0.90 if is_city_core else 1.00


# =========================================================
# 6. DETECT CITY CORE EDGES
# =========================================================
def is_city_core_edge(u, v, edge_data, G):
    """
    Determines whether an edge is in a city core.
    Uses explicit flags first, then node-level flags.
    Does NOT use distance as a fallback (unreliable).
    """

    # Prefer explicit edge information.
    if "is_city_core" in edge_data:
        return bool(edge_data["is_city_core"])

    if "is_short" in edge_data:
        return bool(edge_data["is_short"])

    # Check endpoint node information.
    u_core = G.nodes[u].get("is_city_core", False)
    v_core = G.nodes[v].get("is_city_core", False)

    if u_core or v_core:
        return True

    # Default: not a city core edge.
    return False
# =========================================================
# 7. DYNAMIC TRAVEL TIME
# =========================================================

def get_dynamic_travel_time(
    G,
    source,
    target,
    sim_time_mins,
    scenario="Baseline"
):

    if source not in G or target not in G:
        raise ValueError(
            "Source or target node does not exist in graph."
        )

    def dynamic_weight(u, v, edge_data):

        # IMPORTANT:
        # Layer 1 stores travel time as time_min.
        base_time = edge_data.get("time_min")

        if base_time is None:
            raise ValueError(
                f"Edge ({u}, {v}) has no time_min attribute."
            )

        base_time = float(base_time)

        if base_time < 0:
            raise ValueError(
                "Road travel time cannot be negative."
            )

        city_core = is_city_core_edge(
            u,
            v,
            edge_data,
            G
        )

        traffic_factor = get_traffic_factor(
            sim_time_mins,
            scenario,
            city_core
        )

        if traffic_factor <= 0:
            return float("inf")

        return base_time / traffic_factor

    try:

        travel_time = nx.shortest_path_length(
            G,
            source=source,
            target=target,
            weight=dynamic_weight
        )

        return float(travel_time)

    except nx.NetworkXNoPath:

        return float("inf")


# =========================================================
# 8. VALIDATE GRAPH NODES
# =========================================================

def validate_resource_nodes(G, hospitals, ambulances):

    missing_hospitals = [
        h["IDname"]
        for h in hospitals
        if h["IDname"] not in G
    ]

    missing_stations = [
        a["IDname"]
        for a in ambulances
        if a["IDname"] not in G
    ]

    if missing_hospitals:
        raise ValueError(
            f"Hospitals missing from graph: {missing_hospitals}"
        )

    if missing_stations:
        raise ValueError(
            f"Ambulance stations missing from graph: {missing_stations}"
        )

    return True


# =========================================================
# 9. SELECT INCIDENT LOCATION
# =========================================================

def select_incident_node(G, rng):

    road_nodes = [
        node
        for node, attributes in G.nodes(data=True)
        if attributes.get("node_type") == "road"
    ]

    if not road_nodes:

        raise ValueError(
            "No road nodes found in the graph."
        )

    selected_index = rng.integers(
        0,
        len(road_nodes)
    )

    return road_nodes[selected_index]


# =========================================================
# 10. GENERATE VICTIM
# =========================================================

def generate_victim(
    victim_id,
    incident_node,
    incident_time,
    rng
):

    triage = str(rng.choice(
        TRIAGE_LEVELS,
        p=TRIAGE_PROBABILITIES
    ))

    mean_service_time = SERVICE_MEAN_TIMES[triage]

    service_time = rng.exponential(
        scale=mean_service_time
    )

    service_time = max(
        3.0,
        float(service_time)
    )

    if triage == "Red":

        critical_time = float(
            rng.uniform(
                RED_CRITICAL_MIN,
                RED_CRITICAL_MAX
            )
        )

    else:

        critical_time = float("inf")

    victim = {

        "victim_id": victim_id,

        "incident_time": float(incident_time),

        "incident_node": incident_node,

        "initial_triage": triage,

        "final_triage": triage,

        "t_crit_mins": critical_time,

        "service_time_mins": service_time
    }

    return victim


# =========================================================
# 11. GENERATE INCIDENT
# =========================================================

def generate_incident(
    G,
    rng,
    scenario="Baseline",
    incident_time=None,
    hospitals_path="Hospitals.json",
    ambulances_path="Ampulance.json"
):

    if scenario not in SCENARIO_LAM:

        raise ValueError(
            f"Unknown scenario: {scenario}"
        )

# تعديل المشكلة رقم 9: توزيع الحوادث عشوائياً على مدار 24 ساعة (1440 دقيقة)
    if incident_time is None:
        incident_time = float(rng.uniform(0, 1440))
    else:
        incident_time = float(incident_time)
    if incident_time < 0:
        raise ValueError(
            "Incident time cannot be negative."
        )

    # Load actual resources.
    resources = load_actual_resources(
        hospitals_path,
        ambulances_path
    )

    hospitals = resources["hospitals"]
    ambulances = resources["ambulances"]

    # Validate graph connections.
    validate_resource_nodes(
        G,
        hospitals,
        ambulances
    )

    # Select incident location.
    incident_node = select_incident_node(
        G,
        rng
    )

    # Determine number of victims.
    lam = SCENARIO_LAM[scenario]

    num_victims = max(
        MIN_VICTIMS,
        int(rng.poisson(lam))
    )

    # Generate victims.
    victims = []

    for i in range(num_victims):

        victim = generate_victim(
            victim_id=f"VIC_{i + 1}",
            incident_node=select_incident_node(G, rng),
            incident_time=incident_time,
            rng=rng
        )

        victims.append(victim)

    # Return complete incident data.
    incident_data = {

        "incident_node": incident_node,

        "incident_time": incident_time,

        "scenario": scenario,

        "num_victims": num_victims,

        "hospitals": hospitals,

        "ambulances": ambulances,

        "resources_summary": resources["summary"],

        "victims": victims
    }

    return incident_data


# =========================================================
# 12. RUN LAYER 2
# =========================================================

def run_layer2(
    G,
    scenario="Baseline",
    seed=42,
    incident_time=5.0,
    hospitals_path="Hospitals.json",
    ambulances_path="Ampulance.json"
):

    rng = create_rng(seed)

    incident_data = generate_incident(
        G=G,
        rng=rng,
        scenario=scenario,
        incident_time=incident_time,
        hospitals_path=hospitals_path,
        ambulances_path=ambulances_path
    )

    return incident_data


# =========================================================
# 13. DISPLAY INCIDENT SUMMARY
# =========================================================

def display_incident_summary(incident_data):

    print("\n========== LAYER 2 SUMMARY ==========")

    print(
        "Scenario:",
        incident_data["scenario"]
    )

    print(
        "Incident Node:",
        incident_data["incident_node"]
    )

    print(
        "Incident Time:",
        incident_data["incident_time"]
    )

    print(
        "Number of Victims:",
        incident_data["num_victims"]
    )

    print("\n--- Actual Resources ---")

    for key, value in incident_data["resources_summary"].items():

        print(f"{key}: {value}")

    print("\n--- Triage Distribution ---")

    counts = {
        "Red": 0,
        "Yellow": 0,
        "Green": 0
    }

    for victim in incident_data["victims"]:

        counts[victim["initial_triage"]] += 1

    for triage, count in counts.items():

        print(f"{triage}: {count}")

    print("=====================================\n")


# =========================================================
# END OF LAYER 2
# =========================================================