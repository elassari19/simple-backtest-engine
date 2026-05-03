"""Technical Analysis Indicators.

Provides common technical indicators: EMA, SMA, RSI, MACD, Bollinger Bands,
ATR, Stochastic, etc. All indicators are calculated using numerical
methods suitable for both batch and real-time streaming.
"""

from typing import Optional, List, Tuple
import math


def sma(values: List[float], period: int) -> Optional[float]:
    """Simple Moving Average."""
    if len(values) < period:
        return None
    return sum(values[-period:]) / period


def ema(values: List[float], period: int, smoothing: float = 2.0) -> Optional[float]:
    """Exponential Moving Average.
    
    Uses the standard Wilder smoothing factor: multiplier = 2 / (period + 1)
    """
    if len(values) < period:
        return None
    
    multiplier = smoothing / (period + 1)
    
    result = sum(values[:period]) / period
    
    for value in values[period:]:
        result = (value * multiplier) + (result * (1 - multiplier))
    
    return result


def rsi(values: List[float], period: int = 14) -> Optional[float]:
    """Relative Strength Index.
    
    Standard RSI calculation using average gains/losses over period.
    Returns value between 0-100.
    """
    if len(values) < period + 1:
        return None
    
    gains = []
    losses = []
    
    for i in range(1, len(values)):
        change = values[i] - values[i-1]
        if change > 0:
            gains.append(change)
            losses.append(0)
        else:
            gains.append(0)
            losses.append(abs(change))
    
    avg_gain = sum(gains[-period-1:]) / period
    avg_loss = sum(losses[-period-1:]) / period
    
    if avg_loss == 0:
        return 100.0
    
    rs = avg_gain / avg_loss
    rsi_value = 100.0 - (100.0 / (1.0 + rs))
    
    return rsi_value


def macd(
    values: List[float],
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9
) -> Optional[Tuple[float, float, float]]:
    """MACD (Moving Average Convergence Divergence).
    
    Returns: (macd_line, signal_line, histogram)
    """
    if len(values) < slow_period + signal_period:
        return None
    
    fast_ema = ema(values, fast_period)
    slow_ema = ema(values, slow_period)
    
    if fast_ema is None or slow_ema is None:
        return None
    
    macd_line = fast_ema - slow_ema
    
    macd_values = []
    for i in range(slow_period - 1, len(values)):
        fast = ema(values[:i+1], fast_period)
        slow = ema(values[:i+1], slow_period)
        if fast is not None and slow is not None:
            macd_values.append(fast - slow)
    
    if len(macd_values) < signal_period:
        return None
    
    signal_line = ema(macd_values, signal_period)
    histogram = macd_line - signal_line if signal_line else None
    
    return (macd_line, signal_line, histogram)


def bollinger_bands(
    values: List[float],
    period: int = 20,
    std_dev: float = 2.0
) -> Optional[Tuple[float, float, float]]:
    """Bollinger Bands.
    
    Returns: (upper_band, middle_band, lower_band)
    """
    if len(values) < period:
        return None
    
    middle = sma(values, period)
    if middle is None:
        return None
    
    variance = sum((x - middle) ** 2 for x in values[-period:]) / period
    std = math.sqrt(variance)
    
    upper = middle + (std_dev * std)
    lower = middle - (std_dev * std)
    
    return (upper, middle, lower)


def atr(candles: List[Tuple[float, float, float, float]], period: int = 14) -> Optional[float]:
    """Average True Range.
    
    candles: list of (high, low, close) tuples
    """
    if len(candles) < period + 1:
        return None
    
    true_ranges = []
    
    for i in range(1, len(candles)):
        high, low, close = candles[i]
        prev_close = candles[i-1][2]
        
        tr = max(
            high - low,
            abs(high - prev_close),
            abs(low - prev_close)
        )
        true_ranges.append(tr)
    
    if len(true_ranges) < period:
        return None
    
    return sum(true_ranges[-period:]) / period


def stochastic(
    candles: List[Tuple[float, float, float, float]],
    period: int = 14,
    smooth_k: int = 3,
    smooth_d: int = 3
) -> Optional[Tuple[float, float]]:
    """Stochastic Oscillator.
    
    candles: list of (high, low, close) tuples
    
    Returns: (%K, %D)
    """
    if len(candles) < period:
        return None
    
    k_values = []
    
    for i in range(len(candles) - period + 1):
        window = candles[i:i+period]
        high = max(c[0] for c in window)
        low = min(c[1] for c in window)
        close = window[-1][2]
        
        if high == low:
            k_values.append(50.0)
        else:
            k = ((close - low) / (high - low)) * 100
            k_values.append(k)
    
    if len(k_values) < smooth_k:
        return None
    
    k = sma(k_values[-smooth_k:], smooth_k)
    d = sma(k_values[-smooth_k-smooth_d+1:], smooth_d) if k else None
    
    return (k, d)


