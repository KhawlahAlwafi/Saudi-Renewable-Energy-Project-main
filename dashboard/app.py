"""Saudi Renewable Energy Dashboard - Overview page (Stage 4).

Run from the project root:   streamlit run dashboard/app.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd
import plotly.express as px
import streamlit as st

from utils import db, ui
from utils.projects import dedupe_projects

ui.bootstrap("Overview", "🌍")

st.title("🌍 Saudi Renewable Energy Dashboard")
st.caption("Solar and wind resources and projects in Saudi Arabia · data from PostgreSQL (Stages 1-3)")

interval = ui.refresh_controls()

# ---------------------------------------------------------------- filters
st.sidebar.header("Project filters")
raw_projects = db.load_projects_raw()
unique_all, aggregates = dedupe_projects(raw_projects)

if unique_all.empty:
    types, statuses, regions, years = [], [], [], (2020, 2030)
else:
    types = sorted(unique_all["energy_type"].unique())
    statuses = sorted(unique_all["project_status"].unique())
    regions = sorted(unique_all["region"].unique())
    years = (int(unique_all["year"].min()), int(unique_all["year"].max()))

sel_types = st.sidebar.multiselect("Energy type", types, default=types)
sel_status = st.sidebar.multiselect("Project status", statuses, default=statuses)
sel_regions = st.sidebar.multiselect("Region", regions, default=regions)
if years[0] < years[1]:
    sel_years = st.sidebar.slider("Reported year", years[0], years[1], years)
else:
    sel_years = years


def render(types, statuses, regions, years):
    ui.status_strip()
    raw = db.load_projects_raw()
    unique, aggs = dedupe_projects(raw)

    if unique.empty:
        st.info("The `renewable_projects` table is empty. Run the Stage 3 processing first.")
        return

    f = unique[
        unique["energy_type"].isin(types)
        & unique["project_status"].isin(statuses)
        & unique["region"].isin(regions)
        & unique["year"].between(*years)
    ]

    installed = f.loc[f["project_status"] == "Installed", "capacity_mw"].sum()
    planned = f.loc[f["project_status"] == "Planned", "capacity_mw"].sum()
    sites = db.load_locations()
    ui.kpi_row([
        ("Unique projects", f"{len(f):,}", f"{len(raw)} raw records collapsed to unique projects (see data notes below)."),
        ("Installed capacity", ui.fmt(installed, 0, " MW"), "Named projects only, duplicates across sources removed."),
        ("Planned capacity", ui.fmt(planned, 0, " MW"), "Named projects only, duplicates across sources removed."),
        ("Regions covered", f"{f['region'].nunique()}", None),
        ("Monitored sites", f"{len(sites)}", "Locations with weather / radiation / air-quality data."),
    ])

    if f.empty:
        st.warning("No projects match the current filters.")
        return

    left, right = st.columns(2)
    by_type = f.groupby(["energy_type", "project_status"], as_index=False)["capacity_mw"].sum()
    fig = px.bar(by_type, x="energy_type", y="capacity_mw", color="project_status", barmode="group",
                 color_discrete_map=ui.STATUS_COLORS, text_auto=".0f",
                 labels={"energy_type": "Energy type", "capacity_mw": "Capacity (MW)", "project_status": "Status"},
                 title="Capacity by energy type and status")
    left.plotly_chart(ui.style(fig, 380), width="stretch")

    by_year = f.groupby(["year", "energy_type"], as_index=False)["capacity_mw"].sum()
    fig = px.bar(by_year, x="year", y="capacity_mw", color="energy_type", color_discrete_map=ui.TYPE_COLORS,
                 labels={"year": "Reported year", "capacity_mw": "Capacity (MW)", "energy_type": "Energy type"},
                 title="Capacity by reported year")
    fig.update_xaxes(type="category")
    right.plotly_chart(ui.style(fig, 380), width="stretch")

    left, right = st.columns(2)
    by_region = (f.groupby(["region", "energy_type"], as_index=False)["capacity_mw"].sum())
    order = by_region.groupby("region")["capacity_mw"].sum().sort_values().index.tolist()
    fig = px.bar(by_region, y="region", x="capacity_mw", color="energy_type", orientation="h",
                 color_discrete_map=ui.TYPE_COLORS, category_orders={"region": order},
                 labels={"region": "", "capacity_mw": "Capacity (MW)", "energy_type": "Energy type"},
                 title="Capacity by region")
    left.plotly_chart(ui.style(fig, 420), width="stretch")

    top = f.nlargest(10, "capacity_mw").sort_values("capacity_mw")
    fig = px.bar(top, y="project_name", x="capacity_mw", color="project_status", orientation="h",
                 color_discrete_map=ui.STATUS_COLORS,
                 labels={"project_name": "", "capacity_mw": "Capacity (MW)", "project_status": "Status"},
                 title="Top 10 projects by capacity")
    right.plotly_chart(ui.style(fig, 420), width="stretch")

    st.subheader("Monitored sites")
    c1, c2 = st.columns([2, 1])
    c1.map(sites[["latitude", "longitude"]], zoom=7, size=2000)
    c2.dataframe(
        sites[["label", "energy_type", "latitude", "longitude"]].rename(
            columns={"label": "Site", "energy_type": "Type", "latitude": "Lat", "longitude": "Lon"}),
        hide_index=True, width="stretch")

    st.subheader("Project list")
    table = f[["project_name", "energy_type", "project_status", "capacity_mw", "year", "region", "n_sources"]].rename(
        columns={"project_name": "Project", "energy_type": "Type", "project_status": "Status",
                 "capacity_mw": "Capacity (MW)", "year": "Year", "region": "Region", "n_sources": "Sources"})
    st.dataframe(table, hide_index=True, width="stretch")
    st.download_button("Download filtered projects (CSV)", table.to_csv(index=False).encode("utf-8"),
                       "renewable_projects_filtered.csv", "text/csv")

    with st.expander("Data notes - why capacities are not a plain sum"):
        st.markdown(
            f"- The database holds **{len(raw)} raw records**, but many describe the same project "
            f"reported by different sources (e.g. Ministry of Energy, GASTAT, SEC). "
            f"They are collapsed to **{len(unique)} unique projects**; capacity is the median across sources.\n"
            f"- Spelling variants are merged (e.g. *Skaka* = *Sakaka*).\n"
            f"- **{len(aggs)} aggregate / unnamed records** are excluded from totals so they are not double counted:"
        )
        if not aggs.empty:
            st.dataframe(aggs[["year", "source", "project_name", "energy_type", "capacity_mw", "project_status"]],
                         hide_index=True, width="stretch")


ui.run_live(render, interval, sel_types, sel_status, sel_regions, sel_years)
