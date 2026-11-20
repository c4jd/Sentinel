"""Sentinel Agent - Synthetic HTTP Health Checker.

Performs synthetic Layer 7 HTTP health checks, measures round-trip latency
with microsecond precision, and formats results according to the Sentinel API contract.
Uses only the Python standard library to ensure zero runtime dependencies on the host.
"""

from __future__ import annotations

import socket
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional


def check_target(
    target_name: str,
    url: str,
    timeout_seconds: float = 2.0,
    user_agent: str = "Sentinel-Agent/0.1",
) -> Dict[str, Any]:
    """Execute a synthetic HTTP GET request against a target URL.

    Args:
        target_name: Human-readable identifier for the service (e.g. 'api_gateway').
        url: Complete target HTTP/HTTPS URL.
        timeout_seconds: Maximum time to wait for a socket response in seconds.
        user_agent: Custom User-Agent header value.

    Returns:
        Dict matching the OpenAPI HTTPCheck schema:
            {
                "target_name": str,
                "url": str,
                "status_code": int,
                "latency_ms": float,
                "success": bool,
                "error_message": Optional[str]
            }
    """
    request = urllib.request.Request(
        url=url,
        headers={"User-Agent": user_agent},
        method="GET",
    )

    start_time = time.perf_counter()

    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            end_time = time.perf_counter()
            status_code = int(response.getcode())
            latency_ms = round((end_time - start_time) * 1000.0, 2)
            # Standard HTTP check consideration: 2xx and 3xx are considered healthy
            is_success = 200 <= status_code < 400

            return {
                "target_name": target_name,
                "url": url,
                "status_code": status_code,
                "latency_ms": latency_ms,
                "success": is_success,
                "error_message": None if is_success else f"HTTP Status {status_code}",
            }

    except urllib.error.HTTPError as http_err:
        end_time = time.perf_counter()
        latency_ms = round((end_time - start_time) * 1000.0, 2)
        return {
            "target_name": target_name,
            "url": url,
            "status_code": int(http_err.code),
            "latency_ms": latency_ms,
            "success": False,
            "error_message": f"HTTP Error: {http_err.code} {http_err.reason}",
        }

    except (urllib.error.URLError, socket.timeout, TimeoutError) as net_err:
        end_time = time.perf_counter()
        latency_ms = round((end_time - start_time) * 1000.0, 2)

        # Distinguish timeout from connection refused or DNS resolution failure
        reason = getattr(net_err, "reason", str(net_err))
        if isinstance(reason, socket.timeout) or "timed out" in str(reason).lower():
            err_msg = f"Connection timed out after {timeout_seconds}s"
        else:
            err_msg = f"Connection failed: {reason}"

        return {
            "target_name": target_name,
            "url": url,
            "status_code": 0,
            "latency_ms": latency_ms,
            "success": False,
            "error_message": err_msg,
        }

    except Exception as exc:  # Catch unexpected operational errors to protect agent loop
        end_time = time.perf_counter()
        latency_ms = round((end_time - start_time) * 1000.0, 2)
        return {
            "target_name": target_name,
            "url": url,
            "status_code": 0,
            "latency_ms": latency_ms,
            "success": False,
            "error_message": f"Unexpected error: {str(exc)}",
        }


def check_all_targets(targets: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Perform health checks across a list of configured target endpoints.

    Args:
        targets: List of dicts with 'name', 'url', and optional 'timeout_seconds'.

    Returns:
        List of dicts formatted per OpenAPI HTTPCheck schema.
    """
    results: List[Dict[str, Any]] = []
    for target in targets:
        name = target.get("name", "unnamed_target")
        url = target.get("url", "")
        timeout = float(target.get("timeout_seconds", 2.0))

        if not url:
            continue

        result = check_target(name, url, timeout)
        results.append(result)

    return results


if __name__ == "__main__":
    import json
    import sys

    print("=== Sentinel Agent: Testing HTTP Health Checker ===")

    # Test targets demonstrating success, client error, server error, and offline service
    sample_targets = [
        {"name": "example_com", "url": "https://example.com", "timeout_seconds": 3.0},
        {"name": "local_mock_service", "url": "http://127.0.0.1:8080/health", "timeout_seconds": 1.0},
        {"name": "unreachable_port", "url": "http://127.0.0.1:9999", "timeout_seconds": 1.0},
    ]

    print(f"Executing checks on {len(sample_targets)} sample targets...\n")
    results = check_all_targets(sample_targets)

    for item in results:
        status_symbol = "✅ [UP]" if item["success"] else "❌ [DOWN]"
        print(f"{status_symbol} {item['target_name']}")
        print(f"   URL:         {item['url']}")
        print(f"   Status Code: {item['status_code']}")
        print(f"   Latency:     {item['latency_ms']} ms")
        if item["error_message"]:
            print(f"   Error:       {item['error_message']}")
        print("-" * 50)

    print("\nFormatted Contract Output (JSON):")
    print(json.dumps(results, indent=2))
