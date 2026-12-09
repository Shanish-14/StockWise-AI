import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.transfer_routes import router
from src.inventory import database as inventory_database


class TransferRouteTests(unittest.TestCase):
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

    def test_approve_is_transactional_and_not_duplicate_approved(self):
        create = self.client.post(
            "/api/transfers/",
            json={
                "product_id": "PRD-105",
                "donor_store_id": "ST-01",
                "receiver_store_id": "ST-02",
                "recommended_qty": 10,
                "distance_km": 14,
            },
        )
        self.assertEqual(create.status_code, 200)
        transfer_id = create.json()["id"]

        first = self.client.post(f"/api/transfers/{transfer_id}/approve")
        self.assertEqual(first.status_code, 200)

        second = self.client.post(f"/api/transfers/{transfer_id}/approve")
        self.assertEqual(second.status_code, 400)

        with inventory_database.get_connection() as connection:
            donor = connection.execute(
                "SELECT quantity FROM store_inventory WHERE store_id='ST-01' AND product_id='PRD-105'"
            ).fetchone()
            receiver = connection.execute(
                "SELECT quantity FROM store_inventory WHERE store_id='ST-02' AND product_id='PRD-105'"
            ).fetchone()
        self.assertEqual(donor["quantity"], 230)
        self.assertEqual(receiver["quantity"], 140)

    def test_duplicate_pending_transfer_is_rejected(self):
        payload = {
            "product_id": "PRD-105",
            "donor_store_id": "ST-01",
            "receiver_store_id": "ST-02",
            "recommended_qty": 10,
            "distance_km": 14,
        }
        first = self.client.post("/api/transfers/", json=payload)
        second = self.client.post("/api/transfers/", json=payload)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 409)


if __name__ == "__main__":
    unittest.main()
