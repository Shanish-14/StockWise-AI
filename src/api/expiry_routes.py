

from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationInfo, field_validator

from src.expiry.database import (
    add_product,
    get_products,
    delete_product,
    DuplicateProductBatchError,
)


router = APIRouter(
    prefix="/api/expiry",
    tags=["Expiry Management"]
)


# Request format for adding a product
class ProductCreate(BaseModel):
    sku: str = Field(min_length=1)
    product_name: str = Field(min_length=1)
    category: str = Field(default="Other")
    batch_number: str = Field(min_length=1)
    quantity: int = Field(gt=0)
    expiry_date: date
    store: str = Field(default="Downtown Flagship #01")

    @field_validator("sku", "product_name", "batch_number", "store")
    @classmethod
    def strip_required_text(cls, value: str, info: ValidationInfo):
        value = value.strip()
        if not value:
            labels = {
                "sku": "SKU",
                "product_name": "Product name",
                "batch_number": "Batch number",
                "store": "Store",
            }
            raise ValueError(f"{labels[info.field_name]} must not be blank.")
        return value


# Calculate expiry status
def get_expiry_status(expiry_date):
    today = date.today()
    days_remaining = (expiry_date - today).days

    if days_remaining < 0:
        status = "Expired"
    elif days_remaining <= 30:
        status = "Expiring Soon"
    else:
        status = "Safe"

    return status, days_remaining


# 1. Get all expiry products
@router.get("/")
def list_expiry_products():

    products = get_products()
    result = []

    for product in products:
        expiry_date = date.fromisoformat(product["expiry_date"])

        status, days_remaining = get_expiry_status(expiry_date)

        product["expiry_status"] = status
        product["days_remaining"] = days_remaining

        result.append(product)

    return {
        "total_products": len(result),
        "products": result
    }


# 2. Add a new expiry product
@router.post("/")
def create_expiry_product(product: ProductCreate):

    try:
        add_product(
            product_name=product.product_name,
            batch_number=product.batch_number,
            quantity=product.quantity,
            expiry_date=product.expiry_date.isoformat(),
            sku=product.sku.upper(),
            category=product.category.strip(),
            store=product.store
        )
    except DuplicateProductBatchError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return {
        "message": "Product added successfully",
        "product": product.model_dump(mode="json")
    }


# 3. Delete an expiry product
@router.delete("/{product_id}")
def remove_expiry_product(product_id: int):
    if not delete_product(product_id):
        raise HTTPException(
            status_code=404,
            detail="Product not found"
        )

    return {
        "message": "Product deleted successfully",
        "product_id": product_id
    }
