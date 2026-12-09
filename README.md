# StockWise AI — Intelligent Grocery Inventory Management System

StockWise AI is a prototype for exploring grocery inventory workflows across stores. It brings expiry tracking, demand forecasting, supplier-delay scoring, stock transfers, and inventory what-if calculations into one React dashboard backed by a FastAPI service.

The business problem is balancing availability and freshness: excess stock can expire, while shortages can lose sales. StockWise AI demonstrates possible workflows for monitoring and planning, but its demo inventory and supplier model are not validated for commercial decisions.

## Core features

1. **Expiry management and OCR** — Track product batches and expiry dates in SQLite. Upload a label image to receive suggested expiry dates and batch codes; review suggestions before saving them.
2. **Next-day demand forecasting** — Use observed store-product demand through the latest available date, plus explicit planned discount and holiday inputs, to forecast the next day. Historical reconstruction is a separate endpoint.
3. **Supplier delay prediction** — Score the probability of delay with the saved V3 Random Forest classifier. The model uses synthetic supplier data and is experimental.
4. **Inter-store stock transfers** — Recommend transfers using current quantity and safety-stock thresholds; create and approve proposals.
5. **What-if planning** — Estimate stock requirements, shortages, surplus, revenue impact, and waste risk for a demand scenario. These are planning calculations, not model forecasts.

## Technology

- **Frontend:** React 19, Vite 8, Tailwind CSS 4, Lucide icons
- **Backend:** Python 3.11, FastAPI, Pydantic, Uvicorn
- **Data and models:** pandas, NumPy, PyArrow, scikit-learn, joblib
- **OCR:** EasyOCR, PyTorch, Pillow, OpenCV
- **Local persistence:** SQLite
- **Tests:** pytest and Node.js built-in test runner

## System architecture

```mermaid
flowchart LR
    Browser["React + Vite dashboard"] -->|"HTTP: JSON / image upload"| API["FastAPI"]
    API --> Expiry["Expiry and OCR routes"]
    Expiry --> OCR["EasyOCR and date/batch parsing"]
    API --> DB[("SQLite demo inventory")]
    API --> Transfers["Rule-based transfer and what-if routes"]
    API --> Demand["Demand forecasting routes"]
    Demand --> DemandData[("FreshRetailNet-derived Parquet")]
    Demand --> DemandModel["Saved Random Forest regressor"]
    API --> Supplier["Supplier-delay route"]
    Supplier --> SupplierModel["Saved V3 Random Forest classifier"]
```

The API is documented interactively at `http://127.0.0.1:8000/docs` when running locally. The FastAPI startup initializes the local database. Inventory records are demo data, not a live POS connection.

## Repository layout

```text
.
├── dashboard/
│   └── expiry_app.py          # Separate Streamlit prototype
├── data/
│   ├── raw/                   # Source datasets (not all included)
│   └── processed/             # Derived forecasting features
├── database/                  # Local SQLite database; do not commit
├── frontend/
│   ├── src/                   # React application and UI helpers
│   └── tests/                 # Node.js frontend tests
├── models/
│   ├── demand_forecasting_model.pkl
│   └── supplier_delay/v3/     # Active supplier model artifact
├── reports/                   # Evaluation and analysis artifacts
├── src/
│   ├── api/                   # FastAPI routers and application entry point
│   ├── expiry/                # Expiry persistence and date detection
│   ├── forecasting/           # Demand preparation, features, training, evaluation
│   ├── inventory/             # SQLite inventory and transfer persistence
│   ├── simulation/            # Supporting scenario utilities
│   ├── stock_transfer/        # Supporting transfer utilities
│   ├── suppliers/             # Supplier-related supporting modules
│   ├── supplier_delay/        # Supplier model data and training scripts
│   └── what_if/               # Supporting what-if modules
├── tests/                     # Official backend tests
├── DATASET_ATTRIBUTION.md
├── requirements.txt
└── requirements-dev.txt
```

The normal demand-forecast runtime requires the tracked `data/processed/forecasting_features.parquet` and `models/demand_forecasting_model.pkl`. Rebuilding those features from raw data requires separately obtaining the source dataset described below.

## Data sources and attribution

