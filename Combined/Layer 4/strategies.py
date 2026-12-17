# strategies.py

import math
import networkx as nx

# =========================================================
# 1. CONFIGURATION
# =========================================================

DEFAULT_TREATMENT_TIME = 20.0

SUPPORTED_STRATEGIES = {
    "nearest",
    "load_balanced",
    "triage_aware"
}

# =========================================================
# 2. BASIC HELPERS
# =========================================================

def get_hospital_ids(G, hospital_resources):
    """
    Return hospital IDs that:
    1. Exist in Layer 3 hospital_resources.
    2. Exist as nodes in the Layer 1 graph.
    """

    if G is None:
        raise ValueError("The road graph G is required.")

    if hospital_resources is None:
        raise ValueError("hospital_resources is required.")

    hospital_ids = []

    for hospital_id in hospital_resources:

        if hospital_id in G:
            hospital_ids.append(hospital_id)

    if not hospital_ids:
        raise ValueError(
            "No valid hospitals were found in both "
            "the graph and hospital_resources."
        )

    return hospital_ids

def get_patient_triage(victim):
    """
    Read the patient's final triage.
    If final_triage is missing, use initial_triage.
    """

    triage = victim.get(
        "final_triage",
        victim.get("initial_triage", "Green")
    )

    if triage is None:
        triage = "Green"

    return str(triage).strip().capitalize()

def get_patient_priority(victim):
    """
    Lower number means higher medical priority.
    """

    priorities = {
        "Red": 1,
        "Yellow": 2,
        "Green": 3
    }

    return priorities.get(get_patient_triage(victim), 3)


def get_required_department(victim):
    """
    Select the required hospital department
    based on the patient's final triage.

    Red = ICU
    Yellow = ER
    Green = ER

    Must remain consistent with Layer 3.
    """

    triage = get_patient_triage(victim)

    if triage == "Red":
        return "ICU"

    return "ER"


def get_hospital_resource(
    hospital_resources,
    hospital_id,
    department="ER"
):
    """
    Safely retrieve the SimPy resource for a hospital.
    """

    hospital = hospital_resources.get(hospital_id)

    if hospital is None:
        return None

    return hospital.get(department)

# =========================================================
# 3. TRAVEL TIME
# =========================================================

def calculate_travel_time(
    G,
    source,
    target,
    sim_time,
    travel_time_function=None,
    scenario="Baseline"
):
    """
    Calculate travel time between two graph nodes.

    Default:
        Layer 1 shortest path using edge weight 'time_min'.

    Optional:
        Layer 2 dynamic travel-time function.

    Expected dynamic function interface:
        function(G, source, target, sim_time, scenario)
    """

    if source not in G or target not in G:
        return float("inf")

    try:

        if travel_time_function is not None:

            travel_time = travel_time_function(
                G,
                source,
                target,
                sim_time,
                scenario
            )

        else:

            travel_time = nx.shortest_path_length(
                G,
                source=source,
                target=target,
                weight="time_min"
            )

        travel_time = float(travel_time)

        if not math.isfinite(travel_time) or travel_time < 0:
            return float("inf")

        return travel_time

    except (
        nx.NetworkXNoPath,
        nx.NodeNotFound,
        TypeError,
        ValueError
    ):

        return float("inf")

# =========================================================
# 4. HOSPITAL CAPACITY AND QUEUE
# =========================================================

def get_resource_capacity(resource):
    """
    Get the capacity of a SimPy PriorityResource.
    """

    if resource is None:
        return 0

    try:
        return max(0, int(resource.capacity))

    except (AttributeError, TypeError, ValueError):
        return 0

def get_resource_count(resource):
    """
    Number of patients currently using the resource.
    """

    if resource is None:
        return 0

    try:
        return len(resource.users)

    except (AttributeError, TypeError):
        return 0

def get_resource_queue_length(resource):
    """
    Number of patients waiting for the resource.
    """

    if resource is None:
        return 0

    try:
        return len(resource.queue)

    except (AttributeError, TypeError):
        return 0

