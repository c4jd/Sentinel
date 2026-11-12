# Sentinel Architecture & System Design Document

This document provides a comprehensive technical overview of Sentinel's system architecture, telemetry ingestion pipelines, anomaly detection algorithms, and communication contracts.

---

## 1. System Vision & Design Principles

Sentinel is engineered as a lightweight, developer-friendly observability solution for Linux servers and network services. Its architectural choices are guided by four core principles:

1. **Zero-Dependency Agent:** The host monitoring agent strictly uses the Python 3 standard library. No native package installations, compilers, or third-party package managers (`pip`) are required on target nodes.
2. **Deterministic Kernel Introspection:** Rather than relying on intrusive packet capture (`libpcap`) or kernel tracing modules (`eBPF`), Sentinel reads kernel-exposed network tables directly via the virtual filesystem (`/proc/net/tcp` and `/proc/net/tcp6`).
3. **Low Computational Footprint:** Memory usage on the monitored host remains under 25 MB, and CPU utilization stays below 2% during regular 5-second polling intervals.
4. **Push-to-Pocket Incident Lifecycle:** Alerts are formatted as rich webhook embeds and pushed directly to engineering teams' mobile devices via Discord, tracking the lifecycle from initial incident firing to full resolution.

---

## 2. High-Level Architecture

```mermaid
flowchart TB
    subgraph Host["Monitored Host (Linux Kernel Space / User Space)"]
        direction TB
        ProcTCP["/proc/net/tcp\n/proc/net/tcp6"] -->|Hex Stream| ProcParser["proc_parser.py\n(State Decoder)"]
        TargetApp["Target HTTP Services"] -->|GET Request| HTTPCheck["http_checker.py\n(Latency & Status)"]
        
        ProcParser --> AgentCore["sentinel_agent.py\n(Event Loop & Packager)"]
        HTTPCheck --> AgentCore
        
        AgentCore -->|HTTPS / HTTP POST\nToken: X-Sentinel-Token| Dispatcher["HTTP Client Dispatcher"]
    end

    subgraph Central["Central Sentinel Server"]
        direction TB
        Ingress["FastAPI REST Ingest\n(/api/v1/telemetry)"]
        PydanticVal["Pydantic Payload Validation"]
        
        Ingress --> PydanticVal
        PydanticVal --> DBQueue["Database Handler"]
        PydanticVal --> AlertProc["Alert Engine"]
        
        DBQueue --> SQLite[("SQLite Storage\n(sentinel.db)")]
        
        subgraph AlertModule["Detection & Alerting Core"]
            AlertProc --> StaticRules["Static Threshold Rules\n(CLOSE_WAIT, HTTP Errors)"]
            AlertProc --> EWMAModule["EWMA Anomaly Detector\n(Dynamic Latency Baseline)"]
            StaticRules --> StateMachine["Incident State Machine\n(OK / FIRING / RESOLVED)"]
            EWMAModule --> StateMachine
        end

        Watchdog["Heartbeat Watchdog Daemon"] -->|Check Last Seen > 30s| StateMachine
        
        StateMachine -->|Format Embed| Notifier["Discord Webhook Client"]
    end

    subgraph Out["Receivers & Consumers"]
        Notifier --> DiscordAPI["Discord Webhook API\n(Mobile & Desktop Push)"]
        SQLite --> DashAPI["Dashboard Data Endpoints"]
        DashAPI --> UI["Web Dashboard\n(Chart.js + Tailwind)"]
    end

    Dispatcher --> Ingress
```

---

## 3. Component Deep Dive

### 3.1 Sentinel Agent (Host Layer)

The agent runs as an unprivileged or root daemon on any modern Linux distribution. It executes two main collection tasks in each iteration:

#### A. Kernel TCP Table Parsing (`/proc/net/tcp` and `/proc/net/tcp6`)
The Linux kernel maintains active TCP socket information in `/proc/net/tcp`. The file layout is structured as follows:

```text
  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 24513 1 ...
   1: 0100007F:1F90 0100007F:C2E4 01 00000000:00000000 00:00000000 00000000  1000        0 25689 1 ...
```

