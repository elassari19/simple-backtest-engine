"""Strategy DSL JSON Schema and validation."""

from enum import Enum
from typing import Optional, List, Dict, Any, Union
from pydantic import BaseModel, Field, field_validator


class ConditionOperator(str, Enum):
    """Comparison operators for conditions."""
    EQUALS = "equals"
    NOT_EQUALS = "not_equals"
    GREATER_THAN = "greater_than"
    LESS_THAN = "less_than"
    GREATER_EQUAL = "greater_equal"
    LESS_EQUAL = "less_equal"
    CROSSES_ABOVE = "crosses_above"
    CROSSES_BELOW = "crosses_below"


class LogicalOperator(str, Enum):
    """Logical operators for combining conditions."""
    AND = "and"
    OR = "or"


class OrderSide(str, Enum):
    """Order side."""
    BUY = "buy"
    SELL = "sell"
    CLOSE = "close"


class OrderType(str, Enum):
    """Order type."""
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"
    STOP_LIMIT = "stop_limit"


class IndicatorType(str, Enum):
    """Available indicator types."""
    EMA = "ema"
    SMA = "sma"
    RSI = "rsi"
    MACD = "macd"
    BOLLINGER = "bollinger"
    ATR = "atr"
    VWAP = "vwap"


class SourceField(str, Enum):
    """Price source fields."""
    CLOSE = "close"
    OPEN = "open"
    HIGH = "high"
    LOW = "low"
    VOLUME = "volume"


class Condition(BaseModel):
    """Single condition in a rule."""
    indicator: Optional[str] = None
    field: Optional[SourceField] = None
    operator: ConditionOperator
    value: Optional[Union[float, str]] = None
    compare_indicator: Optional[str] = None
    compare_field: Optional[SourceField] = None

    @field_validator("value")
    @classmethod
    def validate_value(cls, v, info):
        if v is None and not info.data.get("compare_indicator"):
            raise ValueError("Either 'value' or 'compare_indicator' must be specified")
        return v


class Rule(BaseModel):
    """A rule containing conditions and actions."""
    name: str = Field(..., min_length=1)
    conditions: List[Condition] = Field(..., min_length=1)
    logical_operator: LogicalOperator = LogicalOperator.AND
    enter_action: Optional[Dict[str, Any]] = None
    exit_action: Optional[Dict[str, Any]] = None


class EnterAction(BaseModel):
    """Enter position action."""
    side: OrderSide
    amount_type: str = Field(default="percent", pattern="^(percent|fixed)$")
    amount: float = Field(..., gt=0)
    order_type: OrderType = OrderType.MARKET
    limit_price: Optional[float] = None
    stop_price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    comment: Optional[str] = None


class ExitAction(BaseModel):
    """Exit position action."""
    amount_type: str = Field(default="percent", pattern="^(percent|fixed|all)$")
    amount: float = Field(..., gt=0)
    order_type: OrderType = OrderType.MARKET
    limit_price: Optional[float] = None
    comment: Optional[str] = None


class IndicatorConfig(BaseModel):
    """Indicator configuration."""
    type: IndicatorType
    name: str = Field(..., min_length=1)
    period: Optional[int] = Field(default=14, gt=0)
    source: SourceField = SourceField.CLOSE
    params: Dict[str, Any] = Field(default_factory=dict)


class PositionSizing(BaseModel):
    """Position sizing configuration."""
    method: str = Field(default="fixed", pattern="^(fixed|percent_risk|kelly)$")
    percent_risk: Optional[float] = Field(default=2.0, gt=0, le=100)
    fixed_amount: Optional[float] = None
    kelly_fraction: Optional[float] = Field(default=0.25, gt=0, le=1)


class StrategyDSL(BaseModel):
    """Complete Strategy DSL schema."""
    version: str = Field(default="1.0.0", pattern=r"^\d+\.\d+\.\d+$")
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    symbols: List[str] = Field(..., min_length=1)
    timeframe: str = Field(default="1h", pattern=r"^\d+[mhdw]$")
    
    indicators: List[IndicatorConfig] = Field(default_factory=list)
    rules: List[Rule] = Field(..., min_length=1)
    
    position_sizing: PositionSizing = Field(default_factory=PositionSizing)
    
    risk: Dict[str, Any] = Field(default_factory=dict)
    
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("rules")
    @classmethod
    def validate_rules_have_actions(cls, v):
        for rule in v:
            if not rule.enter_action and not rule.exit_action:
                raise ValueError(f"Rule '{rule.name}' must have at least enter_action or exit_action")
        return v


class StrategyValidationError(BaseModel):
    """Validation error details."""
    field: str
    message: str
    value: Optional[Any] = None


class StrategyValidationResult(BaseModel):
    """Result of strategy validation."""
    valid: bool
    errors: List[StrategyValidationError] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


def validate_strategy_dsl(data: Dict[str, Any]) -> StrategyValidationResult:
    """Validate a strategy DSL dictionary."""
    errors = []
    warnings = []
    
    try:
        strategy = StrategyDSL(**data)
    except Exception as e:
        errors.append(StrategyValidationError(
            field="root",
            message=str(e)
        ))
        return StrategyValidationResult(valid=False, errors=errors)
    
    indicator_names = {ind.name for ind in strategy.indicators}
    for rule in strategy.rules:
        for cond in rule.conditions:
            if cond.indicator and cond.indicator not in indicator_names:
                errors.append(StrategyValidationError(
                    field=f"rules.{rule.name}.conditions",
                    message=f"Indicator '{cond.indicator}' not defined in indicators",
                    value=cond.indicator
                ))
            if cond.compare_indicator and cond.compare_indicator not in indicator_names:
                errors.append(StrategyValidationError(
                    field=f"rules.{rule.name}.conditions",
                    message=f"Compare indicator '{cond.compare_indicator}' not defined",
                    value=cond.compare_indicator
                ))
    
    return StrategyValidationResult(
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings
    )