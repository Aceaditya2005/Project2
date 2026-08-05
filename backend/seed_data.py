"""
seed_data.py — Generate realistic synthetic data for 200 customers,
12 months of billing/login/ticket history, and 30 SKUs with supply logs.
Run once before starting the server.
"""
import random
import sys
import os
from datetime import date, datetime, timedelta

# Allow running from the backend directory
sys.path.insert(0, os.path.dirname(__file__))

from faker import Faker
from database import (
    create_tables, SessionLocal,
    Customer, Subscription, BillingCycle, SupportTicket,
    LoginEvent, InventoryItem, SupplyLog
)

fake = Faker()
random.seed(42)
Faker.seed(42)

# ─── Config ──────────────────────────────────────────────────────────────────
NUM_CUSTOMERS  = 200
NUM_SKUS       = 30
HISTORY_MONTHS = 12
BASE_DATE      = date(2025, 8, 1)   # Start of history

PLANS = {
    "Starter":    {"mrr": (49,  99),  "weight": 40},
    "Growth":     {"mrr": (199, 399), "weight": 30},
    "Pro":        {"mrr": (499, 799), "weight": 20},
    "Enterprise": {"mrr": (999, 4999),"weight": 10},
}
SEGMENTS     = ["SMB", "SMB", "Mid-Market", "Mid-Market", "Enterprise"]
SEVERITIES   = ["low", "low", "medium", "medium", "high", "critical"]
CATEGORIES   = ["Electronics", "Apparel", "Home & Kitchen", "Beauty", "Sports", "Food & Beverage"]

# Churn profile weights: most customers healthy, some at-risk, few churned
CHURN_PROFILES = ["healthy"] * 120 + ["at_risk"] * 55 + ["churned"] * 25


def random_date_in_month(year: int, month: int) -> date:
    first = date(year, month, 1)
    if month == 12:
        last = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        last = date(year, month + 1, 1) - timedelta(days=1)
    return first + timedelta(days=random.randint(0, (last - first).days))


def months_range():
    """Yield (year, month) tuples for HISTORY_MONTHS months starting BASE_DATE."""
    y, m = BASE_DATE.year, BASE_DATE.month
    for _ in range(HISTORY_MONTHS):
        yield y, m
        m += 1
        if m > 12:
            m = 1
            y += 1


