
import requests
import json

url = "https://air-quality-api.open-meteo.com/v1/air-quality"

locations = {
    "Sakaka": {
        "latitude": 29.749851,
        "longitude": 40.119686
    },
    "Dumat_Al_Jandal": {
        "latitude": 29.954878,
        "longitude": 39.909946
    }
}

for city, coordinates in locations.items():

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

    response = requests.get(url, params=params, timeout=60)

    print("\nLocation:", city)
    print("Status Code:", response.status_code)

    response.raise_for_status()

    data = response.json()

    filename = f"data_sources/{city}_air_quality.json"

    with open(filename, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4)

    print("Air Quality Data Saved Successfully!")
    print("Available Variables:", list(data["hourly"].keys()))
    print("Total Readings:", len(data["hourly"]["time"]))
