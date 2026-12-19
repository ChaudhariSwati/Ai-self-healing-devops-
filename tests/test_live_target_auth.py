import os
import unittest
from unittest.mock import Mock, patch

from selfheal.collectors import LiveTarget


class LiveTargetAuthTests(unittest.TestCase):
    @patch.dict(os.environ, {"CHAOS_TOKEN": "s" * 32})
    @patch("selfheal.collectors.requests.post")
    def test_remote_injection_sends_token_header(self, post):
        response = Mock(ok=True)
        post.return_value = response
        target = LiveTarget(url="http://victim-app:3000")

        message = target.inject("app", "cpu_overload")

        self.assertIn("Injected cpu_overload", message)
        post.assert_called_once_with(
            "http://victim-app:3000/chaos/cpu",
            headers={"X-Chaos-Token": "s" * 32},
            timeout=3,
        )

    @patch.dict(os.environ, {"CHAOS_TOKEN": "s" * 32})
    @patch("selfheal.collectors.requests.post")
    def test_remote_admin_rejection_is_reported(self, post):
        post.return_value = Mock(ok=False, status_code=404)
        target = LiveTarget(url="http://victim-app:3000")

        with self.assertRaisesRegex(RuntimeError, "HTTP 404"):
            target.scale()


if __name__ == "__main__":
    unittest.main()
