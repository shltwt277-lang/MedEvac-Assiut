
"""
MedEvac Layer 5 - Neon Cyberpunk Command Center
Run: streamlit run app.py
"""

from pathlib import Path
import json
import base64
from io import BytesIO

import pandas as pd
import streamlit as st
import plotly.express as px
import folium
from streamlit_folium import st_folium


# ============================================================
# 1. Page configuration
# ============================================================
st.set_page_config(
    page_title="MedEvac | Command Center",
    page_icon="🚑",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ============================================================
# 2. Paths and constants
# ============================================================
BASE_DIR = Path(__file__).resolve().parent

RAW_FILE = BASE_DIR / "layer5_raw_results.csv"
METRICS_FILE = BASE_DIR / "layer5_replication_metrics.csv"
HOSPITALS_FILE = BASE_DIR / "Hospitals.json"
AMBULANCES_FILE = BASE_DIR / "Ambulance.json"
LEGACY_AMBULANCES_FILE = BASE_DIR / "Ampulance.json"

# الصورة الأصلية مدمجة داخل app.py
PROJECT_IMAGE_B64 = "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"

CYAN = "#00F2FE"
RED = "#FF4B4B"
GREEN = "#00FF87"
BG = "#0B1018"
MUTED = "#A0AAB5"


# ============================================================
# 3. Neon interface styling
# ============================================================
st.markdown(
    f"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700;800;900&display=swap');

    html, body, [class*="css"], [data-testid="stMarkdownContainer"] {{
        font-family: 'Cairo', sans-serif;
    }}

    .stApp {{
        background:
            radial-gradient(circle at 12% 5%, rgba(0,242,254,.075), transparent 28%),
            radial-gradient(circle at 90% 12%, rgba(255,75,75,.055), transparent 25%),
            {BG};
        color: #F4F8FC;
    }}

    [data-testid="stHeader"] {{
        background: rgba(11,16,24,.78);
    }}

    [data-testid="stSidebar"] {{
        background: linear-gradient(180deg, #101B29 0%, #0B111B 100%);
        border-right: 1px solid rgba(0,242,254,.24);
    }}

    [data-testid="stSidebar"] * {{
        color: #EAF7FC;
    }}

    .main-title {{
        background: linear-gradient(90deg, {RED}, {CYAN});
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        font-size: clamp(1.8rem, 3.2vw, 3rem);
        line-height: 1.2;
        font-weight: 900;
        margin: 0;
    }}

    .subtitle {{
        color: {MUTED};
        font-size: 1rem;
        margin-top: .35rem;
    }}

    .neon-line {{
        height: 2px;
        background: linear-gradient(90deg, transparent, {CYAN}, {RED}, transparent);
        margin: 1.2rem 0 1.5rem 0;
        border-radius: 5px;
        box-shadow: 0 0 14px rgba(0,242,254,.45);
    }}

    .kpi-card {{
        min-height: 126px;
        padding: 17px 12px;
        text-align: center;
        background: linear-gradient(145deg, rgba(24,37,52,.94), rgba(13,22,33,.94));
        border: 1px solid rgba(0,242,254,.30);
        border-radius: 16px;
        box-shadow: 0 5px 22px rgba(0,0,0,.28);
        transition: transform .2s ease, border-color .2s ease;
    }}

    .kpi-card:hover {{
        transform: translateY(-4px);
        border-color: {RED};
        box-shadow: 0 8px 26px rgba(255,75,75,.15);
    }}

    .kpi-title {{
        color: {MUTED};
        font-size: .94rem;
        font-weight: 700;
        margin-bottom: 7px;
    }}

    .kpi-value {{
        color: #FFFFFF;
        font-size: clamp(1.7rem, 2.4vw, 2.35rem);
        font-weight: 900;
        line-height: 1.2;
    }}

    .section-heading {{
        color: #EAFBFF;
        font-weight: 800;
        border-left: 3px solid {CYAN};
        padding-left: 10px;
        margin: .4rem 0 1rem 0;
    }}

    div[data-testid="stPlotlyChart"],
    div[data-testid="stDataFrame"],
    div[data-testid="stMap"] {{
        border: 1px solid rgba(0,242,254,.16);
        border-radius: 13px;
        overflow: hidden;
    }}

    div.stButton > button, div.stDownloadButton > button {{
        border: 1px solid rgba(0,242,254,.55);
        border-radius: 10px;
        background: linear-gradient(90deg, rgba(0,242,254,.13), rgba(255,75,75,.10));
        color: white;
        font-weight: 700;
    }}

    div.stButton > button:hover, div.stDownloadButton > button:hover {{
        border-color: {RED};
        color: white;
        box-shadow: 0 0 14px rgba(0,242,254,.20);
    }}

    #MainMenu, footer {{
        visibility: hidden;
    }}

    @media (max-width: 768px) {{
        .subtitle {{ font-size: .88rem; }}
        .kpi-card {{ min-height: 105px; padding: 12px 8px; }}
    }}
    </style>
    """,
    unsafe_allow_html=True,
)


# ============================================================
# 4. Helper functions
# ============================================================
def load_json_list(path: Path, label: str):
    if not path.exists():
        st.warning(f"ملف {label} غير موجود: {path.name}")
        return []

    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))

        if isinstance(data, list):
            return data

        if isinstance(data, dict):
            for value in data.values():
                if isinstance(value, list):
                    return value

        st.warning(f"تنسيق ملف {label} غير متوقع.")
    except (json.JSONDecodeError, OSError) as exc:
        st.error(f"تعذر قراءة ملف {label}: {exc}")

    return []


def get_coordinates(item):
    coords = item.get("Coordinates") or {}

    try:
        lat = float(coords["lat"])
        lon = float(coords["lon"])

        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return lat, lon

    except (KeyError, TypeError, ValueError):
        pass

    return None


def safe_number(series):
    return pd.to_numeric(series, errors="coerce")


# ============================================================
# 5. Load analytics data
# ============================================================
missing_files = [
    p.name for p in (RAW_FILE, METRICS_FILE) if not p.exists()
]

if missing_files:
    st.error(
        "ملفات نتائج التحليل غير موجودة. شغّل analytics.py أولاً، "
        f"ثم تأكد من وجود: {', '.join(missing_files)}"
    )
    st.stop()

try:
    raw = pd.read_csv(RAW_FILE)
    metrics = pd.read_csv(METRICS_FILE)

except Exception as exc:
    st.error(f"حدث خطأ أثناء قراءة ملفات النتائج: {exc}")
    st.stop()


required_raw = {
    "Scenario",
    "Strategy",
    "Outcome",
    "Hospital_Wait_Time"
}

required_metrics = {
    "Scenario",
    "Strategy",
    "Survival_Rate",
    "Mean_Hospital_Wait"
}

missing_raw_columns = required_raw - set(raw.columns)
missing_metric_columns = required_metrics - set(metrics.columns)

if missing_raw_columns or missing_metric_columns:
    messages = []

    if missing_raw_columns:
        messages.append(
            "أعمدة ناقصة في ملف النتائج: "
            + ", ".join(sorted(missing_raw_columns))
        )

    if missing_metric_columns:
        messages.append(
            "أعمدة ناقصة في ملف المؤشرات: "
            + ", ".join(sorted(missing_metric_columns))
        )

    st.error(" | ".join(messages))
    st.stop()


scenario_values = sorted(
    raw["Scenario"].dropna().unique().tolist(),
    key=str
)

strategy_values = sorted(
    raw["Strategy"].dropna().unique().tolist(),
    key=str
)

if not scenario_values or not strategy_values:
    st.warning("لا توجد سيناريوهات أو استراتيجيات متاحة.")
    st.stop()


# ============================================================
# 6. Sidebar controls
# ============================================================
with st.sidebar:

    st.markdown(
        "<h2 style='text-align:center;color:#00F2FE;font-weight:900;'>⚙️ CONTROL PANEL</h2>",
        unsafe_allow_html=True,
    )

    st.markdown("---")
    st.caption("FILTER SIMULATION RESULTS")

    selected_scenario = st.selectbox(
        "SCENARIO",
        scenario_values
    )

    selected_strategy = st.multiselect(
        "STRATEGIES",
        strategy_values,
        default=strategy_values,
    )

    st.markdown("---")

    st.info(
        "💡 Tip: Switch to `Mass_Casualty` "
        "to compare strategies under a large incident."
    )

    st.caption("MedEvac • Assiut Emergency Response")


filtered = raw[
    (raw["Scenario"] == selected_scenario)
    & raw["Strategy"].isin(selected_strategy)
].copy()

filtered_metrics = metrics[
    (metrics["Scenario"] == selected_scenario)
    & metrics["Strategy"].isin(selected_strategy)
].copy()


# ============================================================
# 7. Header + embedded project image
# ============================================================
header_left, header_right = st.columns(
    [1.15, 4.85],
    vertical_alignment="center"
)

with header_left:

    # الصورة مدمجة داخل app.py نفسه
    project_image_bytes = base64.b64decode(PROJECT_IMAGE_B64)

    st.image(
        BytesIO(project_image_bytes),
        use_container_width=True
    )

with header_right:

    st.markdown(
        "<h1 class='main-title'>MedEvac Command Center</h1>",
        unsafe_allow_html=True,
    )

    st.markdown(
        "<div class='subtitle'>Assiut Emergency Response Simulation • "
        "Accident-to-Hospital Monitoring</div>",
        unsafe_allow_html=True,
    )


st.markdown(
    "<div class='neon-line'></div>",
    unsafe_allow_html=True
)


if filtered.empty:
    st.warning(
        "لا توجد بيانات للفلاتر المختارة. "
        "جرّب اختيار سيناريو أو استراتيجية أخرى."
    )
    st.stop()


# ============================================================
# 8. KPI cards
# ============================================================
total_victims = len(filtered)

treated = int(
    (filtered["Outcome"] == "Treated").sum()
)

survival = (
    treated / total_victims
    if total_victims
    else 0.0
)

wait_values = safe_number(
    filtered["Hospital_Wait_Time"]
)

mean_hospital_wait = wait_values.mean()


k1, k2, k3, k4 = st.columns(4)

kpi_items = [
    (k1, "👥 VICTIMS", f"{total_victims:,}", "#FFFFFF"),
    (k2, "✅ TREATED", f"{treated:,}", GREEN),
    (k3, "📈 TREATED RATE", f"{survival:.1%}", CYAN),
    (
        k4,
        "⏱️ AVG. WAIT TIME",
        "N/A" if pd.isna(mean_hospital_wait)
        else f"{mean_hospital_wait:.1f} min",
        RED,
    ),
]


for column, title, value, value_color in kpi_items:

    with column:

        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-title">{title}</div>
                <div class="kpi-value" style="color:{value_color};">
                    {value}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


st.markdown(
    "<div class='neon-line'></div>",
    unsafe_allow_html=True
)


# ============================================================
# 9. Charts
# ============================================================
chart_left, chart_right = st.columns(2)


with chart_left:

    st.markdown(
        "<h3 class='section-heading'>📊 Strategy Performance</h3>",
        unsafe_allow_html=True
    )

    if not filtered_metrics.empty:

        comparison = (
            filtered_metrics.groupby(
                "Strategy",
                as_index=False
            )
            .agg(
                Survival=("Survival_Rate", "mean"),
                Wait_Time=("Mean_Hospital_Wait", "mean"),
            )
        )

        fig1 = px.bar(
            comparison,
            x="Strategy",
            y="Survival",
            template="plotly_dark",
            color_discrete_sequence=[CYAN],
            title="Survival Rate by Strategy",
            labels={
                "Survival": "Survival Rate",
                "Strategy": "Strategy"
            },
        )

        fig1.update_layout(
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            font=dict(
                family="Cairo",
                color="#EAF7FC"
            ),
            title_x=0.03,
            yaxis_tickformat=".0%",
            margin=dict(
                l=15,
                r=15,
                t=55,
                b=15
            ),
        )

        fig1.update_traces(
            marker_line_width=0,
            opacity=0.9
        )

        st.plotly_chart(
            fig1,
            use_container_width=True
        )

    else:
        st.info("لا توجد مؤشرات أداء لهذا الاختيار.")


with chart_right:

    st.markdown(
        "<h3 class='section-heading'>🍩 Triage Outcomes</h3>",
        unsafe_allow_html=True
    )

    triage = (
        filtered.groupby(
            "Outcome",
            dropna=False
        )
        .size()
        .reset_index(name="Count")
    )

    triage["Outcome"] = triage["Outcome"].fillna("Unknown")

    fig2 = px.pie(
        triage,
        names="Outcome",
        values="Count",
        hole=0.62,
        template="plotly_dark",
        color="Outcome",
        color_discrete_map={
            "Treated": GREEN,
            "Deceased": RED,
            "Unknown": "#8B9AAF",
        },
        title="Patient Outcomes",
    )

    fig2.update_layout(
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(
            family="Cairo",
            color="#EAF7FC"
        ),
        title_x=0.03,
        margin=dict(
            l=15,
            r=15,
            t=55,
            b=15
        ),
        legend_title_text="Outcome",
    )

    st.plotly_chart(
        fig2,
        use_container_width=True
    )


st.markdown(
    "<div class='neon-line'></div>",
    unsafe_allow_html=True
)


# ============================================================
# 10. Satellite facilities map
# ============================================================
st.markdown(
    "<h3 class='section-heading'>🗺️ Assiut Facilities Map • Satellite View</h3>",
    unsafe_allow_html=True
)

ambulance_source = (
    AMBULANCES_FILE
    if AMBULANCES_FILE.exists()
    else LEGACY_AMBULANCES_FILE
)

hospitals = load_json_list(
    HOSPITALS_FILE,
    "Hospitals"
)

ambulances = load_json_list(
    ambulance_source,
    "Ambulance"
)


if hospitals or ambulances:

    m = folium.Map(
        location=[27.18, 31.18],
        zoom_start=9,
        tiles=(
            "https://server.arcgisonline.com/ArcGIS/rest/services/"
            "World_Imagery/MapServer/tile/{z}/{y}/{x}"
        ),
        attr="Esri World Imagery",
        control_scale=True,
    )

    # Hospital markers
    for hospital in hospitals:

        coords = get_coordinates(hospital)

        if coords:

            name = (
                hospital.get("Name")
                or hospital.get("IDname")
                or "Hospital"
            )

            er_beds = hospital.get("ER_Beds", "N/A")
            icu_beds = hospital.get("ICU_Beds", "N/A")

            popup_html = (
                f"<b>{name}</b><br>"
                f"ER Beds: {er_beds}<br>"
                f"ICU Beds: {icu_beds}"
            )

            folium.Marker(
                location=coords,
                tooltip=name,
                popup=folium.Popup(
                    popup_html,
                    max_width=260
                ),
                icon=folium.Icon(
                    color="red",
                    icon="plus-sign",
                    prefix="glyphicon"
                ),
            ).add_to(m)


    # Ambulance markers
    for ambulance in ambulances:

        coords = get_coordinates(ambulance)

        if coords:

            name = (
                ambulance.get("Name")
                or ambulance.get("IDname")
                or "Ambulance"
            )

            folium.CircleMarker(
                location=coords,
                radius=7,
                color=CYAN,
                weight=2,
                fill=True,
                fill_color=CYAN,
                fill_opacity=0.95,
                tooltip=name,
                popup=name,
            ).add_to(m)


    # Satellite map
    st_folium(
        m,
        key="medevac_satellite_map",
        use_container_width=True,
        height=540,
        returned_objects=[],
    )

    st.caption(
        "🔴 Hospitals  •  🔵 Ambulances  |  "
        "اضغط على العلامة لعرض التفاصيل."
    )

else:

    st.error(
        "لم يتم العثور على بيانات صالحة للمستشفيات "
        "أو سيارات الإسعاف؛ راجع ملفات JSON والإحداثيات."
    )


st.markdown(
    "<div class='neon-line'></div>",
    unsafe_allow_html=True
)


# ============================================================
# 11. System logs and CSV export
# ============================================================
st.markdown(
    "<h3 class='section-heading'>📋 SYSTEM LOGS • Raw Records</h3>",
    unsafe_allow_html=True
)

st.dataframe(
    filtered,
    use_container_width=True,
    height=420,
    hide_index=True,
)


csv_data = filtered.to_csv(
    index=False
).encode("utf-8-sig")


st.download_button(
    label="⬇️ Download Filtered Data (CSV)",
    data=csv_data,
    file_name=f"medevac_{selected_scenario}.csv",
    mime="text/csv",
    type="primary",
)


st.markdown(
    f"""
    <div style="
        text-align:center;
        color:#718096;
        font-size:.82rem;
        margin-top:1.4rem;
    ">
        MedEvac Command Center • Layer 5 •
        {total_victims:,} records displayed
    </div>
    """,
    unsafe_allow_html=True,
)
