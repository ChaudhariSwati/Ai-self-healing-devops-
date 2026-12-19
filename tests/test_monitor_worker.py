import threading
import time
import unittest

from run_dashboard import start_monitoring_worker, stop_monitoring_worker


class FakeEngine:
    def __init__(self, paused=True):
        self.paused = paused
        self.tick_seconds = 0.01
        self.steps = 0
        self.stepped = threading.Event()

    def step(self):
        self.steps += 1
        self.stepped.set()


class MonitoringWorkerTests(unittest.TestCase):
    def tearDown(self):
        stop_monitoring_worker()

    def test_start_is_idempotent_for_the_same_engine(self):
        engine = FakeEngine()
        first = start_monitoring_worker(engine)
        second = start_monitoring_worker(engine)
        self.assertIs(first, second)
        self.assertTrue(first.is_alive())

    def test_rejects_a_second_engine_while_worker_is_running(self):
        start_monitoring_worker(FakeEngine())
        with self.assertRaisesRegex(RuntimeError, "already running"):
            start_monitoring_worker(FakeEngine())

    def test_worker_steps_until_stopped(self):
        engine = FakeEngine(paused=False)
        thread = start_monitoring_worker(engine)
        self.assertTrue(engine.stepped.wait(1))
        stop_monitoring_worker()
        self.assertFalse(thread.is_alive())
        self.assertGreater(engine.steps, 0)


if __name__ == "__main__":
    unittest.main()