def adx(candles: List[Tuple[float, float, float, float]], period: int = 14) -> Optional[float]:
    """Average Directional Index.
    
    candles: list of (high, low, close) tuples
    """
    if len(candles) < period + 1:
        return None
    
    plus_dm = []
    minus_dm = []
    true_ranges = []
    
    for i in range(1, len(candles)):
        high, low, close = candles[i]
        prev_high = candles[i-1][0]
        prev_low = candles[i-1][1]
        
        tr = max(
            high - low,
            abs(high - close),
            abs(low - close)
        )
        true_ranges.append(tr)
        
        up_move = high - prev_high
        down_move = prev_low - low
        
        if up_move > down_move and up_move > 0:
            plus_dm.append(up_move)
        else:
            plus_dm.append(0)
        
        if down_move > up_move and down_move > 0:
            minus_dm.append(down_move)
        else:
            minus_dm.append(0)
    
    if len(true_ranges) < period:
        return None
    
    atr_value = sum(true_ranges[-period:]) / period
    plus_di = (sum(plus_dm[-period:]) / atr_value) * 100 if atr_value else 0
    minus_di = (sum(minus_dm[-period:]) / atr_value) * 100 if atr_value else 0
    
    di_sum = plus_di + minus_di
    if di_sum == 0:
        return 0
    
    dx = (abs(plus_di - minus_di) / di_sum) * 100
    
    return dx


def obv(closes: List[float], volumes: List[float]) -> Optional[float]:
    """On-Balance Volume.
    
    Requires matching length lists of closes and volumes.
    """
    if len(closes) < 2 or len(closes) != len(volumes):
        return None
    
    obv_value = 0
    
    for i in range(1, len(closes)):
        if closes[i] > closes[i-1]:
            obv_value += volumes[i]
        elif closes[i] < closes[i-1]:
            obv_value -= volumes[i]
    
    return obv_value


def vwap(candles: List[Tuple[float, float, float, float]], volumes: List[float]) -> Optional[float]:
    """Volume Weighted Average Price.
    
    candles: list of (high, low, close) tuples
    """
    if not candles or len(candles) != len(volumes):
        return None
    
    typical_prices = [(c[0] + c[1] + c[2]) / 3 for c in candles]
    total_pv = sum(tp * v for tp, v in zip(typical_prices, volumes))
    total_volume = sum(volumes)
    
    if total_volume == 0:
        return None
    
    return total_pv / total_volume


def cci(
    candles: List[Tuple[float, float, float, float]],
    period: int = 20
) -> Optional[float]:
    """Commodity Channel Index.
    
    candles: list of (high, low, close) tuples
    """
    if len(candles) < period:
        return None
    
    typical_prices = [(c[0] + c[1] + c[2]) / 3 for c in candles]
    
    window = typical_prices[-period:]
    sma_tp = sum(window) / period
    
    mean_deviation = sum(abs(tp - sma_tp) for tp in window) / period
    
    if mean_deviation == 0:
        return 0
    
    cci_value = (typical_prices[-1] - sma_tp) / (0.015 * mean_deviation)
    
    return cci_value


def williams_r(
    candles: List[Tuple[float, float, float, float]],
    period: int = 14
) -> Optional[float]:
    """Williams %R.
    
    candles: list of (high, low, close) tuples
    """
    if len(candles) < period:
        return None
    
    window = candles[-period:]
    high = max(c[0] for c in window)
    low = min(c[1] for c in window)
    close = window[-1][2]
    
    if high == low:
        return -50.0
    
    wr = ((high - close) / (high - low)) * -100
    
    return wr


def mfi(
    candles: List[Tuple[float, float, float, float]],
    volumes: List[float],
    period: int = 14
) -> Optional[float]:
    """Money Flow Index.
    
    candles: list of (high, low, close) tuples
    """
    if len(candles) < period + 1 or len(candles) != len(volumes):
        return None
    
    typical_prices = [(c[0] + c[1] + c[2]) / 3 for c in candles]
    
    positive_flow = 0
    negative_flow = 0
    
    for i in range(1, len(typical_prices)):
        if typical_prices[i] > typical_prices[i-1]:
            positive_flow += typical_prices[i] * volumes[i]
        elif typical_prices[i] < typical_prices[i-1]:
            negative_flow += typical_prices[i] * volumes[i]
    
    if negative_flow == 0:
        return 100.0
    
    money_ratio = positive_flow / negative_flow
    mfi = 100.0 - (100.0 / (1.0 + money_ratio))
    
    return mfi