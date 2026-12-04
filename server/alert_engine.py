"""Sentinel Server - Alert Engine & EWMA Anomaly Detector.

Evaluates incoming L4/L7 telemetry against static thresholds and an
Exponentially Weighted Moving Average (EWMA) latency baseline. Manages
incident lifecycle (FIRING -> RESOLVED), cooldown suppression, heartbeat
watchdog checks, and Discord webhook dispatching.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from server.database import (
    create_incident,
    get_active_agents,
    get_firing_incident,
    resolve_incident,
    update_agent_status,
)
from server.discord_notifier import notify_incident
from server.models import TelemetryPayload


@dataclass
class AlertThresholds:
    """Configurable alert thresholds and EWMA parameters."""

    latency_warn_ms: float = 100.0
    latency_crit_ms: float = 500.0
    close_wait_threshold: int = 5
    time_wait_threshold: int = 150
    active_conn_threshold: int = 500
    ewma_alpha: float = 0.2
    ewma_multiplier: float = 1.8
    debounce_count: int = 2
    cooldown_sec: float = 60.0
    heartbeat_timeout_sec: float = 30.0


class AlertEngine:
    """Thread-safe telemetry evaluation and incident state machine."""

    def __init__(self, thresholds: Optional[AlertThresholds] = None) -> None:
        self.thresholds = thresholds or AlertThresholds()
        self._lock = threading.Lock()
        # (agent_id, target_name) -> current EWMA latency in ms
        self._ewma_baselines: Dict[Tuple[str, str], float] = {}
        # (agent_id, target_name) -> consecutive anomalous latency count
        self._latency_breach_streaks: Dict[Tuple[str, str], int] = {}
        # (incident_type, agent_id) -> timestamp of last Discord notification
        self._last_notified: Dict[Tuple[str, str], float] = {}

    def update_thresholds(self, config_data: Dict[str, Any]) -> AlertThresholds:
        """Update thresholds dynamically (e.g. from React Dashboard config sync)."""
        with self._lock:
            t = self.thresholds
            if "latencyWarnMs" in config_data:
                t.latency_warn_ms = max(1.0, float(config_data["latencyWarnMs"]))
            if "latencyCritMs" in config_data:
                t.latency_crit_ms = max(1.0, float(config_data["latencyCritMs"]))
            if "closeWaitThreshold" in config_data:
                t.close_wait_threshold = max(1, int(config_data["closeWaitThreshold"]))
            if "timeWaitThreshold" in config_data:
                t.time_wait_threshold = max(1, int(config_data["timeWaitThreshold"]))
            if "activeConnThreshold" in config_data:
                t.active_conn_threshold = max(1, int(config_data["activeConnThreshold"]))
            if "debounceCount" in config_data:
                t.debounce_count = max(1, int(config_data["debounceCount"]))
            if "cooldownSec" in config_data:
                t.cooldown_sec = max(0.0, float(config_data["cooldownSec"]))
            return t

    def get_ewma_baseline(self, agent_id: str, target_name: str = "primary") -> float:
        """Return the latest EWMA latency baseline for an agent target."""
        with self._lock:
            return round(self._ewma_baselines.get((agent_id, target_name), 0.0), 2)

    def _update_ewma(self, agent_id: str, target_name: str, latency_ms: float) -> Tuple[float, float]:
        """Update EWMA and return (previous_baseline, updated_baseline)."""
        key = (agent_id, target_name)
        alpha = self.thresholds.ewma_alpha
        prev = self._ewma_baselines.get(key)
        if prev is None or prev <= 0.0:
            updated = latency_ms
            prev_val = latency_ms
        else:
            prev_val = prev
            updated = alpha * latency_ms + (1.0 - alpha) * prev
        self._ewma_baselines[key] = updated
        return round(prev_val, 2), round(updated, 2)

    def _handle_condition(
        self,
        is_breached: bool,
        incident_type: str,
        agent_id: str,
        severity: str,
        message: str,
        now: float,
        db_path: Optional[str] = None,
        extra_fields: Optional[List[Dict[str, Any]]] = None,
        notify_discord: bool = True,
    ) -> int:
        """Manage state transitions (OK -> FIRING -> RESOLVED) and notifications.

        Returns:
            1 if an incident state transition or reminder occurred, 0 otherwise.
        """
        existing = get_firing_incident(incident_type, agent_id, db_path=db_path)
        key = (incident_type, agent_id)

        if is_breached:
            if existing is None:
                create_incident(
                    incident_type=incident_type,
                    agent_id=agent_id,
                    severity=severity,
                    message=message,
                    started_at=now,
                    db_path=db_path,
                )
                self._last_notified[key] = now
                if notify_discord:
                    notify_incident(
                        incident_type=incident_type,
                        agent_id=agent_id,
                        severity=severity,
                        status="FIRING",
                        message=message,
                        extra_fields=extra_fields,
                    )
                return 1

            # Already FIRING: enforce cooldown before sending a reminder
            last_sent = self._last_notified.get(key, 0.0)
            cooldown = self.thresholds.cooldown_sec
            if cooldown > 0 and (now - last_sent) >= cooldown:
                self._last_notified[key] = now
                if notify_discord:
                    notify_incident(
                        incident_type=incident_type,
                        agent_id=agent_id,
                        severity=severity,
                        status="FIRING",
                        message=f"[Ongoing] {message}",
                        extra_fields=extra_fields,
                    )
                return 1
            return 0

        # Condition is healthy -> resolve if previously FIRING
        if existing is not None:
            resolved = resolve_incident(existing["id"], resolved_at=now, db_path=db_path)
            self._last_notified.pop(key, None)
            duration = resolved["duration_seconds"] if resolved else None
            if notify_discord:
                notify_incident(
                    incident_type=incident_type,
                    agent_id=agent_id,
                    severity="INFO",
                    status="RESOLVED",
                    message=f"Condition normalized for {incident_type}.",
                    duration_seconds=duration,
                    extra_fields=extra_fields,
                )
            return 1

        return 0

    def evaluate_telemetry(
        self,
        payload: TelemetryPayload,
        db_path: Optional[str] = None,
        notify_discord: bool = True,
    ) -> Dict[str, Any]:
        """Evaluate all L4/L7 alert rules for an incoming telemetry payload."""
        now = time.time()
        agent_id = payload.agent_id
        transitions = 0

        with self._lock:
            t = self.thresholds

            # 0. Auto-resolve AGENT_OFFLINE if this agent was previously marked offline
            transitions += self._handle_condition(
                is_breached=False,
                incident_type="AGENT_OFFLINE",
                agent_id=agent_id,
                severity="CRITICAL",
                message="",
                now=now,
                db_path=db_path,
                notify_discord=notify_discord,
            )

            # 1. Layer 7: SERVICE_DOWN check
            failed_checks = [
                c for c in payload.http_checks if (not c.success or c.status_code == 0 or c.status_code >= 500)
            ]
            if failed_checks:
                first_fail = failed_checks[0]
                err_detail = first_fail.error_message or f"HTTP {first_fail.status_code}"
                msg = f"Target '{first_fail.target_name}' ({first_fail.url}) is unreachable: {err_detail}"
                transitions += self._handle_condition(
                    is_breached=True,
                    incident_type="SERVICE_DOWN",
                    agent_id=agent_id,
                    severity="CRITICAL",
                    message=msg,
                    now=now,
                    db_path=db_path,
                    extra_fields=[
                        {"name": "Target", "value": first_fail.target_name, "inline": True},
                        {"name": "HTTP Code", "value": str(first_fail.status_code), "inline": True},
                    ],
                    notify_discord=notify_discord,
                )
            elif payload.http_checks:
                transitions += self._handle_condition(
                    is_breached=False,
                    incident_type="SERVICE_DOWN",
                    agent_id=agent_id,
                    severity="CRITICAL",
                    message="",
                    now=now,
                    db_path=db_path,
                    notify_discord=notify_discord,
                )

            # 2. Layer 7: EWMA & Static Latency Anomaly check (only on successful checks)
            ewma_value = 0.0
            latency_anomalous = False
            latency_msg = ""
            latency_fields: List[Dict[str, Any]] = []

            if payload.http_checks:
                primary = payload.http_checks[0]
                target_key = (agent_id, primary.target_name)
                if primary.success and primary.latency_ms > 0:
                    prev_ewma, updated_ewma = self._update_ewma(
                        agent_id, primary.target_name, primary.latency_ms
                    )
                    ewma_value = updated_ewma

                    is_crit = primary.latency_ms >= t.latency_crit_ms
                    is_ewma_spike = (
                        prev_ewma >= 5.0
                        and primary.latency_ms > (prev_ewma * t.ewma_multiplier)
                        and primary.latency_ms > t.latency_warn_ms
                    )

                    if is_crit or is_ewma_spike:
                        streak = self._latency_breach_streaks.get(target_key, 0) + 1
                        self._latency_breach_streaks[target_key] = streak
                        if streak >= t.debounce_count:
                            latency_anomalous = True
                            latency_msg = (
                                f"Elevated latency on '{primary.target_name}': "
                                f"{primary.latency_ms:.1f}ms (EWMA baseline: {prev_ewma:.1f}ms)"
                            )
                            latency_fields = [
                                {"name": "Latency", "value": f"{primary.latency_ms:.1f} ms", "inline": True},
                                {"name": "EWMA Baseline", "value": f"{prev_ewma:.1f} ms", "inline": True},
                            ]
                    else:
                        self._latency_breach_streaks[target_key] = 0
                else:
                    # Target is down; reset streak and do not pollute EWMA with 0ms failures
                    self._latency_breach_streaks[target_key] = 0
                    ewma_value = self._ewma_baselines.get(target_key, 0.0)

                transitions += self._handle_condition(
                    is_breached=latency_anomalous,
                    incident_type="LATENCY_ANOMALY",
                    agent_id=agent_id,
                    severity="WARNING",
                    message=latency_msg,
                    now=now,
                    db_path=db_path,
                    extra_fields=latency_fields,
                    notify_discord=notify_discord,
                )

            # 3. Layer 4: CLOSE_WAIT Socket Leak check
            close_wait = payload.tcp_metrics.close_wait
            cw_breached = close_wait > t.close_wait_threshold
            transitions += self._handle_condition(
                is_breached=cw_breached,
                incident_type="CLOSE_WAIT_LEAK",
                agent_id=agent_id,
                severity="WARNING",
                message=(
                    f"Potential socket descriptor leak: {close_wait} sockets in CLOSE_WAIT "
                    f"(threshold: {t.close_wait_threshold})"
                ),
                now=now,
                db_path=db_path,
                extra_fields=[
                    {"name": "CLOSE_WAIT", "value": str(close_wait), "inline": True},
                    {"name": "Threshold", "value": str(t.close_wait_threshold), "inline": True},
                ],
                notify_discord=notify_discord,
            )

            # 4. Layer 4: HIGH_CONCURRENCY check (ESTABLISHED or TIME_WAIT saturation)
            est = payload.tcp_metrics.established
            tw = payload.tcp_metrics.time_wait
            hc_breached = est > t.active_conn_threshold or tw > t.time_wait_threshold
            transitions += self._handle_condition(
                is_breached=hc_breached,
                incident_type="HIGH_CONCURRENCY",
                agent_id=agent_id,
                severity="WARNING",
                message=(
                    f"High TCP socket concurrency: ESTABLISHED={est} (limit {t.active_conn_threshold}), "
                    f"TIME_WAIT={tw} (limit {t.time_wait_threshold})"
                ),
                now=now,
                db_path=db_path,
                extra_fields=[
                    {"name": "ESTABLISHED", "value": str(est), "inline": True},
                    {"name": "TIME_WAIT", "value": str(tw), "inline": True},
                ],
                notify_discord=notify_discord,
            )

        return {
            "incidents_evaluated": 4,
            "transitions": transitions,
            "ewma_latency_ms": round(ewma_value, 2),
        }

    def check_offline_agents(
        self,
        db_path: Optional[str] = None,
        notify_discord: bool = True,
    ) -> int:
        """Inspect known agents and trigger AGENT_OFFLINE if heartbeat expired."""
        now = time.time()
        transitions = 0

        with self._lock:
            timeout = self.thresholds.heartbeat_timeout_sec
            agents = get_active_agents(timeout_seconds=timeout, db_path=db_path)

            for agent in agents:
                agent_id = agent["agent_id"]
                if agent["status"] == "OFFLINE":
                    if agent.get("db_status") != "OFFLINE":
                        update_agent_status(agent_id, "OFFLINE", db_path=db_path)

                    last_seen_ago = agent["last_seen_seconds_ago"]
                    transitions += self._handle_condition(
                        is_breached=True,
                        incident_type="AGENT_OFFLINE",
                        agent_id=agent_id,
                        severity="CRITICAL",
                        message=(
                            f"Agent '{agent_id}' stopped sending telemetry "
                            f"(last seen {last_seen_ago:.1f}s ago, timeout {timeout:.0f}s)."
                        ),
                        now=now,
                        db_path=db_path,
                        extra_fields=[
                            {"name": "Last Seen", "value": f"{last_seen_ago:.1f}s ago", "inline": True}
                        ],
                        notify_discord=notify_discord,
                    )

        return transitions