def estimate_waiting_time(
    resource,
    average_service_time=DEFAULT_TREATMENT_TIME,
    patient_priority=None
):
    """
    Estimate waiting time while respecting
    the hospital PriorityResource queue.

    Lower priority number = higher medical priority.
    """

    if resource is None:
        return float("inf")

    capacity = get_resource_capacity(resource)

    if capacity <= 0:
        return float("inf")

    current_count = get_resource_count(resource)

    # If there is an available bed, no waiting is expected.
    if current_count < capacity:
        return 0.0

    average_service_time = max(
        0.0,
        float(average_service_time)
    )

    # Count only patients who have priority
    # equal to or higher than the new patient.
    if patient_priority is None:
        patients_ahead = get_resource_queue_length(resource)
    else:
        patients_ahead = sum(
            1
            for request in resource.queue
            if getattr(request, "priority", float("inf")) <= patient_priority
        )

    waiting_batches = math.ceil(
        (patients_ahead + 1) / capacity
    )

    return waiting_batches * average_service_time

def get_patient_service_time(victim):
    """
    Use the service time supplied by Layer 2.
    Otherwise, use Layer 3's default treatment time.
    """

    try:

        service_time = float(
            victim.get(
                "service_time_mins",
                DEFAULT_TREATMENT_TIME
            )
        )

        return max(0.0, service_time)

    except (TypeError, ValueError):

        return DEFAULT_TREATMENT_TIME

# =========================================================
# 5. HOSPITAL INFORMATION
# =========================================================

def get_hospital_attributes(G, hospital_id):
    """
    Read hospital metadata from Layer 1 graph node attributes.

    The function supports common naming variations.
    """

    attributes = dict(G.nodes[hospital_id])

    # Some datasets may store metadata in a nested dictionary.
    for key in ("properties", "data", "attributes"):
        nested = attributes.get(key)

        if isinstance(nested, dict):
            attributes.update(nested)

    return attributes

def get_hospital_level(G, hospital_id):
    """
    Read hospital level/type from graph metadata.

    Possible field names:
        Level
        level
        Hospital_Level
        hospital_level
        Type
        type
    """

    attributes = get_hospital_attributes(
        G,
        hospital_id
    )

    possible_keys = [
        "Level",
        "level",
        "Hospital_Level",
        "hospital_level",
        "Type",
        "type",
        "Category",
        "category"
    ]

    for key in possible_keys:

        value = attributes.get(key)

        if value is not None:
            return str(value).strip().lower()

    return ""


import re

def get_level_category(level):
    """
    Convert hospital level values into service categories.
    Level 1 = Advanced
    Level 2 = General
    Level 3 = Primary
    """

    if level is None:
        return "unknown"

    level = str(level).strip().lower()

    # Handle numeric levels
    if level in ["1", "1.0"]:
        return "advanced"

    if level in ["2", "2.0"]:
        return "general"

    if level in ["3", "3.0"]:
        return "primary"

    # Handle different text descriptions
    normalized = re.sub(r"[_-]+", " ", level)

    if any(word in normalized for word in [
        "trauma",
        "tertiary",
        "university",
        "specialized",
        "specialised"
    ]) or re.search(r"\blevel\s*1\b", normalized):
        return "advanced"

    if any(word in normalized for word in [
        "general",
        "central"
    ]) or re.search(r"\blevel\s*2\b", normalized):
        return "general"

    if any(word in normalized for word in [
        "primary",
        "basic",
        "clinic"
    ]) or re.search(r"\blevel\s*3\b", normalized):
        return "primary"

    return "unknown"

# =========================================================
# 6. NEAREST HOSPITAL STRATEGY
# =========================================================

