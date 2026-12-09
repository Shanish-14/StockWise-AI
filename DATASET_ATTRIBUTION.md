# Dataset attribution

## Original dataset

- **Dataset:** FreshRetailNet-50K
- **Publisher / data developer:** Dingdong-Inc
- **Source:** [Dingdong-Inc/FreshRetailNet-50K on Hugging Face](https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-50K)
- **License:** [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/)

The dataset card identifies Dingdong-Inc as the data developer and specifies CC BY 4.0. That license requires appropriate credit, a link to the license, and an indication of changes; attribution must not imply endorsement. The dataset card also recommends citing the associated technical report: Wang et al., *FreshRetailNet-50K: A Stockout-Annotated Censored Demand Dataset for Latent Demand Recovery and Forecasting in Fresh Retail* ([arXiv:2505.16319](https://arxiv.org/abs/2505.16319)).

## Derived dataset

- **File:** `data/processed/forecasting_features.parquet`
- **Purpose:** Provides features used by StockWise AI's Demand Forecasting feature.

The project derives this file from `data/raw/demand/train.parquet` in two steps:

1. `src/forecasting/prepare_data.py` selects `store_id`, `product_id`, `dt`, `sale_amount`, `discount`, and `holiday_flag`; converts `dt` to datetime; sorts by store, product, and date; derives `day_of_week`, `month`, and `is_weekend`; renames `sale_amount` to `demand`; and writes the selected and derived columns to `data/processed/forecasting_data.parquet`.
2. `src/forecasting/create_lag_features.py` groups by store and product, adds `lag_1`, `lag_7`, and `lag_14` demand features plus a seven-row rolling mean shifted to use prior observations, drops rows containing missing values, and writes `data/processed/forecasting_features.parquet`.

This is a processed derivative of FreshRetailNet-50K, not an unmodified copy. StockWise AI is an independent project and is not endorsed by Dingdong-Inc or the dataset's publishers.