* **Socket State (`st`):** Expressed as a 2-character hexadecimal string representing the kernel TCP state enum:
  | Hex Code | State Constant | Description / Monitoring Impact |
  | :---: | :--- | :--- |
  | `01` | `TCP_ESTABLISHED` | Open, active connection transfer. |
  | `02` | `TCP_SYN_SENT` | Connection initiated, awaiting SYN-ACK. |
  | `03` | `TCP_SYN_RECV` | SYN received, SYN-ACK sent. |
  | `04` | `TCP_FIN_WAIT1` | Socket closed locally, waiting for ACK. |
  | `05` | `TCP_FIN_WAIT2` | Awaiting FIN from remote side. |
  | `06` | `TCP_TIME_WAIT` | Local active close; socket holding port temporarily. |
  | `07` | `TCP_CLOSE` | Passive close / inactive. |
  | **`08`** | **`TCP_CLOSE_WAIT`** | **Remote closed connection; local application has not yet closed socket. Accumulation indicates a file descriptor or connection leak.** |
  | `09` | `TCP_LAST_ACK` | Waiting for final ACK before closing. |
  | `0A` | `TCP_LISTEN` | Daemon listening on specified port. |
  | `0B` | `TCP_CLOSING` | Mutual simultaneous close. |

* **Address Decoding:**
  IP addresses are formatted in hexadecimal little-endian order. For example, `0100007F` maps to bytes `01`, `00`, `00`, `7F` in reverse order (`127.0.0.1`). The port `1F90` translates from hex to decimal `8080`.

#### B. Synthetic HTTP Health Checker
The agent issues synthetic HTTP `GET` requests against configured endpoints using high-precision timers (`time.perf_counter()`):
* Calculates response latency in milliseconds ($t_{\text{latency}} = (t_{\text{end}} - t_{\text{start}}) \times 1000$).
* Records HTTP status codes (e.g., 200, 404, 500) or intercepts connection exceptions (`ConnectionRefusedError`, `TimeoutError`).

---

### 3.2 Central Server & Ingestion Pipeline

Built with **FastAPI**, the server handles concurrent data ingestion, persistence, and state validation.

#### A. Ingestion Endpoint (`POST /api/v1/telemetry`)
* Enforces request header validation: `X-Sentinel-Token: <SECRET_TOKEN>`.
* Uses **Pydantic** models for strict type checking and schema enforcement.
* Updates an in-memory `last_heartbeat[agent_id]` dictionary used by the Watchdog service.

#### B. SQLite Database Schema
The database (`sentinel.db`) uses three primary tables:

1. **`telemetry_records`:**
   * `id` (INTEGER PRIMARY KEY AUTOINCREMENT)
   * `agent_id` (VARCHAR(64))
   * `timestamp` (REAL)
   * `established_count` (INTEGER)
   * `listen_count` (INTEGER)
   * `time_wait_count` (INTEGER)
   * `close_wait_count` (INTEGER)
   * `total_tcp` (INTEGER)
   * `http_target` (VARCHAR(128))
   * `http_status` (INTEGER)
   * `http_latency_ms` (REAL)
   * `http_success` (BOOLEAN)

2. **`incidents`:**
   * `id` (INTEGER PRIMARY KEY AUTOINCREMENT)
   * `incident_type` (VARCHAR(64)) — e.g., `SERVICE_DOWN`, `CLOSE_WAIT_LEAK`, `LATENCY_ANOMALY`, `AGENT_OFFLINE`
   * `agent_id` (VARCHAR(64))
   * `status` (VARCHAR(16)) — `FIRING` or `RESOLVED`
   * `severity` (VARCHAR(16)) — `CRITICAL`, `WARNING`, `INFO`
   * `triggered_at` (REAL)
   * `resolved_at` (REAL NULLABLE)
   * `details` (TEXT)

---

### 3.3 Anomaly Detection & Alert Engine

The alert engine operates in real time during telemetry ingestion, utilizing both static boundaries and statistical drift analysis.

```mermaid
stateDiagram-v2
    [*] --> OK
    OK --> FIRING : Threshold breached OR EWMA anomaly (2 consecutive cycles)
    FIRING --> FIRING : Continuous failure (Suppressed by Cooldown)
    FIRING --> RESOLVED : Metric back within bounds (1 cycle)
    RESOLVED --> OK : Ready for next incident
```

#### A. Exponentially Weighted Moving Average (EWMA) for Latency
To dynamically adapt to normal network jitter while catching sustained degradations, Sentinel maintains an EWMA baseline for each target service:

$$S_t = \alpha \cdot x_t + (1 - \alpha) \cdot S_{t-1}$$

Where:
* $x_t$: Current measured latency at time step $t$ (in milliseconds).
* $S_t$: Updated exponential moving average at time step $t$.
* $S_{t-1}$: Previous moving average (initialized to the first measured latency $x_0$).
* $\alpha$: Smoothing factor ($0 < \alpha \le 1$). Default: $\alpha = 0.2$ (weights recent history at 20% and past baseline at 80%).

**Anomaly Trigger Condition:**
$$\text{Anomaly} \iff x_t > k \cdot S_{t-1}$$
*(Where $k$ is the anomaly sensitivity multiplier, typically $k = 1.8$ to $2.5$, sustained across 2 consecutive evaluations).*

