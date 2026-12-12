
import requests

URL = "https://power.larc.nasa.gov/api/temporal/daily/point"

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

for name, coordinates in LOCATIONS.items():

    print(f"\nTesting NASA POWER for {name}...")

    params = {
        "parameters": "ALLSKY_SFC_SW_DWN,T2M,WS2M",
        "community": "RE",
        "latitude": coordinates["latitude"],
        "longitude": coordinates["longitude"],
        "start": "20251101",
        "end": "20251107",
        "format": "JSON",
        "time-standard": "UTC"
    }

    try:
        response = requests.get(URL, params=params, timeout=60)
        response.raise_for_status()

        data = response.json()
        parameters = data["properties"]["parameter"]

        for variable, values in parameters.items():
            print(f"{variable}: {len(values)} records")

        print("First solar radiation values:")
        print(list(parameters["ALLSKY_SFC_SW_DWN"].items())[:3])

        print(f"{name}: NASA POWER test successful!")

    except Exception as error:
        print(f"{name}: NASA POWER test failed: {error}")
