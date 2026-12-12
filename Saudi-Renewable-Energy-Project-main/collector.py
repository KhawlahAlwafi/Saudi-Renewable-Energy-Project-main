
import requests
import json
import os
from datetime import date, timedelta, datetime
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


# Collect weather data
def collect_weather(location_name, coordinates):
    url = "https://api.open-meteo.com/v1/forecast"

    params = {
        "latitude": coordinates["latitude"],
        "longitude": coordinates["longitude"],
        "hourly": [
            "temperature_2m",
            "relative_humidity_2m",
            "wind_speed_10m",
            "shortwave_radiation"
        ],
        "forecast_days": 2,
        "timezone": "Asia/Riyadh"
    }

    response = session.get(url, params=params, timeout=30)
    response.raise_for_status()
    return response.json()


# Collect satellite radiation data
def collect_satellite(location_name, coordinates):
    url = "https://satellite-api.open-meteo.com/v1/archive"

    params = {
        "latitude": coordinates["latitude"],
        "longitude": coordinates["longitude"],
        "hourly": [
            "shortwave_radiation",
            "direct_radiation",
            "diffuse_radiation",
            "direct_normal_irradiance",
            "global_tilted_irradiance",
            "shortwave_radiation_instant"
        ],
        "models": "satellite_radiation_seamless",
        "tilt": 25,
        "azimuth": 0,
        "temporal_resolution": "native",
        "timezone": "UTC",
        "start_date": (date.today() - timedelta(days=2)).isoformat(),
"end_date": (date.today() - timedelta(days=2)).isoformat()
    }

    response = session.get(url, params=params, timeout=30)
    response.raise_for_status()
    return response.json()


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


# Collect NASA POWER data
def collect_nasa_power(location_name, coordinates):
    url = "https://power.larc.nasa.gov/api/temporal/daily/point"

    end_date = date.today() - timedelta(days=2)
    start_date = end_date - timedelta(days=6)

    params = {
        "parameters": "ALLSKY_SFC_SW_DWN,T2M,WS2M",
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
        json.dump(data, file, ensure_ascii=False, indent=4)

    print(f"Saved: {new_filename}")


# Main program
print("Renewable Energy Data Collector")
print("Starting data collection...")


for name, coordinates in LOCATIONS.items():
    print(f"\nCollecting data for {name}...")

    # Weather
    try:
        weather_data = collect_weather(name, coordinates)
        save_data(weather_data, f"{name}_weather_collected.json")
        print(f"{name}: Weather collection successful!")
    except requests.exceptions.RequestException as error:
        print(f"{name}: Weather collection failed: {error}")

    # Satellite Radiation
    try:
        satellite_data = collect_satellite(name, coordinates)
        save_data(satellite_data, f"{name}_satellite_collected.json")
        print(f"{name}: Satellite collection successful!")
    except requests.exceptions.RequestException as error:
        print(f"{name}: Satellite collection failed: {error}")

    # Air Quality
    try:
        air_quality_data = collect_air_quality(name, coordinates)
        save_data(air_quality_data, f"{name}_air_quality_collected.json")
        print(f"{name}: Air Quality collection successful!")
    except requests.exceptions.RequestException as error:
        print(f"{name}: Air Quality collection failed: {error}")

    # NASA POWER
    try:
        nasa_data = collect_nasa_power(name, coordinates)
        save_data(nasa_data, f"{name}_nasa_power_collected.json")
        print(f"{name}: NASA POWER collection successful!")
    except requests.exceptions.RequestException as error:
        print(f"{name}: NASA POWER collection failed: {error}")


print("\nData collection process completed!")