Demand forecasting uses a processed derivative of **FreshRetailNet-50K**, developed by Dingdong-Inc and published on [Hugging Face](https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-50K). The dataset is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The project selects and derives columns, calendar fields, lags, and a rolling mean; it is not the unmodified source dataset. See [DATASET_ATTRIBUTION.md](DATASET_ATTRIBUTION.md) for attribution details. The associated report is Wang et al., [*FreshRetailNet-50K: A Stockout-Annotated Censored Demand Dataset for Latent Demand Recovery and Forecasting in Fresh Retail*](https://arxiv.org/abs/2505.16319). The project is independent and is not endorsed by the dataset publisher.

Supplier-delay V1–V3 datasets are generated by project scripts and are **synthetic**, not real supplier or grocery transactions. The active API loads the V3 model artifact. Local inventory starts with demo records for four stores and five products; it does not represent live inventory. OCR processes uploaded images and does not rely on a supplied commercial product-label dataset.

## Machine-learning methodology and evaluation

### Demand forecasting

The saved `RandomForestRegressor` uses 11 features: store and product IDs; weekday, month, weekend, holiday, and discount; `lag_1`, `lag_7`, `lag_14`; and `rolling_mean_7`. Lag features are grouped by store-product, with the rolling mean shifted to use prior observations only. The training script samples up to 300,000 training rows and fits a 100-tree Random Forest (maximum depth 15, minimum leaf size 5).

The prepared history contains 4.5 million rows across 90 consecutive dates; lag generation leaves 3.8 million feature rows. The final 14 dates (700,000 rows) form the chronological holdout.

**The available demand history ends June 25, 2024.** Thus “next day” currently means June 26, 2024, not the current calendar date. On the holdout (June 12–25, 2024), the verified results are:

| Model | MAE | RMSE | R² |
|---|---:|---:|---:|
| Random Forest | 0.3617 | 0.6113 | 0.8763 |
| Naive lag-1 baseline | 0.4648 | 0.7754 | 0.8010 |

This holdout evaluates one-step predictions with observed prior demand available for lag inputs. It is not a recursive multi-day forecast evaluation. The model output is on the source demand scale; its conversion to physical store units has not been independently validated.

The next-day endpoint requires explicit planned `discount` and `holiday_flag` values. It derives calendar features from the forecast date and lag/rolling inputs from observed sales only. The separate historical-reconstruction endpoint does not forecast a future date.

### Supplier delay

The active V3 classifier is a Random Forest selected by validation ROC-AUC and evaluated on a date-ordered final test set. Its 50,000 simulated orders cover January 2024–December 2025; the split contains 34,979 training, 7,565 validation, and 7,456 test rows. At the API’s 0.50 threshold, test results were:

| Accuracy | Precision | Recall | F1 | ROC-AUC | PR-AUC |
|---:|---:|---:|---:|---:|---:|
| 0.4783 | 0.2980 | 0.6691 | 0.4124 | 0.5611 | 0.3187 |

The test confusion matrix contains 3,215 false positives. An always-delayed baseline has test F1 0.4297, slightly higher than the model’s F1. These metrics are weak and apply only to synthetic data; they do not establish real-world supplier performance. Validation analysis selected 0.45 for F1, but the deployed API retains 0.50.

## Windows installation and startup

Prerequisites: Python 3.11, Node.js/npm compatible with Vite 8, and Git. Run commands from the repository root in PowerShell.

### Backend

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn src.api.main:app --reload
```

The API listens at `http://127.0.0.1:8000`. On first startup, local SQLite tables are initialized and demo inventory is seeded without overwriting existing inventory rows. The database is local state and is excluded from Git.

### React frontend

In a second PowerShell window:

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Open the Vite URL shown in the terminal (normally `http://localhost:5173`). The frontend defaults to `http://127.0.0.1:8000`; set `VITE_API_BASE_URL` for another API origin. The backend’s `CORS_ORIGINS` setting defaults to the local Vite origins.

## API reference

All routes are served by the FastAPI application. See `/docs` for generated request schemas.

| Method and path | Purpose / inputs |
|---|---|
| `GET /` · `GET /health` | API welcome and health status |
| `GET /api/expiry/` | List batches with calculated expiry status |
| `POST /api/expiry/` | Add a batch: `sku`, `product_name`, `batch_number`, positive `quantity`, `expiry_date`; optional `category`, `store` |
| `DELETE /api/expiry/{product_id}` | Delete an expiry record |
| `POST /api/expiry/scan` | Multipart upload field `image`; JPG/JPEG/PNG/WEBP, up to 10 MiB. Returns OCR text and expiry/batch suggestions |
| `GET /api/demand/status` | Model and available demand-data identifiers |
| `GET /api/demand/predict?store_id=…&product_id=…` | Historical reconstruction for the latest stored row; not a future forecast |
| `POST /api/demand/forecast/next-day` | One-day forecast; JSON fields `store_id`, `product_id`, `discount`, `holiday_flag` (`0` or `1`). Discount must use the model data’s numeric scale |
| `GET /api/supplier-delay/` | Supplier model status and expected features |
| `POST /api/supplier-delay/predict` | V3 delay classification/probability; requires supplier/store/product/category, quantity, distance, reliability, capacity, promised days, weekday/month, festival flag, and transport risk |
| `GET /api/transfers/inventory` · `GET /api/transfers/` | Read inventory or transfer records |
| `POST /api/transfers/recommendations` | Generate rule-based transfer recommendations |
| `POST /api/transfers/` | Create a transfer proposal: product, donor/receiver stores, positive quantity, optional distance |
| `POST /api/transfers/{transfer_id}/approve` | Approve a pending transfer and update local inventory transactionally |
| `GET /api/what-if/inventory` | Read inventory used in planning scenarios |
| `POST /api/what-if/calculate` | Calculate scenario from baseline daily demand, demand change, target coverage, and lead-time buffer |

## Automated tests

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

For frontend tests and a production build:

```powershell
Set-Location frontend
npm.cmd test
npm.cmd run build
npm.cmd run lint
```

## Known limitations

- Demand data is frozen at June 25, 2024; forecasts are relative to that historical cutoff until the source data is refreshed.
- Demand evaluation uses observed lag history and does not demonstrate recursive multi-day performance or validated physical stock units.
- Supplier delay is trained on synthetic data and has weak test performance; it is experimental decision support, not validated for commercial decisions.
- Inventory is demo data in local SQLite, not connected to a live POS, warehouse, or supplier system.
- Automatic transfer recommendations use quantity and safety-stock rules; generated recommendations do not use verified route distances.
- What-if revenue and waste figures are explicitly planning estimates, not measured outcomes or model predictions.
- OCR output is a suggestion and can be wrong; users should verify dates and batch codes before saving.
- The API has no authentication or authorization and is intended for local development.

## Future improvements

- Refresh demand inputs with current, licensed POS data and known promotion/holiday schedules; validate forecasts with rolling-origin evaluation and calibrated uncertainty.
- Replace synthetic supplier records with consented operational delivery histories, then recalibrate and evaluate thresholds against business costs.
- Connect inventory and transfer planning to validated live stock, store-product mappings, and route-distance data.
- Add user authentication, role-based permissions, audit logs, model/data versioning, and monitoring.
- Improve OCR review workflows and collect verified corrections before expanding automated data entry.
