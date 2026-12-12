import requests
import json

url = "https://datasource.kapsarc.org/api/explore/v2.1/catalog/datasets/saudi-arabia-planned-and-installed-renewables-by-project/records/"

params = {
    "lang": "en",
    "limit": 100,
    "offset": 0
}

response = requests.get(url, params=params)

print("Status Code:", response.status_code)

if response.status_code == 200:
    data = response.json()

    with open("data_sources/kapsarc_renewables.json", "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=4)

    print("Total Results:", data.get("total_count"))
    print("JSON file saved successfully!")

    print("\nProjects in Sakaka or Dumat Al-Jandal:")

    for record in data["results"]:
        city = (record.get("city") or "").lower()
        project = (record.get("project_name") or "").lower()

        if "skaka" in city or "sakaka" in city or "skaka" in project or "sakaka" in project or "dumat al-jandal" in city or "dumat al-jandal" in project:
            print(record)

else:
    print("Error:", response.text)