"""Sentinel Internal Terminal Dashboard.

A lightweight, real-time command-line interface that visualizes
telemetry streams, TCP socket distributions, HTTP service health,
and system status directly in the terminal for internal operations and demos.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

# ANSI escape codes for terminal styling
CLEAR_SCREEN = "\033[H\033[J"
BOLD = "\033[1m"
DIM = "\033[2m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
CYAN = "\033[96m"
RESET = "\033[0m"


def fetch_json(url: str, timeout: float = 2.0) -> Optional[Dict[str, Any]]:
    """Fetch JSON payload from an HTTP endpoint."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Sentinel-CLI/0.1"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.getcode() == 200:
                return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    return None


def format_status(status_str: str) -> str:
    """Apply sober color formatting to health status tags."""
    if status_str in ("HEALTHY", "ONLINE", "UP"):
        return f"{GREEN}{BOLD}[ {status_str} ]{RESET}"
    elif status_str in ("DEGRADED", "WARN"):
        return f"{YELLOW}{BOLD}[ {status_str} ]{RESET}"
    elif status_str in ("CRITICAL", "OFFLINE", "DOWN"):
        return f"{RED}{BOLD}[ {status_str} ]{RESET}"
    return f"{BOLD}[ {status_str} ]{RESET}"


def render_dashboard(
    summary: Optional[Dict[str, Any]],
    history: Optional[Dict[str, Any]],
    chaos_active: bool,
    server_url: str,
) -> None:
    """Render the ASCII terminal dashboard."""
    output = []
    output.append(CLEAR_SCREEN)
    output.append(f"{CYAN}{BOLD}================================================================================")
    output.append("                     SENTINEL - LIVE TERMINAL DASHBOARD                         ")
    output.append(f"================================================================================{RESET}")

    current_time = time.strftime("%H:%M:%S")

    if not summary:
        output.append(f" Server URL:    {server_url}       Time: {current_time}")
        output.append(f" Server Status: {RED}{BOLD}[ UNREACHABLE ]{RESET} (Waiting for backend at {server_url})")
        output.append(f"{CYAN}--------------------------------------------------------------------------------{RESET}")
        output.append(" Ensure the Sentinel server is running: python3 server/main.py")
        output.append(f"{CYAN}================================================================================{RESET}")
        output.append(f"{DIM}Press Ctrl+C to exit.{RESET}")
        sys.stdout.write("\n".join(output) + "\n")
        sys.stdout.flush()
        return

    sys_status = summary.get("system_status", "UNKNOWN")
    agents_online = summary.get("agents_online", 0)
    total_agents = summary.get("total_agents", 0)
    agent = summary.get("agent")

    chaos_badge = f"{RED}{BOLD}[ FAULT INJECTED ]{RESET}" if chaos_active else f"{GREEN}[ INACTIVE ]{RESET}"

    output.append(f" Server URL:    {server_url:<28} Time:          {current_time}")
    output.append(f" System Status: {format_status(sys_status):<37} Chaos Mode:    {chaos_badge}")
    output.append(f" Agents Active: {agents_online} / {total_agents} online")
    output.append(f"{CYAN}--------------------------------------------------------------------------------{RESET}")

    # Monitored Node Information
    if agent:
        agent_id = agent.get("agent_id", "unknown")
        agent_status = agent.get("status", "OFFLINE")
        last_seen = agent.get("last_seen_seconds_ago", 0.0)
        output.append(
            f" [NODE] ID: {BOLD}{agent_id}{RESET} | Status: {format_status(agent_status)} | Last seen: {last_seen:.1f}s ago"
        )

        # L4 TCP Sockets Distribution
        tcp = agent.get("latest_tcp") or {}
        output.append(f"\n {BOLD}[L4] TCP SOCKET METRICS (/proc/net/tcp){RESET}")
        output.append(
            f"   ESTABLISHED: {BOLD}{tcp.get('established', 0):<5}{RESET} "
            f"LISTEN:      {BOLD}{tcp.get('listen', 0):<5}{RESET} "
            f"TIME_WAIT:   {BOLD}{tcp.get('time_wait', 0):<5}{RESET} "
            f"TOTAL:       {BOLD}{tcp.get('total', 0)}{RESET}"
        )

        close_wait_val = tcp.get("close_wait", 0)
        close_wait_color = RED if close_wait_val > 5 else RESET
        output.append(
            f"   CLOSE_WAIT:  {close_wait_color}{BOLD}{close_wait_val:<5}{RESET} "
            f"SYN_SENT:    {tcp.get('syn_sent', 0):<5} "
            f"SYN_RECV:    {tcp.get('syn_recv', 0):<5} "
            f"OTHER:       {tcp.get('other', 0)}"
        )

        # L7 HTTP Health Check
        http_check = agent.get("latest_http") or {}
        output.append(f"\n {BOLD}[L7] SYNTHETIC HTTP HEALTH CHECK{RESET}")
        target_name = http_check.get("target_name", "none")
        code = http_check.get("status_code", 0)
        latency = http_check.get("latency_ms", 0.0)
        ewma = http_check.get("ewma_latency_ms", latency)
        success = http_check.get("success", False)

        status_tag = f"{GREEN}200 OK{RESET}" if success else f"{RED}FAILED ({code}){RESET}"
        output.append(f"   Target:  {target_name}")
        output.append(f"   Status:  {status_tag}")
        output.append(f"   Latency: {BOLD}{latency:.2f} ms{RESET} (EWMA Baseline: {ewma:.2f} ms)")
    else:
        output.append(f" {DIM}No agent telemetry received yet.{RESET}")

    output.append(f"{CYAN}--------------------------------------------------------------------------------{RESET}")

    # Latency History Sparkline / Log
    output.append(f" {BOLD}[HISTORICAL TREND] Recent Latency Samples{RESET}")
    if history and history.get("series"):
        points = history["series"][-8:]  # Last 8 points
        samples = []
        for p in points:
            lat = p.get("latency_ms", 0.0)
            if lat == 0:
                samples.append(f"{RED}ERR{RESET}")
            elif lat > 100:
                samples.append(f"{RED}{lat:.0f}ms{RESET}")
            elif lat > 50:
                samples.append(f"{YELLOW}{lat:.0f}ms{RESET}")
            else:
                samples.append(f"{GREEN}{lat:.0f}ms{RESET}")
        output.append("   " + " -> ".join(samples))
    else:
        output.append(f"   {DIM}Awaiting time-series points...{RESET}")

    output.append(f"{CYAN}================================================================================{RESET}")
    output.append(f"{DIM}Auto-refreshing every 2.0s. Mobile Chaos URL: {server_url}/chaos | Ctrl+C to exit.{RESET}")

    sys.stdout.write("\n".join(output) + "\n")
    sys.stdout.flush()


