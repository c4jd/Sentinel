# Sentinel
Protecting your most fundamental networks.

Sentinel is a lightweight, low-overhead transport and session layer monitoring tool designed to detect connection exhaustion, latency spikes, and socket anomalies before services collapse. Built for modern engineering teams, it cuts through alert fatigue by dispatching critical, real-time alerts straight to your mobile device.


🎯 Target Market & Value Proposition

Sentinel is built for small-to-medium cloud-native applications, P2P distributed platforms, and engineering teams operating on lean infrastructure who cannot justify multi-thousand-dollar monitoring budgets.

The Pain Point: Current enterprise offerings often lack ease-of-use for new users, limit access control configurability, enforce strict data retention limits, and overwhelm teams with excessive, complex notifications.

The Sentinel Solution: We offer a low-cost, minimum-overhead tool providing bespoke network configurability, semi-autonomous remediation, and robust state saving—without sacrificing essential functionality.


✨ Key Features

1. Autonomous Daemon & Dual-Layer Visibility (L4 + L7)

    Low-Overhead: Runs as a standalone binary agent monitoring /proc/net/tcp without causing runtime bloat.

    Deep Inspection: Tracks file descriptor leaks (e.g., CLOSE_WAIT), Layer 4 socket exhaustion, RTT latency, and Layer 7 WebSockets.

2. Adaptive Anomaly Detection & Alerts

    EWMA Sliding Window: Adaptive tripwires detect network saturation before a server crash occurs.

    Mobile Dispatch: Real-time push alerts sent directly to administrative smartphones (via Firebase Cloud Messaging / Webhooks) and a responsive web dashboard.

3. Dynamic Configuration (On-The-Fly Tuning)

    Zero Downtime: Supports hot-reloadable YAML or JSON configuration files.

    Custom Thresholds: Modify rules, thresholds, and operational parameters on the fly without restarting the daemon or dropping the live telemetry stream.

4. Self-Healing (Autonomous Mitigation)

    Automated Remediation: Embeds a library mapping network fault signatures to remediation scripts.

    Zero Human Intervention: Capable of executing pre-defined shell hooks or issuing SIGTERM/SIGKILL to rogue PIDs upon threshold breaches, clearing socket exhaustion automatically.

5. Save State & Historical Persistence

    Telemetry Archiving: Automatically archives all active telemetry and incident data from designated save points.

    Session Persistence: Preserves state across reboots, allowing the daemon to reload and redisplay full historical state and incident replays upon program restart.


🏗️ System Architecture

**add**




👥 Meet the Team

Presenters / Core Engineers:

   Alexander San Agustin-Melendez

   Joseph Dix

   Kenneth Lewis
