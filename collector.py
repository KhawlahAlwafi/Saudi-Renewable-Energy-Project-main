
import requests
import json
import os
from datetime import date, timedelta, datetime, timezone
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# Folder for collected data
DATA_FOLDER = "data_sources"
os.makedirs(DATA_FOLDER, exist_ok=True)

# Locations
LOCATIONS = {
    "Sakaka": {
        "latitude": 29.9697,
        "longitude": 40.2064
    },
    "Dumat_Al_Jandal": {
        "latitude": 29.954878,
        "longitude": 39.909946
    }
}

# Forecast models compared for the day-ahead GHI bias (MBE) analysis.
FORECAST_MODELS = ["ecmwf_ifs025", "gfs_seamless"]

# PV panel / tracker configurations for global_tilted_irradiance (GTI).
# Open-Meteo convention: azimuth 0 = South, -90 = East, 90 = West.
# None is sent to the API as "nan":
#   tilt=nan            -> horizontal single-axis tracker (up-down)
#   azimuth=nan         -> vertical single-axis tracker (east-west)
#   tilt=nan, azimuth=nan -> bi-axial (dual-axis) tracker
# Names must match the rows seeded in database/schema.sql (panel_configurations).
FIXED_CONFIG = {"config_name": "fixed_25_south", "tilt": 25, "azimuth": 0}

TRACKER_CONFIGS = [
    {"config_name": "horizontal_single_axis", "tilt": None, "azimuth": 0},
    {"config_name": "vertical_single_axis", "tilt": 25, "azimuth": None},
    {"config_name": "dual_axis", "tilt": None, "azimuth": None},
]

# NASA POWER solar parameters are published with a delay of several days;
# requesting the most recent days returns the fill value -999.
NASA_POWER_LAG_DAYS = 8
NASA_POWER_WINDOW_DAYS = 7

# Configure API retry mechanism
retry_strategy = Retry(
    total=3,
    connect=3,
    read=3,
    backoff_factor=2,
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=["GET"],
    respect_retry_after_header=True
)

session = requests.Session()

adapter = HTTPAdapter(max_retries=retry_strategy)

session.mount("https://", adapter)


def api_angle(value):
    """Open-Meteo expects the literal string 'nan' for tracker axes."""
    return "nan" if value is None else value


def utc_now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# Collect weather forecast data (one request per model)
def collect_weather(location_name, coordinates):
    url = "https://api.open-meteo.com/v1/forecast"

    issued_at = utc_now_iso()
    model_payloads = {}
    errors = {}

    for model in FORECAST_MODELS:
        params = {
            "latitude": coordinates["latitude"],
            "longitude": coordinates["longitude"],
            "hourly": [
                "temperature_2m",
                "relative_humidity_2m",
                "wind_speed_10m",
                "wind_speed_80m",
                "wind_speed_180m",
                "shortwave_radiation",
                "shortwave_radiation_instant",
                "direct_radiation",
                "diffuse_radiation",
                "direct_normal_irradiance",
                "global_tilted_irradiance"
            ],
            "models": model,
            "tilt": FIXED_CONFIG["tilt"],
            "azimuth": FIXED_CONFIG["azimuth"],
            # Without this Open-Meteo returns km/h.
            "wind_speed_unit": "ms",
            "forecast_days": 2,
            "timezone": "Asia/Riyadh"
        }

        try:
            response = session.get(url, params=params, timeout=30)
            response.raise_for_status()
            model_payloads[model] = response.json()
        except requests.exceptions.RequestException as error:
            errors[model] = str(error)
            print(f"{location_name}: forecast model {model} failed: {error}")

    if not model_payloads:
        raise requests.exceptions.RequestException(
            f"All forecast models failed: {errors}"
        )

    return {
        "collector_envelope_version": 2,
        "forecast_issued_at_utc": issued_at,
        "gti_config_name": FIXED_CONFIG["config_name"],
        "model_errors": errors,
        "models": model_payloads
    }


def satellite_request(coordinates, start, end, variables, tilt, azimuth):
    url = "https://satellite-api.open-meteo.com/v1/archive"

    params = {
        "latitude": coordinates["latitude"],
        "longitude": coordinates["longitude"],
        "hourly": variables,
        "models": "satellite_radiation_seamless",
        "tilt": api_angle(tilt),
        "azimuth": api_angle(azimuth),
        "temporal_resolution": "native",
        "timezone": "UTC",
        "start_date": start,
        "end_date": end
    }

    response = session.get(url, params=params, timeout=30)
    response.raise_for_status()
    return response.json()


