import csv
import simpy
import networkx as nx
# import calculate_travel_time
from pathlib import Path


# =========================================================
# 1. CONFIGURATION 
# =========================================================

LOADING_TIME = 4
UNLOADING_TIME = 2
CLEANING_TIME = 5

RESULTS_FILE = "Victims_Log.csv"

DEFAULT_TREATMENT_TIME = 20

RESULT_FIELDS = [
    "Victim_ID",
    "Initial_Triage",
    "Final_Triage",
    "Incident_Time",
    "Incident_Node",
    "Ambulance_ID",
    "Ambulance_Station",
    "Ambulance_Arrival",
    "Hospital_ID",
    "Hospital_Arrival",
    "Treatment_Start",
    "Treatment_End",
    "Ambulance_Wait_Time",
    "Hospital_Wait_Time",
    "Scene_To_Hospital_Time",
    "Outcome"
]


# =========================================================
# 2. LOAD ACTUAL RESOURCES
# =========================================================

def load_json_data(file_path):
    import json

    with open(file_path, "r", encoding="utf-8") as file:
        return json.load(file)


def get_records(data):
    """
    Supports JSON files containing either:
    - A list of records
    - A dictionary containing a list
    """

    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list):
                return value

    raise ValueError("Unsupported JSON structure.")


# =========================================================
# 3. CREATE AMBULANCE RESOURCES
# =========================================================
def create_ambulance_resources(env, G, ambulances_path):

    data = load_json_data(ambulances_path)
    stations = get_records(data)

        # Use FilterStore so we can pick the nearest available ambulance
    ambulance_store = simpy.FilterStore(env)

    ambulance_number = 1

    for station in stations:

        station_id = station["IDname"]

        if station_id not in G:
            raise ValueError(
                f"Ambulance station {station_id} not found in graph."
            )

        count = int(station.get("Amp_Count", 0))

        for _ in range(count):

            ambulance = {
                "ambulance_id": f"AMB_{ambulance_number}",
                "station_id": station_id,
                "current_node": station_id,
                "status": "Available"
            }

            ambulance_store.put(ambulance)

            ambulance_number += 1

    return ambulance_store
# =========================================================
# 7b. SELECT NEAREST AVAILABLE AMBULANCE
# =========================================================

def select_nearest_ambulance(
    G,
    ambulance_store,
    incident_node,
    sim_time,
    travel_time_function=None,
    scenario="Baseline"
):
    """
    Picks the nearest available ambulance to the incident.
    Uses travel_time_function if provided, else static time_min.
    """

    if len(ambulance_store.items) == 0:
        return None

    def travel_time_to_incident(amb):
        return calculate_travel_time(
            G,
            amb["current_node"],
            incident_node,
            sim_time,
            travel_time_function,
            scenario
        )

    best_ambulance = min(
        ambulance_store.items,
        key=travel_time_to_incident
    )

    return best_ambulance

# =========================================================
# 4. CREATE HOSPITAL RESOURCES
# =========================================================

def create_hospital_resources(env, G, hospitals_path):

    data = load_json_data(hospitals_path)
    hospitals = get_records(data)

    hospital_resources = {}

    for hospital in hospitals:

        hospital_id = hospital["IDname"]

        if hospital_id not in G:
            raise ValueError(
                f"Hospital {hospital_id} not found in graph."
            )

        er_capacity = int(hospital.get("ER_Beds", 0))
        icu_capacity = int(hospital.get("ICU_Beds", 0))

        hospital_resources[hospital_id] = {

            "name": hospital.get("Name", hospital_id),

            "ER": simpy.PriorityResource(
                env,
                capacity=max(0, er_capacity)
            ),

            "ICU": simpy.PriorityResource(
                env,
                capacity=max(0, icu_capacity)
            )
        }

    return hospital_resources


# =========================================================
# 5. GET GRAPH NODES
# =========================================================

def get_hospital_nodes(G):

    return [
        node
        for node, attributes in G.nodes(data=True)
        if attributes.get("node_type") == "hospital"
    ]


def get_ambulance_station_nodes(G):

    return [
        node
        for node, attributes in G.nodes(data=True)
        if attributes.get("node_type") == "ambulance"
    ]


# =========================================================
# 6. CALCULATE TRAVEL TIME
# =========================================================

def calculate_base_travel_time(G, source, target):

    if source not in G or target not in G:
        raise ValueError(
            f"Node not found: {source} or {target}"
        )

    try:

        travel_time = nx.shortest_path_length(
            G,
            source=source,
            target=target,
            weight="time_min"
        )

        return float(travel_time)

    except nx.NetworkXNoPath:

        return float("inf")


