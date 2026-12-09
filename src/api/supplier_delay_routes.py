

from pathlib import Path

import joblib
import pandas as pd

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator


# ============================================================
# ROUTER
# ============================================================

router = APIRouter(
    prefix="/api/supplier-delay",
    tags=["Supplier Delay Prediction"]
)


# ============================================================
# LOAD EXISTING V3 MODEL
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

MODEL_PATH = (
    PROJECT_ROOT
    / "models"
    / "supplier_delay"
    / "v3"
    / "supplier_delay_v3_candidate.joblib"
)
model = None
model_load_error = None


def get_supplier_model():
    global model, model_load_error
    if model is not None:
        return model
    if model_load_error is not None:
        raise HTTPException(
            status_code=503,
            detail="Supplier delay model is unavailable.",
        )
    try:
        model = joblib.load(MODEL_PATH)
    except Exception as error:
        model_load_error = error
        raise HTTPException(
            status_code=503,
            detail="Supplier delay model is unavailable.",
        ) from error
    return model


# ============================================================
# INPUT VALIDATION
# ============================================================

class SupplierDelayInput(BaseModel):

    supplier_id: str
    store_id: str
    product_id: str
    product_category: str

    order_quantity: float = Field(gt=0)
    distance_km: float = Field(ge=0)

    supplier_reliability: float = Field(ge=0, le=1)
    capacity_utilization: float = Field(ge=0, le=1)

    promised_delivery_days: float = Field(gt=0)

    order_day_of_week: int = Field(ge=0, le=6)
    order_month: int = Field(ge=1, le=12)

    is_festival_period: int = Field(ge=0, le=1)
    transport_risk: float = Field(ge=0, le=1)

    @field_validator("product_category")
    @classmethod
    def validate_category(cls, value: str) -> str:
        allowed_categories = {
            "Dairy",
            "Fruits",
            "Vegetables",
            "Bakery",
            "Packaged Food",
            "Beverages",
            "Frozen Food",
            "Household Essentials",
        }
        if value not in allowed_categories:
            raise ValueError(
                "Product category is not supported by the trained model."
            )
        return value


# ============================================================
# HEALTH CHECK
# ============================================================

@router.get("/")
def supplier_delay_status():
    try:
        trained_model = get_supplier_model()
        expected_features = list(trained_model.feature_names_in_)
    except HTTPException:
        expected_features = []
        trained_model = None
    return {
        "status": "running" if trained_model is not None else "degraded",
        "feature": "Supplier Delay Prediction",
        "model": "V3 Random Forest",
        "model_loaded": trained_model is not None,
        "experimental": True,
        "expected_features": expected_features,
    }


# ============================================================
# PREDICT SUPPLIER DELAY
# ============================================================

@router.post("/predict")
def predict_supplier_delay(data: SupplierDelayInput):

    try:
        trained_model = get_supplier_model()

        input_data = pd.DataFrame(
            [data.model_dump()]
        )

        probability = float(
            trained_model.predict_proba(input_data)[0][1]
        )

        prediction = int(probability >= 0.50)

        return {
            "success": True,

            "prediction": prediction,

            "status": (
                "Delayed"
                if prediction == 1
                else "On Time"
            ),

            "delay_probability": round(
                probability * 100, 2
            ),

            "on_time_probability": round(
                (1 - probability) * 100, 2
            ),

            "threshold": 0.50,

            "model": "Supplier Delay V3 Random Forest"
        }

    except Exception as error:
        if isinstance(error, HTTPException):
            raise
        raise HTTPException(
            status_code=500,
            detail="Supplier delay prediction failed.",
        ) from None
