import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.expiry_routes import router as expiry_router
from src.expiry import database as expiry_database


class ExpiryProductRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path_patch = patch.object(
            expiry_database,
            "DB_PATH",
            Path(self.temp_dir.name) / "stockwise.db",
        )
        self.database_path_patch.start()
        expiry_database.init_db()
        app = FastAPI()
        app.include_router(expiry_router)
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.database_path_patch.stop()
        self.temp_dir.cleanup()

    def product_payload(self, **overrides):
        payload = {
            "sku": "OJ-001",
            "product_name": "Fresh Orange Juice",
            "category": "Fresh Produce",
            "batch_number": "OJ2026TEST",
            "quantity": 10,
            "expiry_date": "2026-12-15",
            "store": "Downtown Flagship #01",
        }
        payload.update(overrides)
        return payload

    def create_product(self, **overrides):
        return self.client.post(
            "/api/expiry/",
            json=self.product_payload(**overrides),
        )

    def test_creates_new_product_batch(self):
        response = self.create_product()
        result = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(result["message"], "Product added successfully")
        products = self.client.get("/api/expiry/").json()["products"]
        self.assertEqual(len(products), 1)
        self.assertEqual(products[0]["batch_number"], "OJ2026TEST")

    def test_deletes_existing_product(self):
        self.create_product()
        product = self.client.get("/api/expiry/").json()["products"][0]

        response = self.client.delete(f"/api/expiry/{product['id']}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "message": "Product deleted successfully",
                "product_id": product["id"],
            },
        )
        self.assertEqual(self.client.get("/api/expiry/").json()["products"], [])

    def test_deleting_nonexistent_product_returns_404(self):
        response = self.client.delete("/api/expiry/999999")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Product not found")
        self.assertEqual(self.client.get("/api/expiry/").json()["products"], [])

    def test_deleting_one_product_preserves_other_products(self):
        self.create_product(batch_number="OJ2026DELETE")
        self.create_product(batch_number="OJ2026KEEP")
        products = self.client.get("/api/expiry/").json()["products"]
        product_to_delete = next(
            product for product in products
            if product["batch_number"] == "OJ2026DELETE"
        )

        response = self.client.delete(
            f"/api/expiry/{product_to_delete['id']}"
        )

        self.assertEqual(response.status_code, 200)
        remaining_products = self.client.get("/api/expiry/").json()["products"]
        self.assertEqual(len(remaining_products), 1)
        self.assertEqual(
            remaining_products[0]["batch_number"],
            "OJ2026KEEP",
        )

    def test_connection_commits_and_closes_after_context_exit(self):
        with expiry_database.get_connection() as connection:
            connection.execute("""
                INSERT INTO products (
                    product_name, batch_number, quantity, expiry_date
                )
                VALUES (?, ?, ?, ?)
            """, ("Test Product", "TEST-BATCH", 3, "2026-12-15"))

        products = expiry_database.get_products()
        self.assertEqual(len(products), 1)
        self.assertEqual(products[0]["product_name"], "Test Product")

        with self.assertRaises(sqlite3.ProgrammingError):
            connection.execute("SELECT 1")

    def test_connection_rolls_back_and_closes_after_exception(self):
        with self.assertRaises(RuntimeError):
            with expiry_database.get_connection() as connection:
                connection.execute("""
                    INSERT INTO products (
                        product_name, batch_number, quantity, expiry_date
                    )
                    VALUES (?, ?, ?, ?)
                """, ("Orange Juice", "BATCH-1", 10, "2026-12-15"))
                raise RuntimeError("rollback test")

        with self.assertRaises(sqlite3.ProgrammingError):
            connection.execute("SELECT 1")
        self.assertEqual(expiry_database.get_products(), [])

    def test_rejects_same_batch_for_same_product_and_store(self):
        self.create_product()

        response = self.create_product()

        self.assertEqual(response.status_code, 409)
        self.assertIn("already registered", response.json()["detail"])
        self.assertEqual(len(expiry_database.get_products()), 1)

    def test_allows_same_batch_for_product_at_different_store(self):
        first_response = self.create_product()
        second_response = self.create_product(store="Westside Market #02")

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)
        products = self.client.get("/api/expiry/").json()["products"]
        self.assertEqual(len(products), 2)
        self.assertEqual(
            {product["store"] for product in products},
            {"Downtown Flagship #01", "Westside Market #02"},
        )

    def test_existing_product_updates_are_not_supported(self):
        create_response = self.create_product()
        self.assertEqual(create_response.status_code, 200)
        product_id = self.client.get("/api/expiry/").json()["products"][0]["id"]

        response = self.client.put(
            f"/api/expiry/{product_id}",
            json=self.product_payload(batch_number="OJ2026OTHER"),
        )

        self.assertEqual(response.status_code, 405)
        self.assertEqual(len(expiry_database.get_products()), 1)

    def test_rejects_missing_or_blank_batch_number(self):
        missing_batch = self.product_payload()
        del missing_batch["batch_number"]
        missing_response = self.client.post("/api/expiry/", json=missing_batch)
        blank_response = self.create_product(batch_number="   ")

        self.assertEqual(missing_response.status_code, 422)
        self.assertEqual(blank_response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
