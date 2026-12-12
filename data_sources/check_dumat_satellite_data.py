import json

with open("data_sources/Dumat_Al_Jandal_satellite.json", "r") as file:
    data = json.load(file)

times = data["hourly"]["time"]

print("Total Readings:", len(times))

for variable, values in data["hourly"].items():

    if variable == "time":
        continue

    null_count = sum(value is None for value in values)
    valid_count = len(values) - null_count

    valid_times = [
        time for time, value in zip(times, values)
        if value is not None
    ]

    print("\nVariable:", variable)
    print("Valid Readings:", valid_count)
    print("Null Readings:", null_count)

    if valid_times:
        print("Last Valid Time:", valid_times[-1]) 