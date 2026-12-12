"""Shared UI helpers: page bootstrap, sidebar filters, KPI + chart styling."""
from __future__ import annotations

from datetime import datetime

import pandas as pd
import plotly.express as px
import streamlit as st

from utils import db
from utils.db import TZ, TimeFilter

PALETTE = ["#F5A623", "#2E86DE", "#10AC84", "#EE5A24", "#8E44AD", "#576574"]
TYPE_COLORS = {"Solar": "#F5A623", "Wind": "#2E86DE", "Solar + Wind": "#10AC84"}
STATUS_COLORS = {"Installed": "#10AC84", "Planned": "#A4B0BE"}

_CSS = """
<style>
  .block-container {padding-top: 1.6rem;}
  [data-testid="stMetricValue"] {font-size: 1.7rem;}
  .status-strip {font-size: 0.85rem; opacity: 0.75; margin-bottom: 0.5rem;}
</style>
"""


def bootstrap(title: str, icon: str) -> None:
    """Page config, styling and a schema check. Call first in every page."""
    st.set_page_config(page_title=f"{title} | Saudi Renewable Energy", page_icon=icon, layout="wide")
    st.markdown(_CSS, unsafe_allow_html=True)
    problems = db.check_schema()
    if problems:
        st.title(f"{icon} {title}")
        st.error("The dashboard cannot start because of a database problem:")
        for p in problems:
            st.markdown(f"- {p}")
        st.info(
            "Check that PostgreSQL is running (`docker compose up -d postgres schema-init`) "
            "and that `.env` has the right POSTGRES_* values, then reload."
        )
        if st.button("Retry"):
            st.cache_data.clear()
            st.rerun()
        st.stop()


def refresh_controls() -> int | None:
    """Sidebar auto-refresh controls. Returns the interval in seconds (or None)."""
    st.sidebar.header("Data refresh")
    on = st.sidebar.toggle("Auto-refresh", value=True, key="auto_refresh",
                           help="Re-reads the database periodically so new data appears without reloading.")
    interval = st.sidebar.selectbox("Every", [30, 60, 300], index=1, key="refresh_every",
                                    format_func=lambda s: f"{s} seconds" if s < 60 else f"{s // 60} min",
                                    disabled=not on)
    if st.sidebar.button("Refresh now", width="stretch"):
        st.cache_data.clear()
        st.rerun()
    return interval if on else None


def time_filter_sidebar() -> TimeFilter:
    st.sidebar.header("Filters")
    options = {
        "Last 24 hours": 24,
        "Last 3 days": 72,
        "Last 7 days": 168,
        "All available data": None,
        "Custom date range": "custom",
    }
    choice = st.sidebar.selectbox("Time window", list(options), index=3, key="time_window")
    value = options[choice]
    if value != "custom":
        return TimeFilter(hours=value)

    bounds = db.load_time_bounds()
    if not bounds:
        return TimeFilter()
    lo = min(b[0] for b in bounds.values())
    hi = max(b[1] for b in bounds.values())
    picked = st.sidebar.date_input("Dates (Riyadh time)", value=(lo, hi),
                                   min_value=lo, max_value=hi, key="custom_dates")
    if isinstance(picked, (tuple, list)) and len(picked) == 2:
        return TimeFilter(start=picked[0], end=picked[1])
    st.sidebar.caption("Pick an end date to apply the range.")
    return TimeFilter()


def model_filter(key: str, locs: pd.DataFrame | None = None) -> str:
    """Forecast model selector (weather_data holds one row per model)."""
    ids = tuple(int(i) for i in locs["location_id"]) if locs is not None else None
    models = db.load_forecast_models(ids)
    if not models:
        return db.DEFAULT_MODEL
    labels = {"ecmwf_ifs025": "ECMWF IFS 0.25°", "gfs_seamless": "NCEP GFS",
              "best_match": "Best match (legacy rows)"}
    return st.sidebar.selectbox("Forecast model", models, key=key,
                                format_func=lambda m: labels.get(m, m),
                                help="Open-Meteo forecast model used for weather / wind values.")


def location_filter(default_energy_type: str) -> pd.DataFrame:
    locs = db.load_locations()
    if locs.empty:
        st.warning("No monitoring locations found in the `locations` table.")
        st.stop()
    default = locs.loc[locs["energy_type"] == default_energy_type, "label"].tolist() or locs["label"].tolist()
    chosen = st.sidebar.multiselect(
        "Monitoring locations", locs["label"].tolist(), default=default,
        key=f"loc_{default_energy_type}",
        help=f"Defaults to the {default_energy_type.lower()} site(s). Add more to compare.",
    )
    if not chosen:
        st.warning("Select at least one monitoring location in the sidebar.")
        st.stop()
    return locs[locs["label"].isin(chosen)].reset_index(drop=True)


def run_live(render, interval: int | None, *args, **kwargs) -> None:
    """Run `render` inside a fragment that re-executes every `interval` seconds."""
    st.fragment(run_every=interval)(render)(*args, **kwargs)


def status_strip(extra: str = "") -> None:
    s = db.load_status()
    last = s["last_received"]
    last_txt = (pd.Timestamp(last).tz_convert(TZ).strftime("%Y-%m-%d %H:%M") + " (Riyadh)") if pd.notna(last) else "never"
    parts = [
        f"Last raw data received: **{last_txt}**",
        f"Pending raw records: **{int(s['pending'])}**",
    ]
    if int(s["failed"]):
        parts.append(f"Failed: **{int(s['failed'])}**")
    parts.append(f"Page refreshed: {datetime.now().strftime('%H:%M:%S')}")
    if extra:
        parts.append(extra)
    st.markdown(f"<div class='status-strip'>{' &nbsp;|&nbsp; '.join(parts)}</div>", unsafe_allow_html=True)


def no_data_message(what: str) -> None:
    s = db.load_status()
    st.info(
        f"No {what} in the selected window. "
        f"If the database was just created, the ETL stage may not have processed the raw files yet "
        f"({int(s['pending'])} raw records are pending). Try another time window or location."
    )


def style(fig, height: int = 380, legend: bool = True):
    fig.update_layout(
        height=height,
        margin=dict(l=10, r=10, t=50, b=10),
        legend=dict(orientation="h", yanchor="top", y=-0.18, x=0, title=None),
        showlegend=legend,
        title=dict(font=dict(size=16)),
        hovermode="x unified",
    )
    return fig


def color_map(labels) -> dict:
    return {lab: PALETTE[i % len(PALETTE)] for i, lab in enumerate(sorted(set(labels)))}


def to_local(series: pd.Series) -> pd.Series:
    """UTC timestamps -> naive Riyadh local time (for plotting)."""
    return series.dt.tz_convert(TZ).dt.tz_localize(None)


def attach_labels(df: pd.DataFrame, locs: pd.DataFrame) -> pd.DataFrame:
    return df.merge(locs[["location_id", "label"]], on="location_id", how="left")


def kpi_row(items: list[tuple[str, str, str | None]]) -> None:
    cols = st.columns(len(items))
    for col, (label, value, help_text) in zip(cols, items):
        col.metric(label, value, help=help_text, border=True)


def fmt(value, digits: int = 1, unit: str = "") -> str:
    if value is None or pd.isna(value):
        return "—"
    return f"{value:,.{digits}f}{unit}"


__all__ = ["px"]
