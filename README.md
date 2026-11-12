# Sentinel

> **Lightweight, low-overhead observability prototype for Linux hosts and network services.**

Sentinel is a transport (L4) and application (L7) layer monitoring tool designed to detect connection exhaustion, latency degradation, and socket anomalies before services experience downtime. Inspired by professional incident management and on-call observability platforms, Sentinel provides actionable, real-time alerts dispatched directly to mobile devices via webhook integrations.

---

## 🎯 Target & Value Proposition

Traditional enterprise observability platforms often introduce steep learning curves, heavy memory footprints, high operational costs, and overwhelming alert fatigue. Sentinel addresses these pain points for small teams, homelabs, and edge deployments through:

* **Minimal Overhead:** Runs as a lightweight daemon without external agent dependencies, directly inspecting Linux kernel tables (`/proc/net/tcp`).
* **Dual-Layer Visibility:** Correlates Layer 4 transport anomalies (such as socket leaks in `CLOSE_WAIT` or socket exhaustion) with Layer 7 service availability and response latency.
* **Smart Alerting:** Combines static boundary thresholds with an **Exponentially Weighted Moving Average (EWMA)** model to detect latency degradation while preventing notification storms.
* **Instant Mobile Reach:** Relies on standardized webhooks (e.g., Discord) to deliver formatted alerts with push notifications directly to engineers' mobile devices—requiring zero custom mobile app development.
* **Low Operational Barrier:** Powered by SQLite and standard Python, eliminating the need for external database servers, container orchestration, or complex cloud dependencies.

---

## 🏗️ Architecture Overview

Sentinel follows an agent-server decoupled architecture:

```mermaid
flowchart LR
    subgraph Host["Monitored Linux Host"]
        Agent["Sentinel Agent"]
        Proc["/proc/net/tcp & tcp6"] -->|Parse sockets| Agent
        HTTPTarget["Target Services"] -->|Health check & latency| Agent
    end

    subgraph Server["Sentinel Central Server"]
        API["FastAPI Ingest API"]
        DB[("SQLite Database")]
        Engine["Alert & EWMA Engine"]
        Watchdog["Heartbeat Watchdog"]
        
        Agent -->|HTTP POST Telemetry| API
        API --> DB
        API --> Engine
        API --> Watchdog
    end

    subgraph Consumers["Alerting & Visualization"]
        WebDash["Web Dashboard\n(Chart.js + Tailwind)"]
        Discord["Discord Webhook\n(Mobile Push)"]
        
        API -->|Poll Metrics| WebDash
        Engine -->|Trigger Embeds| Discord
        Watchdog -->|Agent Offline Alert| Discord
    end
```

For a comprehensive breakdown of the internal design, mathematical models, and data contracts, refer to the [Architecture & Product Design Documentation](docs/architecture.md).

---

## ✨ Core Features

1. **Kernel-Level Socket Monitoring (L4):**
   * Periodically parses `/proc/net/tcp` and `/proc/net/tcp6`.
   * Tracks connection distribution: `ESTABLISHED`, `LISTEN`, `TIME_WAIT`, `CLOSE_WAIT`, `SYN_SENT`, `SYN_RECV`.
   * Flags socket leaks and file descriptor exhaustion early.

2. **Synthetic HTTP Health Checks (L7):**
   * Configurable target endpoints for reachability and response code validation.
   * High-resolution latency measurement (in milliseconds).

3. **Anomaly Detection & Thresholds:**
   * Static rule triggers (unreachable target, critical socket volume, `CLOSE_WAIT` accumulation).
   * EWMA-based dynamic thresholding to detect abnormal response time drifts.

4. **Incident Lifecycle & Alerting:**
   * Instant dispatching of rich webhook cards for active incidents.
   * Automatic resolution alerts (`RESOLVED`) when conditions normalize.
   * Agent heartbeat watchdog: triggers an alert if telemetric heartbeats cease for more than 30 seconds.

5. **Live Status Dashboard:**
   * Lightweight web interface displaying overall system health status.
   * Time-series charts for HTTP latency with EWMA trendlines.
   * Stacked connection breakdown for TCP states.

---

## 📂 Repository Structure

