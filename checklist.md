# 📋 Master Checklist: Trading Platform Implementation

This is the comprehensive task checklist to build the TradingView + MetaTrader hybrid platform based on `plan.md` and `idea.md`.

## 🏗️ Phase 1: Core Engine & Unified Broker
- `[x]` Initialize FastAPI project structure (`api`, `core`, `models`, `services`)
- `[x]` Define `BaseBroker` and `BaseStrategy` abstract interface classes
- `[x]` Implement `ReplayBroker` (local state historical execution)
- `[x]` Implement `PaperBroker` (virtual live execution via WSS)
- `[x]` Implement `LiveBroker` (CCXT direct exchange integration)
- `[x]` Setup PostgreSQL with TimescaleDB extension for OHLCV data persistence

## 🔁 Phase 2: Replay Engine & Game Loop
- `[x]` Create `ReplaySession` state manager (tracks `current_index`, `play_speed`)
- `[x]` Implement the core async simulation game loop (`run_loop`)
- `[x]` Implement session controls (Play, Pause, Fast-Forward, Seek)
- `[x]` Create FastAPI WebSocket endpoints for real-time `tick` streaming
- `[x]` Implement Static Backtest mode (instant batch execution, no streaming)
- `[x]` Implement `/backtest/run` API endpoint for instant backtest results

## 📊 Phase 3: Analysis & Indicator Engine
- `[x]` Create Indicator calculation module (EMA, RSI, MACD, etc.)
- `[x]` Implement real-time Unrealized PnL calculation loop
- `[x]` Implement Equity Curve tracking and generation
- `[x]` Format Buy/Sell trade marker payloads for the frontend

## 💻 Phase 4: Analytics Frontend & Visualization
- `[x]` Initialize Next.js 15 App Router + TailwindCSS project
- `[x]` Integrate `lightweight-charts` into a main Chart component
- `[x]` Create WebSocket client state manager (e.g., Zustand) to handle incoming ticks
- `[x]` Build Replay Control panel UI (Play/Pause buttons, speed slider)
- `[x]` Build Strategy Editor with Monaco (Python syntax highlighting)
- `[x]` Build Trading Panel UI (order entry, position view)
- `[x]` Build Drawing Tools (trendlines, zones, fibonacci levels)

## 📬 Phase 5: Event-Driven Messaging & Webhooks
- `[x]` Set up Redis Pub/Sub for the internal `EventBus`
- `[x]` Implement incoming webhook endpoints (e.g., TradingView signal ingestion)
- `[x]` Implement outgoing webhook service (Discord/Telegram execution notifications)

## 🤖 Phase 6: AI Strategy Generation & Secure Sandboxing
- `[x]` Define strict JSON Schema for the Strategy DSL
- `[x]` Build AI Compiler to parse JSON DSL into executable Python strategy logic
- `[x]` Configure Ephemeral Docker Sandbox API (Memory/CPU limits, network=none)
- `[x]` Build `BrokerProxy` to bridge communication between the Sandbox and Host

## 🧬 Phase 7: Optimization & Distributed Research
- `[ ]` Configure Celery worker cluster and Redis broker for distributed tasks
- `[ ]` Implement Genetic Algorithm (GA) for strategy parameter optimization
- `[ ]` Implement Walk-Forward validation pipeline (Train/Test rolling windows)
- `[ ]` Build API endpoints to submit and monitor optimization jobs

## 🏢 Phase 8: Multi-Tenant SaaS Infrastructure
- `[ ]` Configure PostgreSQL Row-Level Security (RLS) for `workspace_id` isolation
- `[ ]` Implement NextAuth/Clerk JWT authentication flow
- `[ ]` Encrypt CCXT API Keys at rest (AES-256-GCM)
- `[ ]` Create Kubernetes (K8s) deployment manifests (API pods, Execution pods, HPA)

## 🛡️ Phase 9: Institutional Risk & Correlation Engine
- `[ ]` Implement Global Portfolio Circuit Breakers (Max Drawdown limits)
- `[ ]` Implement Max Asset Exposure rules
- `[ ]` Build Correlation Engine to compute Pearson correlation matrix of strategies
- `[ ]` Build Correlation Heatmap visualization component for the frontend

## 🧠 Phase 10: Reinforcement Learning (RL) Allocator
- `[ ]` Define RL Agent architecture (Contextual Bandit / PPO)
- `[ ]` Define RL State vector and Action space (capital weights)
- `[ ]` Implement Custom Reward Function ($R = \text{Return} - \lambda\cdot\text{DD} - \dots$)
- `[ ]` Integrate RL Agent into the daily capital allocation cycle

## 🌍 Phase 11: Smart Exchange Routing
- `[ ]` Implement cross-exchange real-time Order Book cache
- `[ ]` Build Smart Routing Scoring Algorithm (Liquidity, Fees, Latency, Slippage)
- `[ ]` Implement order splitting algorithms (TWAP/VWAP) for large trade sizes

## 💳 Phase 12: Monetization & SaaS Billing
- `[ ]` Build Metered Usage Tracker listening to the EventBus
- `[ ]` Integrate Stripe Metered Billing API
- `[ ]` Build SaaS User Dashboard (Manage Plans, view usage, manage API keys)
