"""Narrow Docker control surface for the allowlisted victim container."""
import logging
import threading
import time
from abc import ABC, abstractmethod
from collections import deque

import requests

from . import audit

LOGGER = logging.getLogger(__name__)
COMPOSE_SERVICE_LABEL = "com.docker.compose.service"
COMPOSE_PROJECT_LABEL = "com.docker.compose.project"


class ContainerRuntime(ABC):
    @abstractmethod
    def stats(self):
        """Return normalized CPU and memory metrics for the victim container."""

    @abstractmethod
    def restart_and_wait(self, health_url, timeout=45):
        """Restart the victim container and wait for its health endpoint."""


class RestartGuard:
    def __init__(
        self,
        cooldown_seconds=60,
        restart_limit=3,
        window_seconds=600,
        monotonic=time.monotonic,
    ):
        self.cooldown_seconds = cooldown_seconds
        self.restart_limit = restart_limit
        self.window_seconds = window_seconds
        self._monotonic = monotonic
        self._restart_times = deque()
        self._last_restart = None
        self._lock = threading.Lock()

    def record_attempt(self):
        with self._lock:
            now = self._monotonic()
            while self._restart_times and now - self._restart_times[0] >= self.window_seconds:
                self._restart_times.popleft()
            if self._last_restart is not None and now - self._last_restart < self.cooldown_seconds:
                raise RuntimeError("Victim restart cooldown is active")
            if len(self._restart_times) >= self.restart_limit:
                raise RuntimeError("Victim restart limit reached (3 per 10 minutes)")
            self._last_restart = now
            self._restart_times.append(now)


class DockerSDKRuntime(ContainerRuntime):
    def __init__(
        self,
        client=None,
        service_name="victim-app",
        project_name=None,
        allowed_names=("victim-app",),
        restart_cooldown_seconds=60,
        restart_limit=3,
        restart_window_seconds=600,
        health_poll_seconds=1,
        monotonic=time.monotonic,
        sleep=time.sleep,
        restart_guard=None,
    ):
        if client is None:
            import docker

            client = docker.from_env()
        self.client = client
        self.client.ping()
        self.service_name = service_name
        self.project_name = project_name
        self.allowed_names = frozenset(name.lstrip("/") for name in allowed_names)
        self.restart_cooldown_seconds = restart_cooldown_seconds
        self.restart_limit = restart_limit
        self.restart_window_seconds = restart_window_seconds
        self.health_poll_seconds = health_poll_seconds
        self._monotonic = monotonic
        self._sleep = sleep
        self._previous_cpu = {}
        self._restart_lock = threading.Lock()
        self.restart_guard = restart_guard or RestartGuard(
            cooldown_seconds=restart_cooldown_seconds,
            restart_limit=restart_limit,
            window_seconds=restart_window_seconds,
            monotonic=monotonic,
        )

    def find_victim(self):
        containers = self.client.containers.list(all=True)
        matches = []
        for container in containers:
            labels = getattr(container, "labels", None)
            if labels is None:
                labels = getattr(container, "attrs", {}).get("Config", {}).get("Labels") or {}
            label_match = labels.get(COMPOSE_SERVICE_LABEL) == self.service_name
            if self.project_name:
                label_match = label_match and labels.get(COMPOSE_PROJECT_LABEL) == self.project_name
            name = str(getattr(container, "name", "")).lstrip("/")
            name_match = name in self.allowed_names
            if label_match or name_match:
                matches.append(container)

        if len(matches) != 1:
            reason = "not found" if not matches else "ambiguous"
            raise RuntimeError(f"Allowlisted victim container {reason}")
        return matches[0]

    @staticmethod
    def _cpu_percent(stats, previous):
        cpu = stats.get("cpu_stats") or {}
        usage = cpu.get("cpu_usage") or {}
        total = usage.get("total_usage")
        system = cpu.get("system_cpu_usage")
        if previous is None or total is None or system is None:
            return 0.0
        cpu_delta = total - previous[0]
        system_delta = system - previous[1]
        if cpu_delta <= 0 or system_delta <= 0:
            return 0.0
        cpus = cpu.get("online_cpus") or len(usage.get("percpu_usage") or [])
        if not cpus:
            return 0.0
        return round((cpu_delta / system_delta) * cpus * 100.0, 2)

    def stats(self):
        container = self.find_victim()
        snapshot = container.stats(stream=False)
        cpu_stats = snapshot.get("cpu_stats") or {}
        cpu_usage = (cpu_stats.get("cpu_usage") or {}).get("total_usage")
        system_usage = cpu_stats.get("system_cpu_usage")
        previous = self._previous_cpu.get(container.id)
        cpu_percent = self._cpu_percent(snapshot, previous)
        if cpu_usage is not None and system_usage is not None:
            self._previous_cpu[container.id] = (cpu_usage, system_usage)

        memory = snapshot.get("memory_stats") or {}
        limit = memory.get("limit")
        usage = memory.get("usage")
        if not isinstance(limit, (int, float)) or limit <= 0 or not isinstance(usage, (int, float)):
            raise RuntimeError("Docker did not provide a valid container memory limit and usage")
        cache = memory.get("stats") or {}
        inactive = cache.get("inactive_file", cache.get("total_inactive_file", 0))
        used = max(0, usage - inactive)

        container.reload()
        return {
            "cpu": cpu_percent,
            "mem": round(used / limit * 100.0, 2),
            "memory_usage_bytes": used,
            "memory_limit_bytes": limit,
            "status": container.status,
        }

    def restart_and_wait(self, health_url, timeout=45):
        try:
            self.restart_guard.record_attempt()
        except RuntimeError as error:
            audit.log("docker_restart_blocked", reason=str(error), container=self.service_name)
            raise
        with self._restart_lock:
            container = self.find_victim()
            audit.log("docker_restart_started", container=container.name)
            try:
                container.restart(timeout=10)
                deadline = self._monotonic() + timeout
                while self._monotonic() < deadline:
                    container.reload()
                    if container.status == "running":
                        try:
                            response = requests.get(health_url, timeout=2)
                            if response.ok:
                                audit.log("docker_restart_verified", container=container.name)
                                return True
                        except requests.RequestException:
                            pass
                    self._sleep(self.health_poll_seconds)
                raise TimeoutError(f"Victim failed health verification at {health_url}")
            except Exception as error:
                audit.log(
                    "docker_restart_failed",
                    container=container.name,
                    error=type(error).__name__,
                    detail=str(error),
                )
                raise


def create_docker_runtime(
    service_name="victim-app",
    project_name=None,
    allowed_names=("victim-app",),
    restart_guard=None,
):
    """Create the Docker runtime or explicitly record why HTTP fallback is used."""
    try:
        runtime = DockerSDKRuntime(
            service_name=service_name,
            project_name=project_name,
            allowed_names=allowed_names,
            restart_guard=restart_guard,
        )
        runtime.find_victim()
        return runtime
    except Exception as error:
        message = f"Docker unavailable; using HTTP collection/remediation ({type(error).__name__}: {error})"
        LOGGER.warning(message)
        audit.log(
            "docker_http_fallback",
            service=service_name,
            error=type(error).__name__,
            detail=str(error),
            message=message,
        )
        return None
