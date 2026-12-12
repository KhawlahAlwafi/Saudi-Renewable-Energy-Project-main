
import json

locations = ["Sakaka", "Dumat_Al_Jandal"]

for city in locations:

    filename = f"data_sources/{city}_air_quality.json"

    with open(filename, "r") as file:
        data = json.load(file)

    times = data["hourly"]["time"]

    print("\nLocation:", city)
    print("Total Readings:", len(times))

    for variable, values in data["hourly"].items():

        if variable == "time":
            continue

        valid_count = sum(v is not None for v in values)
        null_count = sum(v is None for v in values)

        print("\nVariable:", variable)
        print("Valid Readings:", valid_count)
        print("Null Readings:", null_count)
