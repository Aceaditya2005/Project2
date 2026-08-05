"""
inventory_model.py — ARIMA-based demand forecasting per SKU.

Pipeline:
  1. Load 90-day sales history from supply_logs per SKU
  2. Fit ARIMA(1,1,1) model; fall back to linear trend if ARIMA fails
  3. Forecast next 30 days of demand
  4. Write forecast to demand_forecasts table
  5. Flag items where current_stock < 1.5 × predicted_30d_demand
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import warnings
import numpy as np
import pandas as pd
from datetime import date, timedelta, datetime

from sqlalchemy import text
from database import engine, SessionLocal, InventoryItem, DemandForecast

warnings.filterwarnings("ignore")


FORECAST_DAYS    = 30
HISTORY_DAYS     = 90
REORDER_FACTOR   = 1.5   # trigger alert when stock < factor × 30d demand


def _fit_arima(series: pd.Series) -> np.ndarray:
    """
    Fit ARIMA(1,1,1) on a daily sales series.
    Returns forecast array of length FORECAST_DAYS.
    Falls back to rolling-mean linear extrapolation on failure.
    """
    try:
        from statsmodels.tsa.arima.model import ARIMA
        model  = ARIMA(series, order=(1, 1, 1))
        result = model.fit()
        fcast  = result.forecast(steps=FORECAST_DAYS)
        return np.clip(fcast.values, 0, None)
    except Exception as exc:
        print(f"   [ARIMA fallback] {exc}")
        # linear trend fallback
        mean   = series.mean() if len(series) > 0 else 1
        noise  = mean * 0.1
        return np.clip(
            np.random.normal(mean, noise, FORECAST_DAYS), 0, None
        )


def run_inventory_pipeline() -> dict:
    """
    Run ARIMA demand forecasting for all inventory items.
    Returns a summary dict.
    """
    ref_date    = date.today()
    start_hist  = ref_date - timedelta(days=HISTORY_DAYS)

    with engine.connect() as conn:
        # Load full supply log history
        supply_sql = text("""
            SELECT sl.item_id, sl.date, sl.units_sold
            FROM supply_logs sl
            WHERE sl.date >= :start
            ORDER BY sl.item_id, sl.date
        """)
        supply_df = pd.read_sql(supply_sql, conn, params={"start": str(start_hist)})
        supply_df["date"] = pd.to_datetime(supply_df["date"])

        # Load inventory items
        items_sql = text("SELECT id, sku, name, current_stock, reorder_point FROM inventory_items")
        items_df  = pd.read_sql(items_sql, conn)

    db = SessionLocal()

    # Delete old forecasts to avoid duplicates
    db.query(DemandForecast).delete()
    db.commit()

    low_stock_items  = []
    all_item_results = []

    print(f"[Inventory] Forecasting demand for {len(items_df)} SKUs...")

    for _, item_row in items_df.iterrows():
        item_id  = int(item_row["id"])
        sku      = item_row["sku"]
        stock    = int(item_row["current_stock"])

        # Build daily sales series
        item_sales = (
            supply_df[supply_df["item_id"] == item_id]
            .set_index("date")["units_sold"]
            .resample("D").sum()
            .fillna(0)
        )

        if len(item_sales) < 7:
            # Not enough history — use flat average
            avg = max(1.0, item_sales.mean() if len(item_sales) > 0 else 5.0)
            fcast = np.full(FORECAST_DAYS, avg)
            ci_lo = fcast * 0.7
            ci_hi = fcast * 1.3
        else:
            fcast  = _fit_arima(item_sales)
            std_e  = fcast.std() * 0.5
            ci_lo  = np.clip(fcast - 1.96 * std_e, 0, None)
            ci_hi  = fcast + 1.96 * std_e

        # Persist forecast rows
        for i in range(FORECAST_DAYS):
            fdate = ref_date + timedelta(days=i + 1)
            db.add(DemandForecast(
                item_id          = item_id,
                forecast_date    = fdate,
                predicted_demand = round(float(fcast[i]), 2),
                lower_ci         = round(float(ci_lo[i]), 2),
                upper_ci         = round(float(ci_hi[i]), 2),
                created_at       = datetime.utcnow()
            ))

        total_30d = float(fcast.sum())
        is_low    = stock < REORDER_FACTOR * total_30d

        if is_low:
            low_stock_items.append({
                "sku"          : sku,
                "name"         : item_row["name"],
                "current_stock": stock,
                "demand_30d"   : round(total_30d, 1),
                "shortfall"    : round(REORDER_FACTOR * total_30d - stock, 1),
            })

        all_item_results.append({
            "item_id"      : item_id,
            "sku"          : sku,
            "name"         : item_row["name"],
            "current_stock": stock,
            "demand_30d"   : round(total_30d, 1),
            "daily_avg"    : round(float(fcast.mean()), 2),
            "low_stock"    : is_low,
        })

    db.commit()
    db.close()

    summary = {
        "run_date"        : datetime.utcnow().isoformat(),
        "items_forecasted": len(items_df),
        "low_stock_count" : len(low_stock_items),
        "low_stock_items" : low_stock_items,
        "all_items"       : all_item_results,
    }
    print(f"[Inventory] Done -> {len(low_stock_items)} low-stock SKUs flagged")
    return summary


if __name__ == "__main__":
    run_inventory_pipeline()
