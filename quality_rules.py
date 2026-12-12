"""Physical-range, consistency and schema-contract rules for the ETL stage.

Validation is enforced with Pandera schemas at two levels:

  1. Field level (RANGE_SCHEMAS): every numeric value read from an API is
     validated against a Pandera SeriesSchema built from HARD_LIMITS.
     A value that fails is flagged as "rejected" and loaded as NULL.

  2. Table level (TABLE_SCHEMAS): before a raw payload is committed, the
     rows produced for each target table are validated against a Pandera
     DataFrameSchema (column types, value ranges, nullability, allowed
     categories and unique natural keys). Any violation raises
     SchemaContractError, the whole payload is rolled back and the raw_data
     record is marked as 'failed' with the Pandera failure summary.

Soft rules (e.g. irradiance closure error) only produce "warning" flags.
Every flag is written to the data_quality_flags table.
"""

import math
from datetime import datetime, timezone

import pandas as pd
import pandera.pandas as pa
from pandera.errors import SchemaError, SchemaErrors


SOLAR_CONSTANT = 1361.0  # W/m^2

# (min, max) hard limits per logical field. Values outside are rejected.
HARD_LIMITS = {
    "ghi": (0.0, 1500.0),
    "direct": (0.0, 1500.0),
    "diffuse": (0.0, 1000.0),
    "dni": (0.0, 1400.0),
    "gti": (0.0, 1600.0),
    "temperature_c": (-40.0, 65.0),
    "relative_humidity_pct": (0.0, 100.0),
    "wind_ms": (0.0, 75.0),
    "pm_ugm3": (0.0, 20000.0),
}


def _range_schema(kind):
    low, high = HARD_LIMITS[kind]
    return pa.SeriesSchema(
        float,
        checks=pa.Check.in_range(low, high),
        nullable=True,
        coerce=True,
        name=kind,
    )


# Field-level Pandera schemas, one per logical measurement kind.
RANGE_SCHEMAS = {kind: _range_schema(kind) for kind in HARD_LIMITS}


def _num(kind, nullable=True):
    """Pandera column for a measurement validated against HARD_LIMITS."""
    low, high = HARD_LIMITS[kind]
    return pa.Column(float, pa.Check.in_range(low, high),
                     nullable=nullable, coerce=True)


_ID = pa.Column(int, pa.Check.gt(0), coerce=True)
_OPTIONAL_ID = pa.Column(float, pa.Check.gt(0), nullable=True, coerce=True)
_TIME = pa.Column(pd.DatetimeTZDtype("ns", "UTC"), coerce=True)
_INTERVAL = pa.Column(int, pa.Check.isin([10, 15, 30, 60]), coerce=True)


