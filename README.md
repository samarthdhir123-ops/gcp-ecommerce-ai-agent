# ShopFlow AI v2 — E-Commerce Order & Support AI Agent

[![CI - Test & Build](https://github.com/samarthdhir123-ops/gcp-ecommerce-ai-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/samarthdhir123-ops/gcp-ecommerce-ai-agent/actions)

An end-to-end **Function Calling / Tool-Use AI Agent** built with **FastAPI**, **Google Gemini API (`google-genai`)**, **SQLite**, **Docker**, and **GitHub Actions CI** — engineered to run **100% free** locally and deploy on **Google Cloud Run** Always Free tier (`min-instances=0`, `max-instances=1`).

> **Zero-Cost Portfolio Mode:** Works immediately out-of-the-box with NO API key required using a deterministic tool-calling router over the **exact same Python tools & SQLite database**, with full **Tool Call Trace** visibility in the UI. Add a free `GEMINI_API_KEY` from Google AI Studio to activate live Gemini Function Calling.

## Architecture

```mermaid
flowchart LR
    U["Customer Browser (Split-Screen UI)"] --> API["FastAPI Backend (Cloud Run)"]
    API --> AG["Agent Orchestrator (Gemini Function Calling / Local Router)"]
    AG --> T1["track_order()"]
    AG --> T2["check_return_eligibility()"]
    AG --> T3["initiate_size_exchange()"]
    AG --> T4["create_support_ticket()"]
    T1 & T2 & T3 & T4 --> DB[("SQLite DB (orders, exchanges, tickets)")]
    API --> U
```

## What's New in v2

- **Order Cancellation Tool (`cancel_order`):** Blocks cancelling Delivered, Out for Delivery, or already-cancelled orders; calculates COD vs prepaid refund note.
- **Operational KPI Endpoint (`GET /api/metrics`):** Real-time order status breakdown, active exchanges, and high-priority ticket counts.

## 6 Deterministic Business Guardrails

1. **Delivery Status Guard:** Blocks returns/exchanges on orders still `In Transit` or `Out for Delivery` (e.g., `#1044`).
2. **Duplicate Exchange Guard:** Prevents creating a second exchange on an already-exchanged order.
3. **Non-Returnable Category Guard:** Blocks returns on personalized/custom-printed apparel (e.g., `#1043`).
4. **14-Day Return Window Guard:** Calculates exact days since delivery and blocks expired orders (e.g., `#1045`).
5. **Same-Size Guard:** Rejects exchanging an item for the size the customer already owns.
6. **Stock/Size Availability Guard:** Validates the requested size exists in inventory.

## Demo Orders Pre-Seeded

| Order ID | Item | Status | Scenario Tested |
| :--- | :--- | :--- | :--- |
| `#1041` | Oversized Cotton Hoodie (M) | Delivered (4d ago) | Eligible exchange / same-size guard |
| `#1042` | Linen Relaxed Kurta (M, COD) | Delivered (2d ago) | Eligible exchange → XL + COD UPI refund |
| `#1043` | Custom Name Cricket Jersey (L) | Delivered (3d ago) | Non-returnable guardrail + ticket escalation |
| `#1044` | Classic Denim Jacket (S) | In Transit | Blocked until delivered |
| `#1045` | Slim Fit Chinos (32) | Delivered (20d ago) | Expired 14-day window guardrail |
| `#1046` | Handloom Silk Stole (Free) | Out for Delivery | Live courier tracking |

## Quick Start (Zero Cost)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # Optional: add free GEMINI_API_KEY
uvicorn app.main:app --reload --port 8080
```

Run tests:

```bash
python -m pytest -v
```

Deploy to Cloud Run (Free-Tier Limits):

```bash
gcloud run deploy shopflow-ai-agent \
  --source . --region asia-south1 --allow-unauthenticated \
  --min-instances 0 --max-instances 1 --memory 512Mi --cpu 1 \
  --set-env-vars GEMINI_API_KEY="YOUR_FREE_GEMINI_API_KEY"
```

## License

MIT
