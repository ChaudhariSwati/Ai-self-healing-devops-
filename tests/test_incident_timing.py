import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from run_dashboard import create_app
from selfheal.engine import mttr_seconds
from selfheal.store import INCIDENT_TIME_COLUMNS, Store


LEGACY_INCIDENT_SCHEMA = """
CREATE TABLE incidents(id TEXT PRIMARY KEY, run INT, num INT, ts TEXT, status TEXT, root TEXT,
  failure_type TEXT, action TEXT, confidence REAL, attempts INT, mttr REAL, mttd REAL, data TEXT);
"""


class IncidentTimingTests(unittest.TestCase):
    def test_migration_adds_utc_columns_idempotently(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.sqlite"
            connection = sqlite3.connect(path)
            connection.executescript(LEGACY_INCIDENT_SCHEMA)
            connection.close()

            first = Store(path)
            columns = {row["name"] for row in first.db.execute("PRAGMA table_info(incidents)")}
            first.close()
            second = Store(path)
            columns_after_restart = {
                row["name"] for row in second.db.execute("PRAGMA table_info(incidents)")
            }
            second.close()

        self.assertTrue(set(INCIDENT_TIME_COLUMNS).issubset(columns))
        self.assertEqual(columns, columns_after_restart)

    def test_incident_api_data_includes_persisted_timestamps(self):
        store = Store(":memory:")
        detected = "2026-12-19T10:00:00+00:00"
        action_started = "2026-12-19T10:00:01+00:00"
        recovered = "2026-12-19T10:00:05+00:00"
        incident = {
            "id": "EVT-001",
            "status": "resolved",
            "root": "api",
            "failure_type": "container_crash",
            "action": "restart",
            "confidence": 0.9,
            "attempts": 1,
            "mttr": 5.0,
            "mttd": None,
            "detected_at_utc": detected,
            "action_started_at_utc": action_started,
            "recovered_at_utc": recovered,
        }
        try:
            store.save_incident(incident, run=1)
            self.assertEqual(store.list_incidents()[0]["detected_at_utc"], detected)

            update = {**incident, "detected_at_utc": None, "action_started_at_utc": None,
                      "recovered_at_utc": None}
            store.save_incident(update, run=1)
            saved = store.get_incident("EVT-001")
            engine = Mock()
            engine.incident = None
            client = create_app(engine, object(), "sim", store).test_client()
            listed = client.get("/api/incidents").get_json()[0]
            detail = client.get("/api/incidents/EVT-001").get_json()
        finally:
            store.close()

        self.assertEqual(saved["detected_at_utc"], detected)
        self.assertEqual(saved["action_started_at_utc"], action_started)
        self.assertEqual(saved["recovered_at_utc"], recovered)
        for response in (listed, detail):
            self.assertEqual(response["detected_at_utc"], detected)
            self.assertEqual(response["action_started_at_utc"], action_started)
            self.assertEqual(response["recovered_at_utc"], recovered)

    def test_mttr_is_detection_to_recovery_elapsed_seconds(self):
        self.assertEqual(
            mttr_seconds("2026-12-19T10:00:00+00:00", "2026-12-19T10:00:02.375+00:00"),
            2.375,
        )
        self.assertIsNone(mttr_seconds(None, "2026-12-19T10:00:02+00:00"))


if __name__ == "__main__":
    unittest.main()
