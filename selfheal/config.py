"""Central configuration for the AI Self-Healing DevOps framework."""
import math
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA_DIR = BASE / "data"
DATA_DIR.mkdir(exist_ok=True)
KB_PATH = DATA_DIR / "incident_kb.json"
KB_SEED_PATH = DATA_DIR / "incident_kb_seed.json"
AUDIT_PATH = DATA_DIR / "audit_log.jsonl"

# Simulated microservice topology (MERN-style app)
SERVICES = ["frontend", "api", "auth", "database"]
# service -> services it depends on
DEPENDENCIES = {
    "frontend": ["api"],
    "api": ["auth", "database"],
    "auth": [],
    "database": [],
}

TICK_SECONDS = 1.0          # 1 tick = 1 monitoring cycle
WARMUP_TICKS = 60           # healthy samples used to seed rolling baselines
ANOMALY_WINDOW_SIZE = int(os.environ.get("ANOMALY_WINDOW_SIZE", "60"))
ANOMALY_Z_THRESHOLD = float(os.environ.get("ANOMALY_Z_THRESHOLD", "3.0"))
ANOMALY_WARMUP_SAMPLES = int(os.environ.get("ANOMALY_WARMUP_SAMPLES", "20"))
ANOMALY_STD_FLOOR = float(os.environ.get("ANOMALY_STD_FLOOR", "0.5"))
if ANOMALY_WINDOW_SIZE < 2:
    raise ValueError("ANOMALY_WINDOW_SIZE must be at least 2")
if not 2 <= ANOMALY_WARMUP_SAMPLES <= ANOMALY_WINDOW_SIZE:
    raise ValueError("ANOMALY_WARMUP_SAMPLES must be between 2 and ANOMALY_WINDOW_SIZE")
if not math.isfinite(ANOMALY_Z_THRESHOLD) or ANOMALY_Z_THRESHOLD <= 0:
    raise ValueError("ANOMALY_Z_THRESHOLD must be a finite positive number")
if not math.isfinite(ANOMALY_STD_FLOOR) or ANOMALY_STD_FLOOR <= 0:
    raise ValueError("ANOMALY_STD_FLOOR must be a finite positive number")
CONSECUTIVE_ANOMALIES = 3   # anomalous ticks in a row before we act (avoids flapping)
VERIFY_STREAK = 3           # healthy ticks in a row needed to declare recovery
VERIFY_TIMEOUT = 14         # ticks to wait for recovery after an action
MAX_ATTEMPTS = 2            # remediation attempts before escalating to a human
MANUAL_MTTR_SECONDS = 900   # ASSUMED manual MTTR (15 min) used only for comparison on dashboard
MAX_REPLICAS = 5
