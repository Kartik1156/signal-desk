"""
NetScope AI — Traceroute Service
"""
from __future__ import annotations

import platform
import re
import subprocess
from typing import Any


def _run(cmd: list[str], timeout: float = 40) -> tuple[str, str, int]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           check=False, encoding="utf-8", errors="replace", shell=False)
        return r.stdout, r.stderr, r.returncode
    except (OSError, subprocess.SubprocessError) as err:
        return "", str(err), -1


def traceroute(host: str) -> dict[str, Any]:
    if platform.system() == "Windows":
        cmd = ["tracert", "-d", "-h", "20", "-w", "1500", host]
    else:
        cmd = ["traceroute", "-m", "20", "-n", "-w", "1", host]

    stdout, stderr, returncode = _run(cmd, timeout=60)
    hops: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        m = re.match(r"\s*(\d+)\s+(.*)", line)
        if not m:
            continue
        hop_num = int(m.group(1))
        detail = m.group(2).strip()
        times = [float(t) for t in re.findall(r"(\d+)\s*ms", detail)]
        ips = re.findall(r"(\d{1,3}(?:\.\d{1,3}){3})", detail)
        is_timeout = "*" in detail and not times
        hops.append({
            "hop": hop_num,
            "ip": ips[-1] if ips else None,
            "times_ms": times,
            "avg_ms": round(sum(times) / len(times), 2) if times else None,
            "timeout": is_timeout,
        })

    return {
        "status": "success" if hops else "error",
        "target": host,
        "hops": hops,
        "hop_count": len(hops),
        "raw": stdout.strip() or stderr.strip(),
    }
