"""Markets API - Exchange and symbol listings."""

import logging
from typing import Optional
import ccxt

logger = logging.getLogger(__name__)


EXCHANGE_CONFIGS = {
    "binance": {
        "name": "Binance",
        "color": "#F0B90B",
        "enabled": True,
    },
    "bybit": {
        "name": "Bybit",
        "color": "#5B5FE4",
        "enabled": True,
    },
    "okx": {
        "name": "OKX",
        "color": "#000000",
        "enabled": True,
    },
    "kucoin": {
        "name": "KuCoin",
        "color": "#23AF91",
        "enabled": True,
    },
    "kraken": {
        "name": "Kraken",
        "color": "#5741D9",
        "enabled": True,
    },
    "coinbase": {
        "name": "Coinbase",
        "color": "#0052FF",
        "enabled": True,
    },
    "huobi": {
        "name": "Huobi",
        "color": "#67D26F",
        "enabled": True,
    },
    "gate": {
        "name": "Gate.io",
        "color": "#2A80F0",
        "enabled": True,
    },
    "bitget": {
        "name": "Bitget",
        "color": "#5C4EE5",
        "enabled": True,
    },
    "mexc": {
        "name": "MEXC",
        "color": "#1DB100",
        "enabled": True,
    },
    "coinex": {
        "name": "CoinEx",
        "color": "#2B72C1",
        "enabled": True,
    },
    "poloniex": {
        "name": "Poloniex",
        "color": "#00B578",
        "enabled": True,
    },
    "whitebit": {
        "name": "WhiteBit",
        "color": "#387BDE",
        "enabled": True,
    },
    "cryptocom": {
        "name": "Crypto.com",
        "color": "#003AD5",
        "enabled": True,
    },
    "phemex": {
        "name": "Phemex",
        "color": "#0EAD83",
        "enabled": True,
    },
    "upbit": {
        "name": "Upbit",
        "color": "#0EAD83",
        "enabled": True,
    },
}

_SYMBOL_CACHE: dict[str, list[dict]] = {}
_SYMBOL_CACHE_TIME: dict[str, float] = {}
CACHE_TTL_SECONDS = 300


class ExchangeInfo:
    def __init__(self, exchange_id: str, name: str, color: str, enabled: bool):
        self.exchange_id = exchange_id
        self.name = name
        self.color = color
        self.enabled = enabled


class SymbolInfo:
    def __init__(
        self,
        symbol: str,
        base: str,
        quote: str,
        price: Optional[float] = None,
        change_24h: Optional[float] = None,
        volume_24h: Optional[float] = None,
    ):
        self.symbol = symbol
        self.base = base
        self.quote = quote
        self.price = price
        self.change_24h = change_24h
        self.volume_24h = volume_24h

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "base": self.base,
            "quote": self.quote,
            "price": self.price,
            "change_24h": self.change_24h,
            "volume_24h": self.volume_24h,
        }


def get_available_exchanges() -> list[ExchangeInfo]:
    """Get list of available exchanges."""
    return [
        ExchangeInfo(exchange_id, config["name"], config["color"], config["enabled"])
        for exchange_id, config in EXCHANGE_CONFIGS.items()
        if config["enabled"]
    ]


async def fetch_symbols(exchange_id: str, use_cache: bool = True) -> list[SymbolInfo]:
    """Fetch available symbols for an exchange."""
    import time
    import asyncio

    logger.info(f"Fetching symbols for exchange: {exchange_id}")
    current_time = time.time()

    if use_cache and exchange_id in _SYMBOL_CACHE:
        if current_time - _SYMBOL_CACHE_TIME.get(exchange_id, 0) < CACHE_TTL_SECONDS:
            logger.info(f"Returning cached symbols for {exchange_id}: {len(_SYMBOL_CACHE[exchange_id])}")
            return _SYMBOL_CACHE[exchange_id]

    if exchange_id not in EXCHANGE_CONFIGS:
        logger.warning(f"Exchange {exchange_id} not in configs")
        return []

    try:
        exchange_class = getattr(ccxt, exchange_id)
        exchange = exchange_class({"enableRateLimit": True})
        logger.info(f"Loading markets for {exchange_id}...")

        # ccxt load_markets is synchronous, run in thread pool
        markets = await asyncio.get_event_loop().run_in_executor(None, exchange.load_markets)
        logger.info(f"Loaded {len(markets)} markets for {exchange_id}")

        symbols = []
        for symbol, market in markets.items():
            is_spot = market.get("spot", False)
            is_active = market.get("active", True)
            
            # Debug: log first few markets structure
            if len(symbols) < 3:
                logger.info(f"Market {symbol}: spot={is_spot}, active={is_active}, type={market.get('type')}")
            
            # Accept both 'spot' type and markets without type (default to spot-like)
            if is_active and (is_spot or market.get('type') in [None, 'spot', '']):
                base = market.get("base", "")
                quote = market.get("quote", "")

                symbol_info = SymbolInfo(
                    symbol=symbol,
                    base=base,
                    quote=quote,
                )
                symbols.append(symbol_info)

        logger.info(f"Filtered to {len(symbols)} spot symbols for {exchange_id}")
        symbols.sort(key=lambda s: s.symbol)

        _SYMBOL_CACHE[exchange_id] = symbols
        _SYMBOL_CACHE_TIME[exchange_id] = current_time

        return symbols

    except Exception as e:
        logger.error(f"Error fetching symbols for {exchange_id}: {e}", exc_info=True)
        return []


async def fetch_ticker(exchange_id: str, symbol: str) -> Optional[SymbolInfo]:
    """Fetch ticker for a specific symbol."""
    if exchange_id not in EXCHANGE_CONFIGS:
        return None

    try:
        exchange_class = getattr(ccxt, exchange_id)
        exchange = exchange_class({"enableRateLimit": True})

        ticker = await exchange.fetch_ticker(symbol)

        parts = symbol.split("/")
        base = parts[0] if len(parts) > 0 else ""
        quote = parts[1] if len(parts) > 1 else ""

        change_24h = None
        if ticker.get("percentage") is not None:
            change_24h = ticker["percentage"]

        return SymbolInfo(
            symbol=symbol,
            base=base,
            quote=quote,
            price=ticker.get("last"),
            change_24h=change_24h,
            volume_24h=ticker.get("quoteVolume"),
        )

    except Exception:
        return None