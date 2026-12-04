"""Sentinel Server - Pydantic Data Models.

Strictly aligned with the OpenAPI specification (api/openapi.yml).
Provides schema validation, serialization, and typing across the central server.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, HttpUrl


class SystemStatusEnum(str, Enum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    CRITICAL = "CRITICAL"


class AgentStatusEnum(str, Enum):
    ONLINE = "ONLINE"
    OFFLINE = "OFFLINE"


class IncidentTypeEnum(str, Enum):
    SERVICE_DOWN = "SERVICE_DOWN"
    CLOSE_WAIT_LEAK = "CLOSE_WAIT_LEAK"
    HIGH_CONCURRENCY = "HIGH_CONCURRENCY"
    LATENCY_ANOMALY = "LATENCY_ANOMALY"
    AGENT_OFFLINE = "AGENT_OFFLINE"


class IncidentSeverityEnum(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class IncidentStatusEnum(str, Enum):
    FIRING = "FIRING"
    RESOLVED = "RESOLVED"


class HealthStatus(BaseModel):
    status: str = Field(..., example="UP")
    version: str = Field(..., example="0.1.0")
    database: str = Field(..., example="connected")
    timestamp: float = Field(..., example=1710002400.0)
    discord_configured: bool = False


class TCPMetrics(BaseModel):
    established: int = Field(0, ge=0)
    listen: int = Field(0, ge=0)
    time_wait: int = Field(0, ge=0)
    close_wait: int = Field(0, ge=0)
    syn_sent: int = Field(0, ge=0)
    syn_recv: int = Field(0, ge=0)
    other: int = Field(0, ge=0)
    total: int = Field(0, ge=0)


class HTTPCheck(BaseModel):
    target_name: str
    url: str
    status_code: int
    latency_ms: float
    success: bool
    error_message: Optional[str] = None
    ewma_latency_ms: Optional[float] = None


class TelemetryPayload(BaseModel):
    agent_id: str = Field(..., min_length=3)
    timestamp: float
    tcp_metrics: TCPMetrics
    http_checks: List[HTTPCheck]


class IngestResponse(BaseModel):
    status: str = Field("success")
    recorded_at: float
    incidents_evaluated: int = Field(0)


class DashboardAgentInfo(BaseModel):
    agent_id: str
    status: AgentStatusEnum
    last_seen_seconds_ago: float
    latest_tcp: Optional[TCPMetrics] = None
    latest_http: Optional[HTTPCheck] = None


class DashboardSummary(BaseModel):
    system_status: SystemStatusEnum
    server_time: float
    agents_online: int
    total_agents: int
    active_incidents_count: int
    agent: Optional[DashboardAgentInfo] = None


class TimeSeriesPoint(BaseModel):
    timestamp: float
    formatted_time: str
    latency_ms: float
    ewma_latency_ms: float
    tcp_established: int
    tcp_close_wait: int
    tcp_time_wait: int


class MetricsHistory(BaseModel):
    agent_id: str
    points_count: int
    series: List[TimeSeriesPoint]


class Incident(BaseModel):
    id: int
    incident_type: IncidentTypeEnum
    agent_id: str
    severity: IncidentSeverityEnum
    status: IncidentStatusEnum
    started_at: float
    resolved_at: Optional[float] = None
    duration_seconds: Optional[float] = None
    message: str


class ErrorResponse(BaseModel):
    detail: str
