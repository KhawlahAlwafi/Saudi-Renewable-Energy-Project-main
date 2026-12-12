"""Day-ahead GHI forecast accuracy and PV tracker comparison."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from utils import db, ui

ui.bootstrap("Forecast Accuracy", "🎯")
st.title("🎯 Forecast Accuracy & Tracker Comparison")
st.caption("Day-ahead GHI forecasts vs satellite on matched daytime windows, and GTI for fixed vs tracking panels")

interval = ui.refresh_controls()
tf = ui.time_filter_sidebar()
locs = ui.location_filter("Solar")

st.sidebar.header("Forecast filters")
all_models = db.load_forecast_models(tuple(int(i) for i in locs["location_id"]))
models = st.sidebar.multiselect("Forecast models", all_models,
                                default=[m for m in all_models if m != "best_match"] or all_models,
                                key="acc_models")
LEADS = {"Day-ahead (lead day 1)": 1, "Same day (lead day 0)": 0}
lead_day = LEADS[st.sidebar.selectbox("Forecast horizon", list(LEADS), key="acc_lead")]
daytime_only = st.sidebar.toggle("Daytime hours only", value=True, key="acc_daytime",
                                 help="Night hours (sun below the horizon) have GHI = 0 in both sources "
                                      "and would dilute the mean bias error.")


def _mbe_table(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (site, model), g in df.groupby(["location_name", "forecast_model"]):
        day = g[g["is_daytime"]]
        rows.append({
            "Site": site.replace("_", " "),
            "Model": model,
            "Daytime hours": len(day),
            "MBE daytime (W/m²)": day["error_wm2"].mean() if len(day) else np.nan,
            "Relative MBE daytime (%)": (100 * day["error_wm2"].mean() / day["sat_ghi_wm2"].mean()
                                         if len(day) and day["sat_ghi_wm2"].mean() else np.nan),
            "RMSE daytime (W/m²)": float(np.sqrt((day["error_wm2"] ** 2).mean())) if len(day) else np.nan,
            "All hours": len(g),
            "MBE all hours (W/m²)": g["error_wm2"].mean(),
        })
    return pd.DataFrame(rows).round(2)


def render(loc_ids, tf, models, lead_day, daytime_only):
    ui.status_strip()

    # ---------------------------------------------------------------- forecast accuracy
    st.subheader("GHI forecast vs satellite")
    if not models:
        st.info("Pick at least one forecast model in the sidebar.")
    else:
        matched = db.load_matched_ghi(loc_ids, tuple(models), lead_day)
        if not tf.is_custom and tf.hours is not None and not matched.empty:
            matched = matched[matched["hour_end"] >= matched["hour_end"].max() - pd.Timedelta(hours=tf.hours)]
        elif tf.is_custom and not matched.empty:
            local_day = matched["hour_end"].dt.tz_convert(db.TZ).dt.date
            matched = matched[(local_day >= tf.start) & (local_day <= tf.end)]

        if matched.empty:
            st.info(
                "No matched forecast / satellite hours yet. The satellite archive lags by about a day, "
                "so a day-ahead forecast can be scored once the satellite data for that day has been "
                "collected (usually 2–3 days after the forecast was issued)."
            )
        else:
            table = _mbe_table(matched)
            day = matched[matched["is_daytime"]]
            ui.kpi_row([
                ("Matched hours", f"{len(matched):,}", "Hours where both forecast and a complete satellite window exist."),
                ("Daytime hours", f"{len(day):,}", "Sun above the horizon at the middle of the hour."),
                ("MBE daytime", ui.fmt(day["error_wm2"].mean() if len(day) else np.nan, 1, " W/m²"),
                 "Mean (forecast − satellite) over daytime hours, all selected models."),
                ("MBE all hours", ui.fmt(matched["error_wm2"].mean(), 1, " W/m²"),
                 "Same, including night zeros: shows how night hours dilute the error."),
                ("RMSE daytime", ui.fmt(float(np.sqrt((day["error_wm2"] ** 2).mean())) if len(day) else np.nan,
                                        1, " W/m²"), None),
            ])

            plot = matched[matched["is_daytime"]] if daytime_only else matched
            plot = plot.assign(local_time=ui.to_local(plot["hour_end"]),
                               site=plot["location_name"].str.replace("_", " "))
            left, right = st.columns(2)

            long = pd.concat([
                plot.assign(series="Satellite", value=plot["sat_ghi_wm2"])
                    .drop_duplicates(["location_id", "hour_end"]),
                plot.assign(series=plot["forecast_model"], value=plot["forecast_ghi_wm2"]),
            ])
            fig = px.line(long.sort_values("local_time"), x="local_time", y="value", color="series",
                          line_dash="site" if plot["site"].nunique() > 1 else None, markers=daytime_only,
                          labels={"local_time": "Hour ending (Riyadh)", "value": "GHI (W/m²)", "series": ""},
                          title="Hourly GHI: forecast vs satellite (matched windows)")
            left.plotly_chart(ui.style(fig, 400), width="stretch")

            lim = float(max(plot["sat_ghi_wm2"].max(), plot["forecast_ghi_wm2"].max(), 1))
            fig = px.scatter(plot, x="sat_ghi_wm2", y="forecast_ghi_wm2", color="forecast_model",
                             labels={"sat_ghi_wm2": "Satellite GHI (W/m²)", "forecast_ghi_wm2": "Forecast GHI (W/m²)",
                                     "forecast_model": "Model"},
                             title="Forecast vs satellite (1:1 line = perfect)")
            fig.add_shape(type="line", x0=0, y0=0, x1=lim, y1=lim, line=dict(dash="dot", color="grey"))
            fig.update_layout(hovermode="closest")
            right.plotly_chart(ui.style(fig, 400), width="stretch")

            st.markdown("**Mean bias error per site and model**")
            st.dataframe(table, hide_index=True, width="stretch")
            st.download_button("Download MBE table (CSV)", table.to_csv(index=False).encode("utf-8"),
                               "ghi_mbe.csv", "text/csv")
            st.caption(
                "Forecast `shortwave_radiation` at hour H is the mean over (H−1h, H]; satellite samples labelled "
                "inside that window are averaged to match it. Only complete windows are used. Positive MBE = the "
                "forecast over-predicts (e.g. it misses dust attenuation)."
            )

    # ---------------------------------------------------------------- tracker comparison
    st.subheader("Fixed panel vs trackers (satellite GTI)")
    tilted = db.load_timeseries("tilted", loc_ids, tf)
    if tilted.empty:
        ui.no_data_message("tilted-irradiance data")
        return

    configs = db.load_panel_configs()
    locs_all = db.load_locations()
    tilted = tilted.merge(configs[["config_id", "label", "tracking_mode"]], on="config_id")
    tilted = tilted.merge(locs_all[["location_id", "label"]].rename(columns={"label": "site"}), on="location_id")
    tilted["local_time"] = ui.to_local(tilted["observed_at"])
    tilted["kwh"] = tilted["global_tilted_irradiance_wm2"] * tilted["interval_minutes"] / 60 / 1000
    tilted["day"] = tilted["local_time"].dt.date

    left, right = st.columns(2)
    fig = px.line(tilted, x="local_time", y="global_tilted_irradiance_wm2", color="label",
                  line_dash="site" if tilted["site"].nunique() > 1 else None,
                  labels={"local_time": "Time (Riyadh)", "global_tilted_irradiance_wm2": "GTI (W/m²)", "label": "Panel"},
                  title="Global tilted irradiance by panel configuration")
    left.plotly_chart(ui.style(fig, 400), width="stretch")

    daily = tilted.groupby(["site", "label", "day"], as_index=False)["kwh"].sum()
    mean_daily = daily.groupby(["site", "label"], as_index=False)["kwh"].mean()
    fixed = mean_daily[mean_daily["label"].str.startswith("Fixed")].set_index("site")["kwh"]
    mean_daily["gain_pct"] = mean_daily.apply(
        lambda r: 100 * (r["kwh"] / fixed.get(r["site"], np.nan) - 1), axis=1)
    fig = px.bar(mean_daily, x="label", y="kwh", color="site", barmode="group", text_auto=".2f",
                 labels={"label": "Panel", "kwh": "Mean daily energy (kWh/m²)", "site": "Site"},
                 title="Mean daily irradiation per configuration")
    right.plotly_chart(ui.style(fig, 400), width="stretch")

    table = mean_daily.rename(columns={"site": "Site", "label": "Panel", "kwh": "kWh/m²/day",
                                       "gain_pct": "Gain vs fixed (%)"}).round(2)
    st.dataframe(table, hide_index=True, width="stretch")
    st.caption("Configurations come from `panel_configurations`: tilt = nan → horizontal single-axis tracker, "
               "azimuth = nan → vertical single-axis tracker, both nan → dual-axis tracker (Open-Meteo convention). "
               "Days are summed from the native satellite interval, so partial days lower the mean.")


ui.run_live(render, interval, tuple(int(i) for i in locs["location_id"]), tf,
            tuple(models), lead_day, daytime_only)
