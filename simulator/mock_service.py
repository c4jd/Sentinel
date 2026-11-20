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

# Standard ANSI Color codes (Zero-dependency formatting)
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
CYAN = "\033[96m"
MAGENTA = "\033[95m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"


class MockServiceHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        """Suppress default HTTP log to output our custom colorized telemetry log."""
        pass

    def do_GET(self) -> None:
        timestamp_str = time.strftime("%H:%M:%S")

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

            sys.stderr.write(
                f"{DIM}[{timestamp_str}]{RESET} {GREEN}{BOLD}[200 OK]{RESET} "
                f"{self.address_string()} -> {CYAN}GET {self.path}{RESET} (Instant)\n"
            )

        elif self.path.startswith("/slow"):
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

            sys.stderr.write(
                f"{DIM}[{timestamp_str}]{RESET} {YELLOW}{BOLD}[200 DEGRADED]{RESET} "
                f"{self.address_string()} -> {CYAN}GET {self.path}{RESET} "
                f"{YELLOW}(Injected Latency: {int(delay * 1000)}ms){RESET}\n"
            )

        elif self.path.startswith("/error"):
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

            sys.stderr.write(
                f"{DIM}[{timestamp_str}]{RESET} {RED}{BOLD}[500 SERVER ERROR]{RESET} "
                f"{self.address_string()} -> {CYAN}GET {self.path}{RESET} "
                f"{RED}(Internal Failure Injected){RESET}\n"
            )

        elif self.path.startswith("/crash"):
            self.send_response(503)
            self.end_headers()
            sys.stderr.write(
                f"\n{RED}{BOLD}💥 [CRASH INJECTION] Hard crash requested by {self.address_string()}! Terminating process...{RESET}\n"
            )
            sys.exit(1)

        else:
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "not_found"}')

            sys.stderr.write(
                f"{DIM}[{timestamp_str}]{RESET} {MAGENTA}[404 NOT FOUND]{RESET} "
                f"{self.address_string()} -> {self.path}\n"
            )


def run_mock_server(host: str = "127.0.0.1", port: int = 8080) -> None:
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer((host, port), MockServiceHandler) as httpd:
        print(f"\n{CYAN}{BOLD}╔══════════════════════════════════════════════════════════╗{RESET}")
        print(f"{CYAN}{BOLD}║         🚀  Sentinel Mock Target Service Started         ║{RESET}")
        print(f"{CYAN}{BOLD}╚══════════════════════════════════════════════════════════╝{RESET}")
        print(f"📡 {BOLD}Listening on:{RESET} {CYAN}http://{host}:{port}{RESET}")
        print(f"\n{BOLD}Available Scenarios:{RESET}")
        print(f"  {GREEN}●{RESET} {BOLD}Normal Health:{RESET}    http://{host}:{port}/health  {DIM}(200 OK, instant){RESET}")
        print(f"  {YELLOW}●{RESET} {BOLD}High Latency:{RESET}     http://{host}:{port}/slow    {DIM}(200 OK, +800ms delay){RESET}")
        print(f"  {RED}●{RESET} {BOLD}Server Error:{RESET}     http://{host}:{port}/error   {DIM}(500 Internal Error){RESET}")
        print(f"  {RED}{BOLD}✖{RESET} {BOLD}Hard Collapse:{RESET}    http://{host}:{port}/crash   {DIM}(Simulates dead process){RESET}")
        print(f"\n{DIM}Press Ctrl+C to terminate cleanly.{RESET}\n")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print(f"\n{YELLOW}Shutting down mock service...{RESET}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sentinel Mock HTTP Target")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8080, help="Bind port (default: 8080)")
    args = parser.parse_args()
    run_mock_server(args.host, args.port)
