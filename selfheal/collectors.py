"""Metric collectors for the live demo app."""
import logging
import os, subprocess, sys, time, shutil
import requests
from . import audit
from .docker_runtime import RestartGuard

APP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo-app")
CHAOS = {"cpu_overload": "/chaos/cpu", "memory_exhaustion": "/chaos/memory",
         "container_crash": "/chaos/crash", "bad_deployment": "/chaos/bad-deploy"}
LOGGER = logging.getLogger(__name__)


class LiveTarget:
    """Starts the Node demo app, probes it like Prometheus/blackbox would, and can restart/roll back/scale it."""
    name = "live"

    def __init__(self, port=3000, url=None, runtime=None, restart_guard=None):
        self.port = port
        self.external = bool(url)
        self.url = url.rstrip("/") if url else f"http://127.0.0.1:{port}"
        self.docker_runtime = runtime
        self.restart_guard = restart_guard or RestartGuard()
        self.chaos_token = os.environ.get("CHAOS_TOKEN", "")
        self.proc, self.version, self.replicas, self.faults = None, "v2.0-bad-capable", 1, {}
        self.tick = 0
        self._sig = dict(logs=[], traces=[], events=[])
        self._pending_events = [dict(service='app', type='Normal', msg='Started: node server.js')]

    def start(self, version=None):
        if self.external:
            self._wait_healthy()
            return
        if shutil.which("node") is None:
            sys.exit("Node.js not found. Install Node 18+ or use --mode sim.")
        if not os.path.isdir(os.path.join(APP_DIR, "node_modules")):
            print("Installing demo-app dependencies (npm install)...")
            subprocess.check_call(["npm", "install", "--silent"], cwd=APP_DIR, shell=(os.name == "nt"))
        self.version = version or self.version
        env = {
            **os.environ,
            "PORT": str(self.port),
            "APP_VERSION": self.version,
            "ENABLE_CHAOS": os.environ.get("ENABLE_CHAOS", "false"),
        }
        self.proc = subprocess.Popen(["node", "server.js"], cwd=APP_DIR, env=env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self._wait_healthy()

    def _wait_healthy(self):
        for _ in range(40):
            try:
                response = requests.get(self.url + "/health", timeout=0.5)
                if response.ok:
                    self.version = response.json().get("version", self.version)
                    return
            except Exception:
                pass
            time.sleep(0.25)
        raise RuntimeError(f"Demo app did not become healthy at {self.url}")

    def _admin_post(self, path, payload=None):
        response = requests.post(
            self.url + path,
            json=payload or {},
            headers={"X-Chaos-Token": self.chaos_token},
            timeout=3,
        )
        if not response.ok:
            raise RuntimeError(f"Demo app rejected {path}: HTTP {response.status_code}")
        return response

    def _disable_docker_runtime(self, error):
        if self.docker_runtime is None:
            return
        message = (
            "Docker runtime became unavailable; using HTTP collection/remediation "
            f"({type(error).__name__}: {error})"
        )
        LOGGER.warning(message)
        audit.log(
            "docker_http_fallback",
            service="victim-app",
            error=type(error).__name__,
            detail=str(error),
            message=message,
        )
        self.docker_runtime = None

    def stop(self):
        if self.external:
            return
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try: self.proc.wait(3)
            except Exception: self.proc.kill()

    def restart(self):
        if self.external:
            self._admin_post("/admin/restart")
            time.sleep(0.2)
            self._wait_healthy()
        else:
            self.stop()
            self.start()

    def rollback(self):
        if self.external:
            self.version = self._admin_post("/admin/rollback").json()["version"]
        else:
            self.stop()
            self.start("v1.9-stable")

    def scale(self):
        self.replicas += 1
        response = self._admin_post("/admin/scale", {"replicas": self.replicas})
        self.replicas = response.json()["replicas"]

    def collect(self):
        self.tick += 1
        n, lat, ok = 5, [], 0
        logs, events = [], list(self._pending_events)
        self._pending_events = []
        for _ in range(n):
            t = time.time()
            try:
                r = requests.get(self.url + "/api/items", timeout=2)
                lat.append((time.time() - t) * 1000)
                ok += r.status_code < 500
                if r.status_code >= 500 and len(logs) < 2: logs.append(dict(service='app', level='ERROR', msg=f'GET /api/items -> {r.status_code}'))
                elif lat[-1] > 400 and len(logs) < 2: logs.append(dict(service='app', level='WARN', msg=f'slow response {lat[-1]:.0f}ms (event loop blocked?)'))
            except Exception:
                lat.append(2000)
                if not logs: logs.append(dict(service='app', level='ERROR', msg='connection refused on :%d' % self.port))
        cpu = mem = 0.0
        try:
            j = requests.get(self.url + "/metrics.json", timeout=1).json()
            cpu, mem = j["cpu"], j["mem"]
            self.version = j.get("version", self.version)
        except Exception:
            pass
        if self.docker_runtime is not None:
            try:
                container_metrics = self.docker_runtime.stats()
                cpu = container_metrics["cpu"]
                mem = container_metrics["mem"]
            except Exception as error:
                self._disable_docker_runtime(error)
        time.sleep(0.3)
        if mem > 80: logs.append(dict(service='app', level='WARN', msg=f'rss at {mem:.0f}% of memory cap'))
        if ok == 0: events.append(dict(service='app', type='Warning', msg='Unhealthy: probe failed, no successful responses'))
        self._sig = dict(logs=logs, events=events, traces=[dict(span='probe->app', ms=round(sum(lat) / n, 1), status='OK' if ok else 'ERROR')])
        return {"app": dict(cpu=round(cpu, 1), mem=round(mem, 1), latency=round(sum(lat) / n, 1),
                            error_rate=round(100 * (n - ok) / n, 1), rps=round(100 * ok / n, 1),
                            replicas=self.replicas, version=self.version)}

    def signals(self): return self._sig
    # --- fault injection for the demo
    def inject(self, service, fault, stubborn=False):
        if fault not in CHAOS:
            raise ValueError(f"{fault} not supported in live mode (use cpu_overload, memory_exhaustion, container_crash, bad_deployment)")
        response = requests.post(
            self.url + CHAOS[fault],
            headers={"X-Chaos-Token": self.chaos_token},
            timeout=3,
        )
        if not response.ok:
            raise RuntimeError(f"Demo app rejected chaos injection: HTTP {response.status_code}")
        self.faults["app"] = fault
        self.fault_tick = self.tick
        return f"Injected {fault} into the live Node app"

    def fault_started(self, service): return getattr(self, "fault_tick", None)
    def ground_truth(self): return dict(self.faults)
    def clear_all(self):
        self.faults.clear(); self.replicas = 1
        if self.external:
            self.version = self._admin_post("/admin/reset").json()["version"]
        else:
            self.stop(); self.start("v2.0-bad-capable")
