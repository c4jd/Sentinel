"""Sentinel Server - Discord Webhook Notifier.

Dispatches structured alert and recovery embed notifications to a configured
Discord Webhook URL using Python's standard library.
"""

from __future__ import annotations

import datetime
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

# Discord Embed Hex Colors
COLOR_CRITICAL = 0xE74C3C  # Red
COLOR_WARNING = 0xF1C40F   # Amber / Yellow
COLOR_RESOLVED = 0x2ECC71  # Green
COLOR_INFO = 0x3498DB      # Blue


def get_webhook_url() -> str:
    """Read Discord Webhook URL dynamically from environment."""
    return os.environ.get("DISCORD_WEBHOOK_URL", "").strip()


def is_discord_configured() -> bool:
    """Return True if DISCORD_WEBHOOK_URL is set and looks like an HTTP URL."""
    url = get_webhook_url()
    return url.startswith("http://") or url.startswith("https://")


def build_incident_embed(
    incident_type: str,
    agent_id: str,
    severity: str,
    status: str,
    message: str,
    duration_seconds: Optional[float] = None,
    extra_fields: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Build a Discord Embed payload for an incident trigger or resolution."""
    is_resolved = status.upper() == "RESOLVED"
    sev_upper = severity.upper()

    if is_resolved:
        color = COLOR_RESOLVED
        title = f"[RESOLVED] {incident_type} - {agent_id}"
    elif sev_upper == "CRITICAL":
        color = COLOR_CRITICAL
        title = f"[CRITICAL] {incident_type} - {agent_id}"
    elif sev_upper == "WARNING":
        color = COLOR_WARNING
        title = f"[WARNING] {incident_type} - {agent_id}"
    else:
        color = COLOR_INFO
        title = f"[INFO] {incident_type} - {agent_id}"

    fields: List[Dict[str, Any]] = [
        {"name": "Agent", "value": f"`{agent_id}`", "inline": True},
        {"name": "Severity", "value": sev_upper, "inline": True},
        {"name": "Status", "value": status.upper(), "inline": True},
    ]

    if is_resolved and duration_seconds is not None:
        fields.append(
            {"name": "Duration", "value": f"{duration_seconds:.1f}s", "inline": True}
        )

    if extra_fields:
        fields.extend(extra_fields)

    iso_ts = datetime.datetime.now(datetime.timezone.utc).isoformat()

    return {
        "username": "Sentinel Observability",
        "embeds": [
            {
                "title": title,
                "description": message,
                "color": color,
                "fields": fields,
                "footer": {"text": "Sentinel Lightweight Observability"},
                "timestamp": iso_ts,
            }
        ],
    }


def send_discord_payload(
    payload: Dict[str, Any],
    webhook_url: Optional[str] = None,
    timeout_seconds: float = 4.0,
) -> bool:
    """Send JSON payload to Discord Webhook URL.

    Returns:
        True if Discord accepted the webhook (HTTP 2xx), False otherwise.
    """
    target_url = (webhook_url or get_webhook_url()).strip()
    if not target_url:
        return False

    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url=target_url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Sentinel-Server/0.1",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            return 200 <= int(resp.getcode()) < 300
    except urllib.error.HTTPError as err:
        sys.stderr.write(
            f"[WARN] Discord webhook rejected payload: HTTP {err.code} ({err.reason})\n"
        )
        return False
    except Exception as exc:
        sys.stderr.write(f"[WARN] Failed to dispatch Discord webhook: {exc}\n")
        return False


def notify_incident(
    incident_type: str,
    agent_id: str,
    severity: str,
    status: str,
    message: str,
    duration_seconds: Optional[float] = None,
    extra_fields: Optional[List[Dict[str, Any]]] = None,
    webhook_url: Optional[str] = None,
) -> bool:
    """Format and send an incident notification to Discord."""
    if not (webhook_url or is_discord_configured()):
        return False

    payload = build_incident_embed(
        incident_type=incident_type,
        agent_id=agent_id,
        severity=severity,
        status=status,
        message=message,
        duration_seconds=duration_seconds,
        extra_fields=extra_fields,
    )
    return send_discord_payload(payload, webhook_url=webhook_url)


def send_test_notification(webhook_url: Optional[str] = None) -> bool:
    """Send a diagnostic test notification to verify Discord integration."""
    return notify_incident(
        incident_type="WEBHOOK_TEST",
        agent_id="sentinel-server",
        severity="INFO",
        status="INFO",
        message="Sentinel Discord webhook connectivity verified. Ready for live alerts.",
        webhook_url=webhook_url,
    )
