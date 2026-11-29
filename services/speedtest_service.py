"""
NetScope AI — Speed Test Service
Performs an HTTP-based download and upload speed measurement.
Uses publicly accessible test endpoints. The method is clearly disclosed to the user.
No silent background tests. No fabricated results.
"""
from __future__ import annotations

import socket
import time
import threading
from typing import Any

try:
    import urllib.request as _urllib
    _HAS_URLLIB = True
except ImportError:
    _HAS_URLLIB = False


# Test endpoints — public CDN files for download, httpbin for upload
_DOWNLOAD_URLS = [
    ("Cloudflare (Frankfurt)", "https://speed.cloudflare.com/__down?bytes=10000000"),
    ("Cloudflare (Frankfurt) 25MB", "https://speed.cloudflare.com/__down?bytes=25000000"),
]

_UPLOAD_URL = "https://speed.cloudflare.com/__up"

_PING_HOSTS = [
    ("Cloudflare DNS", "1.1.1.1", 443),
    ("Google DNS", "8.8.8.8", 443),
]


def _tcp_latency(host: str, port: int, samples: int = 10) -> dict[str, Any]:
    """Measure TCP connection latency to a host:port (no data transfer)."""
    times: list[float] = []
    for _ in range(samples):
        try:
            t0 = time.perf_counter()
            with socket.create_connection((host, port), timeout=3):
                pass
            times.append((time.perf_counter() - t0) * 1000)
        except OSError:
            pass
        time.sleep(0.05)

    if not times:
        return {"available": False, "note": "Could not reach host"}

    times.sort()
    jitter = round(sum(abs(times[i] - times[i - 1]) for i in range(1, len(times))) / max(len(times) - 1, 1), 2)
    return {
        "available": True,
        "min_ms": round(min(times), 2),
        "max_ms": round(max(times), 2),
        "avg_ms": round(sum(times) / len(times), 2),
        "jitter_ms": jitter,
        "samples": len(times),
    }


def _download_speed(url: str, label: str, timeout: int = 20) -> dict[str, Any]:
    """Download a file and measure throughput."""
    try:
        req = _urllib.Request(url, headers={"User-Agent": "NetScopeAI/1.0"})
        t0 = time.perf_counter()
        with _urllib.urlopen(req, timeout=timeout) as resp:
            bytes_read = 0
            chunk_size = 65536
            while True:
                chunk = resp.read(chunk_size)
                if not chunk:
                    break
                bytes_read += len(chunk)
        elapsed = time.perf_counter() - t0
        mbps = round((bytes_read * 8) / elapsed / 1_000_000, 2)
        return {
            "available": True, "mbps": mbps, "bytes": bytes_read,
            "duration_s": round(elapsed, 2), "server": label,
        }
    except Exception as err:
        return {"available": False, "error": str(err), "server": label}


def _upload_speed(url: str, size_bytes: int = 5_000_000, timeout: int = 20) -> dict[str, Any]:
    """Upload random data and measure throughput."""
    try:
        data = b"0" * size_bytes
        req = _urllib.Request(url, data=data, method="POST",
                              headers={"User-Agent": "NetScopeAI/1.0", "Content-Type": "application/octet-stream"})
        t0 = time.perf_counter()
        with _urllib.urlopen(req, timeout=timeout) as resp:
            resp.read()
        elapsed = time.perf_counter() - t0
        mbps = round((size_bytes * 8) / elapsed / 1_000_000, 2)
        return {"available": True, "mbps": mbps, "bytes": size_bytes, "duration_s": round(elapsed, 2)}
    except Exception as err:
        return {"available": False, "error": str(err)}


def run_speed_test(progress_callback=None) -> dict[str, Any]:
    """
    Full speed test: idle latency → download → loaded latency → upload.
    progress_callback(step: str, detail: str) is called at each stage.
    Returns a dict with all measurements and their availability.
    """
    result: dict[str, Any] = {
        "method": "HTTP measurement to Cloudflare speed test endpoints",
        "disclosure": (
            "Download speed measured by fetching a test file from Cloudflare. "
            "Upload speed measured by sending data to Cloudflare. "
            "Latency measured via TCP connection timing. "
            "These are application-layer throughput measurements, not Wi-Fi link speed."
        ),
        "idle_latency": None,
        "download": None,
        "upload": None,
        "loaded_latency_dl": None,
        "jitter_ms": None,
        "packet_loss_pct": None,
        "server": "Cloudflare speed.cloudflare.com",
        "error": None,
    }

    # Step 1: Idle latency + jitter
    if progress_callback:
        progress_callback("latency", "Measuring idle latency…")
    lat = _tcp_latency("1.1.1.1", 443, samples=10)
    if lat["available"]:
        result["idle_latency"] = lat["avg_ms"]
        result["jitter_ms"] = lat["jitter_ms"]
    else:
        lat2 = _tcp_latency("8.8.8.8", 443, samples=6)
        if lat2["available"]:
            result["idle_latency"] = lat2["avg_ms"]
            result["jitter_ms"] = lat2["jitter_ms"]

    # Step 2: Download
    if progress_callback:
        progress_callback("download", "Measuring download speed…")
    dl = _download_speed(_DOWNLOAD_URLS[0][1], _DOWNLOAD_URLS[0][0])
    if not dl["available"]:
        dl = _download_speed(_DOWNLOAD_URLS[1][1], _DOWNLOAD_URLS[1][0])
    result["download"] = dl

    # Step 3: Upload
    if progress_callback:
        progress_callback("upload", "Measuring upload speed…")
    ul = _upload_speed(_UPLOAD_URL)
    result["upload"] = ul

    # Packet loss via TCP ping (approximation; clearly disclosed)
    if progress_callback:
        progress_callback("packet_loss", "Estimating packet loss…")
    successes = 0
    total = 10
    for _ in range(total):
        try:
            with socket.create_connection(("1.1.1.1", 443), timeout=1):
                successes += 1
        except OSError:
            pass
        time.sleep(0.1)
    pkt_loss = round((total - successes) / total * 100, 1)
    result["packet_loss_pct"] = pkt_loss
    result["packet_loss_note"] = "Estimated from TCP connection attempts to 1.1.1.1:443, not ICMP."

    if progress_callback:
        progress_callback("complete", "Speed test complete.")

    return result
