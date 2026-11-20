"""Sentinel Agent - Linux Kernel TCP State Parser.

Reads and parses /proc/net/tcp and /proc/net/tcp6 directly from the Linux
virtual filesystem without external third-party dependencies.
Aggregates connection counts by standard TCP connection states.
"""

from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional

# Standard Linux kernel TCP connection state hex mapping:
# 01: ESTABLISHED
# 02: SYN_SENT
# 03: SYN_RECV
# 04: FIN_WAIT1
# 05: FIN_WAIT2
# 06: TIME_WAIT
# 07: CLOSE
# 08: CLOSE_WAIT
# 09: LAST_ACK
# 0A: LISTEN
# 0B: CLOSING
STATE_MAP = {
    "01": "established",
    "02": "syn_sent",
    "03": "syn_recv",
    "06": "time_wait",
    "08": "close_wait",
    "0A": "listen",
}


def parse_tcp_file(file_path: str) -> Dict[str, int]:
    """Parse a single /proc/net/tcp formatted file.

    Args:
        file_path: Path to the procfs TCP table file.

    Returns:
        Dictionary with counted connection states.
    """
    counts = {
        "established": 0,
        "listen": 0,
        "time_wait": 0,
        "close_wait": 0,
        "syn_sent": 0,
        "syn_recv": 0,
        "other": 0,
        "total": 0,
    }

    if not os.path.exists(file_path):
        return counts

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except (OSError, IOError) as err:
        sys.stderr.write(f"[WARN] Failed to read {file_path}: {err}\n")
        return counts

    if not lines:
        return counts

    # First line is always the header:
    # sl local_address rem_address st tx_queue rx_queue ...
    for line in lines[1:]:
        tokens = line.strip().split()
        if len(tokens) < 4:
            continue

        # Column 3 (0-indexed) contains the connection state 'st'
        state_hex = tokens[3].upper()
        state_name = STATE_MAP.get(state_hex, "other")

        counts[state_name] += 1
        counts["total"] += 1

    return counts


def get_tcp_metrics(
    custom_tcp4_path: Optional[str] = None,
    custom_tcp6_path: Optional[str] = None,
) -> Dict[str, int]:
    """Retrieve and aggregate TCP connection metrics from IPv4 and IPv6 tables.

    Args:
        custom_tcp4_path: Custom path for /proc/net/tcp (used in testing).
        custom_tcp6_path: Custom path for /proc/net/tcp6 (used in testing).

    Returns:
        Aggregated dictionary matching the OpenAPI TCPMetrics schema.
    """
    tcp4_path = custom_tcp4_path or "/proc/net/tcp"
    tcp6_path = custom_tcp6_path or "/proc/net/tcp6"

    counts4 = parse_tcp_file(tcp4_path)
    counts6 = parse_tcp_file(tcp6_path)

    # Aggregate counts across both protocols
    aggregated = {
        "established": counts4["established"] + counts6["established"],
        "listen": counts4["listen"] + counts6["listen"],
        "time_wait": counts4["time_wait"] + counts6["time_wait"],
        "close_wait": counts4["close_wait"] + counts6["close_wait"],
        "syn_sent": counts4["syn_sent"] + counts6["syn_sent"],
        "syn_recv": counts4["syn_recv"] + counts6["syn_recv"],
        "other": counts4["other"] + counts6["other"],
        "total": counts4["total"] + counts6["total"],
    }

    return aggregated


if __name__ == "__main__":
    import json

    print("--- Sentinel Agent: Reading TCP Metrics ---")
    metrics = get_tcp_metrics()
    print(json.dumps(metrics, indent=2))
