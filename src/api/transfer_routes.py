
from datetime import datetime
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.inventory.database import get_connection

router = APIRouter(
    prefix="/api/transfers",
    tags=["Inter-Store Stock Transfer"]
)


class TransferCreate(BaseModel):
    product_id: str
    donor_store_id: str
    receiver_store_id: str
    recommended_qty: int = Field(gt=0)
    distance_km: float = Field(default=0, ge=0)


def get_urgency(shortage, safety_stock):
    if shortage >= safety_stock:
        return "High"
    if shortage >= safety_stock * 0.5:
        return "Medium"
    return "Low"


@router.get("/inventory")
def get_store_inventory():
    with get_connection() as connection:
        rows = connection.execute("""
            SELECT * FROM store_inventory
            ORDER BY store_id, product_id
        """).fetchall()

    return {
        "total_records": len(rows),
        "inventory": [dict(row) for row in rows]
    }


@router.get("/")
def get_transfers():
    with get_connection() as connection:
        rows = connection.execute("""
            SELECT * FROM stock_transfers
            ORDER BY created_at DESC
        """).fetchall()

    return {
        "total_transfers": len(rows),
        "transfers": [dict(row) for row in rows]
    }


@router.post("/recommendations")
def generate_recommendations():
    recommendations = []

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        inventory = connection.execute("""
            SELECT * FROM store_inventory
            ORDER BY product_id, store_id
        """).fetchall()

        products = {}

        for row in inventory:
            products.setdefault(row["product_id"], []).append(dict(row))

        for product_id, stores in products.items():
            donors = [
                store for store in stores
                if store["quantity"] > store["safety_stock"]
            ]

            receivers = [
                store for store in stores
                if store["quantity"] < store["safety_stock"]
            ]

            for receiver in receivers:
                shortage = receiver["safety_stock"] - receiver["quantity"]

                suitable_donors = sorted(
                    donors,
                    key=lambda store: store["quantity"] - store["safety_stock"],
                    reverse=True
                )

                for donor in suitable_donors:
                    surplus = donor["quantity"] - donor["safety_stock"]

                    if surplus <= 0 or shortage <= 0:
                        continue

                    quantity = min(surplus, shortage)

                    existing = connection.execute("""
                        SELECT 1
                        FROM stock_transfers
                        WHERE product_id = ?
                          AND donor_store_id = ?
                          AND receiver_store_id = ?
                          AND recommended_qty = ?
                          AND status = 'Recommended'
                        LIMIT 1
                    """, (
                        product_id,
                        donor["store_id"],
                        receiver["store_id"],
                        quantity,
                    )).fetchone()

                    if existing is not None:
                        continue

                    transfer_id = f"TRF-{uuid4().hex[:8].upper()}"

                    urgency = get_urgency(
                        shortage,
                        receiver["safety_stock"]
                    )

                    connection.execute("""
                        INSERT INTO stock_transfers (
                            id, product_id, product_name,
                            donor_store_id, donor_store,
                            receiver_store_id, receiver_store,
                            donor_surplus, receiver_shortage,
                            recommended_qty, distance_km,
                            urgency, status
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        transfer_id,
                        product_id,
                        donor["product_name"],
                        donor["store_id"],
                        donor["store_name"],
                        receiver["store_id"],
                        receiver["store_name"],
                        surplus,
                        shortage,
                        quantity,
                        0,
                        urgency,
                        "Recommended"
                    ))

                    recommendations.append({
                        "id": transfer_id,
                        "product": donor["product_name"],
                        "sku": product_id,
                        "donor": donor["store_name"],
                        "receiver": receiver["store_name"],
                        "donorSurplus": surplus,
                        "receiverShortage": shortage,
                        "recommendedQty": quantity,
                        "distanceKm": 0,
                        "urgency": urgency,
                        "status": "Recommended"
                    })

                    # Avoid recommending the same donor stock twice
                    donors.remove(donor)
                    break

    return {
        "message": "Transfer recommendations generated",
        "total_recommendations": len(recommendations),
        "recommendations": recommendations
    }


@router.post("/")
def create_custom_transfer(request: TransferCreate):
    if request.donor_store_id == request.receiver_store_id:
        raise HTTPException(
            status_code=400,
            detail="Donor and receiver must be different stores"
        )

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        donor = connection.execute("""
            SELECT * FROM store_inventory
            WHERE store_id = ? AND product_id = ?
        """, (request.donor_store_id, request.product_id)).fetchone()

        receiver = connection.execute("""
            SELECT * FROM store_inventory
            WHERE store_id = ? AND product_id = ?
        """, (request.receiver_store_id, request.product_id)).fetchone()

        if donor is None or receiver is None:
            raise HTTPException(
                status_code=404,
                detail="Inventory record not found"
            )

        surplus = donor["quantity"] - donor["safety_stock"]
        shortage = receiver["safety_stock"] - receiver["quantity"]

        if surplus <= 0:
            raise HTTPException(
                status_code=400,
                detail="Donor store has no available surplus"
            )

        if shortage <= 0:
            raise HTTPException(
                status_code=400,
                detail="Receiver store does not need additional stock"
            )

        if request.recommended_qty > min(surplus, shortage):
            raise HTTPException(
                status_code=400,
                detail="Requested quantity exceeds available surplus or shortage"
            )

        transfer_id = f"TRF-{uuid4().hex[:8].upper()}"
        urgency = get_urgency(shortage, receiver["safety_stock"])

        existing = connection.execute("""
            SELECT id
            FROM stock_transfers
            WHERE product_id = ?
              AND donor_store_id = ?
              AND receiver_store_id = ?
              AND recommended_qty = ?
              AND status = 'Recommended'
            LIMIT 1
        """, (
            request.product_id,
            request.donor_store_id,
            request.receiver_store_id,
            request.recommended_qty,
        )).fetchone()
        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail="An identical pending transfer already exists",
            )

        connection.execute("""
            INSERT INTO stock_transfers (
                id, product_id, product_name,
                donor_store_id, donor_store,
                receiver_store_id, receiver_store,
                donor_surplus, receiver_shortage,
                recommended_qty, distance_km,
                urgency, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            transfer_id,
            request.product_id,
            donor["product_name"],
            donor["store_id"],
            donor["store_name"],
            receiver["store_id"],
            receiver["store_name"],
            surplus,
            shortage,
            request.recommended_qty,
            request.distance_km,
            urgency,
            "Recommended"
        ))

    return {
        "message": "Transfer proposal created successfully",
        "id": transfer_id
    }


