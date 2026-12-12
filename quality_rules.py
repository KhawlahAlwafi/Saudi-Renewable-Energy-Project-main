"""Physical-range and consistency rules for the ETL stage.

Two severities are produced:
  * rejected - physically impossible value; it is loaded as NULL.
  * warning  - value is kept but looks suspicious (e.g. closure error).
Every result is written to the data_quality_flags table.
"""

import math
from datetime import datetime, timezone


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
        """Return the value, or None (and a flag) if outside hard limits."""
        if value is None:
            return None

        low, high = HARD_LIMITS[kind]

        if value < low or value > high:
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
