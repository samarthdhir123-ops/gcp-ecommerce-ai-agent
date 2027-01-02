"""AI Agent orchestrator supporting BOTH Gemini Function Calling & Local Demo Mode.

Every tool call executed during a turn is captured in `tool_trace` so recruiters
and reviewers can inspect the exact tool name, input arguments, and JSON output.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Sequence

from app import config
from app.tools import (
    cancel_order,
    check_return_eligibility,
    create_support_ticket,
    initiate_size_exchange,
    track_order,
)

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTION = (
    "You are ShopFlow AI, an e-commerce order and support agent. "
    "Always use the provided tools to check order status, verify return eligibility, "
    "initiate size exchanges, or create support tickets — NEVER invent order facts. "
    "If an order is ineligible due to policy (custom item, expired window, not delivered), "
    "politely explain the exact reason and offer to create a support ticket if damaged/urgent. "
    "Match the user's language (English, Hindi, or Hinglish)."
)

ORDER_RE = re.compile(r"#?\b(10\d{2})\b")
SIZE_RE = re.compile(r"\b(?:size\s*(?:to|mein|me)?\s*)?(XXL|XL|XS|S|M|L|30|32|34|36)\b", re.I)


def is_gemini_configured() -> bool:
    return bool(config.GEMINI_API_KEY)


def _extract_order_id(text: str, history: Sequence[dict] | None) -> str | None:
    match = ORDER_RE.search(text)
    if match:
        return match.group(1)
    # Multi-turn memory: reuse last order ID mentioned in recent conversation
    if history:
        for msg in reversed(history[-6:]):
            prev_match = ORDER_RE.search(msg.get("content") or "")
            if prev_match:
                return prev_match.group(1)
    return None


def _extract_size(text: str) -> str | None:
    # Prefer explicit "to XL" / "size L" pattern
    explicit = re.search(
        r"(?:to|size|mein|me|into)\s+(XXL|XL|XS|S|M|L|30|32|34|36)\b", text, re.I
    )
    if explicit:
        return explicit.group(1).upper()
    fallback = SIZE_RE.findall(text)
    if fallback:
        return fallback[-1].upper()
    return None


def _run_local_agent(
    message: str,
    history: Sequence[dict] | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Zero-cost deterministic agent that mirrors Gemini Function Calling."""
    lower = message.lower()
    trace: list[dict[str, Any]] = []
    order_id = _extract_order_id(message, history)

    if not order_id:
        return (
            "Please share your **4-digit Order ID** (for example: `#1041`, `#1042`, `#1043`, `#1044`, `#1045`, or `#1046`) "
            "so I can track it, check return eligibility, or initiate a size exchange!",
            trace,
        )

    def call(name: str, fn, args: dict[str, Any]) -> dict[str, Any]:
        result = fn(**args)
        trace.append({"tool": name, "args": args, "result": result})
        return result

    # Intent 1: Support ticket / damaged item / escalate
    if any(k in lower for k in ("ticket", "damaged", "broken", "defect", "complaint", "human", "support", "kharab", "tuta")):
        priority = "high" if any(k in lower for k in ("damaged", "broken", "urgent", "kharab")) else "medium"
        res = call(
            "create_support_ticket",
            create_support_ticket,
            {"order_id": order_id, "issue_summary": message[:200], "priority": priority},
        )
        return (
            f"Maine Order **#{order_id}** ke liye support ticket **`{res['ticket_id']}`** "
            f"(priority: **{res['priority']}**) create kar diya hai. "
            "Hamari team 4–6 business hours mein aapse contact karegi.",
            trace,
        )

    # Intent 2: Size exchange
    if any(k in lower for k in ("exchange", "badal", "replace", "size change")):
        new_size = _extract_size(message)
        if not new_size:
            elig = call("check_return_eligibility", check_return_eligibility, {"order_id": order_id})
            if not elig.get("eligible"):
                return f"Order **#{order_id}** exchange ke liye eligible nahi hai: {elig['reason']}", trace
            sizes = ", ".join(elig.get("available_sizes", []))
            return (
                f"Order **#{order_id}** (**{elig['item_name']}**, current size **{elig['current_size']}**) "
                f"exchange ke liye eligible hai! Available sizes: **{sizes}**. "
                "Batayein kaunsa size chahiye?",
                trace,
            )

        res = call(
            "initiate_size_exchange",
            initiate_size_exchange,
            {"order_id": order_id, "new_size": new_size, "reason": "Size fit issue"},
        )
        if res.get("success"):
            return (
                f"Done! Order **#{order_id}** ke liye size exchange **`{res['exchange_id']}`** initiate ho gaya hai:\n"
                f"- **Size change:** {res['old_size']} → **{res['new_size']}**\n"
                f"- **Pickup:** {res['pickup_status']}",
                trace,
            )
        return (
            f"Sorry, Order **#{order_id}** par size exchange nahi ho saka.\n"
            f"**Guardrail Reason:** {res['error']}\n\n"
            "Agar item damaged aaya hai toh boliye — main turant **high-priority support ticket** bana doonga.",
            trace,
        )

    # Intent 2.5: Cancel order (v2)
    if any(k in lower for k in ("cancel", "radd", "stop order")):
        res = call("cancel_order", cancel_order, {"order_id": order_id, "reason": message[:200]})
        if res.get("success"):
            return (
                f"Done! Order **#{order_id}** cancel kar diya gaya hai ({res['previous_status']} → **Cancelled**).\n"
                f"- **Refund:** {res['refund_note']}",
                trace,
            )
        return (
            f"Sorry, Order **#{order_id}** cancel nahi ho saka.\n"
            f"**Guardrail Reason:** {res['error']}",
            trace,
        )

    # Intent 3: Return eligibility check
    if any(k in lower for k in ("return", "refund", "eligible", "wapas", "policy")):
        res = call("check_return_eligibility", check_return_eligibility, {"order_id": order_id})
        if res.get("eligible"):
            sizes = ", ".join(res.get("available_sizes", []))
            return (
                f"Haan! Order **#{order_id}** (**{res['item_name']}**) return/exchange ke liye **eligible** hai.\n"
                f"- **Window left:** {res['days_left']} days\n"
                f"- **Refund method:** {res['refund_method']}\n"
                f"- **Exchange sizes available:** {sizes}",
                trace,
            )
        return (
            f"Order **#{order_id}** return/exchange ke liye **eligible nahi** hai.\n"
            f"**Reason:** {res['reason']}\n\n"
            "Agar item damaged mila tha, toh batao main support ticket escalate kar deta hoon.",
            trace,
        )

    # Intent 4: Default → Track order
    res = call("track_order", track_order, {"order_id": order_id})
    if not res.get("found"):
        return res["error"], trace

    date_line = (
        f"- **Delivered on:** {res['delivery_date']}"
        if res.get("delivery_date")
        else f"- **Expected ETA:** {res.get('eta_date') or 'TBD'}"
    )
    return (
        f"Order **#{res['order_id']}** ka current status:\n"
        f"- **Item:** {res['item_name']} (Size **{res['size']}**, INR {res['amount_inr']})\n"
        f"- **Status:** **{res['status']}**\n"
        f"- **Courier:** {res['courier']} (Tracking: `{res['tracking_id']}`)\n"
        f"{date_line}\n"
        f"- **Payment:** {res['payment_mode']}",
        trace,
    )


