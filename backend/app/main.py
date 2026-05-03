"""FastAPI application entry point."""

import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import replay
from app.api import webhooks
from app.api import ai_strategy
from app.api import rl_allocator
from app.api import routing
from app.api import billing


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.events.event_bus import event_bus
    from app.events.outgoing_webhooks import outgoing_webhook_service

    redis_url = os.getenv("REDIS_URL", "redis://localhost:6379")
    event_bus.redis_url = redis_url
    await event_bus.connect()
    if os.getenv("ENABLE_EVENT_LISTENING", "false").lower() == "true":
        await event_bus.start_listening()
    await outgoing_webhook_service.start()
    yield
    await outgoing_webhook_service.stop()
    await event_bus.disconnect()

app = FastAPI(
    title="Trading Engine API",
    description="Hybrid TradingView + MetaTrader platform",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(replay.router)
app.include_router(webhooks.router)
app.include_router(ai_strategy.router)
app.include_router(rl_allocator.router)
app.include_router(routing.router)
app.include_router(billing.router)


@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "trading-engine"}


@app.get("/")
async def root():
    return {
        "message": "Trading Engine API",
        "version": "0.1.0",
        "docs": "/docs",
    }