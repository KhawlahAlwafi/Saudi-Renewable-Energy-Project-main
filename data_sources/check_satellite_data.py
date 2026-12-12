import json

with open("data_sources/Sakaka_satellite.json", "r") as file:
    data = json.load(file)

times = data["hourly"]["time"]

print("Total Readings:", len(times))

for variable, values in data["hourly"].items():

    if variable == "time":
        continue

    valid = sum(v is not None for v in values)
    missing = sum(v is None for v in values)

    print("\nVariable:", variable)
    print("Valid Readings:", valid)
    print("Null Readings:", missing)