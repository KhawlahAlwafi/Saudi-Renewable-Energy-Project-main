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

- **Status:** Pending.
- **Reason:** Suitable independent reference measurements are not currently available.
- **Next Step:** Calculate MBE when reference and corresponding measured or modelled irradiance values are available for the same location and time period.