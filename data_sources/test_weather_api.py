import requests
import json 

url = "https://api.open-meteo.com/v1/forecast"

params = {
   "latitude": 29.9543,
"longitude": 39.9037,
    "hourly": [
        "temperature_2m",
        "shortwave_radiation",
        "direct_radiation",
        "diffuse_radiation",
        "wind_speed_80m",
        "wind_speed_180m"
    ],
    "forecast_days": 2,
    "timezone": "UTC" ,
    "wind_speed_unit": "ms"
}

response = requests.get(url, params=params)

print("Status Code:", response.status_code)

data = response.json()
with open("data_sources/Dumat_Al_Jandal_weather.json", "w", encoding="utf-8") as file:
    json.dump(data, file, indent=4)

print("Weather Data:")
print(data)