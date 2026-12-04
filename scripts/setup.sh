#!/usr/bin/env bash
# Sentinel - Cross-Environment Setup Script (Ubuntu/Debian/macOS)
# Sets up Python virtual environment, backend dependencies, agent config,
# optional React dashboard build, and verifies installation via unit tests.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "=== Sentinel Environment Setup ==="
echo "Project root: $ROOT_DIR"

# 1. Check Python 3.10+
if ! command -v python3 >/dev/null 2>&1; then
    echo "[ERROR] python3 is not installed. Please install Python 3.10 or higher."
    exit 1
fi

PY_OK="$(python3 -c 'import sys; print(1 if sys.version_info >= (3, 10) else 0)')"
if [ "$PY_OK" != "1" ]; then
    echo "[ERROR] Python 3.10+ is required. Found: $(python3 --version)"
    exit 1
fi
echo "[OK] Python detected: $(python3 --version)"

# 2. Check python3-venv support and create .venv
if [ ! -d ".venv" ]; then
    echo "[INFO] Creating Python virtual environment (.venv)..."
    if ! python3 -m venv .venv 2>/dev/null; then
        echo "[ERROR] Failed to create virtual environment."
        echo "On Ubuntu/Debian, install venv & pip first:"
        echo "  sudo apt update && sudo apt install -y python3-venv python3-pip"
        rm -rf .venv
        exit 1
    fi
else
    echo "[OK] Existing virtual environment found (.venv)"
fi

# 3. Install Python server dependencies
echo "[INFO] Installing Python server dependencies from requirements.txt..."
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/pip install -r requirements.txt

# 4. Initialize agent config if missing
if [ ! -f "agent/config.json" ] && [ -f "agent/config.example.json" ]; then
    cp agent/config.example.json agent/config.json
    echo "[OK] Created agent/config.json from agent/config.example.json"
else
    echo "[OK] Keeping existing agent/config.json"
fi

# 5. Build React Frontend if Node.js / npm is installed
if command -v npm >/dev/null 2>&1; then
    echo "[INFO] Node.js $(node -v) detected. Installing & building React Frontend..."
    (
        cd "$ROOT_DIR/Frontend"
        if [ -f "package-lock.json" ]; then
            npm ci
        else
            npm install
        fi
        npm run build
    )
    echo "[OK] React Frontend built into Frontend/dist"
else
    echo "[WARN] npm not found. Skipping React Frontend build."
    echo "       Backend API, CLI Dashboard (tools/terminal_dashboard.py), and /chaos still work."
    echo "       To build the React UI later, install Node.js 20+ and run: cd Frontend && npm install && npm run build"
fi

# 6. Run test suite to verify installation
echo "[INFO] Running verification test suite..."
.venv/bin/python -m unittest discover tests

echo ""
echo "=== Setup Complete ==="
echo "Next steps:"
echo "  1. Start Server:        source .venv/bin/activate && python3 server/main.py"
echo "     (Optional Discord):  export DISCORD_WEBHOOK_URL=\"https://discord.com/api/webhooks/...\""
echo "  2. Start Agent:         python3 agent/sentinel_agent.py"
echo "  3. Start CLI Dashboard: python3 tools/terminal_dashboard.py"
echo "  4. Open Web Dashboard:  http://localhost:8000/"
echo "  5. Open Chaos Control:  http://localhost:8000/chaos"
