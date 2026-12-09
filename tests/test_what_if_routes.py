import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.what_if_routes import router
from src.inventory import database as inventory_database


class WhatIfRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.path_patch = patch.object(
            inventory_database,
            "DB_PATH",
            Path(self.temp_dir.name) / "stockwise.db",
        )
        self.path_patch.start()
        inventory_database.init_inventory_db()
        inventory_database.seed_initial_inventory()

        app = FastAPI()
        app.include_router(router)
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.path_patch.stop()
        self.temp_dir.cleanup()

    def test_calculate_returns_estimates_from_live_inventory(self):
        response = self.client.post(
            "/api/what-if/calculate",
            json={
                "baseline_daily_demand": 1395,
                "demand_change_percent": 20,
                "target_coverage_days": 12,
                "lead_time_buffer_days": 3,
            },
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["method"], "planning_estimate")
        self.assertTrue(body["revenue_impact_is_estimate"])
        self.assertTrue(body["waste_risk_is_estimate"])
        self.assertGreaterEqual(body["required_stock"], 0)

    def test_rejects_invalid_scenario(self):
        response = self.client.post(
            "/api/what-if/calculate",
            json={
                "baseline_daily_demand": -1,
                "demand_change_percent": 20,
                "target_coverage_days": 12,
                "lead_time_buffer_days": 3,
            },
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
