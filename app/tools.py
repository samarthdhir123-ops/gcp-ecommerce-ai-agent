"""E-commerce action tools with deterministic business guardrails.

These exact Python functions are called both by Gemini Function Calling
(when GEMINI_API_KEY is set) and by the local deterministic agent mode.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from app import config, db


def _normalize_order_id(order_id: str) -> str:
    return str(order_id).strip().lstrip("#")


def track_order(order_id: str) -> dict[str, Any]:
    """Fetch live tracking details for an order ID (e.g. '1042')."""
    clean_id = _normalize_order_id(order_id)
    order = db.get_order(clean_id)
    if not order:
        return {
            "found": False,
            "order_id": clean_id,
            "error": f"Order #{clean_id} not found. Please double-check the 4-digit order ID.",
        }
    return {
        "found": True,
        "order_id": order["order_id"],
        "customer_name": order["customer_name"],
        "item_name": order["item_name"],
        "size": order["size"],
        "amount_inr": order["amount_inr"],
        "payment_mode": order["payment_mode"],
        "status": order["status"],
        "courier": order["courier"],
        "tracking_id": order["tracking_id"],
        "order_date": order["order_date"],
        "delivery_date": order["delivery_date"],
        "eta_date": order["eta_date"],
    }


def check_return_eligibility(order_id: str) -> dict[str, Any]:
    """Validate whether an order qualifies for return or size exchange."""
    clean_id = _normalize_order_id(order_id)
    order = db.get_order(clean_id)
    if not order:
        return {
            "eligible": False,
            "order_id": clean_id,
            "reason": f"Order #{clean_id} does not exist in our system.",
        }

    # Guardrail 1: Must be delivered before return/exchange
    if order["status"] not in ("Delivered", "Exchange Requested"):
        return {
            "eligible": False,
            "order_id": clean_id,
            "status": order["status"],
            "reason": (
                f"Order #{clean_id} is currently '{order['status']}'. "
                "Returns and exchanges are only allowed after delivery."
            ),
        }

    # Guardrail 2: Duplicate exchange guard
    existing = db.get_exchange_by_order(clean_id)
    if existing:
        return {
            "eligible": False,
            "order_id": clean_id,
            "status": order["status"],
            "reason": (
                f"An exchange ({existing['exchange_id']}) is already active for "
                f"Order #{clean_id} ({existing['old_size']} → {existing['new_size']})."
            ),
        }

    # Guardrail 3: Category / non-returnable check
    if not order["returnable"]:
        return {
            "eligible": False,
            "order_id": clean_id,
            "item_name": order["item_name"],
            "reason": order["non_returnable_reason"]
            or "This item is marked non-returnable.",
        }

    # Guardrail 4: 14-day return window check
    today = datetime.now(timezone.utc).date()
    delivery = date.fromisoformat(order["delivery_date"]) if order["delivery_date"] else today
    days_since_delivery = (today - delivery).days
    days_left = config.RETURN_WINDOW_DAYS - days_since_delivery

    if days_since_delivery > config.RETURN_WINDOW_DAYS:
        return {
            "eligible": False,
            "order_id": clean_id,
            "days_since_delivery": days_since_delivery,
            "return_window_days": config.RETURN_WINDOW_DAYS,
            "reason": (
                f"The {config.RETURN_WINDOW_DAYS}-day return window expired "
                f"({days_since_delivery} days since delivery on {order['delivery_date']})."
            ),
        }

    refund_method = (
        "Original payment method (5-7 business days)"
        if order["payment_mode"] != "COD"
        else "UPI or bank transfer (5-7 business days)"
    )
    return {
        "eligible": True,
        "order_id": clean_id,
        "item_name": order["item_name"],
        "current_size": order["size"],
        "available_sizes": order["available_sizes"].split(","),
        "days_since_delivery": days_since_delivery,
        "days_left": days_left,
        "refund_method": refund_method,
        "reason": f"Eligible! {days_left} days remaining in the {config.RETURN_WINDOW_DAYS}-day window.",
    }


def initiate_size_exchange(
    order_id: str,
    new_size: str,
    reason: str = "Size fit issue",
) -> dict[str, Any]:
    """Create a real size-exchange request after passing all business guardrails."""
    clean_id = _normalize_order_id(order_id)
    eligibility = check_return_eligibility(clean_id)
    if not eligibility.get("eligible"):
        return {
            "success": False,
            "order_id": clean_id,
            "error": eligibility.get("reason", "Order is not eligible for exchange."),
        }

    order = db.get_order(clean_id)
    assert order is not None
    target_size = str(new_size).strip().upper()
    available = [s.strip().upper() for s in order["available_sizes"].split(",")]

    # Guardrail 5: Same-size guard
    if target_size == order["size"].upper():
        return {
            "success": False,
            "order_id": clean_id,
            "error": f"Order #{clean_id} is already size {order['size']}. Please pick a different size.",
        }

    # Guardrail 6: Stock/size availability guard
    if target_size not in available:
        return {
            "success": False,
            "order_id": clean_id,
            "available_sizes": available,
            "error": f"Size '{target_size}' is out of stock. Available sizes: {', '.join(available)}.",
        }

    exchange_id = f"EX-{uuid.uuid4().hex[:6].upper()}"
    record = db.insert_exchange(
        exchange_id=exchange_id,
        order_id=clean_id,
        old_size=order["size"],
        new_size=target_size,
        reason=reason.strip() or "Size fit issue",
    )
    return {"success": True, **record}


def create_support_ticket(
    order_id: str,
    issue_summary: str,
    priority: str = "medium",
) -> dict[str, Any]:
    """Escalate a customer issue (e.g. damaged item, exception) to human support."""
    clean_id = _normalize_order_id(order_id) if order_id else None
    prio = priority.lower() if priority.lower() in ("low", "medium", "high") else "medium"
    ticket_id = f"TKT-{uuid.uuid4().hex[:6].upper()}"
    record = db.insert_ticket(
        ticket_id=ticket_id,
        order_id=clean_id,
        issue_summary=issue_summary.strip() or "Customer requested human support",
        priority=prio,
    )
    return {"success": True, **record}



def cancel_order(
    order_id: str,
    reason: str = "Customer changed mind",
) -> dict[str, Any]:
    """Cancel an order before it is delivered or out for delivery."""
    import sqlite3

    clean_id = _normalize_order_id(order_id)
    order = db.get_order(clean_id)
    if not order:
        return {
            "success": False,
            "order_id": clean_id,
            "error": f"Order #{clean_id} not found.",
        }
    if order["status"] == "Cancelled":
        return {
            "success": False,
            "order_id": clean_id,
            "error": f"Order #{clean_id} is already cancelled.",
        }
    if order["status"] in ("Delivered", "Exchange Requested"):
        return {
            "success": False,
            "order_id": clean_id,
            "status": order["status"],
            "error": (
                f"Order #{clean_id} is already '{order['status']}'. "
                "Please request a return or size exchange instead."
            ),
        }
    if order["status"] == "Out for Delivery":
        return {
            "success": False,
            "order_id": clean_id,
            "status": order["status"],
            "error": (
                f"Order #{clean_id} is already Out for Delivery and cannot be cancelled mid-route. "
                "You may refuse delivery at the doorstep or raise a support ticket."
            ),
        }

    with sqlite3.connect(config.DB_PATH) as conn:
        conn.execute(
            "UPDATE orders SET status = 'Cancelled' WHERE order_id = ?",
            (clean_id,),
        )
        conn.commit()

    refund_note = (
        "No charge collected (COD)."
        if order["payment_mode"] == "COD"
        else f"Refund of INR {order['amount_inr']} initiated to original payment method (5-7 business days)."
    )
    return {
        "success": True,
        "order_id": clean_id,
        "previous_status": order["status"],
        "new_status": "Cancelled",
        "reason": reason.strip() or "Customer changed mind",
        "refund_note": refund_note,
    }


def get_agent_metrics() -> dict[str, Any]:
    """Return live operational KPIs from the SQLite store."""
    orders = db.list_orders()
    exchanges = db.list_exchanges()
    tickets = db.list_tickets()
    status_counts: dict[str, int] = {}
    for o in orders:
        st = o["status"]
        status_counts[st] = status_counts.get(st, 0) + 1
    return {
        "total_orders": len(orders),
        "status_breakdown": status_counts,
        "total_exchanges": len(exchanges),
        "total_tickets": len(tickets),
        "high_priority_tickets": sum(1 for t in tickets if t.get("priority") == "high"),
    }


TOOL_REGISTRY = {
    "track_order": track_order,
    "check_return_eligibility": check_return_eligibility,
    "initiate_size_exchange": initiate_size_exchange,
    "create_support_ticket": create_support_ticket,
    "cancel_order": cancel_order,
}
