


from contextlib import asynccontextmanager
import os

from src.api.supplier_delay_routes import router as supplier_delay_router
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.expiry_routes import router as expiry_router
from src.api.ocr_routes import router as ocr_router
from src.api.transfer_routes import router as transfer_router
from src.api.demand_routes import router as demand_router
from src.api.what_if_routes import router as what_if_router
from src.expiry.database import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(
    title="StockWise AI API",
    description="Backend API for StockWise AI inventory intelligence system",
    version="1.0.0",
    lifespan=lifespan,
)

# Allow React frontend to communicate with FastAPI
cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def home():
    return {
        "message": "Welcome to StockWise AI API",
        "status": "running"
    }

@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "project": "StockWise AI"
    }

app.include_router(expiry_router)
app.include_router(ocr_router)
app.include_router(supplier_delay_router)
app.include_router(transfer_router)
app.include_router(demand_router)
app.include_router(what_if_router)