def calculate_travel_time(
    G,
    source,
    target,
    sim_time,
    travel_time_function=None,
    scenario="Baseline"
):
    """
    If Layer 2 provides a compatible dynamic travel-time
    function, it can be passed here.

    Otherwise, Layer 1 static time_min is used.
    """

    if travel_time_function is not None:

        result = travel_time_function(
            G,
            source,
            target,
            sim_time,
            scenario
        )

        return float(result)

    return calculate_base_travel_time(
        G,
        source,
        target
    )


# =========================================================
# 7. PATIENT PRIORITY
# =========================================================

def get_patient_priority(triage):

    priorities = {
        "Red": 1,
        "Yellow": 2,
        "Green": 3
    }

    return priorities.get(triage, 3)


# =========================================================
# 8. HOSPITAL SELECTION INTERFACE
# =========================================================

def select_hospital(
    victim,
    G,
    hospital_resources,
    sim_time,
    hospital_selector
):
    """
    Hospital selection belongs to Layer 4.

    Layer 4 should provide a function with this interface:

    hospital_selector(
        victim,
        G,
        hospital_resources,
        sim_time
    )

    It must return a valid hospital ID.

    This function only connects Layer 3 to Layer 4.
    """

    if hospital_selector is None:

        raise ValueError(
            "Layer 4 hospital_selector must be provided."
        )

    hospital_id = hospital_selector(
        victim,
        G,
        hospital_resources,
        sim_time
    )

    if hospital_id not in hospital_resources:

        raise ValueError(
            f"Invalid hospital returned by Layer 4: {hospital_id}"
        )

    return hospital_id


# =========================================================
# 9. LOG RESULTS
# =========================================================

def log_victim_result(victim, results_file):

    file_exists = Path(results_file).exists()

    with open(
        results_file,
        "a",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=RESULT_FIELDS
        )

        if not file_exists:
            writer.writeheader()

        row = {
            field: victim.get(field, "")
            for field in RESULT_FIELDS
        }

        writer.writerow(row)


# =========================================================
# 10. RETURN AMBULANCE
# =========================================================

def return_ambulance(
    env,
    G,
    ambulance,
    hospital_id,
    ambulance_store,
    travel_time_function=None,
    scenario="Baseline"
):

    station_id = ambulance["station_id"]

    return_time = calculate_travel_time(
        G,
        hospital_id,
        station_id,
        env.now,
        travel_time_function,
        scenario
    )

    if return_time == float("inf"):
        # Fallback: إذا فشل حساب الوقت، نفترض وقت افتراضي للرجوع (مثلاً 30 دقيقة)
        return_time = 30.0

    yield env.timeout(return_time)

    yield env.timeout(CLEANING_TIME)

    ambulance["current_node"] = station_id
    ambulance["status"] = "Available"

    yield ambulance_store.put(ambulance)


# =========================================================
# 11. HOSPITAL TREATMENT
# =========================================================

def hospital_treatment(
    env,
    victim,
    hospital_id,
    hospital_resources
):

    triage = victim.get(
        "final_triage",
        victim.get("initial_triage", "Green")
    )

    department = (
        "ICU"
        if triage == "Red"
        else "ER"
    )

    hospital = hospital_resources[hospital_id]

    resource = hospital[department]

    priority = get_patient_priority(triage)

    with resource.request(priority=priority) as request:

        yield request

        if victim.get("status") == "Deceased":
            return

        victim["status"] = "In_Treatment"
        victim["Treatment_Start"] = env.now

# Get the treatment time directly without subtracting transit time
        total_service = float(
            victim.get("service_time_mins", DEFAULT_TREATMENT_TIME)
        )
        
        # Ensure a minimum treatment time of at least 1 minute to avoid zero-duration treatments
        in_hospital_treatment = max(1.0, total_service)

        yield env.timeout(in_hospital_treatment)

        victim["Treatment_End"] = env.now

        victim["Outcome"] = "Treated"


# =========================================================
# 12. PATIENT PROCESS
# =========================================================

