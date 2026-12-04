# Sentinel Live Demonstration Guide

Step-by-step operational runbook for running the live Sentinel observability demonstration with Jellyfin, the React Dashboard, the Terminal Dashboard, Mobile Chaos Control, and Discord Webhook alerts.

---

## 1. Pre-Flight Setup (Do Before Presenting)

### 1.1 Install Backend & Frontend Dependencies
```bash
# Python server dependencies
pip install -r requirements.txt

# React frontend build (optional if running via Vite dev server, required for FastAPI static serving)
cd Frontend
npm install
npm run build
cd ..
```

### 1.2 Start the Isolated Jellyfin Demo Container
Create a sample media folder and launch an isolated container named `jellyfin-demo` on port `8097`:

```bash
mkdir -p ~/jellyfin_demo_media
curl -L -o ~/jellyfin_demo_media/demo_video.mp4 \
  http://distribution.bbb3d.renderfarming.net/video/mp4/bbb_sunflower_1080p_30fps_normal.mp4

docker run -d \
  --name jellyfin-demo \
  -p 8097:8096 \
  -v ~/jellyfin_demo_media:/media \
  jellyfin/jellyfin:latest
```

Verify Jellyfin responds cleanly:
```bash
curl -i http://127.0.0.1:8097/health
# Expected: HTTP/1.1 200 OK ("Healthy")
```

Open `http://127.0.0.1:8097` once in your browser to finish the 1-minute Jellyfin setup wizard and add `/media` as a Movies library.

### 1.3 Configure the Agent (`agent/config.json`)
```bash
cp agent/config.example.json agent/config.json
```
Verify `agent/config.json` points to `http://127.0.0.1:8097/health` (Jellyfin) and `http://127.0.0.1:8000/api/v1/telemetry` (Sentinel Server).

---

## 2. Launching the Live Demo Stack

Open **three terminals** in the repository root:

### Terminal 1: Sentinel Central Server (with Discord Webhook)
Export your Discord Webhook URL and start FastAPI:
```bash
export DISCORD_WEBHOOK_URL="https://discord.com/api/webhooks/YOUR_ID/YOUR_TOKEN"
python3 server/main.py
```

Verify Discord Webhook connectivity immediately:
```bash
curl -X POST http://127.0.0.1:8000/api/v1/alerts/test
```
Check your phone or Discord desktop app: you should receive an `[INFO] WEBHOOK_TEST` embed.

### Terminal 2: Sentinel Host Agent
```bash
python3 agent/sentinel_agent.py
```
Expected output every 5 seconds:
```text
[11:30:05] [INFO] Telemetry dispatched successfully (HTTP 201). TCP total: ..., Checks: 1
```

### Terminal 3: Internal Terminal Dashboard (Optional / Secondary Screen)
```bash
python3 tools/terminal_dashboard.py
```

### Browser Windows (Projector Layout)
1. **Left Half:** Jellyfin Web Player (`http://127.0.0.1:8097`) playing `demo_video.mp4`.
2. **Right Half:** Sentinel React Dashboard (`http://127.0.0.1:8000/` when built, or `http://localhost:5173` if running `npm run dev` inside `Frontend/`).
   - If running on a different port/IP, verify `API Base URL` in the **Settings** tab points to `http://<SERVER_IP>:8000/api`.

### Mobile Device (Presenter / Evaluator Phone)
Connect your phone to the same local network and open:
```text
http://<YOUR_LAPTOP_LOCAL_IP>:8000/chaos
```
*(You can find your local IP on macOS/Linux via `ipconfig getifaddr en0` or `hostname -I`).*

---

## 3. Live Demonstration Scenarios

### Scenario 1: Service Outage & Recovery (Jellyfin + Mobile Chaos Button + Discord)
1. Start playing the video in Jellyfin. Show healthy telemetry (`200 OK`, low latency, active connections) in the React Dashboard and Terminal Dashboard.
2. Tap **INTERRUPT SERVICE** (red button) on the mobile phone (`/chaos`).
   - Backend executes `docker pause jellyfin-demo`.
   - Jellyfin playback freezes on screen.
   - Within 5 seconds, the agent reports `Connection failed / Timeout`.
   - Server transitions to `CRITICAL`, logs `SERVICE_DOWN`, updates React Dashboard `Dispatch & Sys Events`, and sends a red `[CRITICAL]` embed to Discord.
3. Tap **RESTORE SERVICE** (green button) on the phone.
   - Backend executes `docker unpause jellyfin-demo`.
   - Video resumes playback.
   - Server resolves `SERVICE_DOWN`, logs duration, and dispatches a green `[RESOLVED]` embed to Discord.

### Scenario 2: Socket Descriptor Exhaustion (`CLOSE_WAIT` / High Concurrency)
Inject open TCP connections targeting the test port without closing them:
```bash
python3 simulator/chaos_simulator.py --leak-sockets 20 --target-port 8097
```
Press `Ctrl+C` when finished to release the held sockets.

### Scenario 3: Latency Degradation & EWMA Anomaly Detection
If testing against the mock target (`python3 simulator/mock_service.py --port 8080`) with a target configured to `/slow`:
- Requests take ~800ms.
- After 2 consecutive elevated samples above the EWMA baseline, `LATENCY_ANOMALY` fires and alerts Discord (`WARNING`).

### Scenario 4: Agent Heartbeat Watchdog (`AGENT_OFFLINE`)
1. Press `Ctrl+C` in **Terminal 2** to terminate the Sentinel Agent.
2. After 30 seconds without telemetry, the server's background watchdog marks the node `OFFLINE`, creates an `AGENT_OFFLINE` incident, and sends a red `[CRITICAL]` alert to Discord.
3. Restart `python3 agent/sentinel_agent.py` to trigger automatic recovery (`[RESOLVED]`).
