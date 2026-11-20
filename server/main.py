"""Sentinel Central Server - REST Telemetry Ingestion API.

Exposes OpenAPI compliant endpoints for telemetric ingestion,
health checks, and aggregated status for the monitoring dashboard.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# Ensure project root is in sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from server.database import (
    check_db_health,
    get_active_agents,
    get_latest_telemetry,
    get_telemetry_history,
    init_db,
    store_telemetry,
)
from server.models import (
    AgentStatusEnum,
    DashboardAgentInfo,
    DashboardSummary,
    HealthStatus,
    HTTPCheck,
    Incident,
    IngestResponse,
    MetricsHistory,
    SystemStatusEnum,
    TCPMetrics,
    TelemetryPayload,
    TimeSeriesPoint,
)

SERVER_VERSION = "0.1.0"
SHARED_AUTH_TOKEN = os.environ.get("SENTINEL_AUTH_TOKEN", "sentinel-shared-secret-change-me")


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan context for startup and shutdown hooks."""
    init_db()
    print(f"[{time.strftime('%H:%M:%S')}] [INFO] Sentinel Server database initialized.")
    yield


app = FastAPI(
    title="Sentinel Telemetry & Observability API",
    description="Central ingestion and observability engine for Linux hosts.",
    version=SERVER_VERSION,
    lifespan=lifespan,
)

# Enable CORS for local web dashboard development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def verify_auth_token(
    x_sentinel_token: Optional[str] = Header(None, alias="X-Sentinel-Token"),
) -> str:
    """Security dependency validating the pre-shared authentication header."""
    if not x_sentinel_token or x_sentinel_token != SHARED_AUTH_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Sentinel-Token header",
        )
    return x_sentinel_token


# ============================================================================
# API Routes
# ============================================================================


@app.get(
    "/api/v1/health",
    response_model=HealthStatus,
    tags=["System"],
    summary="Server Health Check",
)
def get_health() -> HealthStatus:
    """Return operational status and database connectivity of the central server."""
    db_connected = check_db_health()
    return HealthStatus(
        status="UP" if db_connected else "DEGRADED",
        version=SERVER_VERSION,
        database="connected" if db_connected else "disconnected",
        timestamp=time.time(),
    )


@app.post(
    "/api/v1/telemetry",
    response_model=IngestResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Telemetry"],
    summary="Ingest Telemetry",
)
def ingest_telemetry(
    payload: TelemetryPayload,
    _: str = Depends(verify_auth_token),
) -> IngestResponse:
    """Ingest, validate, and persist telemetry data from a Sentinel agent."""
    recorded_time = time.time()
    try:
        store_telemetry(payload)
        return IngestResponse(
            status="success",
            recorded_at=recorded_time,
            incidents_evaluated=0,
        )
    except Exception as exc:
        sys.stderr.write(f"[ERROR] Database persistence error: {exc}\n")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to persist telemetry payload",
        )


@app.get(
    "/api/v1/dashboard/summary",
    response_model=DashboardSummary,
    tags=["Dashboard"],
    summary="Dashboard Status Summary",
)
def get_dashboard_summary() -> DashboardSummary:
    """Provide aggregated status and latest telemetry metrics for dashboard polling."""
    now = time.time()
    agents = get_active_agents(timeout_seconds=30.0)

    online_count = sum(1 for a in agents if a["status"] == "ONLINE")
    total_count = len(agents)

    latest_record = get_latest_telemetry()
    agent_info: Optional[DashboardAgentInfo] = None

    if latest_record:
        # Reconstruct TCP metrics
        tcp_metrics = TCPMetrics(
            established=latest_record["established"],
            listen=latest_record["listen"],
            time_wait=latest_record["time_wait"],
            close_wait=latest_record["close_wait"],
            syn_sent=latest_record["syn_sent"],
            syn_recv=latest_record["syn_recv"],
            other=latest_record["other"],
            total=latest_record["total_tcp"],
        )

        # Parse primary HTTP check
        http_check_obj: Optional[HTTPCheck] = None
        try:
            checks_list = json.loads(latest_record["http_checks_json"])
            if checks_list:
                http_check_obj = HTTPCheck(**checks_list[0])
        except Exception:
            pass

        diff = now - float(latest_record["timestamp"])
        agent_status = (
            AgentStatusEnum.ONLINE if diff <= 30.0 else AgentStatusEnum.OFFLINE
        )

        agent_info = DashboardAgentInfo(
            agent_id=latest_record["agent_id"],
            status=agent_status,
            last_seen_seconds_ago=round(diff, 1),
            latest_tcp=tcp_metrics,
            latest_http=http_check_obj,
        )

    # Determine overall system health
    if online_count == 0 and total_count > 0:
        system_status = SystemStatusEnum.CRITICAL
    elif agent_info and agent_info.latest_http and not agent_info.latest_http.success:
        system_status = SystemStatusEnum.CRITICAL
    elif agent_info and agent_info.latest_tcp and agent_info.latest_tcp.close_wait > 5:
        system_status = SystemStatusEnum.DEGRADED
    else:
        system_status = SystemStatusEnum.HEALTHY

    return DashboardSummary(
        system_status=system_status,
        server_time=now,
        agents_online=online_count,
        total_agents=total_count,
        active_incidents_count=0,
        agent=agent_info,
    )


@app.get(
    "/api/v1/metrics/history",
    response_model=MetricsHistory,
    tags=["Dashboard"],
    summary="Historical Time Series",
)
def get_metrics_history(
    agent_id: Optional[str] = Query(None, description="Specific agent identifier"),
    limit: int = Query(50, ge=5, le=200, description="Number of recent points"),
) -> MetricsHistory:
    """Return chronologically ordered time-series telemetry points."""
    records = get_telemetry_history(agent_id=agent_id, limit=limit)
    series_points: List[TimeSeriesPoint] = []

    # Simple moving average placeholder until Step 4 EWMA engine is mounted
    ewma_current = 0.0
    alpha = 0.2

    for r in records:
        ts = float(r["timestamp"])
        latency = float(r["primary_latency_ms"])

        if ewma_current == 0.0:
            ewma_current = latency
        else:
            ewma_current = round(alpha * latency + (1 - alpha) * ewma_current, 2)

        formatted_time = time.strftime("%H:%M:%S", time.localtime(ts))
        series_points.append(
            TimeSeriesPoint(
                timestamp=ts,
                formatted_time=formatted_time,
                latency_ms=latency,
                ewma_latency_ms=ewma_current,
                tcp_established=r["established"],
                tcp_close_wait=r["close_wait"],
                tcp_time_wait=r["time_wait"],
            )
        )

    resolved_agent_id = agent_id or (records[0]["agent_id"] if records else "unknown")
    return MetricsHistory(
        agent_id=resolved_agent_id,
        points_count=len(series_points),
        series=series_points,
    )


@app.get(
    "/api/v1/incidents",
    response_model=List[Incident],
    tags=["Incidents"],
    summary="List Recent Incidents",
)
def get_incidents(
    limit: int = Query(20, ge=1, le=100),
) -> List[Incident]:
    """Retrieve recent active and resolved incidents."""
    # Step 3 placeholder: returns empty list until alert engine is connected in Step 4
    return []


if __name__ == "__main__":
    uvicorn.run("server.main:app", host="0.0.0.0", port=8000, reload=True)
