"""Comprehensive pytest suite for tools, guardrails, multi-turn agent, and FastAPI."""

from __future__ import annotations

import os
import tempfile

import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.main import app
from app.tools import (
    cancel_order,
    check_return_eligibility,
    create_support_ticket,
    initiate_size_exchange,
    track_order,
)


@pytest.fixture(autouse=True)
def isolated_db(monkeypatch):
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_path = tmp.name
    monkeypatch.setattr(config, "DB_PATH", tmp_path)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    db.init_db(reset=True)
    yield
    if os.path.exists(tmp_path):
        os.unlink(tmp_path)


def test_track_order_found_and_missing():
    ok = track_order("#1042")
    assert ok["found"] is True
    assert ok["status"] == "Delivered"
    assert ok["courier"] == "BlueDart"

    missing = track_order("9999")
    assert missing["found"] is False


def test_guardrail_non_returnable_custom_item():
    res = check_return_eligibility("1043")
    assert res["eligible"] is False
    assert "non-returnable" in res["reason"].lower()


def test_guardrail_in_transit_order():
    res = check_return_eligibility("1044")
    assert res["eligible"] is False
    assert "In Transit" in res["reason"]


def test_guardrail_expired_return_window():
    res = check_return_eligibility("1045")
    assert res["eligible"] is False
    assert "expired" in res["reason"].lower()


def test_initiate_exchange_success_and_duplicate_guard():
    ok = initiate_size_exchange("1042", "XL", "Too tight")
    assert ok["success"] is True
    assert ok["old_size"] == "M"
    assert ok["new_size"] == "XL"
    assert ok["exchange_id"].startswith("EX-")

    # Second exchange on the same order must be blocked
    dup = initiate_size_exchange("1042", "L", "Changed mind")
    assert dup["success"] is False
    assert "already active" in dup["error"].lower()


def test_exchange_out_of_stock_and_same_size_guards():
    same = initiate_size_exchange("1041", "M")
    assert same["success"] is False
    assert "already size" in same["error"].lower()

    oos = initiate_size_exchange("1041", "XXXL")
    assert oos["success"] is False
    assert "out of stock" in oos["error"].lower()


def test_support_ticket_creation():
    tkt = create_support_ticket("1043", "Jersey arrived torn", "high")
    assert tkt["success"] is True
    assert tkt["priority"] == "high"
    assert tkt["ticket_id"].startswith("TKT-")


def test_fastapi_chat_multi_turn_and_tool_trace():
    client = TestClient(app)

    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["orders"] == 6

    # Turn 1: track order #1042
    r1 = client.post("/api/chat", json={"message": "Order #1042 kahan hai?"})
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["tool_trace"][0]["tool"] == "track_order"
    assert "BlueDart" in b1["reply"]

    # Turn 2: follow-up WITHOUT repeating order ID (tests multi-turn memory!)
    r2 = client.post(
        "/api/chat",
        json={
            "message": "Exchange to size XL please",
            "history": [
                {"role": "user", "content": "Order #1042 kahan hai?"},
                {"role": "assistant", "content": b1["reply"]},
            ],
        },
    )
    assert r2.status_code == 200
    b2 = r2.json()
    assert b2["tool_trace"][0]["tool"] == "initiate_size_exchange"
    assert b2["tool_trace"][0]["result"]["success"] is True
    assert len(b2["state"]["exchanges"]) == 1


def test_cancel_order_guardrails():
    # Delivered order cannot be cancelled
    delivered = cancel_order("1042")
    assert delivered["success"] is False
    assert "return" in delivered["error"].lower()

    # Out for Delivery cannot be cancelled mid-route
    ofd = cancel_order("1046")
    assert ofd["success"] is False
    assert "out for delivery" in ofd["error"].lower()

    # In Transit order cancels cleanly once
    ok = cancel_order("1044", "Ordered by mistake")
    assert ok["success"] is True
    assert ok["new_status"] == "Cancelled"

    # Duplicate cancel blocked
    dup = cancel_order("1044")
    assert dup["success"] is False
    assert "already cancelled" in dup["error"].lower()


def test_metrics_endpoint_and_chat_cancel():
    client = TestClient(app)
    chat_res = client.post("/api/chat", json={"message": "Cancel order #1044 please"})
    assert chat_res.status_code == 200
    assert chat_res.json()["tool_trace"][0]["tool"] == "cancel_order"
    assert chat_res.json()["tool_trace"][0]["result"]["success"] is True

    m = client.get("/api/metrics")
    assert m.status_code == 200
    body = m.json()
    assert body["total_orders"] == 6
    assert body["status_breakdown"]["Cancelled"] == 1