def nearest_hospital(
    victim,
    G,
    hospital_resources,
    sim_time,
    travel_time_function=None,
    scenario="Baseline"
):
    """
    Strategy 1: Nearest Hospital

    Select the hospital with the shortest travel time
    from the incident location.

    The required treatment department must have
    a valid resource capacity.
    """

    incident_node = victim.get("incident_node")

    if incident_node not in G:
        raise ValueError(
            f"Incident node not found in graph: {incident_node}"
        )

    department = get_required_department(victim)

    hospital_ids = get_hospital_ids(
        G,
        hospital_resources
    )

    best_hospital = None
    minimum_travel_time = float("inf")

    for hospital_id in hospital_ids:

        resource = get_hospital_resource(
            hospital_resources,
            hospital_id,
            department
        )

        capacity = get_resource_capacity(resource)

        if capacity <= 0:
            continue

        travel_time = calculate_travel_time(
            G,
            incident_node,
            hospital_id,
            sim_time,
            travel_time_function,
            scenario
        )

        if travel_time < minimum_travel_time:

            minimum_travel_time = travel_time
            best_hospital = hospital_id

    if best_hospital is None:

        raise ValueError(
            "Nearest strategy could not find "
            "a reachable hospital with the required resource."
        )

    return best_hospital

# =========================================================
# 7. LOAD BALANCED STRATEGY
# =========================================================

def load_balanced_hospital(
    victim,
    G,
    hospital_resources,
    sim_time,
    travel_time_function=None,
    scenario="Baseline"
):
    """
    Strategy 2: Load Balanced

    Select the hospital that minimizes:

        Total Cost = Travel Time + Estimated Waiting Time

    Waiting time is estimated using the relevant
    ER or ICU resource.
    """

    incident_node = victim.get("incident_node")

    if incident_node not in G:
        raise ValueError(
            f"Incident node not found in graph: {incident_node}"
        )

    department = get_required_department(victim)

    hospital_ids = get_hospital_ids(
        G,
        hospital_resources
    )

    average_service_time = get_patient_service_time(victim)

    best_hospital = None
    minimum_total_cost = float("inf")

    for hospital_id in hospital_ids:

        resource = get_hospital_resource(
            hospital_resources,
            hospital_id,
            department
        )

        capacity = get_resource_capacity(resource)

        if capacity <= 0:
            continue

        travel_time = calculate_travel_time(
            G,
            incident_node,
            hospital_id,
            sim_time,
            travel_time_function,
            scenario
        )

        if not math.isfinite(travel_time):
            continue

        waiting_time = estimate_waiting_time(
            resource,
            average_service_time,
            get_patient_priority(victim)
        )

        if not math.isfinite(waiting_time):
            continue

        total_cost = travel_time + waiting_time

        if total_cost < minimum_total_cost:

            minimum_total_cost = total_cost
            best_hospital = hospital_id

    if best_hospital is None:

        raise ValueError(
            "Load Balanced strategy could not find "
            "a reachable hospital with the required resource."
        )

    return best_hospital

# =========================================================
# 8. TRIAGE-AWARE STRATEGY
# =========================================================

def get_triage_level_score(triage, hospital_level):
    """
    Score hospital suitability according to patient triage.

    Lower score means a better match.

    Red:
        Prefer advanced / trauma hospitals.

    Yellow:
        Prefer general hospitals, then advanced hospitals.

    Green:
        Prefer primary hospitals, then general hospitals.
        Advanced hospitals are considered if no better
        alternative is available.
    """

    category = get_level_category(hospital_level)

    if triage == "Red":

        scores = {
            "advanced": 0,
            "general": 1,
            "primary": 2,
            "unknown": 3
        }

    elif triage == "Yellow":

        scores = {
            "general": 0,
            "advanced": 1,
            "primary": 2,
            "unknown": 3
        }

    else:

        scores = {
            "primary": 0,
            "general": 1,
            "advanced": 2,
            "unknown": 3
        }

    return scores.get(category, 3)