def run_dashboard(server_url: str = "http://127.0.0.1:8000", interval: float = 2.0) -> None:
    """Continuously poll backend and refresh the terminal display."""
    summary_url = f"{server_url}/api/v1/dashboard/summary"
    history_url = f"{server_url}/api/v1/metrics/history?limit=15"
    chaos_url = f"{server_url}/api/v1/chaos/status"

    try:
        while True:
            summary = fetch_json(summary_url)
            history = fetch_json(history_url)
            chaos_data = fetch_json(chaos_url)
            chaos_active = bool(chaos_data.get("chaos_active", False)) if chaos_data else False

            render_dashboard(
                summary=summary,
                history=history,
                chaos_active=chaos_active,
                server_url=server_url,
            )
            time.sleep(interval)
    except KeyboardInterrupt:
        sys.stdout.write(f"\n{YELLOW}[INFO] Terminal dashboard terminated.{RESET}\n")
        sys.exit(0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sentinel Live Terminal Dashboard")
    parser.add_argument(
        "--server-url", default="http://127.0.0.1:8000", help="Sentinel server URL"
    )
    parser.add_argument(
        "--interval", type=float, default=2.0, help="Polling interval in seconds"
    )
    args = parser.parse_args()
    run_dashboard(server_url=args.server_url, interval=args.interval)