# Table-level Pandera contracts, one per typed target table.
TABLE_SCHEMAS = {
    "weather_data": pa.DataFrameSchema(
        {
            "location_id": _ID,
            "raw_id": _ID,
            "gti_config_id": _OPTIONAL_ID,
            "forecast_model": pa.Column(
                str, pa.Check.str_length(1, 50), coerce=True),
            "observation_time": _TIME,
            "radiation_period_start": _TIME,
            "forecast_issued_at": _TIME,
            "lead_day": pa.Column(int, pa.Check.in_range(-31, 16),
                                  coerce=True),
            "temperature_2m_c": _num("temperature_c"),
            "relative_humidity_2m_pct": _num("relative_humidity_pct"),
            "wind_speed_10m_ms": _num("wind_ms"),
            "wind_speed_80m_ms": _num("wind_ms"),
            "wind_speed_180m_ms": _num("wind_ms"),
            "shortwave_radiation_wm2": _num("ghi"),
            "shortwave_radiation_instant_wm2": _num("ghi"),
            "direct_radiation_wm2": _num("direct"),
            "diffuse_radiation_wm2": _num("diffuse"),
            "direct_normal_irradiance_wm2": _num("dni"),
            "global_tilted_irradiance_wm2": _num("gti"),
        },
        checks=[
            # Backward-averaged radiation: the period must end at the
            # observation time stamp and last exactly one hour.
            pa.Check(
                lambda df: (df["observation_time"]
                            - df["radiation_period_start"])
                == pd.Timedelta(hours=1),
                error="radiation_period_start must be 1 h before "
                      "observation_time",
            ),
        ],
        unique=["location_id", "forecast_model", "observation_time",
                "lead_day"],
        strict=True,
        name="weather_data",
    ),
    "satellite_radiation": pa.DataFrameSchema(
        {
            "location_id": _ID,
            "raw_id": _ID,
            "observation_time": _TIME,
            "avg_period_start": _TIME,
            "shortwave_radiation_wm2": _num("ghi"),
            "direct_radiation_wm2": _num("direct"),
            "diffuse_radiation_wm2": _num("diffuse"),
            "direct_normal_irradiance_wm2": _num("dni"),
            "global_tilted_irradiance_wm2": _num("gti"),
            "shortwave_radiation_instant_wm2": _num("ghi"),
            "tilt_deg": pa.Column(float, pa.Check.in_range(0, 90),
                                  nullable=True, coerce=True),
            "azimuth_deg": pa.Column(float, pa.Check.in_range(-180, 180),
                                     nullable=True, coerce=True),
            "interval_minutes": _INTERVAL,
        },
        checks=[
            pa.Check(
                lambda df: df["avg_period_start"] < df["observation_time"],
                error="avg_period_start must precede observation_time",
            ),
        ],
        unique=["location_id", "observation_time", "tilt_deg",
                "azimuth_deg", "interval_minutes"],
        strict=True,
        name="satellite_radiation",
    ),
    "tilted_irradiance": pa.DataFrameSchema(
        {
            "location_id": _ID,
            "raw_id": _ID,
            "config_id": _ID,
            "observation_time": _TIME,
            "avg_period_start": _TIME,
            "interval_minutes": _INTERVAL,
            "global_tilted_irradiance_wm2": _num("gti"),
            "global_tilted_irradiance_instant_wm2": _num("gti"),
        },
        unique=["location_id", "config_id", "observation_time",
                "interval_minutes"],
        strict=True,
        name="tilted_irradiance",
    ),
    "air_quality": pa.DataFrameSchema(
        {
            "location_id": _ID,
            "raw_id": _ID,
            "observation_time": _TIME,
            "pm10_ugm3": _num("pm_ugm3"),
            "pm2_5_ugm3": _num("pm_ugm3"),
            "dust_ugm3": _num("pm_ugm3"),
        },
        unique=["location_id", "observation_time"],
        strict=True,
        name="air_quality",
    ),
    "nasa_power_hourly": pa.DataFrameSchema(
        {
            "location_id": _ID,
            "raw_id": _ID,
            "observation_time": _TIME,
            "allsky_sfc_sw_dwn_wm2": _num("ghi"),
            "allsky_sfc_sw_dni_wm2": _num("dni"),
            "allsky_sfc_sw_diff_wm2": _num("diffuse"),
            "t2m_c": _num("temperature_c"),
            "ws10m_ms": _num("wind_ms"),
            "ws50m_ms": _num("wind_ms"),
        },
        unique=["location_id", "observation_time"],
        strict=True,
        name="nasa_power_hourly",
    ),
    "renewable_projects": pa.DataFrameSchema(
        {
            "raw_id": _ID,
            "region_id": _OPTIONAL_ID,
            "year": pa.Column(int, pa.Check.in_range(1900, 2100),
                              coerce=True),
            "source": pa.Column(str, pa.Check.str_length(1, 255)),
            "project_name": pa.Column(str, nullable=True),
            "energy_type": pa.Column(
                str, pa.Check.isin(["Solar", "Wind", "Solar + Wind"])),
            "capacity_mw": pa.Column(float, pa.Check.gt(0), coerce=True),
            "project_status": pa.Column(
                str, pa.Check.isin(["Installed", "Planned"])),
            "city": pa.Column(str, nullable=True),
        },
        strict=True,
        name="renewable_projects",
    ),
}


class SchemaContractError(ValueError):
    """Raised when rows violate a Pandera table contract."""


def enforce_table_schema(table, rows):
    """Validate the rows built for one target table with Pandera.

    All failures are collected (lazy validation) and raised together as a
    SchemaContractError, so the caller's transaction is rolled back and no
    invalid row reaches the serving layer. Returns the validated DataFrame.
    """
    if not rows:
        return pd.DataFrame()

    schema = TABLE_SCHEMAS[table]
    frame = pd.DataFrame(rows)

    # Timestamps arrive with the API's local offset; compare them in UTC.
    for column, spec in schema.columns.items():
        if column in frame and isinstance(spec.dtype.type,
                                          pd.DatetimeTZDtype):
            frame[column] = pd.to_datetime(frame[column], utc=True)

    try:
        return schema.validate(frame, lazy=True)
    except SchemaErrors as exc:
        cases = exc.failure_cases
        summary = "; ".join(
            f"{row.column}: {row.check} (value={row.failure_case})"
            for row in cases.head(10).itertuples()
        )
        raise SchemaContractError(
            f"Pandera contract '{table}' failed with {len(cases)} "
            f"violation(s): {summary}"
        ) from exc


class FlagCollector:
    """Collects flags during one raw payload transformation."""

    def __init__(self, raw_id, location_id, target_table):
        self.raw_id = raw_id
        self.location_id = location_id
        self.target_table = target_table
        self.flags = []

    def add(self, observation_time, rule, severity, field, value,
            details, variant=""):
        self.flags.append({
            "raw_id": self.raw_id,
            "location_id": self.location_id,
            "target_table": self.target_table,
            "observation_time": observation_time,
            "variant": variant or "",
            "rule_name": rule,
            "severity": severity,
            "field_name": field or "",
            "observed_value": value,
            "details": details,
        })

    def check_range(self, value, kind, field, observation_time, variant=""):
        """Return the value, or None (and a flag) if it fails the Pandera
        range schema for its measurement kind."""
        if value is None:
            return None

        low, high = HARD_LIMITS[kind]

        try:
            RANGE_SCHEMAS[kind].validate(pd.Series([value], dtype=float))
        except SchemaError:
            self.add(
                observation_time, f"out_of_range_{kind}", "rejected",
                field, value, f"allowed range [{low}, {high}]", variant
            )
            return None

        return value


