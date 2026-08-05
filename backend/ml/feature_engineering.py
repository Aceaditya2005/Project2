"""
feature_engineering.py — Extract windowed rolling features from the SQL database.

Uses raw SQL window-style aggregations via pandas + SQLAlchemy to build
the feature matrix for the churn classification model.

Key features extracted:
  - logins_last_30d           : login count in the last 30 days
  - logins_last_90d           : login count in the last 90 days
  - avg_session_last_30d      : average session duration (minutes) last 30 days
  - support_tickets_last_60d  : support ticket count in the last 60 days
  - high_sev_tickets_last_60d : count of high/critical tickets last 60 days
  - billing_days_late_avg     : average payment delay across billing cycles
  - billing_shortfall_pct     : % of months with underpayment
  - months_since_last_login   : recency signal
  - tenure_months             : how long the customer has been with us
  - plan_mrr                  : subscription value (proxy for commitment)
  - true_label                : ground-truth (healthy=0, at_risk/churned=1)
"""
import pandas as pd
from datetime import date, timedelta
from sqlalchemy import text
from database import engine


REF_DATE = date.today()


def build_feature_matrix() -> pd.DataFrame:
    """Return a DataFrame with one row per customer and all features + label."""

    with engine.connect() as conn:

        # ── Login features ────────────────────────────────────────────────────
        logins_sql = text("""
            SELECT
                c.id                                                   AS customer_id,
                COALESCE(SUM(CASE WHEN DATE(le.logged_in_at) >= :d30
                                  THEN 1 ELSE 0 END), 0)               AS logins_last_30d,
                COALESCE(SUM(CASE WHEN DATE(le.logged_in_at) >= :d90
                                  THEN 1 ELSE 0 END), 0)               AS logins_last_90d,
                COALESCE(AVG(CASE WHEN DATE(le.logged_in_at) >= :d30
                                  THEN le.session_duration_min END), 0) AS avg_session_last_30d,
                COALESCE(
                    CAST(
                        (julianday(:today) - julianday(MAX(DATE(le.logged_in_at))))
                        / 30.0 AS REAL
                    ), 999
                )                                                       AS months_since_last_login
            FROM customers c
            LEFT JOIN login_events le ON le.customer_id = c.id
            GROUP BY c.id
        """)
        logins_df = pd.read_sql(logins_sql, conn, params={
            "d30":   str(REF_DATE - timedelta(days=30)),
            "d90":   str(REF_DATE - timedelta(days=90)),
            "today": str(REF_DATE),
        })

        # ── Support ticket features ──────────────────────────────────────────
        tickets_sql = text("""
            SELECT
                c.id                                                         AS customer_id,
                COALESCE(SUM(CASE WHEN DATE(st.created_at) >= :d60
                                  THEN 1 ELSE 0 END), 0)                     AS support_tickets_last_60d,
                COALESCE(SUM(CASE WHEN DATE(st.created_at) >= :d60
                                   AND st.severity IN ('high','critical')
                                  THEN 1 ELSE 0 END), 0)                     AS high_sev_tickets_last_60d
            FROM customers c
            LEFT JOIN support_tickets st ON st.customer_id = c.id
            GROUP BY c.id
        """)
        tickets_df = pd.read_sql(tickets_sql, conn, params={
            "d60": str(REF_DATE - timedelta(days=60)),
        })

        # ── Billing features ─────────────────────────────────────────────────
        billing_sql = text("""
            SELECT
                c.id                                                     AS customer_id,
                COALESCE(AVG(bc.days_late), 0)                           AS billing_days_late_avg,
                COALESCE(
                    SUM(CASE WHEN bc.amount_paid < bc.amount_due THEN 1.0 ELSE 0.0 END)
                    / NULLIF(COUNT(bc.id), 0), 0
                )                                                         AS billing_shortfall_pct
            FROM customers c
            LEFT JOIN billing_cycles bc ON bc.customer_id = c.id
            GROUP BY c.id
        """)
        billing_df = pd.read_sql(billing_sql, conn)

        # ── Customer/subscription base ────────────────────────────────────────
        base_sql = text("""
            SELECT
                c.id                                          AS customer_id,
                COALESCE(s.mrr, 0)                            AS plan_mrr,
                CAST(
                    (julianday(:today) - julianday(DATE(c.created_at)))
                    / 30.0 AS REAL
                )                                             AS tenure_months,
                c.account_status,
                c.segment,
                c.name,
                c.email
            FROM customers c
            LEFT JOIN subscriptions s ON s.customer_id = c.id
        """)
        base_df = pd.read_sql(base_sql, conn, params={"today": str(REF_DATE)})

    # ── Merge all feature frames ──────────────────────────────────────────────
    df = (base_df
          .merge(logins_df,  on="customer_id", how="left")
          .merge(tickets_df, on="customer_id", how="left")
          .merge(billing_df, on="customer_id", how="left"))

    # ── Encode categorical features ───────────────────────────────────────────
    seg_map = {"SMB": 0, "Mid-Market": 1, "Enterprise": 2}
    df["segment_enc"] = df["segment"].map(seg_map).fillna(0)

    # ── Ground-truth label (1 = at_risk or churned) ───────────────────────────
    df["true_label"] = (df["account_status"].isin(["at_risk", "churned"])).astype(int)

    df = df.fillna(0)
    return df


FEATURE_COLS = [
    "logins_last_30d",
    "logins_last_90d",
    "avg_session_last_30d",
    "support_tickets_last_60d",
    "high_sev_tickets_last_60d",
    "billing_days_late_avg",
    "billing_shortfall_pct",
    "months_since_last_login",
    "tenure_months",
    "plan_mrr",
    "segment_enc",
]
