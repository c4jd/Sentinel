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
├── .gitignore                 # Python, Node, and database ignore rules
├── requirements.txt           # Server dependencies (FastAPI, Uvicorn, Pydantic)
├── api/
│   └── openapi.yml            # OpenAPI 3.0.3 API specification
├── scripts/
│   └── setup.sh               # Automated setup script for Ubuntu/Debian/macOS
├── agent/                     # Lightweight host agent (Python standard library)
│   ├── sentinel_agent.py      # Agent entrypoint and event loop
│   ├── proc_parser.py         # Kernel /proc/net/tcp & tcp6 parser
│   ├── http_checker.py        # HTTP synthetic health checks
│   └── config.example.json    # Agent configuration template
├── server/                    # Central management and ingestion server
│   ├── main.py                # FastAPI REST API, Chaos UI, and static frontend mount
│   ├── database.py            # SQLite connection and persistence layer
│   ├── alert_engine.py        # Threshold rules, EWMA detector, and watchdog
│   ├── discord_notifier.py    # Discord Webhook embed dispatcher
│   └── models.py              # Pydantic schemas and data validation
├── Frontend/                  # React + TypeScript + Recharts web dashboard
├── tools/
│   └── terminal_dashboard.py  # Live ANSI terminal dashboard for CLI monitoring
├── simulator/                 # Controlled fault injection and testing tools
│   ├── chaos_simulator.py     # Fault injector (container pause & socket leaks)
│   └── mock_service.py        # Lightweight HTTP mock target (/health, /slow, /error)
├── tests/                     # Unit and integration test suites
└── docs/                      # Technical and operational documentation
    ├── architecture.md        # Comprehensive architecture and design document
    ├── demo_guide.md          # Live demo runbook (Jellyfin + Discord + Chaos UI)
    └── git-workflow.md        # Git branching, commit conventions, and PR workflow
```

---

## 🚀 Quickstart Guide

### Prerequisites

* **Operating System:** Linux (Ubuntu 22.04+ / Debian 12+ recommended; WSL2 or Linux VM supported; macOS supported for server/dashboard development).
* **Python:** 3.10 or higher (`python3-venv` and `python3-pip` on Ubuntu/Debian).
* **Node.js (Optional, for React Web UI):** Node.js 20+ and `npm` (the backend API, CLI Dashboard, and `/chaos` UI work without Node).
* **Network:** Local network connectivity between the agent host and the server.

---

### Option 1: Automated One-Command Setup (Recommended)

```bash
git clone git@github.com:c4jd/Sentinel.git
cd Sentinel
./scripts/setup.sh
```

The setup script creates `.venv`, installs Python dependencies, initializes `agent/config.json`, builds the React `Frontend/` (if `npm` is available), and runs the automated test suite.

---

### Option 2: Manual Setup

1. **Clone and create a virtual environment:**
   ```bash
   git clone git@github.com:c4jd/Sentinel.git
   cd Sentinel
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **(Optional) Build the React Web Dashboard:**
   ```bash
   cd Frontend
   npm install
   npm run build
   cd ..
   ```

---

### Running Sentinel

1. **Start the Central Server (Terminal 1):**
   ```bash
   source .venv/bin/activate
   export DISCORD_WEBHOOK_URL="https://discord.com/api/webhooks/your/webhook/url"
   export SENTINEL_AUTH_TOKEN="sentinel-shared-secret-change-me"
   python3 server/main.py
   ```
   * **React Web Dashboard:** `http://localhost:8000/`
   * **Interactive API Documentation (Swagger UI):** `http://localhost:8000/docs`
   * **Mobile Chaos Control UI:** `http://localhost:8000/chaos`

   Verify Discord integration anytime with:
   ```bash
   curl -X POST http://localhost:8000/api/v1/alerts/test
   ```

2. **Configure and Run the Host Agent (Terminal 2):**
   ```bash
   cp agent/config.example.json agent/config.json
   python3 agent/sentinel_agent.py
   ```
   *(The agent uses only the Python standard library and can run on remote Linux hosts without installing `.venv` or `requirements.txt`.)*

3. **(Optional) Launch the Internal CLI Dashboard (Terminal 3):**
   ```bash
   python3 tools/terminal_dashboard.py
   ```

---

## 🧪 Testing with Simulator & Chaos Tools

Sentinel includes a mock target service and controlled fault injection tools:

```bash
# Terminal 1: Launch mock HTTP target (/health, /slow, /error, /crash)
python3 simulator/mock_service.py --port 8080

# Terminal 2: Inject held TCP connections on target port
python3 simulator/chaos_simulator.py --leak-sockets 20 --target-port 8080

# Toggle Docker container pause/unpause (defaults to 'jellyfin-demo')
python3 simulator/chaos_simulator.py --toggle
```

For full live demonstration instructions (including Jellyfin setup and mobile `/chaos` usage), see the [Live Demonstration Guide](docs/demo_guide.md).

---

## 📚 Team Documentation & Workflows

* [Architecture & Detailed Design](docs/architecture.md): Deep-dive into `/proc/net/tcp` parsing, EWMA calculation, state machines, and API schemas.
* [OpenAPI Specification](api/openapi.yml): Formal API contract between agent, server, and frontend.
* [Live Demonstration Guide](docs/demo_guide.md): Step-by-step live demo runbook.
* [Git & GitHub Workflow](docs/git-workflow.md): Branching model, code review rules, commit conventions, and security guidelines.

---

## 🛡️ Security & Privacy Notice

* Do **not** commit credentials, webhook URLs, tokens, or sensitive endpoint addresses to Git.
* Store secrets in environment variables or `.env` files that match the `.gitignore` rules.
