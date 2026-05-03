# Trading Engine Backend

FastAPI-based trading engine with unified broker interface.

## Project Structure

```
backend/
├── api/              # FastAPI endpoints
├── core/              # Core engine & interfaces
│   ├── broker/        # Broker implementations
│   ├── strategy/     # Strategy base classes
│   ├── types/        # Core types & enums
│   └── events.py      # Event system
├── models/           # Pydantic & DB models
├── services/         # Business logic services
├── database/         # SQLAlchemy & TimescaleDB
└── main.py           # Application entry point
```

## Setup

```bash
# Install dependencies
pip install -r requirements.txt

# Run the server
uvicorn main:app --reload
```

## Environment Variables

- `DATABASE_URL` - PostgreSQL connection string
- `REDIS_URL` - Redis connection string
- `CCXT_API_KEY` - Exchange API key (for LiveBroker)
- `CCXT_SECRET` - Exchange API secret