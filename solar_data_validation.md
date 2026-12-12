# Solar Data Validation

## 1. Data Source

- Source: Open-Meteo Satellite API
- Locations: Sakaka and Dumat Al-Jandal

## 2. Solar Parameters

- Tilt: 25°
- Azimuth: 0°
- Global Tilted Irradiance: `global_tilted_irradiance`
- Unit: W/m²

## 3. Validation Results

The latest collected satellite JSON files for both locations were inspected.

| Validation Check | Sakaka | Dumat Al-Jandal |
|---|---:|---:|
| Field exists | Yes | Yes |
| Total values | 144 | 144 |
| Missing values | 0 | 0 |
| Invalid values | 0 | 0 |
| Tilt setting | 25° | 25° |
| Azimuth setting | 0° | 0° |

### Inspected Files

- `Sakaka_satellite_20261127_234439_collected.json`
- `Dumat_Al_Jandal_satellite_20261127_234445_collected.json`

The `global_tilted_irradiance` field exists in both files. All 144 inspected values for each location are present and valid.

Tilt and azimuth settings are defined in `collector.py`.

## 4. Data Validation Notes

- Both locations passed the missing-value check for `global_tilted_irradiance`.
- No invalid numeric values were detected in the inspected files.
- The inspected JSON files do not contain separate Tilt and Azimuth fields; these settings are defined in the collection parameters.

## 5. Mean Bias Error (MBE)

- **Status:** Implemented in `database/analytics_views.sql`.
- **Reference:** Open-Meteo satellite GHI (`satellite_radiation.shortwave_radiation_wm2`).
- **Forecast:** Open-Meteo GHI from ECMWF IFS 0.25° and GFS (`weather_data.shortwave_radiation_wm2`), split by `lead_day` (1 = day-ahead).
- **Matched windows:** the forecast value at hour H is the mean over (H-1h, H]. The satellite samples labelled in (H-1h, H] cover exactly the same window and are averaged in `v_satellite_ghi_hourly`. Only complete windows (6 samples at 10 min, 4 at 15 min) are used.
- **Daytime only:** an hour counts as daytime when the solar elevation at the middle of the window is above 0° (`solar_elevation_deg()` SQL function). Night-time zeros would otherwise pull the MBE towards zero.
- **Output:** `SELECT * FROM v_ghi_mbe;` returns `mbe_daytime_wm2`, `rel_mbe_daytime_pct`, `rmse_daytime_wm2`, and the diluted `mbe_all_hours_wm2` for comparison.
- **Correction:** `v_ghi_day_ahead_bias_corrected` subtracts the trailing 7-day daytime MBE that was known before each forecast was issued (no look-ahead).

Test with synthetic forecasts built from the Sakaka satellite day (ECMWF +10 %, GFS -5 % bias): the daytime MBE was +35.5 W/m² (+10.0 %) and -17.7 W/m² (-5.0 %). Over all hours it was only +17.8 and -8.9 W/m², which shows the night-time dilution the matched daytime window removes.
