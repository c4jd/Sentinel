"""Sentinel Internal Terminal Dashboard.

A lightweight, real-time command-line interface that visualizes
telemetry streams, TCP socket distributions, HTTP service health,
EWMA latency baselines, active incidents, and Discord alert status.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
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


def fetch_json(url: str, timeout: float = 2.0) -> Optional[Any]:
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
    if status_str in ("HEALTHY", "ONLINE", "UP", "RESOLVED", "CONFIGURED"):
        return f"{GREEN}{BOLD}[{status_str}]{RESET}"
    if status_str in ("DEGRADED", "WARN", "WARNING"):
        return f"{YELLOW}{BOLD}[{status_str}]{RESET}"
    if status_str in ("CRITICAL", "OFFLINE", "DOWN", "FIRING"):
        return f"{RED}{BOLD}[{status_str}]{RESET}"
    return f"{BOLD}[{status_str}]{RESET}"


def build_socket_bar(tcp: Dict[str, Any], width: int = 40) -> str:
    """Build a compact proportional ASCII bar of TCP socket states."""
    total = max(1, int(tcp.get("total", 0)))
    est = int(tcp.get("established", 0))
    tw = int(tcp.get("time_wait", 0))
    cw = int(tcp.get("close_wait", 0))
    lst = int(tcp.get("listen", 0))

    if tcp.get("total", 0) == 0:
        return f"{DIM}[{'-' * width}]{RESET} (no sockets)"

    est_len = round((est / total) * width)
    lst_len = round((lst / total) * width)
    tw_len = round((tw / total) * width)
    cw_len = round((cw / total) * width)
    used = est_len + lst_len + tw_len + cw_len
    other_len = max(0, width - used)

    bar = (
        f"{GREEN}{'#' * est_len}{RESET}"
        f"{CYAN}{'=' * lst_len}{RESET}"
        f"{YELLOW}{'+' * tw_len}{RESET}"
        f"{RED}{'!' * cw_len}{RESET}"
        f"{DIM}{'.' * other_len}{RESET}"
    )
    return f"[{bar}] {DIM}(#=EST ==LST +=TW !=CW){RESET}"


def build_latency_sparkline(points: List[Dict[str, Any]]) -> str:
    """Render a compact ASCII sparkline for recent latency samples."""
    if not points:
        return f"{DIM}Awaiting samples...{RESET}"
    blocks = " .:-=+*#%@"
    latencies = [float(p.get("latency_ms", 0.0)) for p in points]
    max_lat = max(max(latencies), 10.0)
    chars = []
    for lat in latencies:
        if lat <= 0:
            chars.append(f"{RED}X{RESET}")
        else:
            idx = min(len(blocks) - 1, max(1, int((lat / max_lat) * (len(blocks) - 1))))
            color = RED if lat > 150 else (YELLOW if lat > 60 else GREEN)
            chars.append(f"{color}{blocks[idx]}{RESET}")
    return "".join(chars)


def render_dashboard(
    health: Optional[Dict[str, Any]],
    summary: Optional[Dict[str, Any]],
    history: Optional[Dict[str, Any]],
    incidents: Optional[List[Dict[str, Any]]],
    chaos_active: bool,
    server_url: str,
) -> None:
    """Render the ASCII terminal dashboard."""
    output: List[str] = [CLEAR_SCREEN]
    output.append(f"{CYAN}{BOLD}================================================================================")
    output.append("                     SENTINEL - LIVE TERMINAL DASHBOARD                         ")
    output.append(f"================================================================================{RESET}")

    current_time = time.strftime("%H:%M:%S")

    if not summary:
        output.append(f" Server URL:    {server_url:<34} Time: {current_time}")
        output.append(f" Server Status: {RED}{BOLD}[UNREACHABLE]{RESET} (Waiting for backend)")
        output.append(f"{CYAN}--------------------------------------------------------------------------------{RESET}")
        output.append(" Start the Sentinel server: python3 server/main.py")
        output.append(f"{CYAN}================================================================================{RESET}")
        output.append(f"{DIM}Press Ctrl+C to exit.{RESET}")
        sys.stdout.write("\n".join(output) + "\n")
        sys.stdout.flush()
        return

    sys_status = summary.get("system_status", "UNKNOWN")
    agents_online = summary.get("agents_online", 0)
    total_agents = summary.get("total_agents", 0)
    active_incidents = summary.get("active_incidents_count", 0)
    agent = summary.get("agent")

    discord_ok = bool(health.get("discord_configured", False)) if health else False
    discord_badge = (
        f"{GREEN}[CONFIGURED]{RESET}" if discord_ok else f"{YELLOW}[NOT SET]{RESET}"
    )
    chaos_badge = (
        f"{RED}{BOLD}[FAULT INJECTED]{RESET}" if chaos_active else f"{GREEN}[INACTIVE]{RESET}"
    )
    inc_color = RED if active_incidents > 0 else GREEN

    output.append(f" Server URL:      {server_url:<32} Time:     {current_time}")
    output.append(f" System Status:   {format_status(sys_status):<40} Chaos:    {chaos_badge}")
    output.append(
        f" Agents Online:   {agents_online}/{total_agents}              "
        f"Active Alerts: {inc_color}{BOLD}{active_incidents}{RESET}     Discord:  {discord_badge}"
    )
    output.append(f"{CYAN}--------------------------------------------------------------------------------{RESET}")

    if agent:
        agent_id = agent.get("agent_id", "unknown")
        agent_status = agent.get("status", "OFFLINE")
        last_seen = agent.get("last_seen_seconds_ago", 0.0)
        output.append(
            f" [NODE] {BOLD}{agent_id}{RESET} | State: {format_status(agent_status)} | "
            f"Heartbeat: {last_seen:.1f}s ago"
        )

        # Layer 4 TCP Metrics
        tcp = agent.get("latest_tcp") or {}
        close_wait_val = int(tcp.get("close_wait", 0))
        cw_color = RED if close_wait_val > 5 else RESET
        output.append(f"\n {BOLD}[L4] TCP KERNEL SOCKETS (/proc/net/tcp & tcp6){RESET}")
        output.append(
            f"   ESTABLISHED: {BOLD}{tcp.get('established', 0):<5}{RESET} "
            f"LISTEN:      {BOLD}{tcp.get('listen', 0):<5}{RESET} "
            f"TIME_WAIT:   {BOLD}{tcp.get('time_wait', 0):<5}{RESET} "
            f"TOTAL:       {BOLD}{tcp.get('total', 0)}{RESET}"
        )
        output.append(
            f"   CLOSE_WAIT:  {cw_color}{BOLD}{close_wait_val:<5}{RESET} "
            f"SYN_SENT:    {tcp.get('syn_sent', 0):<5} "
            f"SYN_RECV:    {tcp.get('syn_recv', 0):<5} "
            f"OTHER:       {tcp.get('other', 0)}"
        )
        output.append(f"   Distribution: {build_socket_bar(tcp)}")

        # Layer 7 HTTP Check
        http_check = agent.get("latest_http") or {}
        output.append(f"\n {BOLD}[L7] SYNTHETIC HTTP HEALTH CHECK{RESET}")
        if http_check:
            target_name = http_check.get("target_name", "unknown")
            target_url = http_check.get("url", "")
            code = int(http_check.get("status_code", 0))
            latency = float(http_check.get("latency_ms", 0.0))
            ewma = float(http_check.get("ewma_latency_ms") or latency)
            success = bool(http_check.get("success", False))
            err_msg = http_check.get("error_message")

            status_tag = f"{GREEN}{BOLD}HTTP {code} OK{RESET}" if success else f"{RED}{BOLD}FAILED (HTTP {code}){RESET}"
            ratio_str = f"({latency / ewma:.2f}x EWMA)" if ewma > 0 and latency > 0 else ""

            output.append(f"   Target:  {BOLD}{target_name}{RESET} ({DIM}{target_url}{RESET})")
            output.append(f"   Status:  {status_tag}")
            output.append(
                f"   Latency: {BOLD}{latency:.2f} ms{RESET} | EWMA Baseline: {ewma:.2f} ms {DIM}{ratio_str}{RESET}"
            )
            if err_msg:
                output.append(f"   Detail:  {RED}{err_msg}{RESET}")
        else:
            output.append(f"   {DIM}No HTTP targets configured.{RESET}")
    else:
        output.append(f" {DIM}Waiting for first telemetry payload from Sentinel Agent...{RESET}")

    output.append(f"{CYAN}--------------------------------------------------------------------------------{RESET}")

    # Latency History
    output.append(f" {BOLD}[TREND] HTTP LATENCY SAMPLES{RESET}")
    if history and history.get("series"):
        points = history["series"][-10:]
        samples: List[str] = []
        for p in points:
            lat = float(p.get("latency_ms", 0.0))
            if lat <= 0:
                samples.append(f"{RED}ERR{RESET}")
            elif lat > 150:
                samples.append(f"{RED}{lat:.0f}ms{RESET}")
            elif lat > 60:
                samples.append(f"{YELLOW}{lat:.0f}ms{RESET}")
            else:
                samples.append(f"{GREEN}{lat:.0f}ms{RESET}")
        output.append(f"   Graph:  {build_latency_sparkline(points)}")
        output.append("   Recent: " + " -> ".join(samples))
    else:
        output.append(f"   {DIM}Awaiting time-series points...{RESET}")

    output.append(f"{CYAN}--------------------------------------------------------------------------------{RESET}")

    # Incidents Panel
    output.append(f" {BOLD}[INCIDENTS] RECENT ALERTS & RECOVERIES{RESET}")
    if incidents:
        for inc in incidents[:4]:
            st = inc.get("status", "UNKNOWN")
            sev = inc.get("severity", "INFO")
            itype = inc.get("incident_type", "UNKNOWN")
            msg = inc.get("message", "")
            started = time.strftime("%H:%M:%S", time.localtime(float(inc.get("started_at", 0))))
            dur = inc.get("duration_seconds")
            dur_txt = f" ({dur:.1f}s)" if st == "RESOLVED" and dur is not None else ""
            tag = format_status(st)
            sev_txt = f"{RED}{sev}{RESET}" if sev == "CRITICAL" else f"{YELLOW}{sev}{RESET}"
            trimmed_msg = msg[:52] + "..." if len(msg) > 55 else msg
            output.append(f"   [{started}] {tag} {sev_txt} {BOLD}{itype}{RESET}{dur_txt} - {trimmed_msg}")
    else:
        output.append(f"   {GREEN}No incidents recorded. All monitored signals nominal.{RESET}")

    output.append(f"{CYAN}================================================================================{RESET}")
    output.append(f"{DIM}Refresh: 2.0s | Chaos UI: {server_url}/chaos | API Docs: {server_url}/docs | Ctrl+C to exit{RESET}")

    sys.stdout.write("\n".join(output) + "\n")
    sys.stdout.flush()


def run_dashboard(server_url: str = "http://127.0.0.1:8000", interval: float = 2.0) -> None:
    """Continuously poll backend and refresh the terminal display."""
    base = server_url.rstrip("/")
    health_url = f"{base}/api/v1/health"
    summary_url = f"{base}/api/v1/dashboard/summary"
    history_url = f"{base}/api/v1/metrics/history?limit=15"
    incidents_url = f"{base}/api/v1/incidents?limit=5"
    chaos_url = f"{base}/api/v1/chaos/status"

    try:
        while True:
            health = fetch_json(health_url)
            summary = fetch_json(summary_url)
            history = fetch_json(history_url)
            incidents = fetch_json(incidents_url)
            chaos_data = fetch_json(chaos_url)
            chaos_active = bool(chaos_data.get("chaos_active", False)) if isinstance(chaos_data, dict) else False

            render_dashboard(
                health=health if isinstance(health, dict) else None,
                summary=summary if isinstance(summary, dict) else None,
                history=history if isinstance(history, dict) else None,
                incidents=incidents if isinstance(incidents, list) else None,
                chaos_active=chaos_active,
                server_url=base,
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
