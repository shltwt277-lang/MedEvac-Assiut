import json
import math
import xml.etree.ElementTree as ET
import networkx as nx
from scipy.spatial import KDTree
import numpy as np


# ==========================================
# 1. دوال مساعدة (تنظيف النصوص وحساب المسافات)
# ==========================================
def clean_id(text):
    """تنظيف الأسماء من المسافات وحروف التحكم المخفية Unicode RLM/LRM والتشكيل"""
    if text is None:
        return ""
    return (
        str(text)
        .strip()
        .replace("\u200f", "")
        .replace("\u200e", "")
        .replace("\u0650", "")
    )


def haversine_km(lat1, lon1, lat2, lon2):
    """حساب المسافة الفعلية بالكيلومتر بين إحداثيين"""
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2 * R * math.atan2(math.sqrt(a), math.sqrt(1 - a))


# ==========================================
# 2. JSON قراءة بيانات المستشفيات والإسعاف من 
# ==========================================
def load_json_data(hosp_path="Hospitals.json", amp_path="Ampulance.json"):
    with open(hosp_path, "r", encoding="utf-8") as f:
        hospitals = json.load(f)

    with open(amp_path, "r", encoding="utf-8") as f:
        ambulances = json.load(f)

    return hospitals, ambulances


# ==========================================
# 3.(Nearest) بناء شبكة الطرق وربط المنشآت بأقرب نقطة 
# ==========================================
def build_evac_network(kml_path, hospitals, ambulances, avg_speed_kmh=45.0):
    tree = ET.parse(kml_path)
    root = tree.getroot()
    ns = {"kml": "http://www.opengis.net/kml/2.2"}

    G = nx.Graph()  # إنشاء رسم بياني غير موجه لتمثيل شبكة الطرق والمنشآت

    # أ. استخراج خطوط الطرق (LineStrings) وبناء الهيكل الأساسي للشبكة
    road_nodes = []  # لتخزين (node_id, lat, lon) لاستخدامها في KDTree
    coord_to_node = {}  # لتوحيد النقاط المشتركة بين المسارات المتداخلة

    def get_or_create_road_node(lat, lon):
        # تقريب لـ 5 أرقام عشرية (~1.1 متر) لتوحيد التقاطعات والطرق المشتركة
        key = (round(lat, 5), round(lon, 5))
        if key not in coord_to_node:
            node_id = f"ROAD_{len(coord_to_node)}"
            coord_to_node[key] = node_id
            G.add_node(node_id, node_type="road", lat=lat, lon=lon)
            road_nodes.append((node_id, lat, lon))
        return coord_to_node[key]

    for folder in root.findall(".//kml:Folder", ns):
        for pm in folder.findall("kml:Placemark", ns):
            line = pm.find(".//kml:LineString/kml:coordinates", ns)
            if line is not None and line.text:
                raw_coords = line.text.strip().split()
                prev_node = None
                prev_lat, prev_lon = None, None
                for c in raw_coords:
                    parts = c.split(",")
                    lon, lat = float(parts[0]), float(parts[1])
                    curr_node = get_or_create_road_node(lat, lon)
                    if prev_node is not None and prev_node != curr_node:
                        dist_km = haversine_km(prev_lat, prev_lon, lat, lon)
                        time_min = (dist_km / avg_speed_kmh) * 60.0
                        if not G.has_edge(prev_node, curr_node):
                            G.add_edge(
                                prev_node,
                                curr_node,
                                distance_km=dist_km,
                                time_min=time_min,
                                edge_type="road_segment",
                            )
                    prev_node, prev_lat, prev_lon = curr_node, lat, lon

    # بناء KDTree للبحث السريع عن أقرب نقطة على الطريق (Nearest Neighbor)
    road_coords_rad = np.radians([[n[1], n[2]] for n in road_nodes])
    kdtree = KDTree(road_coords_rad)

    def attach_facility_to_nearest_road(node_id, lat, lon, **attrs):
        G.add_node(node_id, lat=lat, lon=lon, **attrs)
        _, idx = kdtree.query(np.radians([lat, lon]))
        nearest_road_id, r_lat, r_lon = road_nodes[idx]
        snap_dist_km = haversine_km(lat, lon, r_lat, r_lon)
        snap_time_min = (snap_dist_km / avg_speed_kmh) * 60.0
        G.add_edge(
            node_id,
            nearest_road_id,
            distance_km=snap_dist_km,
            time_min=snap_time_min,
            edge_type="access_link",
        )

    # ب. إضافة المستشفيات من Hospitals.json وربطها بأقرب نقطة على الطريق
    for hosp in hospitals:
        attach_facility_to_nearest_road(
            node_id=clean_id(hosp["IDname"]),
            lat=hosp["Coordinates"]["lat"],
            lon=hosp["Coordinates"]["lon"],
            node_type="hospital",
            name=hosp["Name"],
            city=hosp["City"],
            level=hosp["Level"],
            er_beds=hosp["ER_Beds"],
            icu_beds=hosp["ICU_Beds"],
        )

    # ج. إضافة نقط الإسعاف من Ampulance.json وربطها بأقرب نقطة على الطريق
    for amp in ambulances:
        attach_facility_to_nearest_road(
            node_id=clean_id(amp["IDname"]),
            lat=amp["Coordinates"]["lat"],
            lon=amp["Coordinates"]["lon"],
            node_type="ambulance",
            name=amp["Name"],
            amp_count=amp["Amp_Count"],
        )

    # د. استخراج الفروع (Branches) من فولدر Branches فقط في الـ KML
    for folder in root.findall(".//kml:Folder", ns):
        fname = clean_id(folder.find("kml:name", ns).text)
        if fname == "Branches":
            for pm in folder.findall("kml:Placemark", ns):
                pt = pm.find(".//kml:Point/kml:coordinates", ns)
                if pt is not None and pt.text:
                    b_id = clean_id(pm.find("kml:name", ns).text)
                    lon, lat = [float(x) for x in pt.text.strip().split(",")[:2]]
                    attach_facility_to_nearest_road(
                        node_id=b_id,
                        lat=lat,
                        lon=lon,
                        node_type="branch",
                        name=b_id,
                    )

    return G


