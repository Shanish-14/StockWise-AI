

from pathlib import Path

import joblib
import pandas as pd

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field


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

if not MODEL_PATH.exists():
    raise FileNotFoundError(
        f"Supplier delay model not found: {MODEL_PATH}"
    )

model = joblib.load(MODEL_PATH)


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


# ============================================================
# HEALTH CHECK
# ============================================================

@router.get("/")
def supplier_delay_status():

    return {
        "status": "running",
        "feature": "Supplier Delay Prediction",
        "model": "V3 Random Forest",
        "model_loaded": True,
        "expected_features": list(model.feature_names_in_)
    }


# ============================================================
# PREDICT SUPPLIER DELAY
# ============================================================

@router.post("/predict")
def predict_supplier_delay(data: SupplierDelayInput):

    try:

        input_data = pd.DataFrame(
            [data.model_dump()]
        )

        probability = float(
            model.predict_proba(input_data)[0][1]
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

        raise HTTPException(
            status_code=500,
            detail=f"Prediction failed: {str(error)}"
        )
