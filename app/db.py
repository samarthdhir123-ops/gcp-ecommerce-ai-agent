"""SQLite database layer with realistic seeded Indian e-commerce orders."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app import config


def _connect() -> sqlite3.Connection:
    db_file = Path(config.DB_PATH)
    db_file.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_file))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(reset: bool = False) -> None:
    """Create tables and seed demo orders covering all guardrail test cases."""
    with _connect() as conn:
        if reset:
            conn.executescript(
                """
                DROP TABLE IF EXISTS exchange_requests;
                DROP TABLE IF EXISTS support_tickets;
                DROP TABLE IF EXISTS orders;
                """
            )
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                customer_name TEXT NOT NULL,
                item_name TEXT NOT NULL,
                category TEXT NOT NULL,
                size TEXT NOT NULL,
                available_sizes TEXT NOT NULL,
                amount_inr INTEGER NOT NULL,
                payment_mode TEXT NOT NULL,
                status TEXT NOT NULL,
                courier TEXT NOT NULL,
                tracking_id TEXT NOT NULL,
                order_date TEXT NOT NULL,
                delivery_date TEXT,
                eta_date TEXT,
                returnable INTEGER NOT NULL DEFAULT 1,
                non_returnable_reason TEXT
            );

            CREATE TABLE IF NOT EXISTS exchange_requests (
                exchange_id TEXT PRIMARY KEY,
                order_id TEXT NOT NULL,
                old_size TEXT NOT NULL,
                new_size TEXT NOT NULL,
                reason TEXT NOT NULL,
                pickup_status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (order_id) REFERENCES orders(order_id)
            );

            CREATE TABLE IF NOT EXISTS support_tickets (
                ticket_id TEXT PRIMARY KEY,
                order_id TEXT,
                issue_summary TEXT NOT NULL,
                priority TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )

        count = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        if count == 0:
            today = datetime.now(timezone.utc).date()
            seed_rows = [
                (
                    "1041", "Aarav Sharma", "Oversized Cotton Hoodie — Charcoal",
                    "apparel", "M", "S,M,L,XL", 1499, "UPI", "Delivered",
                    "Delhivery", "DLV-904182",
                    (today - timedelta(days=9)).isoformat(),
                    (today - timedelta(days=4)).isoformat(),
                    None, 1, None,
                ),
                (
                    "1042", "Priya Verma", "Linen Relaxed Kurta — Ivory",
                    "apparel", "M", "S,M,L,XL,XXL", 1899, "COD", "Delivered",
                    "BlueDart", "BD-773104",
                    (today - timedelta(days=7)).isoformat(),
                    (today - timedelta(days=2)).isoformat(),
                    None, 1, None,
                ),
                (
                    "1043", "Rohan Mehta", "Custom Name Cricket Jersey — Navy",
                    "custom_apparel", "L", "M,L,XL", 1299, "Card", "Delivered",
                    "Delhivery", "DLV-665219",
                    (today - timedelta(days=8)).isoformat(),
                    (today - timedelta(days=3)).isoformat(),
                    None, 0, "Personalized/custom-printed apparel is non-returnable unless damaged on arrival.",
                ),
                (
                    "1044", "Neha Gupta", "Classic Denim Jacket — Indigo",
                    "apparel", "S", "S,M,L", 2799, "UPI", "In Transit",
                    "Ekart", "EK-552091",
                    (today - timedelta(days=2)).isoformat(),
                    None,
                    (today + timedelta(days=2)).isoformat(),
                    1, None,
                ),
                (
                    "1045", "Vikram Singh", "Slim Fit Chinos — Olive",
                    "apparel", "32", "30,32,34,36", 1699, "Card", "Delivered",
                    "XpressBees", "XB-441802",
                    (today - timedelta(days=25)).isoformat(),
                    (today - timedelta(days=20)).isoformat(),
                    None, 1, None,
                ),
                (
                    "1046", "Ananya Iyer", "Handloom Silk Stole — Maroon",
                    "accessories", "Free", "Free", 1199, "UPI", "Out for Delivery",
                    "BlueDart", "BD-889310",
                    (today - timedelta(days=3)).isoformat(),
                    None,
                    today.isoformat(),
                    1, None,
                ),
            ]
            conn.executemany(
                """
                INSERT INTO orders (
                    order_id, customer_name, item_name, category, size, available_sizes,
                    amount_inr, payment_mode, status, courier, tracking_id, order_date,
                    delivery_date, eta_date, returnable, non_returnable_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                seed_rows,
            )
            conn.commit()


def get_order(order_id: str) -> dict[str, Any] | None:
    clean_id = str(order_id).strip().lstrip("#")
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM orders WHERE order_id = ?", (clean_id,)
        ).fetchone()
    return dict(row) if row else None


def list_orders() -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM orders ORDER BY order_id ASC").fetchall()
    return [dict(r) for r in rows]


def get_exchange_by_order(order_id: str) -> dict[str, Any] | None:
    clean_id = str(order_id).strip().lstrip("#")
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM exchange_requests WHERE order_id = ? ORDER BY created_at DESC LIMIT 1",
            (clean_id,),
        ).fetchone()
    return dict(row) if row else None


def insert_exchange(
    exchange_id: str,
    order_id: str,
    old_size: str,
    new_size: str,
    reason: str,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    pickup_status = "Reverse pickup scheduled (within 48 hours)"
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO exchange_requests
            (exchange_id, order_id, old_size, new_size, reason, pickup_status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (exchange_id, order_id, old_size, new_size, reason, pickup_status, now),
        )
        conn.execute(
            "UPDATE orders SET status = ? WHERE order_id = ?",
            ("Exchange Requested", order_id),
        )
        conn.commit()
    return {
        "exchange_id": exchange_id,
        "order_id": order_id,
        "old_size": old_size,
        "new_size": new_size,
        "reason": reason,
        "pickup_status": pickup_status,
        "created_at": now,
    }


def list_exchanges() -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM exchange_requests ORDER BY created_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def insert_ticket(
    ticket_id: str,
    order_id: str | None,
    issue_summary: str,
    priority: str,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO support_tickets
            (ticket_id, order_id, issue_summary, priority, status, created_at)
            VALUES (?, ?, ?, ?, 'Open', ?)
            """,
            (ticket_id, order_id, issue_summary, priority, now),
        )
        conn.commit()
    return {
        "ticket_id": ticket_id,
        "order_id": order_id,
        "issue_summary": issue_summary,
        "priority": priority,
        "status": "Open",
        "created_at": now,
    }


def list_tickets() -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM support_tickets ORDER BY created_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]