def seed():
    print("Creating tables...")
    create_tables()
    db = SessionLocal()

    # ── Check if already seeded ──────────────────────────────────────────────
    if db.query(Customer).count() > 0:
        print("Database already seeded. Skipping.")
        db.close()
        return

    print(f"Seeding {NUM_CUSTOMERS} customers...")

    # ── Customers & Subscriptions ────────────────────────────────────────────
    plans_list = list(PLANS.keys())
    plan_weights = [PLANS[p]["weight"] for p in plans_list]

    customers = []
    for i in range(NUM_CUSTOMERS):
        profile = CHURN_PROFILES[i]
        segment = random.choice(SEGMENTS)
        plan    = random.choices(plans_list, weights=plan_weights)[0]
        mrr_lo, mrr_hi = PLANS[plan]["mrr"]
        mrr     = round(random.uniform(mrr_lo, mrr_hi), 2)

        c = Customer(
            name           = fake.name(),
            email          = fake.unique.email(),
            company        = fake.company(),
            segment        = segment,
            country        = fake.country(),
            account_status = profile,
            churn_risk_score = 0.0,
            created_at     = datetime.combine(
                BASE_DATE - timedelta(days=random.randint(30, 730)), datetime.min.time()
            )
        )
        db.add(c)
        db.flush()  # get c.id

        sub_status = "active" if profile != "churned" else "cancelled"
        sub = Subscription(
            customer_id = c.id,
            plan        = plan,
            mrr         = mrr,
            start_date  = c.created_at.date(),
            status      = sub_status
        )
        db.add(sub)

        # ── Billing Cycles ───────────────────────────────────────────────────
        for y, m in months_range():
            days_late = 0
            amount_paid = mrr
            if profile == "at_risk":
                days_late   = random.choices([0, 5, 15, 30], weights=[50, 25, 15, 10])[0]
                amount_paid = mrr if random.random() > 0.1 else mrr * random.uniform(0.7, 0.95)
            elif profile == "churned":
                days_late   = random.choices([0, 10, 30, 60], weights=[20, 30, 30, 20])[0]
                amount_paid = mrr if random.random() > 0.3 else mrr * random.uniform(0.4, 0.9)

            bc = BillingCycle(
                customer_id = c.id,
                month       = date(y, m, 1),
                amount_due  = mrr,
                amount_paid = round(amount_paid, 2),
                days_late   = days_late
            )
            db.add(bc)

        # ── Support Tickets ──────────────────────────────────────────────────
        if profile == "healthy":
            ticket_count = random.randint(0, 3)
        elif profile == "at_risk":
            ticket_count = random.randint(3, 10)
        else:
            ticket_count = random.randint(5, 20)

        for _ in range(ticket_count):
            t = SupportTicket(
                customer_id = c.id,
                created_at  = fake.date_time_between(
                    start_date=datetime.combine(BASE_DATE, datetime.min.time()),
                    end_date="now"
                ),
                severity    = random.choice(SEVERITIES),
                resolved    = random.random() > (0.2 if profile == "healthy" else 0.5),
                subject     = fake.sentence(nb_words=6)
            )
            db.add(t)

        # ── Login Events ─────────────────────────────────────────────────────
        if profile == "healthy":
            logins_per_month = random.randint(8, 30)
            avg_session      = random.uniform(20, 90)
        elif profile == "at_risk":
            logins_per_month = random.randint(1, 8)
            avg_session      = random.uniform(5, 25)
        else:
            logins_per_month = random.randint(0, 3)
            avg_session      = random.uniform(1, 10)

        for y, m in months_range():
            count = max(0, int(random.gauss(logins_per_month, 3)))
            for _ in range(count):
                login_dt = fake.date_time_between(
                    start_date=datetime.combine(date(y, m, 1), datetime.min.time()),
                    end_date=datetime.combine(
                        date(y, m, 28), datetime.min.time()
                    )
                )
                le = LoginEvent(
                    customer_id          = c.id,
                    logged_in_at         = login_dt,
                    session_duration_min = round(max(0.5, random.gauss(avg_session, 10)), 2)
                )
                db.add(le)

        customers.append(c)

    db.commit()
    print("Customers seeded.")

    # ── Inventory Items & Supply Logs ────────────────────────────────────────
    print(f"Seeding {NUM_SKUS} inventory SKUs...")

    items = []
    for i in range(NUM_SKUS):
        sku      = f"SKU-{1000 + i}"
        category = random.choice(CATEGORIES)
        name     = f"{fake.word().capitalize()} {category.split()[0]} {fake.word().capitalize()}"
        item = InventoryItem(
            sku           = sku,
            name          = name[:60],
            category      = category,
            current_stock = random.randint(10, 500),
            reorder_point = random.randint(30, 100),
            unit_cost     = round(random.uniform(5, 250), 2)
        )
        db.add(item)
        db.flush()
        items.append(item)

        # Generate daily supply log (sampled every ~3 days)
        base_demand  = random.randint(3, 40)   # average daily units sold
        trend        = random.choice([-0.05, 0, 0, 0.05, 0.10])  # monthly trend
        for y, m in months_range():
            days_in_month = 28
            for day in range(1, days_in_month + 1, random.randint(1, 3)):
                month_idx  = list(months_range()).index((y, m))
                demand_adj = base_demand * (1 + trend * month_idx)
                units_sold = max(0, int(random.gauss(demand_adj, demand_adj * 0.2)))
                units_recv = random.choices([0, 0, 0, random.randint(20, 150)], weights=[70, 10, 10, 10])[0]
                sl = SupplyLog(
                    item_id        = item.id,
                    date           = date(y, m, min(day, 28)),
                    units_received = units_recv,
                    units_sold     = units_sold
                )
                db.add(sl)

    db.commit()
    print("Inventory seeded.")
    db.close()
    print("[OK] Seeding complete!")


if __name__ == "__main__":
    seed()
