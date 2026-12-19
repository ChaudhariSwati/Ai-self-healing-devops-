import os
import unittest
from unittest.mock import Mock, patch

from run_dashboard import build, resolve_mode
from selfheal.automation import AutomationRouter
from selfheal.simulator import SimExecutor, Simulator


class SimulatedModeTests(unittest.TestCase):
    def test_live_is_default_and_simulated_environment_takes_precedence(self):
        self.assertEqual(resolve_mode(environ={}), "live")
        self.assertEqual(resolve_mode("live", {"SIMULATED_MODE": "true"}), "sim")
        self.assertEqual(resolve_mode("sim", {"SIMULATED_MODE": "false"}), "sim")

    @patch("run_dashboard.Engine")
    @patch("selfheal.docker_runtime.create_docker_runtime")
    @patch.dict(os.environ, {"SIMULATED_MODE": "true"})
    def test_simulated_mode_never_builds_docker_or_real_executor(
        self, create_runtime, engine_class
    ):
        engine = Mock()
        engine_class.return_value = engine

        result_engine, target = build(mode="live", warmup=1)

        create_runtime.assert_not_called()
        self.assertIs(result_engine, engine)
        self.assertIsInstance(target, Simulator)
        executor_router = engine_class.call_args.args[1]
        self.assertIsInstance(executor_router, AutomationRouter)
        self.assertIsInstance(executor_router.executor, SimExecutor)


if __name__ == "__main__":
    unittest.main()
