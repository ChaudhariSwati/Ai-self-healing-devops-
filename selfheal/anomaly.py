"""Rolling z-score anomaly detection for live service metrics."""
from collections import deque
from statistics import fmean, pstdev

from . import config as C

DETECTOR_FEATURES = ("cpu", "mem", "latency")
BASELINE_FEATURES = ("cpu", "mem", "latency", "error_rate", "rps")


class AnomalyDetector:
    def __init__(
        self,
        window_size=C.ANOMALY_WINDOW_SIZE,
        z_threshold=C.ANOMALY_Z_THRESHOLD,
        warmup_samples=C.ANOMALY_WARMUP_SAMPLES,
        std_floor=C.ANOMALY_STD_FLOOR,
    ):
        self.window_size = window_size
        self.z_threshold = z_threshold
        self.warmup_samples = warmup_samples
        self.std_floor = std_floor
        self.samples, self.baseline, self.std = {}, {}, {}
        self.incident_open = False

    def fit(self, history):
        """Seed each rolling baseline with known-healthy startup samples."""
        for service, rows in history.items():
            samples = deque(maxlen=self.window_size)
            samples.extend(
                {field: float(row[field]) for field in BASELINE_FEATURES}
                for row in list(rows)[-self.window_size:]
            )
            self.samples[service] = samples
            self._refresh(service)

    def _refresh(self, service):
        rows = self.samples[service]
        if not rows:
            self.baseline[service] = {}
            self.std[service] = {}
            return
        self.baseline[service] = {
            field: fmean(row[field] for row in rows)
            for field in BASELINE_FEATURES
        }
        self.std[service] = {
            field: max(pstdev(row[field] for row in rows), self.std_floor)
            for field in DETECTOR_FEATURES
        }

    def score(self, service, metrics):
        """Return (threshold-relative z score, is_anomaly); negative is anomalous."""
        if len(self.samples.get(service, ())) < self.warmup_samples:
            return 0.0, False
        z_max = max(
            abs(metrics[field] - self.baseline[service][field]) / self.std[service][field]
            for field in DETECTOR_FEATURES
        )
        return round(self.z_threshold - z_max, 4), z_max > self.z_threshold

    def update(self, service, metrics, healthy):
        """Add only healthy samples, and never while an incident is open."""
        if not healthy or self.incident_open:
            return False
        self.samples[service].append(
            {field: float(metrics[field]) for field in BASELINE_FEATURES}
        )
        self._refresh(service)
        return True

    def set_incident_open(self, is_open):
        self.incident_open = bool(is_open)
