"""Sentinel Simulator - Mock Target Service.

A lightweight mock HTTP server for testing agent health checks and fault scenarios.
Provides:
  - GET /health -> 200 OK (Instant)
  - GET /slow   -> 200 OK (Simulated latency via sleep)
  - GET /error  -> 500 Internal Server Error
  - GET /crash  -> Terminates the server process to simulate hard service collapse
"""

from __future__ import annotations

import argparse
import http.server
import json
import socketserver
import sys
import time


class MockServiceHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        """Format request logging with timestamp."""
        sys.stderr.write(
            f"[{time.strftime('%H:%M:%S')}] {self.address_string()} - {format % args}\n"
        )

    def do_GET(self) -> None:
        if self.path in ("/", "/health"):
            response_data = {
                "status": "healthy",
                "service": "mock_target_service",
                "timestamp": time.time(),
            }
            payload = json.dumps(response_data).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        elif self.path.startswith("/slow"):
            # Simulate artificial latency spike (default 0.8s)
            delay = 0.8
            time.sleep(delay)
            response_data = {
                "status": "degraded_latency",
                "injected_delay_seconds": delay,
            }
            payload = json.dumps(response_data).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        elif self.path.startswith("/error"):
            # Simulate upstream server fault (HTTP 500)
            response_data = {
                "status": "error",
                "detail": "Simulated database connection failure",
            }
            payload = json.dumps(response_data).encode("utf-8")
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        elif self.path.startswith("/crash"):
            self.send_response(503)
            self.end_headers()
            sys.stderr.write("\n[CRASH INJECTION] Hard crash requested. Shutting down.\n")
            sys.exit(1)

        else:
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "not_found"}')


def run_mock_server(host: str = "127.0.0.1", port: int = 8080) -> None:
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer((host, port), MockServiceHandler) as httpd:
        print(f"🚀 Sentinel Mock Service running at http://{host}:{port}")
        print("Available test endpoints:")
        print(f"  • http://{host}:{port}/health  (Returns 200 OK)")
        print(f"  • http://{host}:{port}/slow    (Injects ~800ms latency)")
        print(f"  • http://{host}:{port}/error   (Returns 500 Server Error)")
        print(f"  • http://{host}:{port}/crash   (Simulates immediate service death)")
        print("\nPress Ctrl+C to stop.\n")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nShutting down mock service...")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sentinel Mock HTTP Target")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8080, help="Bind port (default: 8080)")
    args = parser.parse_args()
    run_mock_server(args.host, args.port)