@router.post("/{transfer_id}/approve")
def approve_transfer(transfer_id: str):
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        transfer = connection.execute("""
            SELECT * FROM stock_transfers
            WHERE id = ?
        """, (transfer_id,)).fetchone()

        if transfer is None:
            raise HTTPException(
                status_code=404,
                detail="Transfer not found"
            )

        if transfer["status"] != "Recommended":
            raise HTTPException(
                status_code=400,
                detail=f"Transfer cannot be approved because its status is {transfer['status']}"
            )

        quantity = transfer["recommended_qty"]

        donor = connection.execute("""
            SELECT * FROM store_inventory
            WHERE store_id = ? AND product_id = ?
        """, (
            transfer["donor_store_id"],
            transfer["product_id"]
        )).fetchone()

        receiver = connection.execute("""
            SELECT * FROM store_inventory
            WHERE store_id = ? AND product_id = ?
        """, (
            transfer["receiver_store_id"],
            transfer["product_id"]
        )).fetchone()

        if donor is None or receiver is None:
            raise HTTPException(
                status_code=404,
                detail="Donor or receiver inventory record not found"
            )

        available_surplus = donor["quantity"] - donor["safety_stock"]
        current_shortage = receiver["safety_stock"] - receiver["quantity"]

        if available_surplus < quantity:
            raise HTTPException(
                status_code=400,
                detail="Donor no longer has enough available surplus"
            )

        if current_shortage < quantity:
            raise HTTPException(
                status_code=400,
                detail="Receiver no longer needs the proposed quantity"
            )

        # Both stock changes and transfer status update
        # are committed together in one SQLite transaction.
        donor_update = connection.execute("""
            UPDATE store_inventory
            SET quantity = quantity - ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE store_id = ? AND product_id = ?
        """, (
            quantity,
            transfer["donor_store_id"],
            transfer["product_id"]
        ))
        if donor_update.rowcount != 1:
            raise HTTPException(
                status_code=409,
                detail="Donor inventory changed during approval",
            )

        receiver_update = connection.execute("""
            UPDATE store_inventory
            SET quantity = quantity + ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE store_id = ? AND product_id = ?
        """, (
            quantity,
            transfer["receiver_store_id"],
            transfer["product_id"]
        ))
        if receiver_update.rowcount != 1:
            raise HTTPException(
                status_code=409,
                detail="Receiver inventory changed during approval",
            )

        status_update = connection.execute("""
            UPDATE stock_transfers
            SET status = 'Dispatched',
                dispatched_at = ?
            WHERE id = ? AND status = 'Recommended'
        """, (
            datetime.now().isoformat(timespec="seconds"),
            transfer_id
        ))
        if status_update.rowcount != 1:
            raise HTTPException(
                status_code=409,
                detail="Transfer status changed during approval",
            )

    return {
        "message": "Transfer approved and inventory updated successfully",
        "transfer_id": transfer_id,
        "quantity_transferred": quantity,
        "status": "Dispatched"
    }
