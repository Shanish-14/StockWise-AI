
from pathlib import Path

import joblib
import pandas as pd
from fastapi import APIRouter, HTTPException

router = APIRouter(
    prefix="/api/demand",
    tags=["Demand Forecasting"]
)

BASE_DIR = Path(__file__).resolve().parents[2]

MODEL_PATH = BASE_DIR / "models" / "demand_forecasting_model.pkl"
DATA_PATH = BASE_DIR / "data" / "processed" / "forecasting_features.parquet"

model_package = None
historical_data = None


def load_forecasting_resources():
    global model_package, historical_data

    if model_package is None:
        if not MODEL_PATH.exists():
            raise RuntimeError(f"Model not found: {MODEL_PATH}")

        model_package = joblib.load(MODEL_PATH)

    if historical_data is None:
        if not DATA_PATH.exists():
            raise RuntimeError(f"Forecasting data not found: {DATA_PATH}")

        historical_data = pd.read_parquet(DATA_PATH)

    return model_package, historical_data


@router.get("/status")
def demand_status():
    try:
        package, data = load_forecasting_resources()

        return {
            "status": "ready",
            "model": type(package["model"]).__name__,
            "total_records": len(data),
            "total_stores": int(data["store_id"].nunique()),
            "total_products": int(data["product_id"].nunique()),
            "store_ids": sorted(int(value) for value in data["store_id"].dropna().unique()),
            "product_ids": sorted(int(value) for value in data["product_id"].dropna().unique()),
            "latest_date": str(data["dt"].max().date())
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/predict")
def predict_demand(store_id: int, product_id: int):
    try:
        package, data = load_forecasting_resources()

        matching_rows = data[
            (data["store_id"] == store_id)
            & (data["product_id"] == product_id)
        ]

        if matching_rows.empty:
            raise HTTPException(
                status_code=404,
                detail="No historical data found for this store and product."
            )

        latest_row = matching_rows.sort_values("dt").tail(1)

        features = package["features"]
        X = latest_row[features]

        prediction = float(package["model"].predict(X)[0])

        return {
            "store_id": store_id,
            "product_id": product_id,
            "historical_date": str(latest_row["dt"].iloc[0].date()),
            "actual_demand": round(float(latest_row["demand"].iloc[0]), 3),
            "predicted_demand": round(max(0, prediction), 3),
            "model": type(package["model"]).__name__
        }

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
