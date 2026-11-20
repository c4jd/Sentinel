"""Sentinel Agent - Main Telemetry Collection Daemon.

Collects L4 TCP socket metrics and L7 synthetic HTTP health checks,
assembles the standardized telemetry payload, and dispatches it
to the central Sentinel ingestion server via HTTP POST.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List

# Ensure parent directory is in sys.path to allow running directly as script
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from agent.http_checker import check_all_targets
from agent.proc_parser import get_tcp_metrics


class SentinelAgent:
    def __init__(self, config_path: str = "agent/config.json") -> None:
        self.config = self._load_config(config_path)
        self.agent_id: str = self.config.get("agent_id", "host-default-node")
        self.server_url: str = self.config.get(
            "server_url", "http://127.0.0.1:8000/api/v1/telemetry"
        )
        self.auth_token: str = self.config.get("auth_token", "default-token")
        self.interval: float = float(self.config.get("collection_interval_seconds", 5.0))
        self.http_targets: List[Dict[str, Any]] = self.config.get("http_targets", [])
        self._running: bool = True

    def _load_config(self, path: str) -> Dict[str, Any]:
        """Load JSON configuration file with fallback options."""
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as err:
                sys.stderr.write(f"[WARN] Failed to parse config {path}: {err}. Using defaults.\n")

        # Check fallback to example config
        example_path = "agent/config.example.json"
        if os.path.exists(example_path):
            try:
                with open(example_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass

        return {}

    def collect_telemetry(self) -> Dict[str, Any]:
        """Gather current L4 and L7 metrics and construct the payload."""
        timestamp = time.time()
        tcp_metrics = get_tcp_metrics()
        http_checks = check_all_targets(self.http_targets)

        return {
            "agent_id": self.agent_id,
            "timestamp": timestamp,
            "tcp_metrics": tcp_metrics,
            "http_checks": http_checks,
        }

    def dispatch_telemetry(self, payload: Dict[str, Any]) -> bool:
        """Send telemetry payload to the central server via HTTP POST.

        Args:
            payload: Standardized telemetry dictionary.

        Returns:
            True if server acknowledged receipt with 2xx status, False otherwise.
        """
        payload_bytes = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url=self.server_url,
            data=payload_bytes,
            headers={
                "Content-Type": "application/json",
                "X-Sentinel-Token": self.auth_token,
                "User-Agent": "Sentinel-Agent/0.1",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=5.0) as response:
                status_code = response.getcode()
                if 200 <= status_code < 300:
                    timestamp_str = time.strftime("%H:%M:%S")
                    print(
                        f"[{timestamp_str}] [INFO] Telemetry dispatched successfully (HTTP {status_code}). "
                        f"TCP total: {payload['tcp_metrics']['total']}, Checks: {len(payload['http_checks'])}"
                    )
                    return True
                else:
                    sys.stderr.write(f"[WARN] Server responded with HTTP {status_code}\n")
                    return False

        except urllib.error.HTTPError as http_err:
            timestamp_str = time.strftime("%H:%M:%S")
            sys.stderr.write(
                f"[{timestamp_str}] [ERROR] Dispatch failed: HTTP {http_err.code} ({http_err.reason})\n"
            )
            return False

        except (urllib.error.URLError, TimeoutError) as net_err:
            timestamp_str = time.strftime("%H:%M:%S")
            reason = getattr(net_err, "reason", str(net_err))
            sys.stderr.write(
                f"[{timestamp_str}] [WARN] Server unreachable at {self.server_url}: {reason}\n"
            )
            return False

        except Exception as exc:
            timestamp_str = time.strftime("%H:%M:%S")
            sys.stderr.write(f"[{timestamp_str}] [ERROR] Unexpected dispatch error: {exc}\n")
            return False

    def run_cycle(self) -> bool:
        """Execute a single telemetry collection and dispatch cycle."""
        payload = self.collect_telemetry()
        return self.dispatch_telemetry(payload)

    def start(self) -> None:
        """Run the collection daemon loop until interrupted."""
        print(f"--- Sentinel Agent Initialized ---")
        print(f"Agent ID:   {self.agent_id}")
        print(f"Target URL: {self.server_url}")
        print(f"Interval:   {self.interval}s")
        print(f"Monitoring: {len(self.http_targets)} HTTP targets")
        print("Press Ctrl+C to stop.\n")

        while self._running:
            self.run_cycle()
            time.sleep(self.interval)

    def stop(self) -> None:
        """Signal daemon to stop."""
        self._running = False


def main() -> None:
    parser = argparse.ArgumentParser(description="Sentinel Telemetry Agent")
    parser.add_argument("--config", default="agent/config.json", help="Path to config file")
    parser.add_argument("--once", action="store_true", help="Run single collection cycle and exit")
    parser.add_argument("--server-url", help="Override server ingest URL")
    parser.add_argument("--agent-id", help="Override agent ID")
    parser.add_argument("--interval", type=float, help="Override collection interval in seconds")
    parser.add_argument("--token", help="Override authentication token")
    args = parser.parse_args()

    agent = SentinelAgent(config_path=args.config)

    if args.server_url:
        agent.server_url = args.server_url
    if args.agent_id:
        agent.agent_id = args.agent_id
    if args.interval:
        agent.interval = args.interval
    if args.token:
        agent.auth_token = args.token

    def handle_signal(sig: int, frame: Any) -> None:
        print("\n[INFO] Interrupt signal received. Shutting down agent.")
        agent.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    if args.once:
        payload = agent.collect_telemetry()
        print("Collected payload:")
        print(json.dumps(payload, indent=2))
        sys.exit(0)

    agent.start()


if __name__ == "__main__":
    main()