def solar_elevation_deg(latitude, longitude, when_utc):
    """Approximate solar elevation angle (NOAA general solar position).

    Accuracy of a few tenths of a degree, enough for day/night tests.
    """
    if when_utc.tzinfo is None:
        when_utc = when_utc.replace(tzinfo=timezone.utc)

    when_utc = when_utc.astimezone(timezone.utc)
    day_of_year = when_utc.timetuple().tm_yday
    hour = when_utc.hour + when_utc.minute / 60 + when_utc.second / 3600

    gamma = 2 * math.pi / 365 * (day_of_year - 1 + (hour - 12) / 24)

    eqtime = 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2 * gamma)
        - 0.040849 * math.sin(2 * gamma)
    )

    decl = (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2 * gamma)
        + 0.000907 * math.sin(2 * gamma)
        - 0.002697 * math.cos(3 * gamma)
        + 0.00148 * math.sin(3 * gamma)
    )

    true_solar_minutes = hour * 60 + eqtime + 4 * longitude
    hour_angle = math.radians(true_solar_minutes / 4 - 180)
    lat = math.radians(latitude)

    cos_zenith = (
        math.sin(lat) * math.sin(decl)
        + math.cos(lat) * math.cos(decl) * math.cos(hour_angle)
    )
    cos_zenith = max(-1.0, min(1.0, cos_zenith))

    return 90.0 - math.degrees(math.acos(cos_zenith))


def check_irradiance_consistency(flags, observation_time, ghi, direct,
                                 diffuse, latitude, longitude,
                                 period_start=None, variant=""):
    """Soft rules that compare the irradiance components with each other
    and with solar geometry. Only warnings are produced."""

    # Evaluate the sun at the middle of the averaging period.
    when = observation_time
    if period_start is not None:
        when = period_start + (observation_time - period_start) / 2

    elevation = solar_elevation_deg(latitude, longitude, when)

    if ghi is not None and ghi > 5 and elevation < -2:
        flags.add(
            observation_time, "radiation_at_night", "warning",
            "ghi", ghi, f"solar elevation {elevation:.1f} deg", variant
        )

    if ghi is not None:
        toa_horizontal = SOLAR_CONSTANT * max(
            math.sin(math.radians(elevation)), 0.0
        )
        limit = 1.2 * toa_horizontal + 50
        if ghi > limit:
            flags.add(
                observation_time, "ghi_above_extraterrestrial_limit",
                "warning", "ghi", ghi,
                f"limit {limit:.0f} W/m2 at elevation {elevation:.1f} deg",
                variant
            )

    if ghi is not None and direct is not None and diffuse is not None:
        if ghi > 50:
            closure = direct + diffuse - ghi
            if abs(closure) > max(20.0, 0.08 * ghi):
                flags.add(
                    observation_time, "component_closure_error", "warning",
                    "ghi", ghi,
                    f"direct+diffuse-ghi = {closure:.1f} W/m2", variant
                )

    if ghi is not None and diffuse is not None and diffuse > ghi + 5:
        flags.add(
            observation_time, "diffuse_exceeds_ghi", "warning",
            "diffuse", diffuse, f"ghi={ghi}", variant
        )


def save_flags(cur, flags):
    """Idempotent upsert of the collected flags."""
    for flag in flags.flags:
        cur.execute(
            """
            INSERT INTO data_quality_flags (
                raw_id, location_id, target_table, observation_time,
                variant, rule_name, severity, field_name,
                observed_value, details
            )
            VALUES (
                %(raw_id)s, %(location_id)s, %(target_table)s,
                %(observation_time)s, %(variant)s, %(rule_name)s,
                %(severity)s, %(field_name)s, %(observed_value)s,
                %(details)s
            )
            ON CONFLICT (
                target_table, location_id, observation_time,
                variant, rule_name, field_name
            )
            DO UPDATE SET
                raw_id = EXCLUDED.raw_id,
                severity = EXCLUDED.severity,
                observed_value = EXCLUDED.observed_value,
                details = EXCLUDED.details,
                flagged_at = CURRENT_TIMESTAMP
            """,
            flag,
        )

    return len(flags.flags)


if __name__ == "__main__":
    # Quick sanity check: Sakaka, local solar noon in December (~09:20 UTC).
    noon = datetime(2026, 12, 10, 9, 20, tzinfo=timezone.utc)
    print(f"Elevation at Sakaka noon: "
          f"{solar_elevation_deg(29.9697, 40.2064, noon):.1f} deg")
