"""
NetScope AI — TCP Connectivity Service
"""
from __future__ import annotations

import socket
import time
from typing import Any


def tcp_connect(host: str, port: int) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=5):
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            return {
                "status": "success",
                "target": host,
                "port": port,
                "response_ms": elapsed,
                "note": "TCP connection accepted. This confirms TCP reachability only, not full application health.",
            }
    except (OSError, socket.gaierror) as err:
        return {
            "status": "error",
            "target": host,
            "port": port,
            "error": str(err),
            "note": "TCP connection refused, timed out, or host unreachable.",
        }