```text
sentinel/
├── README.md                  # Project overview and quickstart guide
├── .gitignore                 # Standard Python & OS ignore rules
├── requirements.txt           # Server dependencies (FastAPI, Uvicorn, requests)
├── agent/                     # Lightweight host agent (Python standard library)
│   ├── sentinel_agent.py      # Agent entrypoint and event loop
│   ├── proc_parser.py         # Kernel /proc/net/tcp parser
│   ├── http_checker.py        # HTTP synthetic health checks
│   └── config.example.json    # Agent configuration template
├── server/                    # Central management and ingestion server
│   ├── main.py                # FastAPI REST API entrypoint
│   ├── database.py            # SQLite connection and migration logic
│   ├── alert_engine.py        # Rule evaluator and EWMA anomaly detector
│   ├── discord_notifier.py    # Webhook integration and rich embed builder
│   └── models.py              # Pydantic schemas and data validation
├── dashboard/                 # Frontend visualization
│   ├── static/                # Vanilla JavaScript and styling
│   └── templates/             # HTML templates served by FastAPI
├── simulator/                 # Controlled fault injection and testing tools
│   ├── chaos_simulator.py     # Fault injector (socket leaks, latency spikes)
│   └── mock_service.py        # Lightweight dummy HTTP target
├── tests/                     # Unit and integration test suites
└── docs/                      # Technical and operational documentation
    ├── architecture.md        # Comprehensive architecture and design document
    └── git-workflow.md        # Git branching, commit conventions, and PR workflow
```

---

## 🚀 Quickstart Guide

### Prerequisites

* **Operating System:** Linux (Ubuntu 20.04+ recommended; WSL2 or Linux VM supported).
* **Runtime:** Python 3.10 or higher.
* **Network:** Local network connectivity between the agent host and the server.

---

### Step 1: Central Server Setup

1. **Clone the repository:**
   ```bash
   git clone git@github.com:c4jd/Sentinel.git
   cd Sentinel
   ```

2. **Create and activate a virtual environment:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. **Install server dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables:**
   Copy the sample environment file and provide your webhook URL:
   ```bash
   export DISCORD_WEBHOOK_URL="https://discord.com/api/webhooks/your/webhook/url"
   export SENTINEL_AUTH_TOKEN="your-shared-secret-token"
   ```

5. **Launch the server:**
   ```bash
   uvicorn server.main:app --host 0.0.0.0 --port 8000 --reload
   ```
   * Interactive API Documentation (Swagger UI): `http://localhost:8000/docs`
   * Web Dashboard: `http://localhost:8000/dashboard`

---

### Step 2: Agent Setup (on the Monitored Linux Host)

The Sentinel Agent uses the Python standard library to maintain zero operational friction on the host.

1. **Navigate to the agent directory:**
   ```bash
   cd agent
   cp config.example.json config.json
   ```

2. **Update `config.json`:**
   ```json
   {
     "agent_id": "host-linux-node-01",
     "server_url": "http://<SERVER_IP>:8000/api/v1/telemetry",
     "auth_token": "your-shared-secret-token",
     "collection_interval_seconds": 5,
     "http_targets": [
       {
         "name": "local_web_service",
         "url": "http://127.0.0.1:8080/health",
         "timeout_seconds": 2
       }
     ]
   }
   ```

3. **Run the agent:**
   ```bash
   python3 sentinel_agent.py
   ```

---

## 🧪 Testing with Chaos Simulator

Sentinel includes a self-contained simulator to inject controlled failures and verify alert behaviors:

```bash
# Terminal 1: Launch dummy service
python3 simulator/mock_service.py --port 8080

# Terminal 2: Inject deliberate CLOSE_WAIT socket leaks
python3 simulator/chaos_simulator.py --leak-sockets 25

# Terminal 3: Inject artificial latency
python3 simulator/chaos_simulator.py --latency-ms 750
```

---

## 📚 Team Documentation & Workflows

* [Architecture & Detailed Design](docs/architecture.md): Deep-dive into `/proc/net/tcp` parsing, EWMA calculation, state machines, and API schemas.
* [Git & GitHub Workflow](docs/git-workflow.md): Branching model, code review rules, commit conventions, and security guidelines.

---

## 🛡️ Security & Privacy Notice

* Do **not** commit credentials, webhook URLs, tokens, or sensitive endpoint addresses to Git.
* Store secrets in environment variables or `.env` files that match the `.gitignore` rules.