# ==========================================
# 4. مثال للتشغيل والاختبار (Routing Test)
# ==========================================
if __name__ == "__main__":
    KML_FILE = "MED_EVAC_Project.kml"
    HOSP_JSON = "Hospitals.json"
    AMP_JSON = "Ampulance.json"

    hospitals_data, ambulances_data = load_json_data(HOSP_JSON, AMP_JSON)
    G = build_evac_network(KML_FILE, hospitals_data, ambulances_data, avg_speed_kmh=60.0)
    print(f"Total Nodes : {G.number_of_nodes()}")
    print(f"Total Edges : {G.number_of_edges()}")

    is_connected = nx.is_connected(G)
    print(f"Is Completely Connected : {is_connected}")

    if not is_connected:
        components = list(nx.connected_components(G))
        print(f"⚠️  WARNING: Graph has {len(components)} connected components!")
        for i, comp in enumerate(components, 1):
            print(f"   Component {i}: {len(comp)} nodes")
    # اختبار حساب أقصر مسار من نقطة إسعاف الغنايم إلى مستشفى أسيوط الجامعي
    source = "AMP_MANFALOUT1"
    target = "HOS_ASSUIT_UNI"
    if source in G and target in G:
        path = nx.shortest_path(G, source=source, target=target, weight="distance_km")
        total_km = nx.shortest_path_length(
            G, source=source, target=target, weight="distance_km"
        )
        total_min = nx.shortest_path_length(
            G, source=source, target=target, weight="time_min"
        )
        print(f"\nPath from{source} to {target}:")
        print(f"Total Distance : {total_km:.2f} km\n Estimated time: {total_min:.1f}  min ")