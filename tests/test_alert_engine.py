"""Unit tests for Sentinel Alert Engine, EWMA anomaly detection, and Discord Notifier."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from unittest.mock import patch

from server.alert_engine import AlertEngine, AlertThresholds
from server.database import get_recent_incidents, init_db, store_telemetry
from server.discord_notifier import build_incident_embed, send_discord_payload
from server.models import HTTPCheck, TCPMetrics, TelemetryPayload


def make_payload(
    agent_id: str = "node-test-01",
    latency_ms: float = 20.0,
    success: bool = True,
    status_code: int = 200,
    established: int = 10,
    close_wait: int = 0,
    time_wait: int = 2,
    timestamp: float | None = None,
) -> TelemetryPayload:
    return TelemetryPayload(
        agent_id=agent_id,
        timestamp=timestamp if timestamp is not None else time.time(),
        tcp_metrics=TCPMetrics(
            established=established,
            listen=2,
            time_wait=time_wait,
            close_wait=close_wait,
            syn_sent=0,
            syn_recv=0,
            other=0,
            total=established + 2 + time_wait + close_wait,
        ),
        http_checks=[
            HTTPCheck(
                target_name="jellyfin_demo",
                url="http://127.0.0.1:8097/health",
                status_code=status_code,
                latency_ms=latency_ms,
                success=success,
                error_message=None if success else "Connection refused",
            )
        ],
    )


class TestAlertEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        init_db(self.db_path)

    def tearDown(self) -> None:
        os.close(self.db_fd)
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    @patch("server.alert_engine.notify_incident", return_value=True)
    def test_service_down_lifecycle_and_cooldown(self, mock_notify) -> None:
        """Verify SERVICE_DOWN fires once, respects cooldown, and resolves cleanly."""
        engine = AlertEngine(AlertThresholds(cooldown_sec=300.0))

        # 1. Healthy baseline
        engine.evaluate_telemetry(make_payload(success=True, latency_ms=15.0), db_path=self.db_path)
        self.assertEqual(mock_notify.call_count, 0)

        # 2. First failure -> triggers FIRING alert
        engine.evaluate_telemetry(
            make_payload(success=False, status_code=0, latency_ms=0.0), db_path=self.db_path
        )
        self.assertEqual(mock_notify.call_count, 1)
        self.assertEqual(mock_notify.call_args.kwargs["incident_type"], "SERVICE_DOWN")
        self.assertEqual(mock_notify.call_args.kwargs["status"], "FIRING")

        # 3. Repeated failure within cooldown -> no spam notification
        engine.evaluate_telemetry(
            make_payload(success=False, status_code=0, latency_ms=0.0), db_path=self.db_path
        )
        self.assertEqual(mock_notify.call_count, 1)

        # 4. Recovery -> triggers RESOLVED notification
        engine.evaluate_telemetry(make_payload(success=True, latency_ms=18.0), db_path=self.db_path)
        self.assertEqual(mock_notify.call_count, 2)
        self.assertEqual(mock_notify.call_args.kwargs["incident_type"], "SERVICE_DOWN")
        self.assertEqual(mock_notify.call_args.kwargs["status"], "RESOLVED")

        incidents = get_recent_incidents(db_path=self.db_path)
        self.assertEqual(len(incidents), 1)
        self.assertEqual(incidents[0]["status"], "RESOLVED")

    @patch("server.alert_engine.notify_incident", return_value=True)
    def test_close_wait_leak_detection(self, mock_notify) -> None:
        """Verify CLOSE_WAIT_LEAK triggers when threshold is exceeded."""
        engine = AlertEngine(AlertThresholds(close_wait_threshold=5))

        engine.evaluate_telemetry(make_payload(close_wait=12), db_path=self.db_path)
        self.assertEqual(mock_notify.call_count, 1)
        self.assertEqual(mock_notify.call_args.kwargs["incident_type"], "CLOSE_WAIT_LEAK")
        self.assertEqual(mock_notify.call_args.kwargs["severity"], "WARNING")

        engine.evaluate_telemetry(make_payload(close_wait=0), db_path=self.db_path)
        self.assertEqual(mock_notify.call_count, 2)
        self.assertEqual(mock_notify.call_args.kwargs["status"], "RESOLVED")

    @patch("server.alert_engine.notify_incident", return_value=True)
    def test_ewma_latency_anomaly_with_debounce(self, mock_notify) -> None:
        """Verify EWMA detects sustained latency spikes while ignoring single-cycle jitter."""
        engine = AlertEngine(
            AlertThresholds(
                latency_warn_ms=50.0,
                latency_crit_ms=500.0,
                ewma_alpha=0.2,
                ewma_multiplier=1.8,
                debounce_count=2,
            )
        )

        # Establish stable ~20ms baseline
        for _ in range(4):
            engine.evaluate_telemetry(make_payload(latency_ms=20.0), db_path=self.db_path)
        self.assertEqual(mock_notify.call_count, 0)

        # Single spike -> debounced (no alert yet)
        engine.evaluate_telemetry(make_payload(latency_ms=150.0), db_path=self.db_path)
        self.assertEqual(mock_notify.call_count, 0)

        # Second consecutive spike -> triggers LATENCY_ANOMALY
        engine.evaluate_telemetry(make_payload(latency_ms=160.0), db_path=self.db_path)
        self.assertEqual(mock_notify.call_count, 1)
        self.assertEqual(mock_notify.call_args.kwargs["incident_type"], "LATENCY_ANOMALY")

    @patch("server.alert_engine.notify_incident", return_value=True)
    def test_watchdog_agent_offline_and_recovery(self, mock_notify) -> None:
        """Verify watchdog marks silent agents offline and resolves when they return."""
        engine = AlertEngine(AlertThresholds(heartbeat_timeout_sec=0.05))
        p = make_payload(agent_id="watchdog-node")
        store_telemetry(p, db_path=self.db_path)

        time.sleep(0.08)
        transitions = engine.check_offline_agents(db_path=self.db_path)
        self.assertEqual(transitions, 1)
        self.assertEqual(mock_notify.call_args.kwargs["incident_type"], "AGENT_OFFLINE")
        self.assertEqual(mock_notify.call_args.kwargs["status"], "FIRING")

        # Agent comes back online
        engine.evaluate_telemetry(make_payload(agent_id="watchdog-node"), db_path=self.db_path)
        self.assertEqual(mock_notify.call_args.kwargs["incident_type"], "AGENT_OFFLINE")
        self.assertEqual(mock_notify.call_args.kwargs["status"], "RESOLVED")

    def test_discord_embed_and_missing_webhook(self) -> None:
        """Verify embed structure and graceful behavior when webhook is unset."""
        embed_payload = build_incident_embed(
            incident_type="SERVICE_DOWN",
            agent_id="node-01",
            severity="CRITICAL",
            status="FIRING",
            message="Target unreachable",
        )
        self.assertEqual(embed_payload["embeds"][0]["color"], 0xE74C3C)
        self.assertIn("[CRITICAL]", embed_payload["embeds"][0]["title"])

        with patch.dict(os.environ, {"DISCORD_WEBHOOK_URL": ""}, clear=False):
            self.assertFalse(send_discord_payload(embed_payload))


if __name__ == "__main__":
    unittest.main()
