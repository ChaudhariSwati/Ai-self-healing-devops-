"""Fail-closed checks for enabling resource-consuming chaos controls."""
import hmac
import os
from pathlib import Path

MIN_CHAOS_TOKEN_LENGTH = 32


def _read_first(root, *relative_paths):
    for relative_path in relative_paths:
        try:
            return (root / relative_path).read_text(encoding="utf-8").strip()
        except OSError:
            continue
    return None


def has_bounded_docker_resources(root=Path("/")):
    root = Path(root)
    if not (root / ".dockerenv").is_file():
        return False

    memory = _read_first(
        root,
        "sys/fs/cgroup/memory.max",
        "sys/fs/cgroup/memory/memory.limit_in_bytes",
    )
    try:
        memory_limit = int(memory)
        memory_bounded = 0 < memory_limit < 2**60
    except (TypeError, ValueError):
        memory_bounded = False

    cpu_v2 = _read_first(root, "sys/fs/cgroup/cpu.max")
    if cpu_v2:
        fields = cpu_v2.split()
        try:
            cpu_quota, cpu_period = int(fields[0]), int(fields[1])
            cpu_bounded = cpu_quota > 0 and cpu_period > 0
        except (IndexError, ValueError):
            cpu_bounded = False
    else:
        quota = _read_first(root, "sys/fs/cgroup/cpu/cpu.cfs_quota_us")
        period = _read_first(root, "sys/fs/cgroup/cpu/cpu.cfs_period_us")
        try:
            cpu_bounded = int(quota) > 0 and int(period) > 0
        except (TypeError, ValueError):
            cpu_bounded = False

    return memory_bounded and cpu_bounded


def validate_chaos_environment(environ=None, root=Path("/")):
    environ = os.environ if environ is None else environ
    enabled = environ.get("ENABLE_CHAOS", "false").strip().lower() == "true"
    if not enabled:
        return False

    token = environ.get("CHAOS_TOKEN", "")
    if len(token) < MIN_CHAOS_TOKEN_LENGTH or any(char.isspace() for char in token):
        raise RuntimeError(
            f"CHAOS_TOKEN must be at least {MIN_CHAOS_TOKEN_LENGTH} non-whitespace characters"
        )
    if not has_bounded_docker_resources(root):
        raise RuntimeError(
            "Chaos requires a Docker container with finite CPU and memory cgroup limits"
        )
    return True


def chaos_token_is_valid(enabled, expected, provided):
    return bool(
        enabled
        and expected
        and isinstance(provided, str)
        and hmac.compare_digest(provided, expected)
    )
