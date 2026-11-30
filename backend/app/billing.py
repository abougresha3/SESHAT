"""Monthly subscriptions. Uses Stripe Checkout when STRIPE_SECRET_KEY is set; otherwise a demo mode
that activates plans instantly (clearly flagged to the UI) so the product can be evaluated end to end."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import Design, User, now

PLANS = {
    "free": {
        "id": "free", "name": "Starter", "price": 0, "generations": 3,
        "formats": ["sketchup"], "cnc_dxf": False, "nesting": False,
        "features": ["3 AI designs / month", "SketchUp export", "3D preview & cut list", "Public library access"],
    },
    "pro": {
        "id": "pro", "name": "Pro", "price": 29, "generations": 40,
        "formats": ["rhino", "sketchup", "3dsmax"], "cnc_dxf": True, "nesting": True,
        "features": ["40 AI designs / month", "Rhino 3DM + Grasshopper, SketchUp, 3ds Max", "CNC DXF per part",
                     "Nested sheet layouts", "Parametric re-editing", "Private library"],
    },
    "studio": {
        "id": "studio", "name": "Studio", "price": 79, "generations": None,
        "formats": ["rhino", "sketchup", "3dsmax"], "cnc_dxf": True, "nesting": True,
        "features": ["Unlimited AI designs", "Everything in Pro", "Commercial production licence",
                     "Priority generation queue", "Publish to the public library"],
    },
}

STRIPE_KEY = os.getenv("STRIPE_SECRET_KEY")
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET")
STRIPE_PRICES = {"pro": os.getenv("STRIPE_PRICE_PRO"), "studio": os.getenv("STRIPE_PRICE_STUDIO")}
APP_URL = os.getenv("APP_URL", "http://localhost:8000")


def stripe_enabled() -> bool:
    return bool(STRIPE_KEY and all(STRIPE_PRICES.values()))


def plan_of(user: User | None) -> dict:
    if not user or (user.plan != "free" and user.subscription_status not in ("active", "trialing")):
        return PLANS["free"]
    return PLANS.get(user.plan, PLANS["free"])


def month_start() -> datetime:
    n = now()
    return datetime(n.year, n.month, 1, tzinfo=timezone.utc)


def usage(db: Session, user: User) -> dict:
    used = db.scalar(select(func.count()).select_from(Design).where(
        Design.user_id == user.id, Design.created_at >= month_start())) or 0
    limit = plan_of(user)["generations"]
    return {"used": used, "limit": limit, "remaining": None if limit is None else max(0, limit - used)}


def start_checkout(db: Session, user: User, plan: str) -> dict:
    if plan not in ("pro", "studio"):
        raise ValueError("Unknown plan")
    if not stripe_enabled():
        user.plan, user.subscription_status = plan, "active"
        user.current_period_end = now() + timedelta(days=30)
        db.commit()
        return {"url": f"/billing?success=1&plan={plan}", "demo": True}
    import stripe
    stripe.api_key = STRIPE_KEY
    if not user.stripe_customer_id:
        cust = stripe.Customer.create(email=user.email, name=user.name or None, metadata={"user_id": user.id})
        user.stripe_customer_id = cust.id
        db.commit()
    session = stripe.checkout.Session.create(
        mode="subscription", customer=user.stripe_customer_id,
        line_items=[{"price": STRIPE_PRICES[plan], "quantity": 1}],
        success_url=f"{APP_URL}/billing?success=1&plan={plan}", cancel_url=f"{APP_URL}/pricing?canceled=1",
        client_reference_id=str(user.id), metadata={"user_id": user.id, "plan": plan},
        subscription_data={"metadata": {"user_id": user.id, "plan": plan}},
    )
    return {"url": session.url, "demo": False}


def portal_or_cancel(db: Session, user: User) -> dict:
    if not stripe_enabled() or not user.stripe_customer_id:
        user.plan, user.subscription_status, user.current_period_end = "free", "canceled", None
        db.commit()
        return {"url": "/billing?canceled=1", "demo": True}
    import stripe
    stripe.api_key = STRIPE_KEY
    s = stripe.billing_portal.Session.create(customer=user.stripe_customer_id, return_url=f"{APP_URL}/billing")
    return {"url": s.url, "demo": False}


def handle_webhook(db: Session, payload: bytes, sig: str | None) -> None:
    import stripe
    event = stripe.Webhook.construct_event(payload, sig, STRIPE_WEBHOOK_SECRET)
    obj = event["data"]["object"]
    if event["type"] == "checkout.session.completed":
        user = db.get(User, int(obj["metadata"]["user_id"]))
        if user:
            user.plan = obj["metadata"]["plan"]
            user.subscription_status = "active"
            user.stripe_subscription_id = obj.get("subscription")
            db.commit()
    elif event["type"] in ("customer.subscription.updated", "customer.subscription.deleted"):
        user = db.scalar(select(User).where(User.stripe_customer_id == obj["customer"]))
        if user:
            status = "canceled" if event["type"].endswith("deleted") else obj["status"]
            user.subscription_status = status
            if obj.get("current_period_end"):
                user.current_period_end = datetime.fromtimestamp(obj["current_period_end"], tz=timezone.utc)
            plan = (obj.get("metadata") or {}).get("plan")
            if status == "canceled":
                user.plan = "free"
            elif plan:
                user.plan = plan
            db.commit()
