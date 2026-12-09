from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.inventory.database import get_connection


router = APIRouter(
    prefix="/api/what-if",
    tags=["What-if Analysis"],
)


class WhatIfInput(BaseModel):
    baseline_daily_demand: float = Field(ge=0)
    demand_change_percent: float = Field(ge=-100, le=500)
    target_coverage_days: int = Field(gt=0, le=365)
    lead_time_buffer_days: int = Field(ge=0, le=365)


@router.get("/inventory")
def get_live_inventory():
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT *
            FROM store_inventory
            ORDER BY store_id, product_id
            """
        ).fetchall()
    return {
        "total_records": len(rows),
        "inventory": [dict(row) for row in rows],
    }


@router.post("/calculate")
def calculate_what_if(data: WhatIfInput):
    try:
        with get_connection() as connection:
            rows = connection.execute(
                """
                SELECT *
                FROM store_inventory
                """
            ).fetchall()

        if not rows:
            raise HTTPException(
                status_code=404,
                detail="No live inventory records are available.",
            )

        current_on_hand = sum(int(row["quantity"]) for row in rows)
        scenario_daily_demand = data.baseline_daily_demand * (
            1 + data.demand_change_percent / 100
        )
        required_stock = int(
            (
                scenario_daily_demand
                * (
                    data.target_coverage_days
                    + data.lead_time_buffer_days
                )
            )
            + 0.999999
        )
        shortage_units = max(required_stock - current_on_hand, 0)
        surplus_units = max(current_on_hand - required_stock, 0)

        revenue_impact = round(
            (scenario_daily_demand - data.baseline_daily_demand)
            * 7
            * 6.85,
            2,
        )
        waste_risk_pct = max(
            2.1,
            min(
                34.5,
                round(
                    (
                        surplus_units / max(current_on_hand, 1) * 28
                        + (
                            abs(data.demand_change_percent) * 0.25
                            if data.demand_change_percent < 0
                            else 0
                        )
                    ),
                    1,
                ),
            ),
        )

        category_totals = {}
        for row in rows:
            category = row["category"] or "Other"
            category_totals[category] = (
                category_totals.get(category, 0) + int(row["quantity"])
            )

        return {
            "method": "planning_estimate",
            "baseline_daily_demand": data.baseline_daily_demand,
            "scenario_daily_demand": scenario_daily_demand,
            "current_on_hand": current_on_hand,
            "required_stock": required_stock,
            "shortage_units": shortage_units,
            "surplus_units": surplus_units,
            "revenue_impact": revenue_impact,
            "revenue_impact_is_estimate": True,
            "waste_risk_pct": waste_risk_pct,
            "waste_risk_is_estimate": True,
            "category_inventory": [
                {
                    "category": category,
                    "current_on_hand": quantity,
                }
                for category, quantity in sorted(category_totals.items())
            ],
        }
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="What-if calculation failed.",
        ) from None
