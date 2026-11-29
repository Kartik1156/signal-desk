"""
NetScope AI — DNS Service
DNS resolution with timing. Clearly shows what was resolved and from where.
"""
from __future__ import annotations

import socket
import time
from typing import Any


def dns_lookup(host: str) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        infos = socket.getaddrinfo(host, None)
        addresses = sorted({item[4][0] for item in infos})
        ipv4 = [a for a in addresses if ":" not in a]
        ipv6 = [a for a in addresses if ":" in a]
        return {
            "status": "success",
            "target": host,
            "addresses": addresses,
            "ipv4": ipv4,
            "ipv6": ipv6,
            "response_ms": round((time.perf_counter() - t0) * 1000, 2),
            "note": "Resolved using the system resolver (uses your configured DNS servers).",
        }
    except socket.gaierror as err:
        return {
            "status": "error",
            "target": host,
            "addresses": [],
            "ipv4": [],
            "ipv6": [],
            "response_ms": round((time.perf_counter() - t0) * 1000, 2),
            "error": str(err),
        }
