
import unittest

from process_raw_data import process_kapsarc


class FakeCursor:
    """Records INSERTs into renewable_projects; answers region lookups."""

    def __init__(self):
        self.executed = []

    def execute(self, query, params):
        if "INSERT INTO renewable_projects" in query:
            self.executed.append(params)

    def fetchone(self):
        return (1,)


class TestKapsarcValidation(unittest.TestCase):

    def setUp(self):
        self.cur = FakeCursor()

        self.record = {
            "year": "2024",
            "source": "Ministry of Energy",
            "project_name": "Test Solar Project",
            "type_solar_wind": "Solar",
            "capacity": 100,
            "installed_planned": "Planned",
            "location": "Riyadh Province",
            "city": "Riyadh",
        }

    def run_record(self, changes):
        record = self.record.copy()
        record.update(changes)

        return process_kapsarc(
            self.cur,
            {"raw_id": 1, "location_id": None,
             "payload": {"results": [record]}}
        )

    def test_valid_record(self):
        count = self.run_record({})

        self.assertEqual(count, 1)
        self.assertEqual(len(self.cur.executed), 1)

    def test_missing_optional_fields(self):
        count = self.run_record({
            "project_name": None,
            "location": None,
            "city": None,
        })

        self.assertEqual(count, 1)
        params = self.cur.executed[0]
        self.assertIsNone(params[4])  # project_name
        self.assertIsNone(params[1])  # region_id
        self.assertIsNone(params[8])  # city

    def test_invalid_decimal_year(self):
        with self.assertRaises(ValueError):
            self.run_record({"year": "2024.5"})

    def test_invalid_negative_capacity(self):
        with self.assertRaises(ValueError):
            self.run_record({"capacity": -10})

    def test_missing_capacity(self):
        with self.assertRaises(ValueError):
            self.run_record({"capacity": None})

    def test_invalid_energy_type(self):
        with self.assertRaises(ValueError):
            self.run_record({"type_solar_wind": "Hydro"})

    def test_invalid_project_status(self):
        with self.assertRaises(ValueError):
            self.run_record({"installed_planned": "Unknown"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