def run_agent(
    message: str,
    history: Sequence[dict] | None = None,
) -> dict[str, Any]:
    """Run Gemini Function Calling when configured, else deterministic Local Agent."""
    if not is_gemini_configured():
        reply, trace = _run_local_agent(message, history)
        return {
            "reply": reply,
            "mode": "local-agent",
            "model": "deterministic-tool-router",
            "tool_trace": trace,
        }

    trace: list[dict[str, Any]] = []

    def _traced_track_order(order_id: str) -> dict[str, Any]:
        res = track_order(order_id)
        trace.append({"tool": "track_order", "args": {"order_id": order_id}, "result": res})
        return res

    def _traced_check_return(order_id: str) -> dict[str, Any]:
        res = check_return_eligibility(order_id)
        trace.append({"tool": "check_return_eligibility", "args": {"order_id": order_id}, "result": res})
        return res

    def _traced_exchange(order_id: str, new_size: str, reason: str = "Size fit issue") -> dict[str, Any]:
        res = initiate_size_exchange(order_id, new_size, reason)
        trace.append({
            "tool": "initiate_size_exchange",
            "args": {"order_id": order_id, "new_size": new_size, "reason": reason},
            "result": res,
        })
        return res

    def _traced_ticket(order_id: str, issue_summary: str, priority: str = "medium") -> dict[str, Any]:
        res = create_support_ticket(order_id, issue_summary, priority)
        trace.append({
            "tool": "create_support_ticket",
            "args": {"order_id": order_id, "issue_summary": issue_summary, "priority": priority},
            "result": res,
        })
        return res

    def _traced_cancel(order_id: str, reason: str = "Customer changed mind") -> dict[str, Any]:
        res = cancel_order(order_id, reason)
        trace.append({
            "tool": "cancel_order",
            "args": {"order_id": order_id, "reason": reason},
            "result": res,
        })
        return res

    try:
        from google import genai
        from google.genai import types

        recent = ""
        if history:
            lines = [
                f"{'User' if m.get('role') == 'user' else 'Assistant'}: {m.get('content', '')}"
                for m in history[-6:]
            ]
            recent = "Conversation history:\n" + "\n".join(lines) + "\n\n"

        with genai.Client(api_key=config.GEMINI_API_KEY) as client:
            response = client.models.generate_content(
                model=config.GEMINI_MODEL,
                contents=f"{recent}User: {message}",
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    temperature=0.1,
                    tools=[
                        _traced_track_order,
                        _traced_check_return,
                        _traced_exchange,
                        _traced_ticket,
                        _traced_cancel,
                    ],
                ),
            )
            answer = (response.text or "").strip()
            if not answer:
                raise RuntimeError("Empty Gemini response")
            return {
                "reply": answer,
                "mode": "gemini",
                "model": config.GEMINI_MODEL,
                "tool_trace": trace,
            }
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gemini tool-calling failed, using local agent fallback: %s", exc)
        reply, fallback_trace = _run_local_agent(message, history)
        return {
            "reply": f"{reply}\n\n*(Gemini API fallback: `{type(exc).__name__}`)*",
            "mode": "local-agent",
            "model": "deterministic-tool-router",
            "tool_trace": fallback_trace,
        }
