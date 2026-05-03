"""FastAPI application entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import replay

app = FastAPI(
    title="Trading Engine API",
    description="Hybrid TradingView + MetaTrader platform",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(replay.router)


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