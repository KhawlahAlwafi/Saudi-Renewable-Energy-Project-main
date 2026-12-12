"""Wind energy analysis page."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from utils import db, ui
from utils.projects import dedupe_projects

AIR_DENSITY = 1.225      # kg/m³, standard sea-level air
CUT_IN_MS = 3.0          # typical turbine cut-in speed (m/s)

ui.bootstrap("Wind Energy", "💨")
st.title("💨 Wind Energy Analysis")
st.caption("Wind speed, power density and weather conditions at the wind site(s)")

interval = ui.refresh_controls()
tf = ui.time_filter_sidebar()
locs = ui.location_filter("Wind")
model = ui.model_filter("wind_model", locs)
HEIGHTS = {"10 m": 10, "80 m (hub height)": 80, "180 m": 180}
height = HEIGHTS[st.sidebar.selectbox("Wind height", list(HEIGHTS), key="wind_height",
                                      help="Open-Meteo forecast wind speed at 10, 80 or 180 m above ground.")]


def render(loc_ids, tf, model, height):
    locs_all = db.load_locations()
    locs = locs_all[locs_all["location_id"].isin(loc_ids)]
    colors = ui.color_map(locs["label"])
    ui.status_strip()

    wx = db.load_timeseries("weather", loc_ids, tf, model)
    nasa = db.load_timeseries("nasa", loc_ids, tf)

    if wx.empty and nasa.empty:
        ui.no_data_message("wind data")
        return

    if not wx.empty:
        wx = ui.attach_labels(wx, locs)
        wx["local_time"] = ui.to_local(wx["observed_at"])
        wx["ws"] = wx[f"wind_speed_{height}m_ms"]
        wx["power_density"] = 0.5 * AIR_DENSITY * wx["ws"] ** 3
    if not nasa.empty:
        nasa = ui.attach_labels(nasa, locs)

    unique, _ = dedupe_projects(db.load_projects_raw())
    cap_txt, cap_help = "—", "No matching project found in renewable_projects."
    if not unique.empty:
        keys = [l.split()[0].lower() for l in locs["label"]]
        hit = unique[(unique["energy_type"] == "Wind") & (unique["project_status"] == "Installed")
                     & unique["project_name"].str.lower().apply(lambda n: any(n.startswith(k[:4]) for k in keys))]
        if not hit.empty:
            cap_txt = ui.fmt(hit["capacity_mw"].sum(), 0, " MW")
            cap_help = "Installed wind project(s) matching the selected site: " + ", ".join(hit["project_name"])

    ws = wx["ws"] if not wx.empty else pd.Series(dtype=float)
    ui.kpi_row([
        (f"Avg wind speed ({height} m)", ui.fmt(ws.mean(), 1, " m/s"),
         f"Mean of hourly Open-Meteo wind speed at {height} m height."),
        (f"Max wind speed ({height} m)", ui.fmt(ws.max(), 1, " m/s"), None),
        ("Hours above cut-in", ui.fmt((ws >= CUT_IN_MS).mean() * 100 if len(ws) else np.nan, 0, "%"),
         f"Share of hours with wind ≥ {CUT_IN_MS:.0f} m/s, a typical turbine cut-in speed. "
         "Pick 80 m in the sidebar for a typical turbine hub height."),
        ("Est. power density", ui.fmt(wx["power_density"].mean() if not wx.empty else np.nan, 0, " W/m²"),
         f"0.5 · ρ · v³ with ρ = {AIR_DENSITY} kg/m³ at {height} m. A rough indicator, not turbine output."),
        ("NASA wind (50 m)", ui.fmt(nasa["ws50m_ms"].mean() if not nasa.empty else np.nan, 1, " m/s"),
         "NASA POWER mean wind speed at 50 m (hourly values averaged per day)."),
        ("Installed capacity", cap_txt, cap_help),
    ])

    # 1) wind speed over time
    if not wx.empty:
        fig = px.line(wx, x="local_time", y="ws", color="label", color_discrete_map=colors,
                      labels={"local_time": "Time (Riyadh)", "ws": "Wind speed (m/s)", "label": "Site"},
                      title=f"Hourly wind speed at {height} m")
        fig.add_hline(y=CUT_IN_MS, line_dash="dot", annotation_text="typical cut-in (3 m/s)", annotation_position="top left")
        st.plotly_chart(ui.style(fig, 400), width="stretch")

    left, right = st.columns(2)

    # 2) distribution
    if not wx.empty:
        fig = px.histogram(wx, x="ws", color="label", color_discrete_map=colors, nbins=20,
                           barmode="overlay", opacity=0.75,
                           labels={"ws": "Wind speed (m/s)", "label": "Site"},
                           title="Wind speed distribution")
        fig.update_layout(yaxis_title="Hours")
        fig.update_traces(hovertemplate=None)
        left.plotly_chart(ui.style(fig, 380), width="stretch")

        # 3) diurnal profile
        wx["hour"] = wx["local_time"].dt.hour
        prof = wx.groupby(["label", "hour"], as_index=False)["ws"].mean()
        fig = px.line(prof, x="hour", y="ws", color="label", color_discrete_map=colors, markers=True,
                      labels={"hour": "Hour of day (Riyadh)", "ws": "Mean wind speed (m/s)", "label": "Site"},
                      title="Average wind speed by hour of day")
        fig.update_xaxes(dtick=3)
        right.plotly_chart(ui.style(fig, 380), width="stretch")

    left, right = st.columns(2)

    # 4) power density over time
    if not wx.empty:
        fig = px.area(wx, x="local_time", y="power_density", color="label", color_discrete_map=colors,
                      labels={"local_time": "Time (Riyadh)", "power_density": "W/m²", "label": "Site"},
                      title=f"Estimated wind power density ({height} m)")
        left.plotly_chart(ui.style(fig, 380), width="stretch")

    # 5) NASA daily wind + temperature
    if not nasa.empty:
        fig = go.Figure()
        for lab, g in nasa.groupby("label"):
            fig.add_bar(x=g["observed_at"], y=g["ws50m_ms"], name=f"{lab} wind (50 m)", marker_color=colors[lab])
        for lab, g in nasa.groupby("label"):
            fig.add_scatter(x=g["observed_at"], y=g["t2m_c"], name=f"{lab} temperature", yaxis="y2",
                            mode="lines+markers", line=dict(dash="dot"))
        fig.update_layout(title="NASA POWER: daily wind and temperature", barmode="group",
                          yaxis=dict(title="Wind speed (m/s)"),
                          yaxis2=dict(title="Temperature (°C)", overlaying="y", side="right", showgrid=False))
        right.plotly_chart(ui.style(fig, 380), width="stretch")

    # 6) site summary + download
    st.subheader("Site summary")
    rows = []
    for lab in locs["label"]:
        w = wx[wx["label"] == lab] if not wx.empty else wx
        n = nasa[nasa["label"] == lab] if not nasa.empty else nasa
        rows.append({
            "Site": lab,
            f"Avg wind {height} m (m/s)": w["ws"].mean() if len(w) else np.nan,
            f"Max wind {height} m (m/s)": w["ws"].max() if len(w) else np.nan,
            "Hours ≥ 3 m/s (%)": (w["ws"] >= CUT_IN_MS).mean() * 100 if len(w) else np.nan,
            "Avg power density (W/m²)": w["power_density"].mean() if len(w) else np.nan,
            "NASA wind 50 m (m/s)": n["ws50m_ms"].mean() if len(n) else np.nan,
            "Avg temperature (°C)": w["temperature_2m_c"].mean() if len(w) else np.nan,
            "Avg humidity (%)": w["relative_humidity_2m_pct"].mean() if len(w) else np.nan,
        })
    summary = pd.DataFrame(rows).round(2)
    st.dataframe(summary, hide_index=True, width="stretch")
    st.download_button("Download site summary (CSV)", summary.to_csv(index=False).encode("utf-8"),
                       "wind_site_summary.csv", "text/csv")
    st.caption(f"Sources: Open-Meteo weather forecast (hourly, {height} m, model {model}) and "
               "NASA POWER (hourly reanalysis averaged per day, 50 m). "
               "The dataset has no wind direction, so a wind rose is not available.")


ui.run_live(render, interval, tuple(int(i) for i in locs["location_id"]), tf, model, height)
