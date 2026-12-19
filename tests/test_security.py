import tempfile
import unittest
from pathlib import Path

from selfheal.security import (
    chaos_token_is_valid,
    has_bounded_docker_resources,
    validate_chaos_environment,
)


class ChaosSecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / ".dockerenv").touch()
        cgroup = self.root / "sys" / "fs" / "cgroup"
        cgroup.mkdir(parents=True)
        (cgroup / "memory.max").write_text("268435456", encoding="utf-8")
        (cgroup / "cpu.max").write_text("50000 100000", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_requires_finite_cpu_and_memory_limits(self):
        self.assertTrue(has_bounded_docker_resources(self.root))
        (self.root / "sys" / "fs" / "cgroup" / "memory.max").write_text("max", encoding="utf-8")
        self.assertFalse(has_bounded_docker_resources(self.root))

    def test_chaos_is_off_by_default_and_requires_long_token(self):
        self.assertFalse(validate_chaos_environment({}, self.root))
        with self.assertRaisesRegex(RuntimeError, "at least 32"):
            validate_chaos_environment(
                {"ENABLE_CHAOS": "true", "CHAOS_TOKEN": "short"}, self.root
            )

    def test_enabling_chaos_requires_a_bounded_docker_runtime(self):
        env = {"ENABLE_CHAOS": "true", "CHAOS_TOKEN": "s" * 32}
        self.assertTrue(validate_chaos_environment(env, self.root))
        with tempfile.TemporaryDirectory() as host_root:
            with self.assertRaisesRegex(RuntimeError, "Docker container"):
                validate_chaos_environment(env, Path(host_root))

    def test_chaos_token_requires_enablement_and_exact_match(self):
        token = "s" * 32
        self.assertFalse(chaos_token_is_valid(False, token, token))
        self.assertFalse(chaos_token_is_valid(True, token, token[:-1]))
        self.assertTrue(chaos_token_is_valid(True, token, token))


if __name__ == "__main__":
    unittest.main()
