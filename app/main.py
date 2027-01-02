"""FastAPI server for ShopFlow AI — E-Commerce Order & Support Agent."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import config, db
from app.agent import is_gemini_configured, run_agent
from app.tools import get_agent_metrics

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title=config.APP_TITLE,
    description=(
        "End-to-end E-Commerce Order & Support AI Agent with Function Calling, "
        "6 deterministic business guardrails, multi-turn order memory, and SQLite state."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., max_length=2000)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1500)
    history: list[ChatMessage] = Field(default_factory=list)


@app.get("/health")
def health_check() -> dict:
    return {
        "status": "ok",
        "gemini_configured": is_gemini_configured(),
        "model": config.GEMINI_MODEL if is_gemini_configured() else "deterministic-tool-router",
        "orders": len(db.list_orders()),
        "exchanges": len(db.list_exchanges()),
        "tickets": len(db.list_tickets()),
    }


@app.get("/api/metrics")
def metrics() -> dict:
    return get_agent_metrics()


@app.get("/api/state")
def get_state() -> dict:
    return {
        "orders": db.list_orders(),
        "exchanges": db.list_exchanges(),
        "tickets": db.list_tickets(),
    }


@app.post("/api/reset")
def reset_demo_db() -> dict:
    db.init_db(reset=True)
    return {
        "status": "reset",
        "orders": db.list_orders(),
        "exchanges": [],
        "tickets": [],
    }


@app.post("/api/chat")
def chat(request: ChatRequest) -> dict:
    history = [m.model_dump() for m in request.history]
    result = run_agent(request.message, history)
    result["state"] = {
        "orders": db.list_orders(),
        "exchanges": db.list_exchanges(),
        "tickets": db.list_tickets(),
    }
    return result


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")