def patient_process(
    env,
    G,
    victim,
    ambulance_store,
    hospital_resources,
    hospital_selector,
    results_file,
    travel_time_function=None,
    scenario="Baseline"
):

    victim_id = victim.get("victim_id", "Unknown")

    initial_triage = victim.get(
        "initial_triage",
        "Green"
    )

    victim["final_triage"] = victim.get(
        "final_triage",
        initial_triage
    )

    incident_node = victim["incident_node"]

    incident_time = float(
        victim.get("incident_time", env.now)
    )

    # Wait until the incident time.
    if incident_time > env.now:
        yield env.timeout(incident_time - env.now)

    victim["Victim_ID"] = victim_id
    victim["Initial_Triage"] = initial_triage
    victim["Final_Triage"] = victim["final_triage"]
    victim["Incident_Time"] = incident_time
    victim["Incident_Node"] = incident_node

    # -----------------------------------------------------
    # DYNAMIC AGING & CRITICAL TIME MONITOR
    # -----------------------------------------------------

    victim["status"] = "Waiting"
    t_crit_mins = float(victim.get("t_crit_mins", float("inf")))
    t_crit_abs = (
        env.now + t_crit_mins
        if initial_triage == "Red"
        else float("inf")
    )

    def aging_monitor():
        nonlocal t_crit_abs

        if initial_triage == "Yellow":
            yield env.timeout(45.0)
            if victim.get("status") == "Waiting":
                victim["final_triage"] = "Red"
                victim["Final_Triage"] = "Red"
                t_crit_abs = env.now + 30.0

        if victim.get("final_triage") == "Red" and victim.get("status") == "Waiting":
            remaining = max(0.0, t_crit_abs - env.now)
            yield env.timeout(remaining)
            if victim.get("status") == "Waiting":
                victim["status"] = "Deceased"
                victim["Outcome"] = "Deceased"

    env.process(aging_monitor())

    # -----------------------------------------------------
    # A. REQUEST AN AVAILABLE AMBULANCE (NEAREST)
    # -----------------------------------------------------

    ambulance_request_time = env.now

    # Wait until an ambulance is available, then pick the nearest one.
    while True:
        candidate = select_nearest_ambulance(
            G,
            ambulance_store,
            incident_node,
            env.now,
            travel_time_function,
            scenario
        )
        if candidate is not None:
            ambulance = yield ambulance_store.get(
                lambda a: a["ambulance_id"] == candidate["ambulance_id"]
            )
            break
        else:
            # No ambulance available right now, wait 1 minute and retry.
            yield env.timeout(1.0)

    if victim.get("status") == "Deceased":
        ambulance["status"] = "Available"
        yield ambulance_store.put(ambulance)
        log_victim_result(victim, results_file)
        return

    victim["Ambulance_Wait_Time"] = (
        env.now - ambulance_request_time
    )

    ambulance["status"] = "Busy"

    victim["Ambulance_ID"] = ambulance["ambulance_id"]
    victim["Ambulance_Station"] = ambulance["station_id"]

    # -----------------------------------------------------
    # B. TRAVEL TO INCIDENT
    # -----------------------------------------------------

    ambulance_start_node = ambulance["current_node"]

    travel_to_scene = calculate_travel_time(
        G,
        ambulance_start_node,
        incident_node,
        env.now,
        travel_time_function,
        scenario
    )

    if travel_to_scene == float("inf"):

        victim["Outcome"] = "Unreachable_Incident"

        ambulance["status"] = "Available"

        yield ambulance_store.put(ambulance)

        log_victim_result(victim, results_file)

        return
    # إضافة وقت تجهيز الإسعاف
    yield env.timeout(2.0)

    yield env.timeout(travel_to_scene)

    victim["Ambulance_Arrival"] = env.now

    if victim.get("status") == "Deceased":
        ambulance["current_node"] = incident_node
        env.process(
            return_ambulance(
                env,
                G,
                ambulance,
                incident_node,
                ambulance_store,
                travel_time_function,
                scenario
            )
        )
        log_victim_result(victim, results_file)
        return

    # -----------------------------------------------------
    # C. LOAD PATIENT
    # -----------------------------------------------------

    yield env.timeout(LOADING_TIME)

    # -----------------------------------------------------
    # D. SELECT HOSPITAL THROUGH LAYER 4
    # -----------------------------------------------------

    hospital_id = select_hospital(
        victim,
        G,
        hospital_resources,
        env.now,
        hospital_selector
    )

    victim["Hospital_ID"] = hospital_id

    # -----------------------------------------------------
    # E. TRAVEL TO HOSPITAL
    # -----------------------------------------------------

    scene_to_hospital = calculate_travel_time(
        G,
        incident_node,
        hospital_id,
        env.now,
        travel_time_function,
        scenario
    )

    if scene_to_hospital == float("inf"):

        victim["Outcome"] = "Unreachable_Hospital"

        ambulance["status"] = "Available"

        yield ambulance_store.put(ambulance)

        log_victim_result(victim, results_file)

        return

    yield env.timeout(scene_to_hospital)

    victim["Hospital_Arrival"] = env.now

    victim["Scene_To_Hospital_Time"] = scene_to_hospital

    # -----------------------------------------------------
    # F. UNLOAD PATIENT
    # -----------------------------------------------------

    yield env.timeout(UNLOADING_TIME)

    if victim.get("status") == "Deceased":
        env.process(
            return_ambulance(
                env,
                G,
                ambulance,
                hospital_id,
                ambulance_store,
                travel_time_function,
                scenario
            )
        )
        log_victim_result(victim, results_file)
        return

    # -----------------------------------------------------
    # G. HOSPITAL TREATMENT
    # -----------------------------------------------------

    hospital_arrival = env.now

    yield env.process(
        hospital_treatment(
            env,
            victim,
            hospital_id,
            hospital_resources
        )
    )

    if victim.get("status") != "Deceased":
        victim["Hospital_Wait_Time"] = (
            victim["Treatment_Start"] - hospital_arrival
        )

    victim["Final_Triage"] = victim.get(
        "final_triage",
        initial_triage
    )

    # -----------------------------------------------------
    # H. RETURN AMBULANCE
    # -----------------------------------------------------

    env.process(
        return_ambulance(
            env,
            G,
            ambulance,
            hospital_id,
            ambulance_store,
            travel_time_function,
            scenario
        )
    )

    # -----------------------------------------------------
    # I. SAVE RESULTS
    # -----------------------------------------------------

    log_victim_result(
        victim,
        results_file
    )


