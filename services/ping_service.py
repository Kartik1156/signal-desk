"""
NetScope AI — Ping Service
Runs ICMP ping and computes latency statistics including jitter.
"""
from __future__ import annotations

import platform
import re
import subprocess
import time
from typing import Any


def _run(command: list[str], timeout: float = 20) -> tuple[str, str, int]:
    try:
        r = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout,
            check=False, encoding="utf-8", errors="replace", shell=False,
        )
        return r.stdout, r.stderr, r.returncode
    except (OSError, subprocess.SubprocessError) as err:
        return "", str(err), -1


def ping_host(host: str, count: int = 4) -> dict[str, Any]:
    """
    Sends count ICMP echo requests and returns latency statistics.
    Jitter is calculated as average absolute difference between consecutive RTTs.
    """
    if platform.system() == "Windows":
        cmd = ["ping", "-n", str(count), "-w", "3000", host]
    else:
        cmd = ["ping", "-c", str(count), "-W", "3", host]

    t0 = time.perf_counter()
    stdout, stderr, returncode = _run(cmd, timeout=count * 5 + 5)
    elapsed = round((time.perf_counter() - t0) * 1000, 1)

    times = [float(v) for v in re.findall(r"time[=<]\s*([\d.]+)\s*ms", stdout, re.IGNORECASE)]
    loss_match = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:loss|lost)", stdout, re.IGNORECASE)
    loss = float(loss_match.group(1)) if loss_match else round((count - len(times)) / count * 100, 1)

    jitter = None
    if len(times) >= 2:
        diffs = [abs(times[i] - times[i - 1]) for i in range(1, len(times))]
        jitter = round(sum(diffs) / len(diffs), 2)

    return {
        "status": "success" if times else "error",
        "target": host,
        "packets_sent": count,
        "packets_received": len(times),
        "packet_loss_pct": loss,
        "min_ms": round(min(times), 2) if times else None,
        "max_ms": round(max(times), 2) if times else None,
        "avg_ms": round(sum(times) / len(times), 2) if times else None,
        "jitter_ms": jitter,
        "elapsed_ms": elapsed,
        "raw": stdout.strip() or stderr.strip() or f"Exit code {returncode}",
    }


def stability_test(host: str, duration_s: int = 30, interval_s: float = 1.0) -> dict[str, Any]:
    """
    Runs repeated pings over duration_s seconds and returns a jitter/stability profile.
    """
    samples: list[dict[str, Any]] = []
    t_end = time.perf_counter() + duration_s
    while time.perf_counter() < t_end:
        result = ping_host(host, count=1)
        samples.append({
            "timestamp": time.time(),
            "latency_ms": result["avg_ms"],
            "loss": result["packet_loss_pct"],
        })
        remaining = t_end - time.perf_counter()
        if remaining > 0:
            time.sleep(min(interval_s, remaining))

    rtts = [s["latency_ms"] for s in samples if s["latency_ms"] is not None]
    jitter = None
    if len(rtts) >= 2:
        diffs = [abs(rtts[i] - rtts[i - 1]) for i in range(1, len(rtts))]
        jitter = round(sum(diffs) / len(diffs), 2)

    return {
        "samples": samples,
        "count": len(samples),
        "avg_latency_ms": round(sum(rtts) / len(rtts), 2) if rtts else None,
        "min_latency_ms": round(min(rtts), 2) if rtts else None,
        "max_latency_ms": round(max(rtts), 2) if rtts else None,
        "jitter_ms": jitter,
        "packet_loss_pct": round(sum(s["loss"] for s in samples) / len(samples), 1) if samples else None,
    }
