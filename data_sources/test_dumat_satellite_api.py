
import requests
import json

url = "https://satellite-api.open-meteo.com/v1/archive"

params = {
    "latitude": 29.954878,
    "longitude": 39.909946,
    "start_date": "2026-11-25",
    "end_date": "2026-11-25",
    "hourly": [
        "shortwave_radiation",
        "direct_radiation",
        "diffuse_radiation",
        "direct_normal_irradiance",
        "global_tilted_irradiance",
        "shortwave_radiation_instant"
    ],
    "models": "satellite_radiation_seamless",
    "temporal_resolution": "native",
    "tilt": 25,
    "azimuth": 0,
    "timezone": "UTC"
}

response = requests.get(url, params=params, timeout=60)

print("Status Code:", response.status_code)

response.raise_for_status()

data = response.json()

with open("data_sources/Dumat_Al_Jandal_satellite.json", "w", encoding="utf-8") as file:
    json.dump(data, file, indent=4)

print("Satellite Data Saved Successfully!")
print("Total Readings:", len(data["hourly"]["time"]))
print("Available Variables:", list(data["hourly"].keys()))
