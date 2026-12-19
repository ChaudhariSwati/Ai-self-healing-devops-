import unittest

from selfheal.anomaly import AnomalyDetector


def metrics(cpu=40.0, mem=50.0, latency=100.0):
    return {
        "cpu": cpu,
        "mem": mem,
        "latency": latency,
        "error_rate": 0.0,
        "rps": 20.0,
    }


class RollingZScoreTests(unittest.TestCase):
    def make_detector(self, warmup_samples=4):
        return AnomalyDetector(
            window_size=8,
            z_threshold=3.0,
            warmup_samples=warmup_samples,
            std_floor=0.5,
        )

    def fit(self, detector, count=4):
        detector.fit({"api": [metrics(cpu=40 + (i % 2)) for i in range(count)]})

    def test_warmup_blocks_alerts_until_minimum_samples(self):
        detector = self.make_detector(warmup_samples=4)
        self.fit(detector, count=3)

        self.assertFalse(detector.score("api", metrics(cpu=90))[1])
        detector.update("api", metrics(), healthy=True)
        self.assertTrue(detector.score("api", metrics(cpu=90))[1])

    def test_clear_cpu_spike_triggers_anomaly(self):
        detector = self.make_detector()
        self.fit(detector)

        score, anomalous = detector.score("api", metrics(cpu=80))

        self.assertTrue(anomalous)
        self.assertLess(score, 0)

    def test_incident_samples_do_not_contaminate_baseline_and_recovery_resumes_updates(self):
        detector = self.make_detector()
        self.fit(detector)
        baseline_before = detector.baseline["api"]["cpu"]

        for cpu in (70, 72, 74):
            sample = metrics(cpu=cpu)
            _, anomalous = detector.score("api", sample)
            self.assertTrue(anomalous)
            self.assertFalse(detector.update("api", sample, healthy=not anomalous))

        detector.set_incident_open(True)
        self.assertFalse(detector.update("api", metrics(cpu=41), healthy=True))
        self.assertEqual(detector.baseline["api"]["cpu"], baseline_before)

        detector.set_incident_open(False)
        self.assertTrue(detector.update("api", metrics(cpu=41), healthy=True))
        self.assertNotEqual(detector.baseline["api"]["cpu"], baseline_before)

    def test_flat_metrics_respect_standard_deviation_floor(self):
        detector = self.make_detector()
        detector.fit({"api": [metrics() for _ in range(4)]})

        self.assertEqual(detector.std["api"]["cpu"], 0.5)
        self.assertFalse(detector.score("api", metrics(cpu=41))[1])


if __name__ == "__main__":
    unittest.main()
