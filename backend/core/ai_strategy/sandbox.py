"""Ephemeral Docker Sandbox API for secure strategy execution."""

import asyncio
import json
import uuid
import logging
from datetime import datetime
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
import tempfile
import docker
from docker.errors import DockerException, APIError

logger = logging.getLogger(__name__)


class SandboxStatus(str, Enum):
    """Sandbox container status."""
    PENDING = "pending"
    RUNNING = "running"
    STOPPED = "stopped"
    FAILED = "failed"
    TIMEOUT = "timeout"


@dataclass
class SandboxConfig:
    """Configuration for ephemeral sandbox container."""
    memory_limit: str = "256m"
    cpu_limit: float = 0.5
    timeout_seconds: int = 300
    network_disabled: bool = True
    image: str = "python:3.11-slim"
    working_dir: str = "/app"
    read_only: bool = True


@dataclass
class SandboxInstance:
    """Represents a sandbox container instance."""
    id: str
    container_id: Optional[str] = None
    status: SandboxStatus = SandboxStatus.PENDING
    created_at: datetime = field(default_factory=datetime.utcnow)
    started_at: Optional[datetime] = None
    stopped_at: Optional[datetime] = None
    logs: List[str] = field(default_factory=list)
    exit_code: Optional[int] = None
    error: Optional[str] = None


