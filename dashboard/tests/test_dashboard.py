"""Tests for the Stage 4 dashboard.

Run from the project root (needs PostgreSQL running with data loaded):
    pip install pytest
    pytest dashboard/tests -v
"""
import sys
import time
from pathlib import Path

import pandas as pd
import pytest

DASHBOARD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DASHBOARD))

from streamlit.testing.v1 import AppTest  # noqa: E402

from utils import db  # noqa: E402
from utils.projects import dedupe_projects  # noqa: E402

PAGES = ["app.py", "pages/1_Solar_Energy.py", "pages/2_Wind_Energy.py", "pages/3_Forecast_Accuracy.py"]


def _db_ready() -> bool:
    try:
        return not db.check_schema.__wrapped__()
    except Exception:
        return False


needs_db = pytest.mark.skipif(not _db_ready(), reason="database not reachable / schema missing")


# ---------------------------------------------------------------- no DB needed
def test_dedupe_removes_duplicate_source_records():
    raw = pd.DataFrame([
        dict(year=2021, source="GASTAT", project_name="Skaka", energy_type="Solar", capacity_mw=300.0,
             project_status="Installed", region="Al-Jawf Province", city="Skaka"),
        dict(year=2021, source="Ministry of Energy", project_name="Skaka", energy_type="Solar", capacity_mw=300.0,
             project_status="Installed", region="Al-Jawf Province", city="Skaka"),
        dict(year=2022, source="Vision2030", project_name="Skaka", energy_type="Solar", capacity_mw=300.0,
             project_status="Installed", region="Al-Jawf Province", city="Al Jouf"),
        dict(year=2024, source="GASTAT", project_name="Layla", energy_type="Solar", capacity_mw=91.0,
             project_status="Planned", region="Riyadh Province", city="Layla"),
        dict(year=2024, source="SEC", project_name="Layla", energy_type="Solar", capacity_mw=80.0,
             project_status="Planned", region="Riyadh Province", city="Layla"),
        dict(year=2024, source="Ministry of Energy", project_name="Layla", energy_type="Solar", capacity_mw=80.0,
             project_status="Planned", region="Riyadh Province", city="Layla"),
        dict(year=2020, source="WERA", project_name=None, energy_type="Solar + Wind", capacity_mw=340.0,
             project_status="Installed", region=None, city=None),
        dict(year=2021, source="Vision2030", project_name="17 renewable energy projects are under development",
             energy_type="Solar + Wind", capacity_mw=13760.0, project_status="Planned", region=None, city=None),
    ])
    unique, aggregates = dedupe_projects(raw)
    assert len(unique) == 2
    assert len(aggregates) == 2
    sakaka = unique[unique["project_name"] == "Sakaka"].iloc[0]
    assert sakaka["capacity_mw"] == 300.0 and sakaka["n_sources"] == 3
    layla = unique[unique["project_name"] == "Layla"].iloc[0]
    assert layla["capacity_mw"] == 80.0          # median, not the 91 outlier
    assert unique["capacity_mw"].sum() == 380.0  # not 300*3 + 251


# ---------------------------------------------------------------- need the DB
@needs_db
@pytest.mark.parametrize("page", PAGES)
def test_page_renders_without_errors(page):
    at = AppTest.from_file(str(DASHBOARD / page), default_timeout=60).run()
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]
    if page != "pages/3_Forecast_Accuracy.py":   # its KPIs need matched forecast/satellite hours
        assert len(at.metric) >= 5


@needs_db
def test_installed_capacity_matches_known_projects():
    """Sakaka (300 MW) + Dumat Al-Jandal (400 MW) are the installed named projects."""
    at = AppTest.from_file(str(DASHBOARD / "app.py"), default_timeout=60).run()
    installed = next(m for m in at.metric if m.label == "Installed capacity")
    assert installed.value == "700 MW"


@needs_db
def test_filters_change_results():
    at = AppTest.from_file(str(DASHBOARD / "app.py"), default_timeout=60).run()
    before = next(m for m in at.metric if m.label == "Unique projects").value
    type_filter = next(w for w in at.sidebar.multiselect if w.label == "Energy type")
    type_filter.set_value(["Wind"]).run()
    after = next(m for m in at.metric if m.label == "Unique projects").value
    assert int(after) < int(before)


@needs_db
def test_new_data_appears_after_cache_expires():
    """Insert a new weather row and check the Wind page picks it up (task 8)."""
    page = str(DASHBOARD / "pages/2_Wind_Energy.py")
    at = AppTest.from_file(page, default_timeout=60).run()
    old_max = float(next(m for m in at.metric if m.label == "Max wind speed (10 m)").value.split()[0])

    loc = db.load_locations()
    wind_id = int(loc.loc[loc["energy_type"] == "Wind", "location_id"].iloc[0])
    model = db.load_forecast_models((wind_id,))[0]   # the page's default model
    conn = db.get_connection()
    new_speed = round(old_max + 15.0, 1)
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT raw_id, MAX(observation_time) FROM weather_data "
                        "WHERE location_id=%s AND forecast_model=%s GROUP BY raw_id "
                        "ORDER BY 2 DESC LIMIT 1", (wind_id, model))
            raw_id, last_obs = cur.fetchone()
            cur.execute(
                """INSERT INTO weather_data (location_id, raw_id, forecast_model, observation_time,
                       radiation_period_start, forecast_issued_at, lead_day, temperature_2m_c,
                       relative_humidity_2m_pct, wind_speed_10m_ms, shortwave_radiation_wm2)
                   VALUES (%s, %s, %s, %s + interval '1 hour', %s, now(), 0, 20, 30, %s, 0)""",
                (wind_id, raw_id, model, last_obs, last_obs, new_speed))

        time.sleep(db.CACHE_TTL + 2)          # let the cache entry expire
        at.run()
        new_max = float(next(m for m in at.metric if m.label == "Max wind speed (10 m)").value.split()[0])
        assert new_max == new_speed and new_max > old_max
    finally:
        with conn, conn.cursor() as cur:
            cur.execute("DELETE FROM weather_data WHERE location_id=%s AND wind_speed_10m_ms=%s",
                        (wind_id, new_speed))
        conn.close()
