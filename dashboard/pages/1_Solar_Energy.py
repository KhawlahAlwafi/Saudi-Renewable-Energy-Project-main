"""Solar energy analysis page."""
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

ui.bootstrap("Solar Energy", "☀️")
st.title("☀️ Solar Energy Analysis")
st.caption("Satellite irradiance, NASA POWER data, weather and dust at the solar site(s)")

interval = ui.refresh_controls()
tf = ui.time_filter_sidebar()
locs = ui.location_filter("Solar")
model = ui.model_filter("solar_model", locs)

COMPONENTS = {
    "Global horizontal (GHI)": "shortwave_radiation_wm2",
    "Direct": "direct_radiation_wm2",
    "Diffuse": "diffuse_radiation_wm2",
    "Direct normal (DNI)": "direct_normal_irradiance_wm2",
    "Global tilted (GTI)": "global_tilted_irradiance_wm2",
}


def render(loc_ids, tf, model):
    locs_all = db.load_locations()
    locs = locs_all[locs_all["location_id"].isin(loc_ids)]
    colors = ui.color_map(locs["label"])
    ui.status_strip()

    sat = db.load_timeseries("satellite", loc_ids, tf)
    nasa = db.load_timeseries("nasa", loc_ids, tf)
    air = db.load_timeseries("air", loc_ids, tf)
    wx = db.load_timeseries("weather", loc_ids, tf, model)

    if sat.empty and nasa.empty:
        ui.no_data_message("solar data")
        return

    # --- satellite prep: use the most common panel configuration only
    daily_energy = pd.DataFrame()
    if not sat.empty:
        cfg = sat.groupby(["tilt_deg", "azimuth_deg", "interval_minutes"]).size().idxmax()
        sat = sat[(sat["tilt_deg"] == cfg[0]) & (sat["azimuth_deg"] == cfg[1]) & (sat["interval_minutes"] == cfg[2])]
        sat = ui.attach_labels(sat, locs)
        sat["local_time"] = ui.to_local(sat["observed_at"])
        interval_min = float(cfg[2])
        sat["gti_kwh"] = sat["global_tilted_irradiance_wm2"] * interval_min / 60 / 1000
        sat["day"] = sat["observed_at"].dt.tz_convert("UTC").dt.date
        daily_energy = sat.groupby(["label", "day"], as_index=False).agg(
            energy=("gti_kwh", "sum"), n=("global_tilted_irradiance_wm2", "count"))
        expected = 1440 / interval_min
        daily_energy["coverage"] = daily_energy["n"] / expected
        daily_energy = daily_energy[daily_energy["coverage"] >= 0.9]

    nasa = ui.attach_labels(nasa, locs) if not nasa.empty else nasa
    air = ui.attach_labels(air, locs) if not air.empty else air
    wx = ui.attach_labels(wx, locs) if not wx.empty else wx

    # --- site capacity from the (deduplicated) projects table
    unique, _ = dedupe_projects(db.load_projects_raw())
    cap_txt, cap_help = "—", "No matching project found in renewable_projects."
    if not unique.empty:
        keys = [l.split()[0].lower() for l in locs["label"]]
        hit = unique[(unique["energy_type"] == "Solar") & (unique["project_status"] == "Installed")
                     & unique["project_name"].str.lower().apply(lambda n: any(n.startswith(k[:4]) for k in keys))]
        if not hit.empty:
            cap_txt = ui.fmt(hit["capacity_mw"].sum(), 0, " MW")
            cap_help = "Installed solar project(s) matching the selected site: " + ", ".join(hit["project_name"])

    day_ghi = sat.loc[sat["shortwave_radiation_wm2"] > 0, "shortwave_radiation_wm2"].mean() if not sat.empty else np.nan
    ui.kpi_row([
        ("Avg daytime GHI", ui.fmt(day_ghi, 0, " W/m²"), "Mean global horizontal irradiance over daylight records (satellite)."),
        ("Peak tilted irradiance", ui.fmt(sat["global_tilted_irradiance_wm2"].max() if not sat.empty else np.nan, 0, " W/m²"),
         "Highest global tilted irradiance (GTI) in the window."),
        ("Daily energy potential", ui.fmt(daily_energy["energy"].mean() if not daily_energy.empty else np.nan, 2, " kWh/m²"),
         "Integrated GTI per day, complete days only (≥90% of records)."),
        ("NASA irradiance", ui.fmt(nasa["allsky_sfc_sw_dwn_kwh_m2_day"].mean() if not nasa.empty else np.nan, 2, " kWh/m²/day"),
         "NASA POWER all-sky surface shortwave downward irradiance: hourly values summed per UTC day (complete days only)."),
        ("Avg dust", ui.fmt(air["dust_ugm3"].mean() if not air.empty else np.nan, 0, " µg/m³"),
         "Airborne dust can reduce panel output through soiling and light scattering."),
        ("Installed capacity", cap_txt, cap_help),
    ])

    # 1) irradiance components over time
    if not sat.empty:
        picked = st.multiselect("Irradiance components", list(COMPONENTS), default=["Global horizontal (GHI)", "Global tilted (GTI)"],
                                key="solar_components")
        if picked:
            long = sat.melt(id_vars=["label", "local_time"], value_vars=[COMPONENTS[p] for p in picked],
                            var_name="component", value_name="wm2")
            inv = {v: k for k, v in COMPONENTS.items()}
            long["component"] = long["component"].map(inv)
            fig = px.line(long, x="local_time", y="wm2", color="component", line_dash="label" if len(locs) > 1 else None,
                          labels={"local_time": "Time (Riyadh)", "wm2": "Irradiance (W/m²)", "component": "Component", "label": "Site"},
                          title="Satellite irradiance over time")
            st.plotly_chart(ui.style(fig, 400), width="stretch")
        else:
            st.info("Pick at least one irradiance component.")

    left, right = st.columns(2)

    # 2) diurnal profile
    if not sat.empty:
        sat["hour"] = sat["local_time"].dt.hour
        prof = sat.groupby(["label", "hour"], as_index=False)["global_tilted_irradiance_wm2"].mean()
        fig = px.area(prof, x="hour", y="global_tilted_irradiance_wm2", color="label", color_discrete_map=colors,
                      labels={"hour": "Hour of day (Riyadh)", "global_tilted_irradiance_wm2": "Mean GTI (W/m²)", "label": "Site"},
                      title="Average daily irradiance profile")
        fig.update_xaxes(dtick=3)
        left.plotly_chart(ui.style(fig, 380), width="stretch")

    # 3) daily energy potential
    if not daily_energy.empty:
        fig = px.bar(daily_energy, x="day", y="energy", color="label", barmode="group", color_discrete_map=colors,
                     labels={"day": "Date (UTC)", "energy": "kWh/m²", "label": "Site"},
                     title="Daily solar energy potential (satellite GTI)")
        fig.update_xaxes(type="category")
        right.plotly_chart(ui.style(fig, 380), width="stretch")
    elif not sat.empty:
        right.info("No complete satellite day in the window yet (a day needs ≥90% of its records).")

    left, right = st.columns(2)

    # 4) NASA daily irradiance + temperature
    if not nasa.empty:
        has_irr = nasa["allsky_sfc_sw_dwn_kwh_m2_day"].notna().any()
        fig = go.Figure()
        if has_irr:
            for lab, g in nasa.groupby("label"):
                fig.add_bar(x=g["observed_at"], y=g["allsky_sfc_sw_dwn_kwh_m2_day"], name=f"{lab} irradiance",
                            marker_color=colors[lab])
        for lab, g in nasa.groupby("label"):
            fig.add_scatter(x=g["observed_at"], y=g["t2m_c"], name=f"{lab} temperature",
                            yaxis="y2" if has_irr else "y", mode="lines+markers", line=dict(dash="dot"))
        title = "NASA POWER: daily irradiance and temperature" if has_irr else "NASA POWER: daily temperature"
        fig.update_layout(title=title, barmode="group",
                          yaxis=dict(title="Irradiance (kWh/m²/day)" if has_irr else "Temperature (°C)"))
        if has_irr:
            fig.update_layout(yaxis2=dict(title="Temperature (°C)", overlaying="y", side="right", showgrid=False))
        left.plotly_chart(ui.style(fig, 380), width="stretch")
        if not has_irr:
            left.warning("NASA POWER has no irradiance values for this window (all returned as the fill value -999). "
                         "NASA publishes solar irradiance with a delay; use the satellite charts meanwhile, "
                         "or collect an earlier date range.")
        elif len(locs) > 1 and nasa.groupby("observed_at")["t2m_c"].nunique().max() == 1:
            left.caption("Both sites fall in the same NASA grid cell, so their values are identical.")

    # 5) dust vs radiation
    if not air.empty and not wx.empty:
        both = air.merge(wx, on=["location_id", "observed_at"], suffixes=("_air", "_wx"))
        both = both[both["shortwave_radiation_wm2"] > 0]
        if len(both) >= 5:
            both["label"] = both["label_air"]
            fig = px.scatter(both, x="dust_ugm3", y="shortwave_radiation_wm2", color="label", color_discrete_map=colors,
                             labels={"dust_ugm3": "Dust (µg/m³)", "shortwave_radiation_wm2": "Shortwave radiation (W/m²)", "label": "Site"},
                             title="Dust vs. solar radiation (daylight hours)")
            right.plotly_chart(ui.style(fig, 380), width="stretch")
            corr = both["dust_ugm3"].corr(both["shortwave_radiation_wm2"])
            right.caption(f"Correlation: {corr:.2f}. Exploratory only: radiation also depends on the time of day, "
                          "so a short window cannot isolate the effect of dust.")
        else:
            right.info("Not enough overlapping daylight records for a dust vs. radiation chart yet.")

    # 6) per-site summary + download
    st.subheader("Site summary")
    rows = []
    for lab in locs["label"]:
        s = sat[sat["label"] == lab] if not sat.empty else sat
        n = nasa[nasa["label"] == lab] if not nasa.empty else nasa
        a = air[air["label"] == lab] if not air.empty else air
        rows.append({
            "Site": lab,
            "Avg daytime GHI (W/m²)": s.loc[s["shortwave_radiation_wm2"] > 0, "shortwave_radiation_wm2"].mean() if len(s) else np.nan,
            "Peak GTI (W/m²)": s["global_tilted_irradiance_wm2"].max() if len(s) else np.nan,
            "NASA irradiance (kWh/m²/day)": n["allsky_sfc_sw_dwn_kwh_m2_day"].mean() if len(n) else np.nan,
            "Avg temperature (°C)": n["t2m_c"].mean() if len(n) else np.nan,
            "Avg dust (µg/m³)": a["dust_ugm3"].mean() if len(a) else np.nan,
            "Avg PM2.5 (µg/m³)": a["pm2_5_ugm3"].mean() if len(a) else np.nan,
        })
    summary = pd.DataFrame(rows).round(2)
    st.dataframe(summary, hide_index=True, width="stretch")
    st.download_button("Download site summary (CSV)", summary.to_csv(index=False).encode("utf-8"),
                       "solar_site_summary.csv", "text/csv")
    st.caption("Sources: Open-Meteo satellite radiation (native 10/15-min), NASA POWER (hourly, aggregated to days; "
               "published with a delay of about a week), Open-Meteo air quality (hourly forecast). "
               "NASA POWER always shows at least the last 7 days.")


ui.run_live(render, interval, tuple(int(i) for i in locs["location_id"]), tf, model)
