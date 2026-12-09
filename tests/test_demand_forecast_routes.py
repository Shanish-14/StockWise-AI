import unittest
from unittest.mock import patch

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api import demand_routes


FEATURES = [
    "store_id",
    "product_id",
    "day_of_week",
    "month",
    "is_weekend",
    "holiday_flag",
    "discount",
    "lag_1",
    "lag_7",
    "lag_14",
    "rolling_mean_7",
]


class RecordingModel:
    def __init__(self):
        self.last_input = None

    def predict(self, features):
        self.last_input = features.copy()
        return [42.5]


def make_history(dates):
    rows = []
    for index, date in enumerate(dates):
        rows.append({
            "store_id": 1,
            "product_id": 2,
            "dt": date,
            "demand": float(100 + index),
            "day_of_week": date.day_of_week,
            "month": date.month,
            "is_weekend": int(date.day_of_week >= 5),
            "holiday_flag": 0,
            "discount": 0.1,
            "lag_1": float(99 + index),
            "lag_7": float(93 + index),
            "lag_14": float(86 + index),
            "rolling_mean_7": float(96 + index),
        })
    return pd.DataFrame(rows)


class DemandForecastRouteTests(unittest.TestCase):
    def setUp(self):
        self.model = RecordingModel()
        self.data = make_history(
            pd.date_range("2024-06-01", periods=14, freq="D")
        )
        self.package = {"model": self.model, "features": FEATURES}
        self._patch_resources(self.data)

        app = FastAPI()
        app.include_router(demand_routes.router)
        self.client = TestClient(app)

    def _patch_resources(self, data):
        if hasattr(self, "resources_patch"):
            self.resources_patch.stop()
        self.resources_patch = patch.object(
            demand_routes,
            "load_forecasting_resources",
            return_value=(self.package, data),
        )
        self.resources_patch.start()

    def tearDown(self):
        self.client.close()
        self.resources_patch.stop()

    def test_next_day_forecast_uses_only_observed_lags_and_explicit_assumptions(self):
        response = self.client.post(
            "/api/demand/forecast/next-day",
            json={
                "store_id": 1,
                "product_id": 2,
                "discount": 0.25,
                "holiday_flag": 1,
            },
        )

        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["prediction_type"], "next_day_forecast")
        self.assertEqual(result["forecast_date"], "2024-06-15")
        self.assertEqual(result["historical_data_cutoff"], "2024-06-14")
        self.assertEqual(result["latest_actual_demand"], 113.0)
        self.assertEqual(result["predicted_demand"], 42.5)
        self.assertEqual(result["forecast_assumptions"], {
            "discount": 0.25,
            "holiday_flag": 1,
        })
        self.assertNotIn("actual_demand", result)

        features = self.model.last_input.iloc[0]
        self.assertEqual(features["lag_1"], 113.0)
        self.assertEqual(features["lag_7"], 107.0)
        self.assertEqual(features["lag_14"], 100.0)
        self.assertEqual(features["rolling_mean_7"], 110.0)
        self.assertEqual(features["discount"], 0.25)
        self.assertEqual(features["holiday_flag"], 1)
        self.assertEqual(features["day_of_week"], 5)
        self.assertEqual(features["is_weekend"], 1)

    def test_next_day_forecast_requires_explicit_discount_and_holiday(self):
        response = self.client.post(
            "/api/demand/forecast/next-day",
            json={"store_id": 1, "product_id": 2, "discount": 0.2},
        )
        self.assertEqual(response.status_code, 422)

    def test_unavailable_store_product_pair_returns_404(self):
        response = self.client.post(
            "/api/demand/forecast/next-day",
            json={
                "store_id": 9,
                "product_id": 2,
                "discount": 0.2,
                "holiday_flag": 0,
            },
        )
        self.assertEqual(response.status_code, 404)

    def test_forecast_requires_fourteen_consecutive_observed_days(self):
        short_history = self.data.iloc[:-1].copy()
        self._patch_resources(short_history)

        response = self.client.post(
            "/api/demand/forecast/next-day",
            json={
                "store_id": 1,
                "product_id": 2,
                "discount": 0.2,
                "holiday_flag": 0,
            },
        )
        self.assertEqual(response.status_code, 422)

        dates = pd.date_range("2024-05-31", periods=15, freq="D")
        gap_history = make_history(dates)
        gap_history = gap_history[
            gap_history["dt"] != pd.Timestamp("2024-06-05")
        ]
        self._patch_resources(gap_history)

        gap_response = self.client.post(
            "/api/demand/forecast/next-day",
            json={
                "store_id": 1,
                "product_id": 2,
                "discount": 0.2,
                "holiday_flag": 0,
            },
        )
        self.assertEqual(gap_response.status_code, 422)

    def test_historical_reconstruction_endpoint_remains_distinct(self):
        response = self.client.get(
            "/api/demand/predict?store_id=1&product_id=2"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["prediction_type"],
            "historical_reconstruction",
        )
        self.assertEqual(response.json()["forward_horizon"], "none")


if __name__ == "__main__":
    unittest.main()