# =========================================================
# 13. RUN SIMULATION
# =========================================================

def run_simulation(
    G,
    incident_data,
    hospitals_path,
    ambulances_path,
    hospital_selector,
    simulation_time=1440,
    results_file=RESULTS_FILE,
    travel_time_function=None,
    scenario=None
):

    env = simpy.Environment()

    # Accept either Layer 2's complete output dictionary
    # or a direct list of victims.
    if isinstance(incident_data, dict):

        victims = incident_data["victims"]
        if scenario is None:
            scenario = incident_data.get("scenario", "Baseline")

    else:

        victims = incident_data
        if scenario is None:
            scenario = "Baseline"
    if not victims:
        raise ValueError("No victims were provided.")

    # Validate incident_time is within simulation window.
    for victim in victims:
        inc_time = float(victim.get("incident_time", 0.0))
        if inc_time < 0:
            raise ValueError(
                f"Victim {victim.get('victim_id')} has negative incident_time."
            )
        if inc_time >= simulation_time:
            raise ValueError(
                f"Victim {victim.get('victim_id')} incident_time "
                f"({inc_time}) >= simulation_time ({simulation_time})."
            )

    # Create ambulance fleet.
    ambulance_store = create_ambulance_resources(
        env,
        G,
        ambulances_path
    )

    # Create hospital beds.
    hospital_resources = create_hospital_resources(
        env,
        G,
        hospitals_path
    )

    if len(ambulance_store.items) == 0:
        raise ValueError("No ambulances were loaded.")

    if not hospital_resources:
        raise ValueError("No hospitals were loaded.")

    # Start one process for each victim.
    for victim in victims:

        env.process(
            patient_process(
                env,
                G,
                victim,
                ambulance_store,
                hospital_resources,
                hospital_selector,
                results_file,
                travel_time_function,
                scenario
            )
        )

    # Run until all processes and ambulance returns finish,
    # OR until simulation_time is reached.
    env.run(until=simulation_time)

    return {
        "environment": env,
        "ambulance_store": ambulance_store,
        "hospital_resources": hospital_resources,
        "results_file": results_file
    }


# =========================================================
# 14. PERFORMANCE SUMMARY
# =========================================================

def calculate_performance_summary(results_file):

    import pandas as pd

    df = pd.read_csv(results_file)

    if df.empty:
        return {}

    summary = {

        "Total_Victims": len(df),

        "Treated_Victims": (
            df["Outcome"] == "Treated"
        ).sum(),

        "Average_Ambulance_Wait": (
            df["Ambulance_Wait_Time"].mean()
        ),

        "Average_Hospital_Wait": (
            df["Hospital_Wait_Time"].mean()
        ),

        "Average_Scene_To_Hospital_Time": (
            df["Scene_To_Hospital_Time"].mean()
        )
    }

    return summary