def triage_aware_hospital(
    victim,
    G,
    hospital_resources,
    sim_time,
    travel_time_function=None,
    scenario="Baseline"
):
    """
    Strategy 3: Triage Aware

    Select a hospital based on:
    1. Patient severity.
    2. Hospital level/type.
    3. Required resource availability.
    4. Travel time.

    The hospital suitability score is considered first.
    Travel time is used to choose between hospitals
    with the same suitability score.
    """

    incident_node = victim.get("incident_node")

    if incident_node not in G:
        raise ValueError(
            f"Incident node not found in graph: {incident_node}"
        )

    triage = get_patient_triage(victim)

    department = get_required_department(victim)

    hospital_ids = get_hospital_ids(
        G,
        hospital_resources
    )

    candidates = []

    for hospital_id in hospital_ids:

        resource = get_hospital_resource(
            hospital_resources,
            hospital_id,
            department
        )

        capacity = get_resource_capacity(resource)

        if capacity <= 0:
            continue

        travel_time = calculate_travel_time(
            G,
            incident_node,
            hospital_id,
            sim_time,
            travel_time_function,
            scenario
        )

        if not math.isfinite(travel_time):
            continue

        hospital_level = get_hospital_level(
            G,
            hospital_id
        )

        suitability_score = get_triage_level_score(
            triage,
            hospital_level
        )

        waiting_time = estimate_waiting_time(
            resource,
            get_patient_service_time(victim),
            get_patient_priority(victim)
        )

        candidates.append((
            suitability_score,
            travel_time + waiting_time,
            travel_time,
            hospital_id
        ))

    if not candidates:

        raise ValueError(
            "Triage Aware strategy could not find "
            "a reachable hospital with the required resource."
        )

    # First: best medical suitability.
    # Second: lowest travel + waiting cost.
    # Third: lowest travel time.
    candidates.sort(
        key=lambda item: (
            item[0],
            item[1],
            item[2]
        )
    )

    return candidates[0][3]

# =========================================================
# 9. STRATEGY SELECTOR FACTORY
# =========================================================

def get_hospital_selector(
    strategy_name="Nearest",
    travel_time_function=None,
    scenario="Baseline"
):
    """
    Return a Layer 4 function compatible with Layer 3.

    Layer 3 expects exactly this interface:

        hospital_selector(
            victim,
            G,
            hospital_resources,
            sim_time
        )

    Available strategies:
        Nearest
        Load_Balanced
        Triage_Aware
    """

    normalized_name = str(
        strategy_name
    ).strip().lower().replace("-", "_").replace(" ", "_")

    if normalized_name not in SUPPORTED_STRATEGIES:

        raise ValueError(
            f"Unknown strategy: {strategy_name}. "
            f"Choose one of: Nearest, Load_Balanced, Triage_Aware."
        )

    def hospital_selector(
        victim,
        G,
        hospital_resources,
        sim_time
    ):

        if normalized_name == "nearest":

            return nearest_hospital(
                victim,
                G,
                hospital_resources,
                sim_time,
                travel_time_function,
                scenario
            )

        if normalized_name == "load_balanced":

            return load_balanced_hospital(
                victim,
                G,
                hospital_resources,
                sim_time,
                travel_time_function,
                scenario
            )

        if normalized_name == "triage_aware":

            return triage_aware_hospital(
                victim,
                G,
                hospital_resources,
                sim_time,
                travel_time_function,
                scenario
            )

    return hospital_selector

# =========================================================
# 10. DIRECT STRATEGY SELECTORS
# =========================================================

def nearest_hospital_selector(
    victim,
    G,
    hospital_resources,
    sim_time
):
    """
    Direct Layer 3-compatible Nearest selector.
    Uses static Layer 1 travel times.
    """

    return nearest_hospital(
        victim,
        G,
        hospital_resources,
        sim_time
    )

def load_balanced_hospital_selector(
    victim,
    G,
    hospital_resources,
    sim_time
):
    """
    Direct Layer 3-compatible Load Balanced selector.
    Uses static Layer 1 travel times.
    """

    return load_balanced_hospital(
        victim,
        G,
        hospital_resources,
        sim_time
    )

def triage_aware_hospital_selector(
    victim,
    G,
    hospital_resources,
    sim_time
):
    """
    Direct Layer 3-compatible Triage Aware selector.
    Uses static Layer 1 travel times.
    """

    return triage_aware_hospital(
        victim,
        G,
        hospital_resources,
        sim_time
    )

# =========================================================
# 11. STRATEGY INFORMATION
# =========================================================

def get_available_strategies():
    """
    Return the available dispatch strategy names.
    """

    return [
        "Nearest",
        "Load_Balanced",
        "Triage_Aware"
    ]