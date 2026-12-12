"""Clean the KAPSARC project records before computing capacities.

The same physical project is usually reported by several sources (Ministry of
Energy, GASTAT, SEC, ...) and sometimes under slightly different spellings.
Summing the raw rows would inflate capacity (e.g. Sakaka 300 MW appears four
times). This module collapses the records to one row per project.
"""
from __future__ import annotations

import pandas as pd

# spelling variants found in the data -> canonical key
ALIASES = {
    "skaka": "sakaka",
    "domat al-jandal": "dumat al-jandal",
    "qurrayat": "qurayyat",
}


def _key(name: str) -> str:
    key = " ".join(str(name).lower().split())
    return ALIASES.get(key, key)


def is_aggregate(name) -> bool:
    """Records without a project name, or that describe a group of projects."""
    if name is None or pd.isna(name) or not str(name).strip():
        return True
    return "projects" in str(name).lower()


def _mode(series: pd.Series):
    values = series.dropna()
    values = values[values.astype(str).str.strip() != ""]
    return values.mode().iloc[0] if not values.empty else None


def _lower_median(series: pd.Series) -> int:
    values = sorted(series.dropna().astype(int))
    return values[(len(values) - 1) // 2]


def dedupe_projects(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (unique_projects, aggregate_records).

    * Aggregate / unnamed records are separated and never summed.
    * Named projects are grouped by (normalised name, energy type, status).
      Capacity = median across sources, year = median report year,
      region = most frequent value.
    """
    if raw.empty:
        return raw.copy(), raw.copy()

    df = raw.copy()
    agg_mask = df["project_name"].map(is_aggregate)
    aggregates = df[agg_mask].copy()
    named = df[~agg_mask].copy()
    if named.empty:
        return named, aggregates

    named["name_key"] = named["project_name"].map(_key)
    named["aliased"] = named["project_name"].map(
        lambda n: " ".join(str(n).lower().split()) in ALIASES
    )

    grouped = (
        named.groupby(["name_key", "energy_type", "project_status"], as_index=False)
        .agg(
            raw_name=("project_name", _mode),
            aliased=("aliased", "any"),
            capacity_mw=("capacity_mw", "median"),
            year=("year", _lower_median),
            region=("region", _mode),
            city=("city", _mode),
            n_sources=("source", "nunique"),
            n_records=("source", "size"),
            sources=("source", lambda s: ", ".join(sorted(set(s)))),
        )
    )
    grouped["project_name"] = grouped.apply(
        lambda r: r["name_key"].title() if r["aliased"] else r["raw_name"], axis=1
    )
    grouped["region"] = grouped["region"].fillna("Unknown")
    grouped = grouped.drop(columns=["raw_name", "aliased", "name_key"])
    return grouped.sort_values("capacity_mw", ascending=False).reset_index(drop=True), aggregates