#### B. Static Threshold Rules
* **Service Down:** `http_success == False` OR `http_status >= 500`. (Severity: **CRITICAL**)
* **Socket Leak (`CLOSE_WAIT`):** `close_wait_count > 5`. (Severity: **WARNING**)
* **High Connection Load:** `established_count > 100`. (Severity: **WARNING**)
* **Agent Unreachable (Watchdog):** $\text{Current Time} - \text{Last Seen} > 30\text{ seconds}$. (Severity: **CRITICAL**)

#### C. Alert Debouncing and Cooldown
To prevent alert fatigue and Discord API rate-limiting (30 requests/minute), the server tracks the state of each alert:
* A notification is sent immediately when entering `FIRING`.
* Repeated alerts for the same active incident are muted for a **60-second cooldown window**.
* A green `RESOLVED` notification is dispatched as soon as metrics normalize.

---

### 3.4 Discord Webhook Notification Service

Alerts are rendered as Discord Embeds with standard operational color codes:
* 🔴 **Critical (`0xE74C3C`):** Service unavailable, agent offline.
* 🟡 **Warning (`0xF1C40F`):** Socket leaks (`CLOSE_WAIT`), high latency anomaly.
* 🟢 **Resolved (`0x2ECC71`):** Incident recovered, latency returned to normal.

---

### 3.5 Web Dashboard

* Serves static assets directly from FastAPI without node/npm build dependencies.
* Polls `GET /api/v1/dashboard/summary` every 3 seconds.
* Employs **Chart.js** for real-time rendering:
  * Line chart showing live latency compared against the calculated EWMA baseline.
  * Stacked bar chart showing the composition of TCP socket states.

---

## 4. API Specification

### `POST /api/v1/telemetry`
Ingests telemetry data from the host agent.

**Headers:**
```http
Content-Type: application/json
X-Sentinel-Token: your-shared-secret-token
```

**Request Payload:**
```json
{
  "agent_id": "host-linux-node-01",
  "timestamp": 1700001234.56,
  "tcp_metrics": {
    "established": 24,
    "listen": 6,
    "time_wait": 12,
    "close_wait": 0,
    "syn_sent": 0,
    "syn_recv": 0,
    "other": 3,
    "total": 45
  },
  "http_checks": [
    {
      "target_name": "api_gateway",
      "url": "http://127.0.0.1:8080/health",
      "status_code": 200,
      "latency_ms": 28.4,
      "success": true,
      "error_message": null
    }
  ]
}
```

**Responses:**
* `201 Created`: Telemetry processed and recorded.
* `401 Unauthorized`: Missing or invalid authentication token.
* `422 Unprocessable Entity`: Malformed JSON schema.

---

### `GET /api/v1/dashboard/summary`
Returns aggregated metrics for frontend rendering.

**Response:**
```json
{
  "status": "HEALTHY",
  "agents_online": 1,
  "total_agents": 1,
  "active_incidents": 0,
  "latest_telemetry": {
    "timestamp": 1700001234.56,
    "latency_ms": 28.4,
    "ewma_latency_ms": 27.1,
    "tcp_states": {
      "established": 24,
      "close_wait": 0,
      "time_wait": 12,
      "listen": 6
    }
  }
}
```

---

## 5. Non-Functional Specifications & Constraints

| Parameter | Target Metric | Verification Method |
| :--- | :--- | :--- |
| **Agent CPU Footprint** | $< 2\%$ CPU core usage | Tested via `top` / `pidstat` on standard Linux host. |
| **Agent Memory Footprint** | $< 25\text{ MB}$ RSS | Tested via `ps -o rss -p <PID>`. |
| **Parsing Performance** | $< 50\text{ ms}$ per table scan | Benchmarked with 1,000 synthetic entries in `/proc/net/tcp`. |
| **Alert Dispatch Time** | $< 8\text{ seconds}$ from fault to Discord | Measured using simulated service kill to webhook arrival. |
| **Ingestion Capacity** | $\ge 100\text{ requests/sec}$ | Tested with `locust` / `ab` benchmark suite. |
| **Agent Resilience** | Zero crash on connection failure | Verified with server offline; agent logs retry warning and resumes. |

---

## 6. Future Expansion (Out of Scope for Initial MVP)

* Dynamic remediation hooks (automatic `kill` of leaked socket processes).
* Distributed agent discovery via mDNS / Consul.
* Native eBPF probe replacement for ultra-high throughput hosts ($> 100{,}000$ concurrent sockets).
* Cross-platform support (macOS `/dev/bpf`, Windows ETW).
