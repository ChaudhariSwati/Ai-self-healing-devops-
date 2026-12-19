import unittest
from unittest.mock import Mock
from unittest.mock import patch

from run_dashboard import create_app


class ChaosApiTests(unittest.TestCase):
    def test_injection_endpoint_is_hidden_by_default(self):
        target = Mock()
        app = create_app(
            engine=object(),
            target=target,
            mode="sim",
            store=object(),
            chaos_enabled=False,
            chaos_token="",
        )

        response = app.test_client().post(
            "/api/inject",
            json={"service": "api", "fault": "container_crash"},
        )

        self.assertEqual(response.status_code, 404)
        target.inject.assert_not_called()

    def test_injection_requires_the_chaos_token(self):
        target = Mock()
        target.inject.return_value = "injected"
        token = "s" * 32
        with patch("run_dashboard.validate_chaos_environment"):
            app = create_app(
                engine=object(),
                target=target,
                mode="sim",
                store=object(),
                chaos_enabled=True,
                chaos_token=token,
            )

        client = app.test_client()
        denied = client.post(
            "/api/inject",
            json={"service": "api", "fault": "container_crash"},
        )
        self.assertEqual(denied.status_code, 401)
        target.inject.assert_not_called()

        accepted = client.post(
            "/api/inject",
            json={"service": "api", "fault": "container_crash"},
            headers={"X-Chaos-Token": token},
        )
        self.assertEqual(accepted.status_code, 200)
        target.inject.assert_called_once_with("api", "container_crash", False)


if __name__ == "__main__":
    unittest.main()
