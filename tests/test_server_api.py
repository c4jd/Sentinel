"""Integration tests for the Sentinel Central Server API."""

from __future__ import annotations

import os
import tempfile
import time
import unittest

from fastapi.testclient import TestClient

from server.database import init_db
from server.main import app

VALID_TOKEN = "sentinel-shared-secret-change-me"


class TestServerAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Use an isolated temporary SQLite database and disable real Discord sends during tests
        cls._prev_webhook = os.environ.pop("DISCORD_WEBHOOK_URL", None)
        cls.temp_db_fd, cls.temp_db_path = tempfile.mkstemp(suffix=".db")
        os.environ["SENTINEL_DB_PATH"] = cls.temp_db_path
        init_db(cls.temp_db_path)
        cls.client = TestClient(app)

        # Ingest baseline record so summary and history endpoints have data
        baseline_payload = {
            "agent_id": "test-node-01",
            "timestamp": time.time(),
            "tcp_metrics": {
                "established": 20,
                "listen": 3,
                "time_wait": 5,
                "close_wait": 0,
                "syn_sent": 0,
                "syn_recv": 0,
                "other": 0,
                "total": 28,
            },
            "http_checks": [
                {
                    "target_name": "primary_service",
                    "url": "http://127.0.0.1:8080/health",
                    "status_code": 200,
                    "latency_ms": 22.0,
                    "success": True,
                    "error_message": None,
                }
            ],
        }
        cls.client.post(
            "/api/v1/telemetry",
            json=baseline_payload,
            headers={"X-Sentinel-Token": VALID_TOKEN},
        )

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._prev_webhook is not None:
            os.environ["DISCORD_WEBHOOK_URL"] = cls._prev_webhook
        os.close(cls.temp_db_fd)
        if os.path.exists(cls.temp_db_path):
            os.remove(cls.temp_db_path)

    def test_health_endpoint(self) -> None:
        """Verify health check endpoint returns 200 and UP status."""
        response = self.client.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "UP")
        self.assertEqual(data["database"], "connected")
        self.assertIn("version", data)

    def test_telemetry_missing_token_unauthorized(self) -> None:
        """Verify 401 response when token header is omitted."""
        payload = {
            "agent_id": "test-node",
            "timestamp": time.time(),
            "tcp_metrics": {
                "established": 10,
                "listen": 2,
                "time_wait": 0,
                "close_wait": 0,
                "syn_sent": 0,
                "syn_recv": 0,
                "other": 0,
                "total": 12,
            },
            "http_checks": [],
        }
        response = self.client.post("/api/v1/telemetry", json=payload)
        self.assertEqual(response.status_code, 401)
        self.assertIn("Invalid or missing X-Sentinel-Token", response.json()["detail"])

    def test_telemetry_invalid_token(self) -> None:
        """Verify 401 response when token header is incorrect."""
        payload = {
            "agent_id": "test-node",
            "timestamp": time.time(),
            "tcp_metrics": {
                "established": 10,
                "listen": 2,
                "time_wait": 0,
                "close_wait": 0,
                "syn_sent": 0,
                "syn_recv": 0,
                "other": 0,
                "total": 12,
            },
            "http_checks": [],
        }
        headers = {"X-Sentinel-Token": "wrong-token"}
        response = self.client.post("/api/v1/telemetry", json=payload, headers=headers)
        self.assertEqual(response.status_code, 401)

    def test_telemetry_ingest_success(self) -> None:
        """Verify 201 response and successful storage when payload is valid."""
        payload = {
            "agent_id": "test-node-01",
            "timestamp": time.time(),
            "tcp_metrics": {
                "established": 25,
                "listen": 4,
                "time_wait": 12,
                "close_wait": 0,
                "syn_sent": 0,
                "syn_recv": 0,
                "other": 1,
                "total": 42,
            },
            "http_checks": [
                {
                    "target_name": "api_gateway",
                    "url": "http://127.0.0.1:8080/health",
                    "status_code": 200,
                    "latency_ms": 18.5,
                    "success": True,
                    "error_message": None,
                }
            ],
        }
        headers = {"X-Sentinel-Token": VALID_TOKEN}
        response = self.client.post("/api/v1/telemetry", json=payload, headers=headers)
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["status"], "success")

    def test_dashboard_summary(self) -> None:
        """Verify dashboard summary reflects ingested telemetry and agent state."""
        response = self.client.get("/api/v1/dashboard/summary")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("system_status", data)
        self.assertGreaterEqual(data["total_agents"], 1)

    def test_metrics_history(self) -> None:
        """Verify history endpoint returns ordered time-series points."""
        response = self.client.get("/api/v1/metrics/history?agent_id=test-node-01&limit=10")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["agent_id"], "test-node-01")
        self.assertGreaterEqual(len(data["series"]), 1)
        point = data["series"][0]
        self.assertIn("latency_ms", point)
        self.assertIn("ewma_latency_ms", point)
        self.assertIn("tcp_established", point)

    def test_chaos_ui_page(self) -> None:
        """Verify the mobile chaos controller HTML page is served."""
        response = self.client.get("/chaos")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers.get("content-type", ""))
        self.assertIn("Sentinel Chaos Test", response.text)
        self.assertIn("RESTORE SERVICE", response.text)
        self.assertIn("INTERRUPT SERVICE", response.text)

    def test_chaos_toggle_endpoints(self) -> None:
        """Verify chaos state toggling via API."""
        res1 = self.client.post("/api/v1/chaos/toggle")
        self.assertEqual(res1.status_code, 200)
        state1 = res1.json()["chaos_active"]

        res_status = self.client.get("/api/v1/chaos/status")
        self.assertEqual(res_status.status_code, 200)
        self.assertEqual(res_status.json()["chaos_active"], state1)

        res2 = self.client.post("/api/v1/chaos/toggle")
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.json()["chaos_active"], not state1)

    def test_incidents_and_frontend_adapter(self) -> None:
        """Verify incident generation, resolution, and React Frontend /api/telemetry adapter."""
        fail_payload = {
            "agent_id": "test-node-01",
            "timestamp": time.time(),
            "tcp_metrics": {
                "established": 15,
                "listen": 2,
                "time_wait": 4,
                "close_wait": 9,
                "syn_sent": 0,
                "syn_recv": 0,
                "other": 0,
                "total": 30,
            },
            "http_checks": [
                {
                    "target_name": "jellyfin_demo",
                    "url": "http://127.0.0.1:8097/health",
                    "status_code": 0,
                    "latency_ms": 0.0,
                    "success": False,
                    "error_message": "Connection refused",
                }
            ],
        }
        headers = {"X-Sentinel-Token": VALID_TOKEN}
        res_fail = self.client.post("/api/v1/telemetry", json=fail_payload, headers=headers)
        self.assertEqual(res_fail.status_code, 201)

        res_inc = self.client.get("/api/v1/incidents?limit=10")
        self.assertEqual(res_inc.status_code, 200)
        incidents = res_inc.json()
        types = {i["incident_type"] for i in incidents}
        self.assertIn("SERVICE_DOWN", types)
        self.assertIn("CLOSE_WAIT_LEAK", types)

        res_fe = self.client.get("/api/telemetry")
        self.assertEqual(res_fe.status_code, 200)
        fe_data = res_fe.json()
        self.assertEqual(fe_data["active_connections"], 15)
        self.assertEqual(fe_data["close_wait_sockets"], 9)
        self.assertGreaterEqual(len(fe_data["events"]), 2)

        # Recover
        ok_payload = dict(fail_payload)
        ok_payload["timestamp"] = time.time()
        ok_payload["tcp_metrics"] = dict(fail_payload["tcp_metrics"], close_wait=0)
        ok_payload["http_checks"] = [
            {
                "target_name": "jellyfin_demo",
                "url": "http://127.0.0.1:8097/health",
                "status_code": 200,
                "latency_ms": 14.2,
                "success": True,
                "error_message": None,
            }
        ]
        res_ok = self.client.post("/api/v1/telemetry", json=ok_payload, headers=headers)
        self.assertEqual(res_ok.status_code, 201)

    def test_frontend_config_sync_and_alert_test(self) -> None:
        """Verify React Frontend config sync and diagnostic Discord test endpoint."""
        try:
            res_cfg = self.client.post(
                "/api/config",
                json={"closeWaitThreshold": 12, "latencyWarnMs": 45},
            )
            self.assertEqual(res_cfg.status_code, 200)
            self.assertEqual(res_cfg.json()["thresholds"]["closeWaitThreshold"], 12)
        finally:
            self.client.post(
                "/api/config",
                json={"closeWaitThreshold": 5, "latencyWarnMs": 100},
            )

        res_alert_test = self.client.post("/api/v1/alerts/test")
        self.assertEqual(res_alert_test.status_code, 200)
        self.assertFalse(res_alert_test.json()["configured"])


if __name__ == "__main__":
    unittest.main()
