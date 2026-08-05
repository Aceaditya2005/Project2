"""
churn_model.py — Random Forest churn classifier.

Pipeline:
  1. Build feature matrix via SQL window queries (feature_engineering.py)
  2. Train RandomForestClassifier on synthetic ground-truth labels
  3. Predict churn risk score (0.0–1.0) for every customer
  4. Update customers.churn_risk_score + customers.account_status in the DB
  5. Write a row to churn_predictions for audit history
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
import pandas as pd
from datetime import datetime

from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline
from sklearn.model_selection import cross_val_score

from database import SessionLocal, Customer, ChurnPrediction
from ml.feature_engineering import build_feature_matrix, FEATURE_COLS


def run_churn_pipeline() -> dict:
    """
    Train the churn model and write predictions back to the database.
    Returns a summary dict with stats about the run.
    """
    print("[Churn] Building feature matrix from SQL...")
    df = build_feature_matrix()

    X = df[FEATURE_COLS].values
    y = df["true_label"].values

    print(f"[Churn] {len(df)} customers | {y.sum()} labelled at-risk/churned")

    # ── Train model ───────────────────────────────────────────────────────────
    model = Pipeline([
        ("scaler", StandardScaler()),
        ("clf",    RandomForestClassifier(
            n_estimators      = 300,
            max_depth         = 6,
            min_samples_leaf  = 4,
            class_weight      = "balanced",
            random_state      = 42,
            n_jobs            = -1
        ))
    ])

    # Quick cross-validation for logging
    cv_scores = cross_val_score(model, X, y, cv=5, scoring="roc_auc")
    print(f"[Churn] CV ROC-AUC: {cv_scores.mean():.3f} ± {cv_scores.std():.3f}")

    model.fit(X, y)

    # ── Predict ───────────────────────────────────────────────────────────────
    risk_scores = model.predict_proba(X)[:, 1]   # probability of churn class

    df["risk_score"] = risk_scores
    df["risk_label"] = pd.cut(
        df["risk_score"],
        bins   = [-0.001, 0.35, 0.65, 1.001],
        labels = ["low", "medium", "high"]
    )

    # ── Write back to DB ──────────────────────────────────────────────────────
    print("[Churn] Writing predictions to database...")
    db  = SessionLocal()
    run = datetime.utcnow()

    for _, row in df.iterrows():
        cid   = int(row["customer_id"])
        score = float(row["risk_score"])
        label = str(row["risk_label"])

        # Derive account_status from risk label
        if label == "high":
            status = "at_risk"
        elif label == "medium":
            status = "at_risk"
        else:
            status = "healthy"

        # Update customer record
        cust = db.query(Customer).filter(Customer.id == cid).first()
        if cust:
            cust.churn_risk_score = round(score, 4)
            cust.account_status   = status

        # Append to audit history
        pred = ChurnPrediction(
            customer_id = cid,
            run_date    = run,
            risk_score  = round(score, 4),
            risk_label  = label
        )
        db.add(pred)

    db.commit()
    db.close()

    high_risk = int((df["risk_label"] == "high").sum())
    med_risk  = int((df["risk_label"] == "medium").sum())
    low_risk  = int((df["risk_label"] == "low").sum())

    summary = {
        "run_date"    : run.isoformat(),
        "total"       : len(df),
        "high_risk"   : high_risk,
        "medium_risk" : med_risk,
        "low_risk"    : low_risk,
        "cv_roc_auc"  : round(float(cv_scores.mean()), 4),
    }
    print(f"[Churn] Done -> High:{high_risk} | Med:{med_risk} | Low:{low_risk}")
    return summary


if __name__ == "__main__":
    run_churn_pipeline()
