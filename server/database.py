"""Sentinel Server - SQLite Database Engine.

Handles schema migration, connection lifecycle, and thread-safe persistence
for telemetry streams, active incidents, and heartbeat tracking.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from typing import Any, Dict, List, Optional

from server.models import TelemetryPayload

def get_db_path() -> str:
    """Return the database path, evaluated dynamically from environment."""
    return os.environ.get("SENTINEL_DB_PATH", "sentinel.db")


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """Create a configured SQLite connection with row dictionary access."""
    target_path = db_path or get_db_path()
    conn = sqlite3.connect(target_path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def init_db(db_path: Optional[str] = None) -> None:
    """Initialize database schema tables if they do not exist."""
    with get_connection(db_path) as conn:
        cursor = conn.cursor()

        # Telemetry storage
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS telemetry_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                agent_id TEXT NOT NULL,
                timestamp REAL NOT NULL,
                established INTEGER NOT NULL DEFAULT 0,
                listen INTEGER NOT NULL DEFAULT 0,
                time_wait INTEGER NOT NULL DEFAULT 0,
                close_wait INTEGER NOT NULL DEFAULT 0,
                syn_sent INTEGER NOT NULL DEFAULT 0,
                syn_recv INTEGER NOT NULL DEFAULT 0,
                other INTEGER NOT NULL DEFAULT 0,
                total_tcp INTEGER NOT NULL DEFAULT 0,
                primary_latency_ms REAL NOT NULL DEFAULT 0.0,
                primary_success INTEGER NOT NULL DEFAULT 1,
                http_checks_json TEXT NOT NULL,
                created_at REAL NOT NULL
            )
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_telemetry_agent_time ON telemetry_records(agent_id, timestamp DESC)"
        )

        # Heartbeat and agent tracking
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS agents (
                agent_id TEXT PRIMARY KEY,
                last_seen REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'ONLINE'
            )
            """
        )

        # Incidents table
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS incidents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                incident_type TEXT NOT NULL,
                agent_id TEXT NOT NULL,
                severity TEXT NOT NULL,
                status TEXT NOT NULL,
                started_at REAL NOT NULL,
                resolved_at REAL,
                duration_seconds REAL,
                message TEXT NOT NULL
            )
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents(status, started_at DESC)"
        )

        conn.commit()


def store_telemetry(payload: TelemetryPayload, db_path: Optional[str] = None) -> int:
    """Persist validated telemetry record into SQLite and update heartbeat."""
    # Extract primary check latency and success for fast indexed querying
    primary_latency = 0.0
    primary_success = 1
    if payload.http_checks:
        first = payload.http_checks[0]
        primary_latency = float(first.latency_ms)
        primary_success = 1 if first.success else 0

    checks_json = json.dumps([c.model_dump() for c in payload.http_checks])
    now = time.time()

    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO telemetry_records (
                agent_id, timestamp, established, listen, time_wait, close_wait,
                syn_sent, syn_recv, other, total_tcp, primary_latency_ms,
                primary_success, http_checks_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.agent_id,
                payload.timestamp,
                payload.tcp_metrics.established,
                payload.tcp_metrics.listen,
                payload.tcp_metrics.time_wait,
                payload.tcp_metrics.close_wait,
                payload.tcp_metrics.syn_sent,
                payload.tcp_metrics.syn_recv,
                payload.tcp_metrics.other,
                payload.tcp_metrics.total,
                primary_latency,
                primary_success,
                checks_json,
                now,
            ),
        )
        record_id = cursor.lastrowid or 0

        # Update or insert heartbeat
        cursor.execute(
            """
            INSERT INTO agents (agent_id, last_seen, status)
            VALUES (?, ?, 'ONLINE')
            ON CONFLICT(agent_id) DO UPDATE SET
                last_seen = excluded.last_seen,
                status = 'ONLINE'
            """,
            (payload.agent_id, payload.timestamp),
        )

        conn.commit()
        return record_id


def get_latest_telemetry(
    agent_id: Optional[str] = None, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """Retrieve the single most recent telemetry record."""
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        if agent_id:
            cursor.execute(
                "SELECT * FROM telemetry_records WHERE agent_id = ? ORDER BY timestamp DESC LIMIT 1",
                (agent_id,),
            )
        else:
            cursor.execute(
                "SELECT * FROM telemetry_records ORDER BY timestamp DESC LIMIT 1"
            )
        row = cursor.fetchone()
        if not row:
            return None
        return dict(row)


def get_telemetry_history(
    agent_id: Optional[str] = None, limit: int = 50, db_path: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Retrieve historical telemetry records ordered chronologically ascending."""
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        if agent_id:
            cursor.execute(
                """
                SELECT * FROM (
                    SELECT * FROM telemetry_records WHERE agent_id = ?
                    ORDER BY timestamp DESC LIMIT ?
                ) ORDER BY timestamp ASC
                """,
                (agent_id, limit),
            )
        else:
            cursor.execute(
                """
                SELECT * FROM (
                    SELECT * FROM telemetry_records
                    ORDER BY timestamp DESC LIMIT ?
                ) ORDER BY timestamp ASC
                """,
                (limit,),
            )
        rows = cursor.fetchall()
        return [dict(r) for r in rows]


def get_active_agents(
    timeout_seconds: float = 30.0, db_path: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Return all known agents with evaluated online/offline status."""
    now = time.time()
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM agents ORDER BY last_seen DESC")
        rows = cursor.fetchall()

        results = []
        for r in rows:
            last_seen = float(r["last_seen"])
            diff = now - last_seen
            status = "ONLINE" if diff <= timeout_seconds else "OFFLINE"
            results.append(
                {
                    "agent_id": r["agent_id"],
                    "status": status,
                    "last_seen_seconds_ago": round(diff, 1),
                }
            )
        return results


def check_db_health(db_path: Optional[str] = None) -> bool:
    """Verify SQLite database connectivity and integrity."""
    try:
        with get_connection(db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT 1")
            return cursor.fetchone() is not None
    except Exception:
        return False
