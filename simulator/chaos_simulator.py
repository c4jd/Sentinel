"""Sentinel Simulator - Chaos Injection Engine.

Provides simple fault injection primitives:
  1. Docker container pausing/unpausing (e.g. for Jellyfin demo).
  2. TCP socket leak generation (holding connections open to simulate CLOSE_WAIT / exhaustion).
  3. Chaos state toggle with flag tracking.
"""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import time
from typing import List, Optional

CHAOS_STATE_FILE = os.path.join(os.path.dirname(__file__), ".chaos_active")
DEFAULT_CONTAINER = os.environ.get("CHAOS_DOCKER_CONTAINER", "jellyfin-demo")

# Store socket objects to prevent garbage collection when generating leaks
_leaked_sockets: List[socket.socket] = []


def is_chaos_active() -> bool:
    """Check if chaos mode is currently enabled."""
    return os.path.exists(CHAOS_STATE_FILE)


def set_chaos_state(active: bool) -> None:
    """Persist chaos state to disk flag."""
    if active:
        with open(CHAOS_STATE_FILE, "w", encoding="utf-8") as f:
            f.write(str(time.time()))
    else:
        if os.path.exists(CHAOS_STATE_FILE):
            os.remove(CHAOS_STATE_FILE)


def execute_docker_command(action: str, container_name: str) -> bool:
    """Run docker pause or unpause command safely.

    Args:
        action: Either 'pause' or 'unpause'.
        container_name: Target container name.

    Returns:
        True if command exited with code 0, False otherwise.
    """
    try:
        result = subprocess.run(
            ["docker", action, container_name],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5.0,
        )
        if result.returncode == 0:
            print(f"[INFO] Container '{container_name}' successfully executed: docker {action}")
            return True
        else:
            sys.stderr.write(
                f"[WARN] docker {action} failed: {result.stderr.strip()} (Code {result.returncode})\n"
            )
            return False
    except FileNotFoundError:
        sys.stderr.write("[WARN] Docker binary not found on host. Simulated flag used.\n")
        return False
    except Exception as exc:
        sys.stderr.write(f"[ERROR] Subprocess error executing docker {action}: {exc}\n")
        return False


def toggle_chaos(container_name: Optional[str] = None) -> bool:
    """Toggle chaos state on or off.

    Returns:
        New chaos state (True if active/failing, False if restored).
    """
    target = container_name or DEFAULT_CONTAINER
    current_state = is_chaos_active()
    new_state = not current_state

    if new_state:
        # Activate chaos: pause container
        execute_docker_command("pause", target)
        set_chaos_state(True)
        print(f"[CHAOS] Fault injected. Service '{target}' paused.")
    else:
        # Restore service: unpause container
        execute_docker_command("unpause", target)
        cleanup_leaked_sockets()
        set_chaos_state(False)
        print(f"[CHAOS] Fault cleared. Service '{target}' restored.")

    return new_state


def leak_tcp_sockets(host: str = "127.0.0.1", port: int = 8080, count: int = 15) -> int:
    """Open TCP connections without closing them to simulate socket descriptor exhaustion.

    Args:
        host: Target service IP.
        port: Target service port.
        count: Number of socket connections to establish.

    Returns:
        Number of successfully established open sockets.
    """
    global _leaked_sockets
    established = 0

    for _ in range(count):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(2.0)
            s.connect((host, port))
            _leaked_sockets.append(s)
            established += 1
        except Exception as exc:
            sys.stderr.write(f"[WARN] Socket leak connection refused: {exc}\n")
            break

    print(f"[CHAOS] Established and holding {established} leaked TCP sockets on {host}:{port}")
    return established


def cleanup_leaked_sockets() -> None:
    """Close and clear all held sockets."""
    global _leaked_sockets
    for s in _leaked_sockets:
        try:
            s.close()
        except Exception:
            pass
    _leaked_sockets.clear()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sentinel Chaos Simulator")
    parser.add_argument(
        "--toggle", action="store_true", help="Toggle chaos state on/off"
    )
    parser.add_argument(
        "--status", action="store_true", help="Show current chaos state"
    )
    parser.add_argument(
        "--container", default=DEFAULT_CONTAINER, help="Docker container name to pause/unpause"
    )
    parser.add_argument(
        "--leak-sockets", type=int, default=0, help="Number of sockets to leak on target port"
    )
    parser.add_argument(
        "--target-port", type=int, default=8080, help="Target port for socket leaks"
    )
    args = parser.parse_args()

    if args.status:
        state = "ACTIVE (Service Interrupted)" if is_chaos_active() else "INACTIVE (Service Healthy)"
        print(f"Chaos state: {state}")
        sys.exit(0)

    if args.leak_sockets > 0:
        leak_tcp_sockets(port=args.target_port, count=args.leak_sockets)
        print("Holding sockets. Press Ctrl+C to release.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            cleanup_leaked_sockets()
            print("\nSockets released.")
        sys.exit(0)

    if args.toggle:
        toggle_chaos(args.container)
    else:
        parser.print_help()