# Collect satellite radiation data (fixed panel + tracker GTI variants)
def collect_satellite(location_name, coordinates):
    start = (date.today() - timedelta(days=2)).isoformat()
    end = (date.today() - timedelta(days=1)).isoformat()

    fixed = satellite_request(
        coordinates, start, end,
        [
            "shortwave_radiation",
            "direct_radiation",
            "diffuse_radiation",
            "direct_normal_irradiance",
            "global_tilted_irradiance",
            "shortwave_radiation_instant"
        ],
        FIXED_CONFIG["tilt"],
        FIXED_CONFIG["azimuth"]
    )

    gti_configurations = [{
        **FIXED_CONFIG,
        "hourly": {
            "time": fixed["hourly"]["time"],
            "global_tilted_irradiance":
                fixed["hourly"]["global_tilted_irradiance"]
        }
    }]

    for config in TRACKER_CONFIGS:
        try:
            response = satellite_request(
                coordinates, start, end,
                ["global_tilted_irradiance"],
                config["tilt"],
                config["azimuth"]
            )
            gti_configurations.append({
                **config,
                "hourly": response["hourly"]
            })
        except requests.exceptions.RequestException as error:
            print(
                f"{location_name}: GTI config "
                f"{config['config_name']} failed: {error}"
            )

    return {
        "collector_envelope_version": 2,
        "collected_at_utc": utc_now_iso(),
        "start_date": start,
        "end_date": end,
        "fixed_config": FIXED_CONFIG,
        "satellite": fixed,
        "gti_configurations": gti_configurations
    }


# Collect air quality data
def collect_air_quality(location_name, coordinates):
    url = "https://air-quality-api.open-meteo.com/v1/air-quality"

    params = {
        "latitude": coordinates["latitude"],
        "longitude": coordinates["longitude"],
        "hourly": [
            "pm10",
            "pm2_5",
            "dust"
        ],
        "forecast_days": 2,
        "timezone": "Asia/Riyadh"
    }

    response = session.get(url, params=params, timeout=30)
    response.raise_for_status()
    return response.json()


# Collect NASA POWER hourly data (community=RE)
# Same endpoint that pvlib.iotools.get_nasa_power wraps; called directly so the
# untouched JSON response can be stored in raw_data for provenance.
def collect_nasa_power(location_name, coordinates):
    url = "https://power.larc.nasa.gov/api/temporal/hourly/point"

    end_date = date.today() - timedelta(days=NASA_POWER_LAG_DAYS)
    start_date = end_date - timedelta(days=NASA_POWER_WINDOW_DAYS - 1)

    params = {
        "parameters": (
            "ALLSKY_SFC_SW_DWN,ALLSKY_SFC_SW_DNI,ALLSKY_SFC_SW_DIFF,"
            "T2M,WS10M,WS50M"
        ),
        "community": "RE",
        "latitude": coordinates["latitude"],
        "longitude": coordinates["longitude"],
        "start": start_date.strftime("%Y%m%d"),
        "end": end_date.strftime("%Y%m%d"),
        "format": "JSON",
        "time-standard": "UTC"
    }

    response = session.get(url, params=params, timeout=60)
    response.raise_for_status()
    return response.json()


# Save data as timestamped JSON files
def save_data(data, filename):
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    base_name = filename.replace("_collected.json", "")

    new_filename = f"{base_name}_{timestamp}_collected.json"

    file_path = os.path.join(DATA_FOLDER, new_filename)

    with open(file_path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=4, allow_nan=False)

    print(f"Saved: {new_filename}")


def main():
    print("Renewable Energy Data Collector")
    print("Starting data collection...")

    collectors = [
        ("weather", "Weather", collect_weather),
        ("satellite", "Satellite", collect_satellite),
        ("air_quality", "Air Quality", collect_air_quality),
        ("nasa_power", "NASA POWER", collect_nasa_power),
    ]

    for name, coordinates in LOCATIONS.items():
        print(f"\nCollecting data for {name}...")

        for dataset, label, collect in collectors:
            try:
                data = collect(name, coordinates)
                save_data(data, f"{name}_{dataset}_collected.json")
                print(f"{name}: {label} collection successful!")
            except (requests.exceptions.RequestException,
                    KeyError, ValueError) as error:
                print(f"{name}: {label} collection failed: {error}")

    print("\nData collection process completed!")


if __name__ == "__main__":
    main()
