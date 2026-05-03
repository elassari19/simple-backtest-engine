"""Order splitting algorithms (TWAP/VWAP) for large trade execution.

This module provides:
- Time-Weighted Average Price (TWAP) execution
- Volume-Weighted Average Price (VWAP) execution
- Adaptive execution with market impact modeling
- Execution monitoring and reporting
"""

import asyncio
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Dict, List, Optional, Callable

import numpy as np


class SplitAlgorithm(Enum):
    """Order splitting algorithm types."""
    TWAP = "twap"
    VWAP = "vwap"
    POV = "pov"
    ADAPTIVE = "adaptive"


class ExecutionStatus(Enum):
    """Execution status states."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    PAUSED = "paused"
    FAILED = "failed"


@dataclass
class Slice:
    """Individual order slice in a split execution."""
    slice_id: str
    amount: float
    price: Optional[float] = None
    status: ExecutionStatus = ExecutionStatus.PENDING
    order_id: Optional[str] = None
    filled_amount: float = 0.0
    filled_price: float = 0.0
    created_at: datetime = field(default_factory=datetime.utcnow)
    filled_at: Optional[datetime] = None
    
    @property
    def fill_pct(self) -> float:
        if self.amount <= 0:
            return 0
        return (self.filled_amount / self.amount) * 100
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "slice_id": self.slice_id,
            "amount": self.amount,
            "price": self.price,
            "status": self.status.value,
            "order_id": self.order_id,
            "filled_amount": self.filled_amount,
            "filled_price": self.filled_price,
            "fill_pct": self.fill_pct,
            "created_at": self.created_at.isoformat(),
        }


@dataclass
class ExecutionPlan:
    """Complete execution plan for a split order."""
    plan_id: str
    symbol: str
    side: str
    total_amount: float
    algorithm: SplitAlgorithm
    
    slices: List[Slice] = field(default_factory=list)
    executed_amount: float = 0.0
    executed_value: float = 0.0
    avg_price: float = 0.0
    
    start_time: datetime = field(default_factory=datetime.utcnow)
    end_time: Optional[datetime] = None
    status: ExecutionStatus = ExecutionStatus.PENDING
    
    params: Dict[str, Any] = field(default_factory=dict)
    
    def get_progress(self) -> float:
        if self.total_amount <= 0:
            return 0
        return (self.executed_amount / self.total_amount) * 100
    
    def get_remaining(self) -> float:
        return self.total_amount - self.executed_amount
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "symbol": self.symbol,
            "side": self.side,
            "total_amount": self.total_amount,
            "algorithm": self.algorithm.value,
            "slices": [s.to_dict() for s in self.slices],
            "executed_amount": self.executed_amount,
            "executed_value": self.executed_value,
            "avg_price": self.avg_price,
            "progress": self.get_progress(),
            "status": self.status.value,
            "start_time": self.start_time.isoformat(),
        }


class BaseSplitter(ABC):
    """Abstract base class for order splitters."""
    
    def __init__(
        self,
        total_amount: float,
        num_slices: int,
        slice_duration_seconds: float = 60,
        start_delay_seconds: float = 0,
    ):
        self.total_amount = total_amount
        self.num_slices = num_slices
        self.slice_duration = timedelta(seconds=slice_duration_seconds)
        self.start_delay = timedelta(seconds=start_delay_seconds)
    
    @abstractmethod
    def calculate_slice_amounts(self) -> List[float]:
        """Calculate the amount for each slice."""
        pass
    
    @abstractmethod
    def calculate_slice_timing(self, slice_idx: int) -> timedelta:
        """Calculate timing offset for a slice."""
        pass
    
    def create_slices(self) -> List[Slice]:
        """Create slice objects based on algorithm."""
        amounts = self.calculate_slice_amounts()
        slices = []
        
        for i, amount in enumerate(amounts):
            timing = self.calculate_slice_timing(i)
            slice = Slice(
                slice_id=f"slice_{i}",
                amount=amount,
            )
            slices.append(slice)
        
        return slices


class TWAPSplitter(BaseSplitter):
    """Time-Weighted Average Price (TWAP) splitter.
    
    Splits order into equal time-based slices.
    """
    
    def calculate_slice_amounts(self) -> List[float]:
        """Equal amount per slice."""
        return [self.total_amount / self.num_slices] * self.num_slices
    
    def calculate_slice_timing(self, slice_idx: int) -> timedelta:
        """Linear time distribution."""
        return self.start_delay + (self.slice_duration * slice_idx)


class VWAPSplitter(BaseSplitter):
    """Volume-Weighted Average Price (VWAP) splitter.
    
    Splits order based on historical volume profiles.
    """
    
    def __init__(
        self,
        total_amount: float,
        num_slices: int,
        slice_duration_seconds: float = 60,
        start_delay_seconds: float = 0,
        volume_profile: Optional[List[float]] = None,
    ):
        super().__init__(
            total_amount=total_amount,
            num_slices=num_slices,
            slice_duration_seconds=slice_duration_seconds,
            start_delay_seconds=start_delay_seconds,
        )
        
        self.volume_profile = volume_profile or [1.0] * num_slices
    
    def calculate_slice_amounts(self) -> List[float]:
        """Amount weighted by volume profile."""
        total_volume = sum(self.volume_profile)
        weights = [v / total_volume for v in self.volume_profile]
        return [self.total_amount * w for w in weights]
    
    def calculate_slice_timing(self, slice_idx: int) -> timedelta:
        """Linear time distribution."""
        return self.start_delay + (self.slice_duration * slice_idx)


class POVSplitter(BaseSplitter):
    """Percentage of Volume (POV) splitter.
    
    Executes at a fixed percentage of market volume.
    """
    
    def __init__(
        self,
        total_amount: float,
        num_slices: int,
        slice_duration_seconds: float = 60,
        start_delay_seconds: float = 0,
        target_pov: float = 0.1,
        max_slice_amount: Optional[float] = None,
        min_slice_amount: float = 0,
    ):
        super().__init__(
            total_amount=total_amount,
            num_slices=num_slices,
            slice_duration_seconds=slice_duration_seconds,
            start_delay_seconds=start_delay_seconds,
        )
        
        self.target_pov = target_pov
        self.max_slice_amount = max_slice_amount
        self.min_slice_amount = min_slice_amount
    
    def calculate_slice_amounts(self, estimated_volume: float = 1000000) -> List[float]:
        """Calculate slice amounts based on POV."""
        slice_amounts = []
        
        for _ in range(self.num_slices):
            target_amount = estimated_volume * self.target_pov / self.num_slices
            
            if self.max_slice_amount:
                target_amount = min(target_amount, self.max_slice_amount)
            
            target_amount = max(target_amount, self.min_slice_amount)
            
            slice_amounts.append(target_amount)
        
        total = sum(slice_amounts)
        
        if total > self.total_amount:
            scale = self.total_amount / total
            slice_amounts = [a * scale for a in slice_amounts]
        
        remaining = self.total_amount - sum(slice_amounts[:-1])
        slice_amounts[-1] += remaining
        
        return slice_amounts
    
    def calculate_slice_timing(self, slice_idx: int) -> timedelta:
        return self.start_delay + (self.slice_duration * slice_idx)


class AdaptiveSplitter(BaseSplitter):
    """Adaptive splitter that adjusts based on market conditions.
    
    Uses real-time market data to optimize execution.
    """
    
    def __init__(
        self,
        total_amount: float,
        num_slices: int,
        slice_duration_seconds: float = 60,
        start_delay_seconds: float = 0,
        volatility_factor: float = 1.0,
        urgency: float = 0.5,
    ):
        super().__init__(
            total_amount=total_amount,
            num_slices=num_slices,
            slice_duration_seconds=slice_duration_seconds,
            start_delay_seconds=start_delay_seconds,
        )
        
        self.volatility_factor = volatility_factor
        self.urgency = urgency
    
    def calculate_slice_amounts(
        self,
        market_volatility: float = 0.02,
        order_book_imbalance: float = 0.5,
    ) -> List[float]:
        """Calculate adaptive slice amounts."""
        urgency_weights = []
        
        for i in range(self.num_slices):
            normalized_pos = i / (self.num_slices - 1) if self.num_slices > 1 else 0
            
            early_weight = (1 - self.urgency) * (1 - normalized_pos)
            late_weight = self.urgency * normalized_pos
            
            volatility_boost = 1 + (market_volatility * self.volatility_factor)
            
            imbalance_penalty = 1.0
            if order_book_imbalance > 0.7:
                imbalance_penalty = 1.2
            elif order_book_imbalance < 0.3:
                imbalance_penalty = 0.8
            
            weight = (early_weight + late_weight) * volatility_boost * imbalance_penalty
            urgency_weights.append(weight)
        
        total_weight = sum(urgency_weights)
        weights = [w / total_weight for w in urgency_weights]
        
        return [self.total_amount * w for w in weights]
    
    def calculate_slice_timing(self, slice_idx: int) -> timedelta:
        if self.urgency >= 0.8:
            return self.start_delay
        elif self.urgency <= 0.2:
            return self.start_delay + (self.slice_duration * slice_idx)
        else:
            return self.start_delay + (self.slice_duration * slice_idx * 0.5)


class OrderSplitter:
    """Main order splitter orchestrator."""
    
    SPLITTER_MAP = {
        SplitAlgorithm.TWAP: TWAPSplitter,
        SplitAlgorithm.VWAP: VWAPSplitter,
        SplitAlgorithm.POV: POVSplitter,
        SplitAlgorithm.ADAPTIVE: AdaptiveSplitter,
    }
    
    def __init__(
        self,
        order_executor: Optional[Callable] = None,
    ):
        self.order_executor = order_executor
        self._active_plans: Dict[str, ExecutionPlan] = {}
    
    def create_plan(
        self,
        plan_id: str,
        symbol: str,
        side: str,
        amount: float,
        algorithm: SplitAlgorithm,
        **params,
    ) -> ExecutionPlan:
        """Create an execution plan."""
        
        splitter_class = self.SPLITTER_MAP.get(algorithm)
        if not splitter_class:
            raise ValueError(f"Unknown algorithm: {algorithm}")
        
        num_slices = params.get("num_slices", 10)
        slice_duration = params.get("slice_duration_seconds", 60)
        start_delay = params.get("start_delay_seconds", 0)
        
        splitter = splitter_class(
            total_amount=amount,
            num_slices=num_slices,
            slice_duration_seconds=slice_duration,
            start_delay_seconds=start_delay,
            **params,
        )
        
        slices = splitter.create_slices()
        
        plan = ExecutionPlan(
            plan_id=plan_id,
            symbol=symbol,
            side=side,
            total_amount=amount,
            algorithm=algorithm,
            slices=slices,
            params=params,
        )
        
        self._active_plans[plan_id] = plan
        
        return plan
    
    async def execute_plan(
        self,
        plan_id: str,
        executor_func: Callable[[str, float, Optional[float]], Any],
    ) -> ExecutionPlan:
        """Execute an order splitting plan."""
        plan = self._active_plans.get(plan_id)
        if not plan:
            raise ValueError(f"Plan not found: {plan_id}")
        
        plan.status = ExecutionStatus.RUNNING
        
        for slice in plan.slices:
            slice.status = ExecutionStatus.PENDING
            
            try:
                result = await executor_func(
                    symbol=plan.symbol,
                    amount=slice.amount,
                    price=slice.price,
                )
                
                slice.order_id = result.get("order_id")
                slice.status = ExecutionStatus.COMPLETED
                slice.filled_amount = result.get("filled_amount", slice.amount)
                slice.filled_price = result.get("filled_price", 0)
                slice.filled_at = datetime.utcnow()
                
                plan.executed_amount += slice.filled_amount
                plan.executed_value += slice.filled_amount * slice.filled_price
                
                if plan.executed_amount > 0:
                    plan.avg_price = plan.executed_value / plan.executed_amount
                
                await asyncio.sleep(0.1)
                
            except Exception as e:
                slice.status = ExecutionStatus.FAILED
                plan.status = ExecutionStatus.FAILED
                raise
        
        if plan.get_progress() >= 99:
            plan.status = ExecutionStatus.COMPLETED
            plan.end_time = datetime.utcnow()
        
        return plan
    
    def get_plan(self, plan_id: str) -> Optional[ExecutionPlan]:
        """Get execution plan by ID."""
        return self._active_plans.get(plan_id)
    
    def cancel_plan(self, plan_id: str) -> bool:
        """Cancel an active execution plan."""
        plan = self._active_plans.get(plan_id)
        if not plan:
            return False
        
        if plan.status == ExecutionStatus.RUNNING:
            plan.status = ExecutionStatus.CANCELLED
            plan.end_time = datetime.utcnow()
            
            for slice in plan.slices:
                if slice.status == ExecutionStatus.PENDING:
                    slice.status = ExecutionStatus.CANCELLED
            
            return True
        
        return False
    
    def pause_plan(self, plan_id: str) -> bool:
        """Pause an active execution plan."""
        plan = self._active_plans.get(plan_id)
        if not plan or plan.status != ExecutionStatus.RUNNING:
            return False
        
        plan.status = ExecutionStatus.PAUSED
        
        for slice in plan.slices:
            if slice.status == ExecutionStatus.PENDING:
                break
        
        return True
    
    def resume_plan(self, plan_id: str) -> bool:
        """Resume a paused execution plan."""
        plan = self._active_plans.get(plan_id)
        if not plan or plan.status != ExecutionStatus.PAUSED:
            return False
        
        plan.status = ExecutionStatus.RUNNING
        return True
    
    def get_active_plans(self) -> List[ExecutionPlan]:
        """Get all active execution plans."""
        return [
            p for p in self._active_plans.values()
            if p.status in (ExecutionStatus.PENDING, ExecutionStatus.RUNNING, ExecutionStatus.PAUSED)
        ]
    
    def get_plan_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get execution plan history."""
        plans = sorted(
            self._active_plans.values(),
            key=lambda p: p.start_time,
            reverse=True,
        )
        
        return [p.to_dict() for p in plans[:limit]]


def create_splitter(
    algorithm: SplitAlgorithm = SplitAlgorithm.TWAP,
    **params,
) -> BaseSplitter:
    """Factory function to create an order splitter."""
    splitter_class = OrderSplitter.SPLITTER_MAP.get(algorithm)
    if not splitter_class:
        raise ValueError(f"Unknown algorithm: {algorithm}")
    
    return splitter_class(**params)