"""Environment configuration for ShopFlow AI E-Commerce Support Agent."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

GEMINI_API_KEY: str = (
    os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
).strip()
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
DB_PATH: str = os.getenv("DB_PATH", str(BASE_DIR / "data" / "orders.db"))
RETURN_WINDOW_DAYS: int = int(os.getenv("RETURN_WINDOW_DAYS", "14"))
APP_TITLE: str = os.getenv("APP_TITLE", "ShopFlow AI — E-Commerce Support Agent").strip()
