"""
database.py — SQLAlchemy ORM models + engine setup (SQLite)
"""
from sqlalchemy import (
    create_engine, Column, Integer, String, Float, Boolean,
    DateTime, Date, ForeignKey, Text
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
from datetime import datetime

DATABASE_URL = "sqlite:///./churn_predictor.db"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# ─── Models ──────────────────────────────────────────────────────────────────

class Customer(Base):
    __tablename__ = "customers"

    id              = Column(Integer, primary_key=True, index=True)
    name            = Column(String(120), nullable=False)
    email           = Column(String(180), unique=True, nullable=False)
    company         = Column(String(120))
    segment         = Column(String(40))          # SMB | Mid-Market | Enterprise
    country         = Column(String(60))
    account_status  = Column(String(20), default="healthy")  # healthy | at_risk | churned
    churn_risk_score= Column(Float, default=0.0)   # 0.0 – 1.0
    created_at      = Column(DateTime, default=datetime.utcnow)

    subscriptions   = relationship("Subscription",    back_populates="customer", cascade="all, delete-orphan")
    billing_cycles  = relationship("BillingCycle",    back_populates="customer", cascade="all, delete-orphan")
    support_tickets = relationship("SupportTicket",   back_populates="customer", cascade="all, delete-orphan")
    login_events    = relationship("LoginEvent",      back_populates="customer", cascade="all, delete-orphan")
    churn_preds     = relationship("ChurnPrediction", back_populates="customer", cascade="all, delete-orphan")


class Subscription(Base):
    __tablename__ = "subscriptions"

    id          = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    plan        = Column(String(40))       # Starter | Growth | Pro | Enterprise
    mrr         = Column(Float)            # Monthly Recurring Revenue in USD
    start_date  = Column(Date)
    status      = Column(String(20), default="active")  # active | cancelled | paused

    customer    = relationship("Customer", back_populates="subscriptions")


class BillingCycle(Base):
    __tablename__ = "billing_cycles"

    id          = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    month       = Column(Date)             # First day of billing month
    amount_due  = Column(Float)
    amount_paid = Column(Float)
    days_late   = Column(Integer, default=0)  # 0 = on-time

    customer    = relationship("Customer", back_populates="billing_cycles")


class SupportTicket(Base):
    __tablename__ = "support_tickets"

    id          = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    created_at  = Column(DateTime)
    severity    = Column(String(20))      # low | medium | high | critical
    resolved    = Column(Boolean, default=False)
    subject     = Column(Text)

    customer    = relationship("Customer", back_populates="support_tickets")


class LoginEvent(Base):
    __tablename__ = "login_events"

    id                   = Column(Integer, primary_key=True)
    customer_id          = Column(Integer, ForeignKey("customers.id"), nullable=False)
    logged_in_at         = Column(DateTime)
    session_duration_min = Column(Float)

    customer             = relationship("Customer", back_populates="login_events")


class InventoryItem(Base):
    __tablename__ = "inventory_items"

    id            = Column(Integer, primary_key=True)
    sku           = Column(String(20), unique=True, nullable=False)
    name          = Column(String(120), nullable=False)
    category      = Column(String(60))
    current_stock = Column(Integer, default=0)
    reorder_point = Column(Integer, default=50)
    unit_cost     = Column(Float)

    supply_logs       = relationship("SupplyLog",       back_populates="item", cascade="all, delete-orphan")
    demand_forecasts  = relationship("DemandForecast",  back_populates="item", cascade="all, delete-orphan")


class SupplyLog(Base):
    __tablename__ = "supply_logs"

    id             = Column(Integer, primary_key=True)
    item_id        = Column(Integer, ForeignKey("inventory_items.id"), nullable=False)
    date           = Column(Date)
    units_received = Column(Integer, default=0)
    units_sold     = Column(Integer, default=0)

    item           = relationship("InventoryItem", back_populates="supply_logs")


class DemandForecast(Base):
    __tablename__ = "demand_forecasts"

    id               = Column(Integer, primary_key=True)
    item_id          = Column(Integer, ForeignKey("inventory_items.id"), nullable=False)
    forecast_date    = Column(Date)
    predicted_demand = Column(Float)
    lower_ci         = Column(Float)
    upper_ci         = Column(Float)
    created_at       = Column(DateTime, default=datetime.utcnow)

    item             = relationship("InventoryItem", back_populates="demand_forecasts")


class ChurnPrediction(Base):
    __tablename__ = "churn_predictions"

    id          = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    run_date    = Column(DateTime, default=datetime.utcnow)
    risk_score  = Column(Float)
    risk_label  = Column(String(20))   # low | medium | high

    customer    = relationship("Customer", back_populates="churn_preds")


# ─── Helpers ─────────────────────────────────────────────────────────────────

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def create_tables():
    Base.metadata.create_all(bind=engine)