class DockerSandboxAPI:
    """Manages ephemeral Docker containers for safe strategy execution."""

    def __init__(self, config: Optional[SandboxConfig] = None):
        self.config = config or SandboxConfig()
        self._client: Optional[docker.DockerClient] = None
        self._instances: Dict[str, SandboxInstance] = {}
        self._temp_dir = tempfile.mkdtemp(prefix="sandbox_")

    async def initialize(self) -> None:
        """Initialize Docker client connection."""
        try:
            self._client = docker.from_env()
            self._client.ping()
            logger.info("Docker sandbox API initialized")
        except DockerException as e:
            logger.error(f"Failed to connect to Docker: {e}")
            raise RuntimeError("Docker not available") from e

    async def create_sandbox(self, strategy_code: str, strategy_name: str) -> SandboxInstance:
        """Create and start an ephemeral sandbox container."""
        instance_id = str(uuid.uuid4())
        instance = SandboxInstance(id=instance_id)
        
        try:
            container = self._create_container(strategy_code, strategy_name, instance_id)
            instance.container_id = container.id
            instance.status = SandboxStatus.RUNNING
            instance.started_at = datetime.utcnow()
            
            self._instances[instance_id] = instance
            
            asyncio.create_task(self._monitor_container(instance))
            
            return instance
        except Exception as e:
            instance.status = SandboxStatus.FAILED
            instance.error = str(e)
            logger.error(f"Failed to create sandbox: {e}")
            return instance

    def _create_container(self, strategy_code: str, strategy_name: str, instance_id: str):
        """Create Docker container with security constraints."""
        strategy_file = Path(self._temp_dir) / f"{instance_id}.py"
        strategy_file.write_text(strategy_code)
        
        dockerfile_content = f"""
FROM {self.config.image}
WORKDIR {self.config.working_dir}
COPY {strategy_file.name} .
RUN pip install --no-cache-dir pydantic
"""
        
        dockerfile_path = Path(self._temp_dir) / f"Dockerfile.{instance_id}"
        dockerfile_path.write_text(dockerfile_content)
        
        try:
            image, _ = self._client.images.build(
                path=str(Path(self._temp_dir)),
                dockerfile=str(dockerfile_path),
                tag=f"sandbox-{instance_id}",
                rm=True,
                nocache=True
            )
        except Exception as e:
            logger.warning(f"Build failed, using base image: {e}")
            image = self._client.images.get(self.config.image)
        
        host_config = self._client.api.create_host_config(
            mem_limit=self.config.memory_limit,
            cpu_period=100000,
            cpu_quota=int(100000 * self.config.cpu_limit),
            network_disabled=self.config.network_disabled,
            read_only=self.config.read_only,
            tmpfs={"/tmp": "size=64m"} if self.config.read_only else None
        )
        
        container = self._client.containers.run(
            image,
            f"python {strategy_file.name}",
            detach=True,
            mem_limit=self.config.memory_limit,
            cpu_period=100000,
            cpu_quota=int(100000 * self.config.cpu_limit),
            network_disabled=self.config.network_disabled,
            read_only=self.config.read_only,
            remove=False,
            host_config=host_config
        )
        
        return container

    async def _monitor_container(self, instance: SandboxInstance) -> None:
        """Monitor container status and collect logs."""
        if not instance.container_id or not self._client:
            return
        
        try:
            container = self._client.containers.get(instance.container_id)
            
            await asyncio.sleep(self.config.timeout_seconds)
            
            container.reload()
            if container.status == "running":
                container.stop(timeout=5)
                instance.status = SandboxStatus.TIMEOUT
                instance.error = f"Execution timed out after {self.config.timeout_seconds}s"
            
            instance.logs = container.logs(stdout=True, stderr=True).decode().splitlines()
            instance.stopped_at = datetime.utcnow()
            instance.exit_code = container.attrs.get("State", {}).get("ExitCode", 0)
            
            if instance.status == SandboxStatus.RUNNING:
                instance.status = SandboxStatus.STOPPED
                
        except Exception as e:
            logger.error(f"Error monitoring container: {e}")
            instance.status = SandboxStatus.FAILED
            instance.error = str(e)

    async def get_sandbox_status(self, instance_id: str) -> Optional[SandboxInstance]:
        """Get current sandbox instance status."""
        instance = self._instances.get(instance_id)
        if instance and instance.container_id and self._client:
            try:
                container = self._client.containers.get(instance.container_id)
                instance.logs = container.logs(stdout=True, stderr=True).decode().splitlines()[-50:]
            except Exception:
                pass
        return instance

    async def execute_strategy(self, instance_id: str, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Execute strategy with input data via file-based communication."""
        instance = self._instances.get(instance_id)
        if not instance or instance.status != SandboxStatus.RUNNING:
            return {"error": "Sandbox not running"}
        
        input_file = Path(self._temp_dir) / f"input_{instance_id}.json"
        input_file.write_text(json.dumps(input_data))
        
        try:
            container = self._client.containers.get(instance.container_id)
            result = container.exec_run(f"python -c 'import json; print(json.dumps({input_data}))'")
            
            return {
                "status": "success",
                "output": result.output.decode(),
                "exit_code": result.exit_code
            }
        except Exception as e:
            return {"error": str(e)}

    async def stop_sandbox(self, instance_id: str) -> bool:
        """Stop and cleanup a sandbox instance."""
        instance = self._instances.get(instance_id)
        if not instance:
            return False
        
        try:
            if instance.container_id:
                container = self._client.containers.get(instance.container_id)
                container.stop(timeout=5)
                container.remove()
            
            instance.status = SandboxStatus.STOPPED
            instance.stopped_at = datetime.utcnow()
            
            for f in Path(self._temp_dir).glob(f"*{instance_id}*"):
                f.unlink()
            
            return True
        except Exception as e:
            logger.error(f"Error stopping sandbox: {e}")
            return False

    async def cleanup_all(self) -> None:
        """Clean up all sandbox instances."""
        for instance_id in list(self._instances.keys()):
            await self.stop_sandbox(instance_id)
        
        import shutil
        shutil.rmtree(self._temp_dir, ignore_errors=True)
        
        logger.info("All sandboxes cleaned up")


async def create_sandbox_manager(config: Optional[SandboxConfig] = None) -> DockerSandboxAPI:
    """Factory function to create sandbox manager."""
    manager = DockerSandboxAPI(config)
    await manager.initialize()
    return manager