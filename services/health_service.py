"""
NetScope AI — Network Experience Scoring & Health Service
Computes a transparent, multi-metric Network Experience Score (0–100)
and evaluates both Wi-Fi Signal Quality and Internet Experience independently.
Strictly distinguishes RF coverage issues from upstream performance bottlenecks.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Configurable Weights & Thresholds
# ---------------------------------------------------------------------------

DEFAULT_WEIGHTS = {
    "download": 0.25,      # 25% Download Throughput
    "upload": 0.15,        # 15% Upload Throughput
    "latency": 0.20,       # 20% Ping Round-Trip Latency
    "loss": 0.15,          # 15% Packet Loss
    "jitter": 0.10,        # 10% Delay Jitter
    "signal": 0.15,        # 15% Wi-Fi Signal Strength (RSSI / %)
}


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(value)))


# ---------------------------------------------------------------------------
# Individual Metric Normalization Functions
# ---------------------------------------------------------------------------

def score_download(mbps: float | None) -> dict[str, Any]:
    """
    Score download throughput:
    - >= 50 Mbps: Excellent (90–100)
    - 25–49 Mbps: Good (75–89)
    - 10–24 Mbps: Moderate (60–74)
    - 5–9 Mbps: Poor (40–59)
    - < 5 Mbps: Critical (0–39)
    """
    if mbps is None:
        return {"score": None, "weight": DEFAULT_WEIGHTS["download"], "label": "Download Speed", "value": None, "unit": "Mbps", "note": "Not measured"}
    m = float(mbps)
    if m >= 50.0:
        s = 90.0 + min(10.0, (m - 50.0) / 50.0 * 10.0)
    elif m >= 25.0:
        s = 75.0 + (m - 25.0) / 25.0 * 14.0
    elif m >= 10.0:
        s = 60.0 + (m - 10.0) / 15.0 * 14.0
    elif m >= 5.0:
        s = 40.0 + (m - 5.0) / 5.0 * 19.0
    else:
        s = max(0.0, m / 5.0 * 39.0)
    return {"score": round(_clamp(s, 0.0, 100.0), 1), "weight": DEFAULT_WEIGHTS["download"], "label": "Download Speed", "value": round(m, 1), "unit": "Mbps"}


def score_upload(mbps: float | None) -> dict[str, Any]:
    """
    Score upload throughput:
    - >= 20 Mbps: Excellent (90–100)
    - 10–19 Mbps: Good (75–89)
    - 5–9 Mbps: Moderate (60–74)
    - 2–4 Mbps: Poor (40–59)
    - < 2 Mbps: Critical (0–39)
    """
    if mbps is None:
        return {"score": None, "weight": DEFAULT_WEIGHTS["upload"], "label": "Upload Speed", "value": None, "unit": "Mbps", "note": "Not measured"}
    m = float(mbps)
    if m >= 20.0:
        s = 90.0 + min(10.0, (m - 20.0) / 30.0 * 10.0)
    elif m >= 10.0:
        s = 75.0 + (m - 10.0) / 10.0 * 14.0
    elif m >= 5.0:
        s = 60.0 + (m - 5.0) / 5.0 * 14.0
    elif m >= 2.0:
        s = 40.0 + (m - 2.0) / 3.0 * 19.0
    else:
        s = max(0.0, m / 2.0 * 39.0)
    return {"score": round(_clamp(s, 0.0, 100.0), 1), "weight": DEFAULT_WEIGHTS["upload"], "label": "Upload Speed", "value": round(m, 1), "unit": "Mbps"}


def score_latency(ms: float | None) -> dict[str, Any]:
    """
    Score round-trip ping latency (lower is better):
    - < 20 ms: Excellent (90–100)
    - 20–50 ms: Good (75–89)
    - 51–100 ms: Moderate (60–74)
    - 101–150 ms: Poor (40–59)
    - > 150 ms: Critical (0–39)
    """
    if ms is None:
        return {"score": None, "weight": DEFAULT_WEIGHTS["latency"], "label": "Ping Latency", "value": None, "unit": "ms", "note": "Not measured"}
    l = float(ms)
    if l < 20.0:
        s = 100.0 - (max(0.0, l - 5.0) / 15.0 * 10.0)
    elif l <= 50.0:
        s = 89.0 - (l - 20.0) / 30.0 * 14.0
    elif l <= 100.0:
        s = 74.0 - (l - 51.0) / 49.0 * 14.0
    elif l <= 150.0:
        s = 59.0 - (l - 101.0) / 49.0 * 19.0
    else:
        s = max(0.0, 39.0 - (l - 150.0) / 150.0 * 39.0)
    return {"score": round(_clamp(s, 0.0, 100.0), 1), "weight": DEFAULT_WEIGHTS["latency"], "label": "Ping Latency", "value": round(l, 1), "unit": "ms"}


def score_packet_loss(pct: float | None) -> dict[str, Any]:
    """
    Score packet loss (lower is better):
    - 0%: Excellent (100)
    - > 0% to 1%: Good (75–89)
    - > 1% to 2%: Moderate (60–74)
    - > 2% to 5%: Poor (40–59)
    - > 5%: Critical (0–39)
    """
    if pct is None:
        return {"score": None, "weight": DEFAULT_WEIGHTS["loss"], "label": "Packet Loss", "value": None, "unit": "%", "note": "Not measured"}
    p = float(pct)
    if p <= 0.0:
        s = 100.0
    elif p <= 1.0:
        s = 89.0 - p * 14.0
    elif p <= 2.0:
        s = 74.0 - (p - 1.0) * 14.0
    elif p <= 5.0:
        s = 59.0 - (p - 2.0) / 3.0 * 19.0
    else:
        s = max(0.0, 39.0 - (p - 5.0) / 10.0 * 39.0)
    return {"score": round(_clamp(s, 0.0, 100.0), 1), "weight": DEFAULT_WEIGHTS["loss"], "label": "Packet Loss", "value": round(p, 1), "unit": "%"}


def score_jitter(ms: float | None) -> dict[str, Any]:
    """
    Score network delay jitter (lower is better):
    - < 10 ms: Excellent (90–100)
    - 10–20 ms: Good (75–89)
    - 21–30 ms: Moderate (60–74)
    - 31–50 ms: Poor (40–59)
    - > 50 ms: Critical (0–39)
    """
    if ms is None:
        return {"score": None, "weight": DEFAULT_WEIGHTS["jitter"], "label": "Jitter", "value": None, "unit": "ms", "note": "Not measured"}
    j = float(ms)
    if j < 10.0:
        s = 100.0 - (j / 10.0 * 10.0)
    elif j <= 20.0:
        s = 89.0 - (j - 10.0) / 10.0 * 14.0
    elif j <= 30.0:
        s = 74.0 - (j - 21.0) / 9.0 * 14.0
    elif j <= 50.0:
        s = 59.0 - (j - 31.0) / 19.0 * 19.0
    else:
        s = max(0.0, 39.0 - (j - 50.0) / 50.0 * 39.0)
    return {"score": round(_clamp(s, 0.0, 100.0), 1), "weight": DEFAULT_WEIGHTS["jitter"], "label": "Jitter", "value": round(j, 1), "unit": "ms"}


def score_signal(rssi: int | None, pct: int | None) -> dict[str, Any]:
    """
    Score Wi-Fi Signal Strength (RSSI in dBm):
    - >= -50 dBm: Excellent (90–100)
    - -51 to -60 dBm: Good (75–89)
    - -61 to -67 dBm: Moderate (60–74)
    - -68 to -75 dBm: Weak (40–59)
    - < -75 dBm: Very Weak (0–39)

    If only signal percentage is available, scores proportionally without fabricating fake RSSI.
    """
    if rssi is not None:
        r = float(rssi)
        if r >= -50.0:
            s = 90.0 + min(10.0, (r - (-50.0)) / 10.0 * 10.0)
        elif r >= -60.0:
            s = 75.0 + (r - (-60.0)) / 10.0 * 14.0
        elif r >= -67.0:
            s = 60.0 + (r - (-67.0)) / 7.0 * 14.0
        elif r >= -75.0:
            s = 40.0 + (r - (-75.0)) / 8.0 * 19.0
        else:
            s = max(0.0, 39.0 + (r + 75.0) * 2.0)
        note = f"Measured RSSI: {rssi} dBm"
        val = rssi
        unit = "dBm"
    elif pct is not None:
        p = float(pct)
        if p >= 80.0:
            s = 90.0 + (p - 80.0) / 20.0 * 10.0
        elif p >= 65.0:
            s = 75.0 + (p - 65.0) / 15.0 * 14.0
        elif p >= 50.0:
            s = 60.0 + (p - 50.0) / 15.0 * 14.0
        elif p >= 30.0:
            s = 40.0 + (p - 30.0) / 20.0 * 19.0
        else:
            s = max(0.0, p / 30.0 * 39.0)
        note = f"Signal: {pct}% (RSSI not available from adapter)"
        val = pct
        unit = "%"
    else:
        return {"score": None, "weight": DEFAULT_WEIGHTS["signal"], "label": "Wi-Fi Signal", "value": None, "unit": None, "note": "No signal data"}

    return {
        "score": round(_clamp(s, 0.0, 100.0), 1),
        "weight": DEFAULT_WEIGHTS["signal"],
        "label": "Wi-Fi Signal",
        "value": val,
        "unit": unit,
        "note": note
    }


# ---------------------------------------------------------------------------
# Signal Quality Classifier (Independent of Internet Experience)
# ---------------------------------------------------------------------------

def classify_signal_quality(rssi: int | None, pct: int | None) -> dict[str, Any]:
    """
    Evaluates physical Wi-Fi signal quality strictly from RF power or driver percentage.
    Does NOT infer internet speeds or dead zones.
    """
    if rssi is not None:
        if rssi >= -50:
            qual = "Excellent"
        elif rssi >= -60:
            qual = "Good"
        elif rssi >= -67:
            qual = "Moderate"
        elif rssi >= -75:
            qual = "Weak"
        else:
            qual = "Very Weak"
        disp = f"{rssi} dBm"
        is_weak = rssi <= -68
    elif pct is not None:
        if pct >= 80:
            qual = "Excellent"
        elif pct >= 65:
            qual = "Good"
        elif pct >= 50:
            qual = "Moderate"
        elif pct >= 30:
            qual = "Weak"
        else:
            qual = "Very Weak"
        disp = f"{pct}%"
        is_weak = pct < 40
    else:
        return {
            "quality": "Unavailable",
            "display": "N/A",
            "is_weak": False,
            "unit": None,
            "numeric_value": None
        }

    return {
        "quality": qual,
        "display": disp,
        "is_weak": is_weak,
        "unit": "dBm" if rssi is not None else "%",
        "numeric_value": rssi if rssi is not None else pct
    }


# ---------------------------------------------------------------------------
# Multi-Metric Network Experience Score (0–100)
# ---------------------------------------------------------------------------

def compute_health_score(
    download_mbps: float | None = None,
    upload_mbps: float | None = None,
    latency_ms: float | None = None,
    jitter_ms: float | None = None,
    packet_loss_pct: float | None = None,
    rssi_dbm: int | None = None,
    signal_pct: int | None = None,
    custom_weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """
    Computes Network Experience Score out of 100 using proportional weight redistribution.
    If a metric is unavailable, its weight is redistributed proportionally among available metrics.
    Never treats missing metrics as zero.
    """
    factors = [
        score_download(download_mbps),
        score_upload(upload_mbps),
        score_latency(latency_ms),
        score_packet_loss(packet_loss_pct),
        score_jitter(jitter_ms),
        score_signal(rssi_dbm, signal_pct),
    ]

    # Override weights if custom weights are passed
    if custom_weights:
        for f in factors:
            key_map = {
                "Download Speed": "download",
                "Upload Speed": "upload",
                "Ping Latency": "latency",
                "Packet Loss": "loss",
                "Jitter": "jitter",
                "Wi-Fi Signal": "signal",
            }
            w_key = key_map.get(f["label"])
            if w_key and w_key in custom_weights:
                f["weight"] = custom_weights[w_key]

    available = [f for f in factors if f["score"] is not None]
    unavailable = [f for f in factors if f["score"] is None]

    if not available:
        return {
            "score": None,
            "grade": "N/A",
            "grade_label": "Insufficient Data",
            "factors": factors,
            "available_factor_count": 0,
            "total_factor_count": len(factors),
            "available_metrics": [],
            "unavailable_metrics": [f["label"] for f in unavailable],
            "note": "No network measurements available to calculate experience score.",
        }

    total_available_weight = sum(f["weight"] for f in available)
    weighted_sum = sum(f["score"] * f["weight"] for f in available)
    score = round(weighted_sum / total_available_weight, 1)
    score = _clamp(score, 0.0, 100.0)

    # Experience grade mapping
    if score >= 90.0:
        grade, grade_label = "A", "Excellent"
    elif score >= 75.0:
        grade, grade_label = "B", "Good"
    elif score >= 60.0:
        grade, grade_label = "C", "Moderate"
    elif score >= 40.0:
        grade, grade_label = "D", "Poor"
    else:
        grade, grade_label = "F", "Critical"

    note = None
    if unavailable:
        missing = ", ".join(f["label"] for f in unavailable)
        avail = ", ".join(f["label"] for f in available)
        note = f"Score computed from {len(available)}/{len(factors)} available metrics ({avail}). Missing: {missing} (weights normalized proportionally)."

    return {
        "score": score,
        "grade": grade,
        "grade_label": grade_label,
        "factors": factors,
        "available_factor_count": len(available),
        "total_factor_count": len(factors),
        "available_metrics": [f["label"] for f in available],
        "unavailable_metrics": [f["label"] for f in unavailable],
        "note": note,
    }


# ---------------------------------------------------------------------------
# Area Classification & Dead-Zone Detection (Master Source of Truth)
# ---------------------------------------------------------------------------

def classify_area_status(
    download_mbps: float | None = None,
    upload_mbps: float | None = None,
    latency_ms: float | None = None,
    jitter_ms: float | None = None,
    packet_loss_pct: float | None = None,
    rssi_dbm: int | None = None,
    signal_pct: int | None = None,
    measurement_count: int = 1,
) -> dict[str, Any]:
    """
    Evaluates both (A) Wi-Fi Signal Quality and (B) Network Experience independently.
    Enforces the core engineering rules:
    1. Low RSSI alone must NOT trigger a confirmed dead zone.
    2. If speeds, latency, and packet loss are acceptable, classify as usable even when signal is weak.
    3. Strong signal + poor speed/latency is classified as 'Network Performance Issue', not coverage dead zone.
    4. Very weak signal + failing connectivity is classified as 'Potential Dead Zone'.
    5. Insufficient metrics = 'Insufficient Data', not a dead zone.
    """
    sig_info = classify_signal_quality(rssi_dbm, signal_pct)
    health = compute_health_score(
        download_mbps=download_mbps,
        upload_mbps=upload_mbps,
        latency_ms=latency_ms,
        jitter_ms=jitter_ms,
        packet_loss_pct=packet_loss_pct,
        rssi_dbm=rssi_dbm,
        signal_pct=signal_pct,
    )

    has_internet_tests = any(v is not None for v in [download_mbps, upload_mbps, latency_ms, packet_loss_pct, jitter_ms])
    exp_score = health.get("score")
    exp_grade = health.get("grade_label")

    is_weak_signal = sig_info["is_weak"]
    is_strong_signal = (rssi_dbm is not None and rssi_dbm >= -60) or (rssi_dbm is None and signal_pct is not None and signal_pct >= 65)

    is_potential_dead_zone = False
    is_signal_warning = False
    is_performance_issue = False
    is_insufficient_data = False

    # Scenario 1: Insufficient Data (No internet performance metrics)
    if not has_internet_tests:
        is_insufficient_data = True
        if is_weak_signal:
            status_text = "Insufficient Data — Weak Signal Warning"
            badge_type = "warning"
            is_signal_warning = True
            diagnosis = "Physical RF signal is weak. Speed and latency benchmarks have not been performed yet. Awaiting network tests."
        else:
            status_text = "Insufficient Data — Awaiting Tests"
            badge_type = "neutral"
            diagnosis = "Wi-Fi signal detected, but no throughput or latency benchmarks have been recorded yet."

    # Scenario 2: Internet Experience is Good or Excellent (Score >= 75)
    elif exp_score is not None and exp_score >= 75.0:
        if is_weak_signal:
            # Rule 2: Low RSSI alone must NOT trigger dead-zone if performance is good
            status_text = "Good — Weak Signal Warning"
            badge_type = "warning"
            is_signal_warning = True
            diagnosis = (
                f"Wi-Fi signal strength is weak ({sig_info['display']}), but measured internet performance is good "
                f"({exp_score:.1f}/100). Usable for standard and heavy tasks, but signal may be vulnerable to interference or movement."
            )
        else:
            status_text = "Excellent — High Performance" if exp_score >= 90.0 else "Good — Stable Network Experience"
            badge_type = "success"
            diagnosis = f"Both RF signal strength ({sig_info['display']}) and internet performance ({exp_score:.1f}/100) are optimal."

    # Scenario 3: Internet Experience is Moderate (Score 60–74)
    elif exp_score is not None and exp_score >= 60.0:
        if is_weak_signal:
            status_text = "Moderate — Weak Signal Notice"
            badge_type = "warning"
            is_signal_warning = True
            diagnosis = (
                f"Measured experience is moderate ({exp_score:.1f}/100) with weak Wi-Fi signal ({sig_info['display']}). "
                f"Connection is usable, but bandwidth-intensive tasks may experience occasional throttling."
            )
        else:
            status_text = "Moderate — Acceptable Connectivity"
            badge_type = "warning"
            diagnosis = f"RF signal is adequate ({sig_info['display']}), with moderate network throughput and response."

    # Scenario 4: Internet Experience is Poor or Critical (Score < 60)
    else:
        score_disp = f"{exp_score:.1f}/100" if exp_score is not None else "Low"
        if is_weak_signal:
            # Rule 4: Weak signal combined with poor/failing connectivity = Potential Dead Zone
            status_text = "Potential Dead Zone"
            badge_type = "danger"
            is_potential_dead_zone = True
            diagnosis = (
                f"CRITICAL COVERAGE DEFICIT: Very weak Wi-Fi signal ({sig_info['display']}) coupled with poor internet experience "
                f"({score_disp}). Indicates severe RF attenuation or excessive distance from access point."
            )
        else:
            # Rule 3: Signal is strong, but internet is bad = Network Performance Issue (NOT a coverage dead zone)
            status_text = "Network Performance Issue"
            badge_type = "danger"
            is_performance_issue = True
            diagnosis = (
                f"UPSTREAM BOTTLENECK: Wi-Fi signal is strong ({sig_info['display']}), but network performance is poor ({score_disp}). "
                f"This is NOT a Wi-Fi coverage dead zone. Issue is likely caused by channel contention, router saturation, or ISP throttling."
            )

    status_category = (
        "insufficient_data" if is_insufficient_data
        else ("potential_dead_zone" if is_potential_dead_zone
        else ("signal_warning" if is_signal_warning
        else ("performance_issue" if is_performance_issue
        else "normal")))
    )

    return {
        "experience_score": exp_score,
        "experience_grade": exp_grade or "N/A",
        "health_score": exp_score,
        "health_grade": health.get("grade", "N/A"),
        "signal_quality": sig_info["quality"],
        "signal_display": sig_info["display"],
        "status": status_text,
        "overall_status": status_text,
        "status_category": status_category,
        "status_badge_type": badge_type,
        "is_potential_dead_zone": is_potential_dead_zone,
        "is_signal_warning": is_signal_warning,
        "is_performance_issue": is_performance_issue,
        "is_insufficient_data": is_insufficient_data,
        "diagnosis": diagnosis,
        "diagnosis_summary": diagnosis,
        "factors": health.get("factors", []),
        "available_metrics": health.get("available_metrics", []),
        "unavailable_metrics": health.get("unavailable_metrics", []),
        "measurement_confidence": "Preliminary (Limited Data)" if measurement_count <= 1 else "Confirmed (Repeated Tests)",
    }
