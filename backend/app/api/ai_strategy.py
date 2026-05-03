"""AI Strategy Generation and Sandbox API endpoints."""

import os
import json
import uuid
from typing import Optional
from datetime import datetime

from fastapi import APIRouter, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field
from pydantic.functional_validators import model_validator

from core.ai_strategy.dsl_schema import validate_strategy_dsl
from core.ai_strategy.compiler import AICompiler
from core.ai_strategy.sandbox import (
    DockerSandboxAPI, 
    SandboxConfig,
    create_sandbox_manager,
    SandboxStatus
)

router = APIRouter(prefix="/ai-strategy", tags=["ai-strategy"])


class StrategyDSLRequest(BaseModel):
    """Request body for Strategy DSL."""
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    symbols: list[str] = Field(..., min_length=1)
    timeframe: str = "1h"
    indicators: list[dict] = Field(default_factory=list)
    rules: list[dict] = Field(..., min_length=1)
    position_sizing: dict = Field(default_factory=lambda: {"method": "fixed", "percent_risk": 2.0})
    risk: dict = Field(default_factory=dict)

    @model_validator(mode='before')
    @classmethod
    def add_version(cls, data):
        if isinstance(data, dict):
            data.setdefault('version', '1.0.0')
        return data


class StrategyCompileResponse(BaseModel):
    """Response from strategy compilation."""
    strategy_id: str
    name: str
    python_code: str
    validation: dict


class SandboxExecuteRequest(BaseModel):
    """Request to execute strategy in sandbox."""
    strategy_id: str
    input_data: dict = Field(default_factory=dict)


class SandboxExecuteResponse(BaseModel):
    """Response from sandbox execution."""
    sandbox_id: str
    status: str
    result: Optional[dict] = None
    error: Optional[str] = None


_sandbox_manager: Optional[DockerSandboxAPI] = None
_compiled_strategies: dict = {}


async def get_sandbox_manager() -> DockerSandboxAPI:
    """Get or create sandbox manager."""
    global _sandbox_manager
    if _sandbox_manager is None:
        config = SandboxConfig(
            memory_limit=os.getenv("SANDBOX_MEMORY", "256m"),
            cpu_limit=float(os.getenv("SANDBOX_CPU", "0.5")),
            timeout_seconds=int(os.getenv("SANDBOX_TIMEOUT", "300")),
            network_disabled=True
        )
        _sandbox_manager = await create_sandbox_manager(config)
    return _sandbox_manager


@router.post("/compile", response_model=StrategyCompileResponse)
async def compile_strategy(request: StrategyDSLRequest):
    """Compile Strategy DSL into executable Python code."""
    dsl_dict = request.model_dump()
    
    validation_result = validate_strategy_dsl(dsl_dict)
    if not validation_result.valid:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Strategy DSL validation failed",
                "errors": [e.model_dump() for e in validation_result.errors]
            }
        )
    
    compiler = AICompiler()
    python_code = compiler.compile(dsl_dict)
    
    strategy_id = str(uuid.uuid4())
    _compiled_strategies[strategy_id] = {
        "name": request.name,
        "code": python_code,
        "dsl": dsl_dict,
        "created_at": datetime.utcnow()
    }
    
    return StrategyCompileResponse(
        strategy_id=strategy_id,
        name=request.name,
        python_code=python_code,
        validation={
            "valid": True,
            "warnings": validation_result.warnings
        }
    )


@router.post("/validate")
async def validate_strategy(dsl_dict: dict):
    """Validate a Strategy DSL without compiling."""
    validation_result = validate_strategy_dsl(dsl_dict)
    
    return {
        "valid": validation_result.valid,
        "errors": [e.model_dump() for e in validation_result.errors],
        "warnings": validation_result.warnings
    }


@router.post("/sandbox/create")
async def create_sandbox(request: StrategyCompileResponse):
    """Create a sandbox execution environment for a compiled strategy."""
    strategy = _compiled_strategies.get(request.strategy_id)
    if not strategy:
        raise HTTPException(
            status_code=404,
            detail="Strategy not found. Compile a strategy first."
        )
    
    sandbox_manager = await get_sandbox_manager()
    instance = await sandbox_manager.create_sandbox(
        strategy_code=strategy["code"],
        strategy_name=strategy["name"]
    )
    
    return {
        "sandbox_id": instance.id,
        "status": instance.status.value,
        "created_at": instance.created_at.isoformat()
    }


@router.post("/sandbox/execute")
async def execute_in_sandbox(request: SandboxExecuteRequest):
    """Execute a strategy in the sandbox with input data."""
    sandbox_manager = await get_sandbox_manager()
    
    try:
        result = await sandbox_manager.execute_strategy(
            instance_id=request.sandbox_id,
            input_data=request.input_data
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/sandbox/{sandbox_id}")
async def get_sandbox_status(sandbox_id: str):
    """Get sandbox execution status."""
    sandbox_manager = await get_sandbox_manager()
    instance = await sandbox_manager.get_sandbox_status(sandbox_id)
    
    if not instance:
        raise HTTPException(status_code=404, detail="Sandbox not found")
    
    return {
        "sandbox_id": instance.id,
        "status": instance.status.value,
        "created_at": instance.created_at.isoformat(),
        "started_at": instance.started_at.isoformat() if instance.started_at else None,
        "stopped_at": instance.stopped_at.isoformat() if instance.stopped_at else None,
        "exit_code": instance.exit_code,
        "logs": instance.logs[-20:] if instance.logs else [],
        "error": instance.error
    }


@router.delete("/sandbox/{sandbox_id}")
async def stop_sandbox(sandbox_id: str):
    """Stop and cleanup a sandbox."""
    sandbox_manager = await get_sandbox_manager()
    success = await sandbox_manager.stop_sandbox(sandbox_id)
    
    if not success:
        raise HTTPException(status_code=404, detail="Sandbox not found")
    
    return {"success": True, "message": "Sandbox stopped and cleaned up"}


@router.get("/strategy/{strategy_id}")
async def get_compiled_strategy(strategy_id: str):
    """Get a previously compiled strategy."""
    strategy = _compiled_strategies.get(strategy_id)
    
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")
    
    return {
        "strategy_id": strategy_id,
        "name": strategy["name"],
        "dsl": strategy["dsl"],
        "created_at": strategy["created_at"].isoformat()
    }


@router.post("/sandbox/cleanup")
async def cleanup_sandboxes(background_tasks: BackgroundTasks):
    """Cleanup all sandbox instances."""
    sandbox_manager = await get_sandbox_manager()
    await sandbox_manager.cleanup_all()
    
    return {"success": True, "message": "All sandboxes cleaned up"}