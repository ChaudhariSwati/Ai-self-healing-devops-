import unittest
from unittest.mock import Mock, patch

from selfheal.collectors import LiveTarget
from selfheal.docker_runtime import (
    COMPOSE_SERVICE_LABEL,
    DockerSDKRuntime,
    RestartGuard,
    create_docker_runtime,
)


class FakeContainer:
    def __init__(self, name="victim-app", labels=None, snapshots=None):
        self.id = name
        self.name = name
        self.labels = labels or {}
        self.status = "running"
        self.snapshots = iter(snapshots or [])
        self.restart_calls = 0

    def stats(self, stream=False):
        return next(self.snapshots)

    def reload(self):
        return None

    def restart(self, timeout=10):
        self.restart_calls += 1
        self.status = "running"


class FakeClient:
    def __init__(self, containers):
        self.containers = Mock()
        self.containers.list.return_value = containers
        self.ping = Mock()


def cpu_memory_snapshot(cpu_total, system_total, usage, limit, inactive=0):
    return {
        "cpu_stats": {
            "cpu_usage": {"total_usage": cpu_total, "percpu_usage": [1, 1]},
            "system_cpu_usage": system_total,
            "online_cpus": 2,
        },
        "memory_stats": {
            "usage": usage,
            "limit": limit,
            "stats": {"inactive_file": inactive},
        },
    }


class DockerRuntimeTests(unittest.TestCase):
    def runtime(self, container, **kwargs):
        return DockerSDKRuntime(client=FakeClient([container]), **kwargs)

    def test_stats_uses_successive_cpu_samples_and_container_memory_limit(self):
        container = FakeContainer(snapshots=[
            cpu_memory_snapshot(100, 1000, 100, 200, inactive=20),
            cpu_memory_snapshot(150, 1100, 150, 300, inactive=50),
        ])
        runtime = self.runtime(container)

        first = runtime.stats()
        second = runtime.stats()

        self.assertEqual(first["cpu"], 0)
        self.assertEqual(first["mem"], 40)
        self.assertEqual(second["cpu"], 100)
        self.assertEqual(second["mem"], 33.33)
        self.assertEqual(second["memory_limit_bytes"], 300)

    def test_victim_lookup_uses_compose_label_or_exact_name(self):
        labelled = FakeContainer(
            name="project-victim-app-1",
            labels={COMPOSE_SERVICE_LABEL: "victim-app"},
        )
        self.assertIs(self.runtime(labelled).find_victim(), labelled)

        exact = FakeContainer(name="/victim-app")
        self.assertIs(self.runtime(exact).find_victim(), exact)

        lookalike = FakeContainer(name="victim-app-evil")
        with self.assertRaisesRegex(RuntimeError, "not found"):
            self.runtime(lookalike).find_victim()

    @patch("selfheal.docker_runtime.requests.get")
    @patch("selfheal.docker_runtime.audit.log")
    def test_restart_waits_for_health_and_audits_success(self, audit_log, get):
        container = FakeContainer()
        get.return_value = Mock(ok=True)
        runtime = self.runtime(container, monotonic=lambda: 10)

        self.assertTrue(runtime.restart_and_wait("http://victim-app:3000/health"))

        self.assertEqual(container.restart_calls, 1)
        get.assert_called_once_with("http://victim-app:3000/health", timeout=2)
        audit_log.assert_any_call("docker_restart_verified", container="victim-app")

    @patch("selfheal.docker_runtime.requests.get")
    @patch("selfheal.docker_runtime.audit.log")
    def test_restart_cooldown_and_three_per_ten_minute_cap(self, audit_log, get):
        container = FakeContainer()
        get.return_value = Mock(ok=True)
        now = [0]
        runtime = self.runtime(
            container,
            restart_cooldown_seconds=10,
            monotonic=lambda: now[0],
        )

        runtime.restart_and_wait("http://victim-app:3000/health")
        with self.assertRaisesRegex(RuntimeError, "cooldown"):
            runtime.restart_and_wait("http://victim-app:3000/health")

        now[0] = 10
        runtime.restart_and_wait("http://victim-app:3000/health")
        now[0] = 20
        runtime.restart_and_wait("http://victim-app:3000/health")
        now[0] = 30
        with self.assertRaisesRegex(RuntimeError, "limit reached"):
            runtime.restart_and_wait("http://victim-app:3000/health")

        self.assertEqual(container.restart_calls, 3)
        audit_log.assert_any_call(
            "docker_restart_blocked",
            reason="Victim restart cooldown is active",
            container="victim-app",
        )
        audit_log.assert_any_call(
            "docker_restart_blocked",
            reason="Victim restart limit reached (3 per 10 minutes)",
            container="victim-app",
        )

    @patch("selfheal.automation.audit.log")
    def test_http_fallback_shares_restart_cooldown_and_limit(self, audit_log):
        from selfheal.automation import LiveExecutor

        now = [0]
        target = Mock()
        target.docker_runtime = None
        target.restart_guard = RestartGuard(
            cooldown_seconds=10,
            monotonic=lambda: now[0],
        )
        target.url = "http://victim-app:3000"
        target.faults = {}
        executor = LiveExecutor(target)

        executor.execute("restart", "app")
        with self.assertRaisesRegex(RuntimeError, "cooldown"):
            executor.execute("restart", "app")
        target.restart.assert_called_once_with()

    @patch("selfheal.docker_runtime.audit.log")
    @patch("selfheal.docker_runtime.DockerSDKRuntime", side_effect=RuntimeError("daemon unavailable"))
    def test_unavailable_docker_records_http_fallback(self, runtime_class, audit_log):
        self.assertIsNone(create_docker_runtime())
        audit_log.assert_called_once()
        self.assertEqual(audit_log.call_args.args[0], "docker_http_fallback")

    @patch("selfheal.collectors.time.sleep")
    @patch("selfheal.collectors.requests.get")
    @patch("selfheal.collectors.audit.log")
    def test_collection_falls_back_to_http_and_audits_the_backend_change(
        self, audit_log, get, sleep
    ):
        response = Mock(ok=True, status_code=200)
        response.json.return_value = {"cpu": 12, "mem": 34, "version": "v2", "replicas": 1}
        get.return_value = response
        runtime = Mock()
        runtime.stats.side_effect = RuntimeError("Docker daemon disconnected")
        target = LiveTarget(url="http://victim-app:3000", runtime=runtime)

        collected = target.collect()

        self.assertEqual(collected["app"]["cpu"], 12)
        self.assertEqual(collected["app"]["mem"], 34)
        self.assertIsNone(target.docker_runtime)
        self.assertTrue(any(
            item.args[0] == "docker_http_fallback"
            and "HTTP collection/remediation" in item.kwargs["message"]
            for item in audit_log.call_args_list
        ))


if __name__ == "__main__":
    unittest.main()
