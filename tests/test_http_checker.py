"""Unit tests for the Sentinel Agent HTTP Health Checker."""

from __future__ import annotations

import http.server
import socketserver
import threading
import time
import unittest

from agent.http_checker import check_all_targets, check_target


class DummyHandler(http.server.BaseHTTPRequestHandler):
    """Ephemeral HTTP handler for unit testing."""

    def log_message(self, format: str, *args: object) -> None:
        pass  # Suppress console logging during test runs

    def do_GET(self) -> None:
        try:
            if self.path == "/health":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"status": "ok"}')

            elif self.path == "/server-error":
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error": "internal_error"}')

            elif self.path == "/delayed":
                time.sleep(0.4)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"delayed ok")

            else:
                self.send_response(404)
                self.end_headers()
        except (BrokenPipeError, ConnectionResetError):
            pass  # Client disconnected or timed out as expected


class TestHTTPChecker(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        """Start a lightweight in-process HTTP server on an OS-assigned free port."""
        cls.server = socketserver.TCPServer(("127.0.0.1", 0), DummyHandler)
        cls.port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"

        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def test_healthy_endpoint(self) -> None:
        """Verify successful check on 200 OK endpoint."""
        result = check_target("test_service", f"{self.base_url}/health", timeout_seconds=1.0)

        self.assertEqual(result["target_name"], "test_service")
        self.assertEqual(result["status_code"], 200)
        self.assertTrue(result["success"])
        self.assertIsNone(result["error_message"])
        self.assertGreater(result["latency_ms"], 0.0)

    def test_http_500_error(self) -> None:
        """Verify handling of upstream 500 error."""
        result = check_target("faulty_service", f"{self.base_url}/server-error", timeout_seconds=1.0)

        self.assertEqual(result["target_name"], "faulty_service")
        self.assertEqual(result["status_code"], 500)
        self.assertFalse(result["success"])
        self.assertIsNotNone(result["error_message"])
        self.assertIn("500", result["error_message"])

    def test_unreachable_connection_refused(self) -> None:
        """Verify behavior when port is completely closed (service down)."""
        # Port 1 is reserved and typically closed
        result = check_target("offline_service", "http://127.0.0.1:1", timeout_seconds=0.5)

        self.assertEqual(result["status_code"], 0)
        self.assertFalse(result["success"])
        self.assertIsNotNone(result["error_message"])
        self.assertTrue(
            "Connection failed" in result["error_message"]
            or "refused" in result["error_message"].lower()
        )

    def test_timeout_expiration(self) -> None:
        """Verify behavior when service response exceeds configured timeout."""
        # /delayed takes 0.4s; setting timeout to 0.1s must trigger timeout
        result = check_target("slow_service", f"{self.base_url}/delayed", timeout_seconds=0.1)

        self.assertEqual(result["status_code"], 0)
        self.assertFalse(result["success"])
        self.assertIsNotNone(result["error_message"])
        self.assertIn("timed out", result["error_message"].lower())

    def test_check_all_targets_batch(self) -> None:
        """Verify batch evaluation across multiple targets."""
        targets = [
            {"name": "svc1", "url": f"{self.base_url}/health"},
            {"name": "svc2", "url": f"{self.base_url}/server-error"},
        ]
        results = check_all_targets(targets)

        self.assertEqual(len(results), 2)
        self.assertTrue(results[0]["success"])
        self.assertFalse(results[1]["success"])


if __name__ == "__main__":
    unittest.main()
