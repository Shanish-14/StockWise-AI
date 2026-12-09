
from pathlib import Path

import joblib
import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(
    prefix="/api/demand",
    tags=["Demand Forecasting"]
)

BASE_DIR = Path(__file__).resolve().parents[2]

MODEL_PATH = BASE_DIR / "models" / "demand_forecasting_model.pkl"
DATA_PATH = BASE_DIR / "data" / "processed" / "forecasting_features.parquet"

model_package = None
historical_data = None


class NextDayDemandRequest(BaseModel):
    store_id: int
    product_id: int
    discount: float = Field(ge=0)
    holiday_flag: int = Field(ge=0, le=1)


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
        raise HTTPException(
            status_code=500,
            detail="Demand forecasting resources are unavailable.",
        ) from None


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
        missing_features = [
            feature for feature in features
            if feature not in latest_row.columns
        ]
        if missing_features:
            raise HTTPException(
                status_code=500,
                detail="Demand model feature compatibility check failed."
            )

        X = latest_row[features]
        if X.isnull().any().any():
            raise HTTPException(
                status_code=500,
                detail="The latest demand record contains missing model features."
            )

        prediction = float(package["model"].predict(X)[0])

        return {
            "store_id": store_id,
            "product_id": product_id,
            "historical_date": str(latest_row["dt"].iloc[0].date()),
            "actual_demand": round(float(latest_row["demand"].iloc[0]), 3),
            "predicted_demand": round(max(0, prediction), 3),
            "prediction_type": "historical_reconstruction",
            "forward_horizon": "none",
            "notice": "This result recreates a prediction for the latest available historical row; it is not a future-date forecast.",
            "model": type(package["model"]).__name__
        }

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail="Demand prediction failed.",
        ) from None


@router.post("/forecast/next-day")
def forecast_next_day(request: NextDayDemandRequest):
    try:
        package, data = load_forecasting_resources()

        matching_rows = data[
            (data["store_id"] == request.store_id)
            & (data["product_id"] == request.product_id)
        ].copy()

        if matching_rows.empty:
            raise HTTPException(
                status_code=404,
                detail="No historical data found for this store and product.",
            )

        matching_rows["dt"] = pd.to_datetime(
            matching_rows["dt"],
            errors="coerce",
        ).dt.normalize()
        if matching_rows["dt"].isna().any():
            raise HTTPException(
                status_code=500,
                detail="Historical demand data contains invalid dates.",
            )

        if matching_rows["dt"].duplicated().any():
            raise HTTPException(
                status_code=422,
                detail="Historical demand has duplicate dates for this store and product.",
            )

        matching_rows = matching_rows.sort_values("dt").set_index("dt")
        latest_date = matching_rows.index.max()
        required_dates = pd.date_range(
            end=latest_date,
            periods=14,
            freq="D",
        )
        history = matching_rows.reindex(required_dates)

        if history["demand"].isna().any():
            raise HTTPException(
                status_code=422,
                detail=(
                    "At least 14 consecutive days of observed demand "
                    "are required for a next-day forecast."
                ),
            )

        forecast_date = latest_date + pd.Timedelta(days=1)
        forecast_features = {
            "store_id": request.store_id,
            "product_id": request.product_id,
            "day_of_week": forecast_date.day_of_week,
            "month": forecast_date.month,
            "is_weekend": int(forecast_date.day_of_week >= 5),
            "holiday_flag": request.holiday_flag,
            "discount": request.discount,
            "lag_1": float(history.loc[latest_date, "demand"]),
            "lag_7": float(
                history.loc[forecast_date - pd.Timedelta(days=7), "demand"]
            ),
            "lag_14": float(
                history.loc[forecast_date - pd.Timedelta(days=14), "demand"]
            ),
            "rolling_mean_7": float(
                history.loc[
                    forecast_date - pd.Timedelta(days=7):latest_date,
                    "demand",
                ].mean()
            ),
        }

        features = package["features"]
        missing_features = [
            feature for feature in features
            if feature not in forecast_features
        ]
        if missing_features:
            raise HTTPException(
                status_code=500,
                detail="Demand model feature compatibility check failed.",
            )

        X = pd.DataFrame([forecast_features])[features]
        prediction = float(package["model"].predict(X)[0])

        return {
            "store_id": request.store_id,
            "product_id": request.product_id,
            "forecast_date": str(forecast_date.date()),
            "historical_data_cutoff": str(latest_date.date()),
            "latest_actual_demand": round(
                float(history.loc[latest_date, "demand"]),
                3,
            ),
            "predicted_demand": round(max(0, prediction), 3),
            "prediction_type": "next_day_forecast",
            "forward_horizon_days": 1,
            "forecast_assumptions": {
                "discount": request.discount,
                "holiday_flag": request.holiday_flag,
            },
            "model": type(package["model"]).__name__,
        }

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail="Next-day demand forecast failed.",
        ) from None
