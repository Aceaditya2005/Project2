"""
main.py — FastAPI application.

Endpoints:
  GET  /api/metrics          KPI summary for the dashboard header
  GET  /api/churn            Customer churn risk list (paginated, sorted by score)
  GET  /api/churn/trend      Historical churn score trend per customer (last 6 runs)
  GET  /api/inventory        Inventory items with forecasts & alert flags
  GET  /api/mrr-trend        Monthly MRR over last 12 months
  GET  /api/login-trend      Total logins per month (usage health)
  POST /api/pipeline/run     Trigger full ML pipeline (churn + inventory)

Static files: serves frontend/ at root /
"""
import os
import sys
import threading
from datetime import date, timedelta
from typing import Optional

sys.path.insert(0, os.path.dirname(__file__))

from fastapi import FastAPI, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from sqlalchemy import text, func

from database import get_db, engine, SessionLocal
from database import (
    Customer, Subscription, BillingCycle, LoginEvent,
    InventoryItem, DemandForecast, ChurnPrediction
)

# ─── App Setup ────────────────────────────────────────────────────────────────
app = FastAPI(title="Churn & Inventory Predictor API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Pipeline run state (simple in-memory flag)
_pipeline_state = {"running": False, "last_run": None, "last_result": None}


# ─── API Routes ───────────────────────────────────────────────────────────────

@app.get("/api/metrics")
def get_metrics(db: Session = Depends(get_db)):
    """KPI summary: total customers, MRR, at-risk count, low-stock count."""
    total_customers = db.query(Customer).count()

    at_risk_count   = db.query(Customer).filter(
        Customer.account_status.in_(["at_risk"])
    ).count()

    churned_count   = db.query(Customer).filter(
        Customer.account_status == "churned"
    ).count()

    # Total MRR from active subscriptions
    mrr_row = db.execute(text(
        "SELECT COALESCE(SUM(mrr), 0) FROM subscriptions WHERE status='active'"
    )).scalar()
    total_mrr = round(float(mrr_row), 2)

    # Low stock items
    today = date.today()
    low_stock_sql = text("""
        SELECT COUNT(DISTINCT ii.id) FROM inventory_items ii
        JOIN (
            SELECT item_id, SUM(predicted_demand) AS demand_30d
            FROM demand_forecasts
            WHERE forecast_date BETWEEN :d1 AND :d2
            GROUP BY item_id
        ) f ON f.item_id = ii.id
        WHERE ii.current_stock < 1.5 * f.demand_30d
    """)
    low_stock = db.execute(low_stock_sql, {
        "d1": str(today),
        "d2": str(today + timedelta(days=30))
    }).scalar() or 0

    avg_churn_risk = db.execute(text(
        "SELECT COALESCE(AVG(churn_risk_score), 0) FROM customers"
    )).scalar()

    return {
        "total_customers" : total_customers,
        "at_risk_count"   : at_risk_count,
        "churned_count"   : churned_count,
        "total_mrr"       : total_mrr,
        "low_stock_count" : int(low_stock),
        "avg_churn_risk"  : round(float(avg_churn_risk), 3),
        "pipeline_state"  : _pipeline_state,
    }


@app.get("/api/churn")
def get_churn_list(
    limit:  int = Query(50, ge=1, le=200),
    offset: int = Query(0,  ge=0),
    status: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """Return customers sorted by churn risk score descending."""
    q = (
        db.query(Customer, Subscription)
        .outerjoin(Subscription, Subscription.customer_id == Customer.id)
        .order_by(Customer.churn_risk_score.desc())
    )
    if status:
        q = q.filter(Customer.account_status == status)

    total = q.count()
    rows  = q.offset(offset).limit(limit).all()

    result = []
    for cust, sub in rows:
        result.append({
            "id"              : cust.id,
            "name"            : cust.name,
            "company"         : cust.company,
            "email"           : cust.email,
            "segment"         : cust.segment,
            "account_status"  : cust.account_status,
            "churn_risk_score": cust.churn_risk_score,
            "plan"            : sub.plan if sub else "—",
            "mrr"             : sub.mrr  if sub else 0,
        })

    return {"total": total, "customers": result}


@app.get("/api/churn/trend")
def get_churn_trend(db: Session = Depends(get_db)):
    """
    Return churn score history for the top 8 at-risk customers
    across the last 6 pipeline runs.
    """
    # Get top 8 at-risk customers
    top_customers = (
        db.query(Customer)
        .filter(Customer.account_status.in_(["at_risk", "churned"]))
        .order_by(Customer.churn_risk_score.desc())
        .limit(8)
        .all()
    )
    if not top_customers:
        top_customers = (
            db.query(Customer)
            .order_by(Customer.churn_risk_score.desc())
            .limit(8)
            .all()
        )

    cids = [c.id for c in top_customers]

    # Get last 6 distinct run dates
    run_dates = (
        db.query(ChurnPrediction.run_date)
        .filter(ChurnPrediction.customer_id.in_(cids))
        .distinct()
        .order_by(ChurnPrediction.run_date.desc())
        .limit(6)
        .all()
    )
    run_dates = sorted([r[0] for r in run_dates])

    series = []
    for cust in top_customers:
        scores = []
        for rd in run_dates:
            pred = (
                db.query(ChurnPrediction)
                .filter(
                    ChurnPrediction.customer_id == cust.id,
                    ChurnPrediction.run_date    == rd
                )
                .first()
            )
            scores.append(round(pred.risk_score, 3) if pred else 0.0)
        series.append({
            "customer"  : cust.name,
            "id"        : cust.id,
            "scores"    : scores,
        })

    labels = [rd.strftime("%b %d %H:%M") for rd in run_dates]
    return {"labels": labels, "series": series}


@app.get("/api/inventory")
def get_inventory(db: Session = Depends(get_db)):
    """Inventory items with 30-day demand forecast and alert flags."""
    today = date.today()
    in_30 = today + timedelta(days=30)

    sql = text("""
        SELECT
            ii.id, ii.sku, ii.name, ii.category,
            ii.current_stock, ii.reorder_point, ii.unit_cost,
            COALESCE(f.demand_30d, 0)  AS demand_30d,
            COALESCE(f.daily_avg,  0)  AS daily_avg
        FROM inventory_items ii
        LEFT JOIN (
            SELECT item_id,
                   SUM(predicted_demand)  AS demand_30d,
                   AVG(predicted_demand)  AS daily_avg
            FROM demand_forecasts
            WHERE forecast_date BETWEEN :d1 AND :d2
            GROUP BY item_id
        ) f ON f.item_id = ii.id
        ORDER BY (ii.current_stock - 1.5 * COALESCE(f.demand_30d, 0)) ASC
    """)
    rows = db.execute(sql, {"d1": str(today), "d2": str(in_30)}).fetchall()

    items = []
    for r in rows:
        demand_30d = float(r.demand_30d)
        items.append({
            "id"           : r.id,
            "sku"          : r.sku,
            "name"         : r.name,
            "category"     : r.category,
            "current_stock": r.current_stock,
            "reorder_point": r.reorder_point,
            "unit_cost"    : float(r.unit_cost),
            "demand_30d"   : round(demand_30d, 1),
            "daily_avg"    : round(float(r.daily_avg), 2),
            "low_stock"    : r.current_stock < 1.5 * demand_30d,
            "days_of_stock": round(
                r.current_stock / max(float(r.daily_avg), 0.01), 1
            ),
        })
    return {"items": items}


@app.get("/api/mrr-trend")
def get_mrr_trend(db: Session = Depends(get_db)):
    """Monthly total MRR (sum of billing amounts paid) over last 12 months."""
    sql = text("""
        SELECT
            strftime('%Y-%m', bc.month) AS ym,
            ROUND(SUM(bc.amount_paid), 2) AS mrr
        FROM billing_cycles bc
        GROUP BY ym
        ORDER BY ym DESC
        LIMIT 12
    """)
    rows = db.execute(sql).fetchall()
    rows = list(reversed(rows))
    return {
        "labels": [r.ym for r in rows],
        "values": [float(r.mrr) for r in rows],
    }


@app.get("/api/login-trend")
def get_login_trend(db: Session = Depends(get_db)):
    """Total logins per month (usage health indicator)."""
    sql = text("""
        SELECT
            strftime('%Y-%m', le.logged_in_at) AS ym,
            COUNT(*) AS logins
        FROM login_events le
        GROUP BY ym
        ORDER BY ym DESC
        LIMIT 12
    """)
    rows = db.execute(sql).fetchall()
    rows = list(reversed(rows))
    return {
        "labels": [r.ym for r in rows],
        "values": [int(r.logins) for r in rows],
    }


# ─── Pipeline Trigger ─────────────────────────────────────────────────────────

def _run_pipeline_bg():
    """Run ML pipeline in a background thread."""
    _pipeline_state["running"] = True
    try:
        from ml.churn_model     import run_churn_pipeline
        from ml.inventory_model import run_inventory_pipeline

        churn_result     = run_churn_pipeline()
        inventory_result = run_inventory_pipeline()

        _pipeline_state["last_result"] = {
            "churn"    : churn_result,
            "inventory": {
                "items_forecasted": inventory_result["items_forecasted"],
                "low_stock_count" : inventory_result["low_stock_count"],
            }
        }
        _pipeline_state["last_run"] = churn_result["run_date"]
    except Exception as e:
        _pipeline_state["last_result"] = {"error": str(e)}
        print(f"[Pipeline ERROR] {e}")
    finally:
        _pipeline_state["running"] = False


@app.post("/api/pipeline/run")
def trigger_pipeline():
    """Trigger the ML pipeline (churn + inventory) in a background thread."""
    if _pipeline_state["running"]:
        return {"status": "already_running", "message": "Pipeline is already running."}

    t = threading.Thread(target=_run_pipeline_bg, daemon=True)
    t.start()
    return {"status": "started", "message": "ML pipeline started in background."}


@app.get("/api/pipeline/status")
def pipeline_status():
    return _pipeline_state


# ─── Static File Serving ──────────────────────────────────────────────────────

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FRONTEND_DIR = os.path.join(ROOT_DIR, "frontend") if os.path.isfile(os.path.join(ROOT_DIR, "frontend", "index.html")) else ROOT_DIR
CSS_DIR = os.path.join(FRONTEND_DIR, "css")
JS_DIR  = os.path.join(FRONTEND_DIR, "js")

if os.path.isdir(FRONTEND_DIR):
    if os.path.isdir(CSS_DIR):
        app.mount("/css", StaticFiles(directory=CSS_DIR), name="css")
    if os.path.isdir(JS_DIR):
        app.mount("/js",  StaticFiles(directory=JS_DIR),  name="js")

    @app.get("/")
    def serve_root():
        return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        target = os.path.join(FRONTEND_DIR, full_path)
        if os.path.isfile(target):
            return FileResponse(target)
        return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))

