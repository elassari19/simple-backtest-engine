"""AI Compiler - transforms Strategy DSL JSON into executable Python code."""

import json
import ast
import textwrap
from typing import Dict, Any, Optional
from uuid import uuid4

from core.ai_strategy.dsl_schema import (
    StrategyDSL, Condition, Rule, IndicatorConfig, 
    IndicatorType, SourceField, ConditionOperator, LogicalOperator,
    OrderSide, OrderType, PositionSizing
)


class AICompiler:
    """Compiles Strategy DSL JSON into executable Python strategy code."""

    def __init__(self):
        self._imports: set = {
            "import asyncio",
            "from abc import ABC, abstractmethod",
            "from datetime import datetime",
            "from typing import Optional, Dict, Any, List",
            "from uuid import uuid4",
            "from core.types import Candle, Order, OrderSide, OrderType, Position",
            "from core.strategy.base import BaseStrategy",
            "from core.analysis.indicators import IndicatorRegistry"
        }
        self._indicator_registry: Dict[str, str] = {
            IndicatorType.EMA: "ema",
            IndicatorType.SMA: "sma",
            IndicatorType.RSI: "rsi",
            IndicatorType.MACD: "macd",
            IndicatorType.BOLLINGER: "bollinger",
            IndicatorType.ATR: "atr",
            IndicatorType.VWAP: "vwap",
        }

    def compile(self, dsl_dict: Dict[str, Any], output_path: Optional[str] = None) -> str:
        """Compile Strategy DSL to Python code."""
        strategy = StrategyDSL(**dsl_dict)
        code = self._generate_strategy_class(strategy)
        
        if output_path:
            with open(output_path, "w") as f:
                f.write(code)
        
        return code

    def _generate_strategy_class(self, strategy: StrategyDSL) -> str:
        """Generate the complete strategy class."""
        class_name = self._sanitize_class_name(strategy.name)
        
        lines = []
        lines.extend(self._generate_imports())
        lines.append("")
        lines.append(f"class {class_name}(BaseStrategy):")
        lines.append(f'    """Auto-generated strategy from DSL: {strategy.name}"""')
        lines.append("")
        lines.append(f"    def __init__(self):")
        lines.append(f'        super().__init__(name="{strategy.name}")')
        lines.append(f'        self.symbols = {json.dumps(strategy.symbols)}')
        lines.append(f'        self.timeframe = "{strategy.timeframe}"')
        lines.append(f'        self._indicators_config = {json.dumps([ind.model_dump() for ind in strategy.indicators])}')
        lines.append(f'        self._rules = {json.dumps([rule.model_dump() for rule in strategy.rules])}')
        lines.append(f'        self._position_sizing = {json.dumps(strategy.position_sizing.model_dump())}')
        lines.append(f'        self._position = None')
        lines.append(f'        self._last_signal = None')
        lines.append("")
        lines.extend(self._generate_on_init(strategy))
        lines.append("")
        lines.extend(self._generate_on_candle(strategy))
        lines.append("")
        lines.extend(self._generate_helper_methods(strategy))
        
        return "\n".join(lines)

    def _generate_imports(self) -> List[str]:
        return sorted(list(self._imports))

    def _generate_on_init(self, strategy: StrategyDSL) -> List[str]:
        lines = ["    async def on_init(self) -> None:"]
        lines.append('        """Initialize strategy - register indicators."""')
        
        for ind in strategy.indicators:
            ind_type = self._indicator_registry.get(ind.type, ind.type.value)
            lines.append(f'        self.register_indicator("{ind.name}", {{')
            lines.append(f'            "type": "{ind_type}",')
            lines.append(f'            "period": {ind.period},')
            lines.append(f'            "source": "{ind.source.value}",')
            lines.append(f'            "params": {json.dumps(ind.params)}')
            lines.append(f'        }})')
        
        if not strategy.indicators:
            lines.append("        pass")
        
        return lines

    def _generate_on_candle(self, strategy: StrategyDSL) -> List[str]:
        lines = ["    async def on_candle(self, candle: Candle) -> None:"]
        lines.append('        """Main evaluation loop - evaluate all rules."""')
        lines.append("        self._last_candle = candle")
        lines.append("")
        lines.append("        current_price = candle.close")
        lines.append("        indicators = self._get_indicator_values()")
        lines.append("")
        lines.append("        # Check exit conditions first")
        lines.extend(self._generate_exit_logic(strategy))
        lines.append("")
        lines.append("        # Check entry conditions")
        lines.extend(self._generate_entry_logic(strategy))
        
        return lines

    def _generate_exit_logic(self, strategy: StrategyDSL) -> List[str]:
        lines = []
        has_exit = any(rule.exit_action for rule in strategy.rules)
        
        if not has_exit:
            lines.append("        # No exit rules defined")
            return lines
        
        lines.append("        if self._position:")
        for i, rule in enumerate(strategy.rules):
            if not rule.exit_action:
                continue
            
            cond_code = self._generate_conditions_code(rule, indent=5)
            action_code = self._generate_exit_action_code(rule.exit_action, i)
            
            lines.append(f"        # Rule: {rule.name}")
            lines.append(f"        if {cond_code}:")
            lines.append(action_code)
            lines.append("")
        
        return lines

    def _generate_entry_logic(self, strategy: StrategyDSL) -> List[str]:
        lines = []
        
        for i, rule in enumerate(strategy.rules):
            if not rule.enter_action:
                continue
            
            cond_code = self._generate_conditions_code(rule, indent=3)
            action_code = self._generate_enter_action_code(rule.enter_action, i)
            
            lines.append(f"        # Rule: {rule.name}")
            lines.append(f"        if {cond_code}:")
            lines.append(action_code)
            lines.append("            return")
            lines.append("")
        
        return lines

    def _generate_conditions_code(self, rule: Rule, indent: int) -> str:
        """Generate Python condition code from rule conditions."""
        indent_str = " " * indent
        
        if not rule.conditions:
            return "True"
        
        conditions = []
        for cond in rule.conditions:
            cond_str = self._generate_single_condition(cond, indent_str)
            conditions.append(cond_str)
        
        if len(conditions) == 1:
            return conditions[0]
        
        if rule.logical_operator == LogicalOperator.OR:
            return f'({" or ".join(conditions)})'
        return f'({" and ".join(conditions)})'

    def _generate_single_condition(self, cond: Condition, indent_str: str) -> str:
        """Generate code for a single condition."""
        ind_name = cond.indicator or "price"
        
        if cond.operator == ConditionOperator.CROSSES_ABOVE:
            return f'self._check_cross_above("{ind_name}", {cond.value})'
        if cond.operator == ConditionOperator.CROSSES_BELOW:
            return f'self._check_cross_below("{ind_name}", {cond.value})'
        
        left = f'indicators.get("{ind_name}", {{"value": current_price}})["value"]'
        
        if cond.compare_indicator:
            right = f'indicators.get("{cond.compare_indicator}", {{"value": 0}})["value"]'
        elif cond.field:
            right = f'candle.{cond.field.value}'
        else:
            right = str(cond.value)
        
        op_map = {
            ConditionOperator.EQUALS: "==",
            ConditionOperator.NOT_EQUALS: "!=",
            ConditionOperator.GREATER_THAN: ">",
            ConditionOperator.LESS_THAN: "<",
            ConditionOperator.GREATER_EQUAL: ">=",
            ConditionOperator.LESS_EQUAL: "<=",
        }
        
        op = op_map.get(cond.operator, "==")
        return f"({left} {op} {right})"

    def _generate_enter_action_code(self, action: Dict[str, Any], rule_idx: int) -> List[str]:
        """Generate code for enter position action."""
        lines = []
        
        side = action.get("side", "buy")
        amount_type = action.get("amount_type", "percent")
        amount = action.get("amount", 10)
        
        if amount_type == "percent":
            lines.append(f'            amount = current_price * ({amount} / 100)')
        else:
            lines.append(f'            amount = {amount}')
        
        lines.append(f'            order = Order(')
        lines.append(f'                id=str(uuid4()),')
        lines.append(f'                symbol=candle.symbol,')
        lines.append(f'                side=OrderSide.{side.upper()},')
        lines.append(f'                type=OrderType.{action.get("order_type", "market").upper()},')
        lines.append(f'                quantity=amount,')
        
        if action.get("limit_price"):
            lines.append(f'                price={action.get("limit_price")},')
        if action.get("stop_price"):
            lines.append(f'                stop_price={action.get("stop_price")},')
        if action.get("stop_loss"):
            lines.append(f'                stop_loss={action.get("stop_loss")},')
        if action.get("take_profit"):
            lines.append(f'                take_profit={action.get("take_profit")},')
        
        lines.append(f'                timestamp=candle.timestamp')
        lines.append(f'            )')
        lines.append(f'            await self._broker.submit_order(order)')
        
        if action.get("comment"):
            lines.append(f'            self._last_signal = "{action["comment"]}"')
        
        return lines

    def _generate_exit_action_code(self, action: Dict[str, Any], rule_idx: int) -> List[str]:
        """Generate code for exit position action."""
        lines = []
        
        amount_type = action.get("amount_type", "all")
        
        if amount_type == "all":
            lines.append(f'            close_amount = self._position.quantity')
        elif amount_type == "percent":
            percent = action.get("amount", 100)
            lines.append(f'            close_amount = self._position.quantity * ({percent} / 100)')
        else:
            lines.append(f'            close_amount = {action.get("amount", 100)}')
        
        lines.append(f'            order = Order(')
        lines.append(f'                id=str(uuid4()),')
        lines.append(f'                symbol=self._position.symbol,')
        lines.append(f'                side=OrderSide.SELL if self._position.side == "long" else OrderSide.BUY,')
        lines.append(f'                type=OrderType.{action.get("order_type", "market").upper()},')
        lines.append(f'                quantity=close_amount,')
        lines.append(f'                timestamp=datetime.utcnow()')
        lines.append(f'            )')
        lines.append(f'            await self._broker.submit_order(order)')
        lines.append(f'            self._position = None')
        
        if action.get("comment"):
            lines.append(f'            self._last_signal = "{action["comment"]}"')
        
        return lines

    def _generate_helper_methods(self, strategy: StrategyDSL) -> List[str]:
        """Generate helper methods."""
        lines = []
        lines.append("    def _get_indicator_values(self) -> Dict[str, Any]:")
        lines.append('        """Get current indicator values."""')
        lines.append("        return {name: self.get_indicator(name) or {} for name in self._indicators}")
        lines.append("")
        
        lines.append("    def _check_cross_above(self, indicator: str, threshold: float) -> bool:")
        lines.append('        """Check if indicator crosses above threshold."""')
        lines.append("        current = self.get_indicator(indicator)")
        lines.append("        if not current or not current.get('prev'):")
        lines.append("            return False")
        lines.append("        prev = current.get('prev', 0)")
        lines.append("        curr = current.get('value', 0)")
        lines.append("        return prev <= threshold and curr > threshold")
        lines.append("")
        
        lines.append("    def _check_cross_below(self, indicator: str, threshold: float) -> bool:")
        lines.append('        """Check if indicator crosses below threshold."""')
        lines.append("        current = self.get_indicator(indicator)")
        lines.append("        if not current or not current.get('prev'):")
        lines.append("            return False")
        lines.append("        prev = current.get('prev', 0)")
        lines.append("        curr = current.get('value', 0)")
        lines.append("        return prev >= threshold and curr < threshold")
        lines.append("")
        
        lines.append("    @property")
        lines.append("    def position(self) -> Optional[Position]:")
        lines.append("        return self._position")
        
        return lines

    def _sanitize_class_name(self, name: str) -> str:
        """Sanitize strategy name to valid Python class name."""
        sanitized = "".join(c if c.isalnum() or c == "_" else "_" for c in name)
        if sanitized[0].isdigit():
            sanitized = "Strategy_" + sanitized
        return sanitized


def compile_strategy_dsl(dsl_dict: Dict[str, Any], output_path: Optional[str] = None) -> str:
    """Convenience function to compile Strategy DSL."""
    compiler = AICompiler()
    return compiler.compile(dsl_dict, output_path)