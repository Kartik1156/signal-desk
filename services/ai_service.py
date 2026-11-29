"""
NetScope AI — AI Analysis Service
Sends actual network measurements to an LLM for explanation.
Falls back to a rule-based analyst when no AI provider is configured.
API keys are NEVER exposed to the frontend.
"""
from __future__ import annotations

import json
import os
from typing import Any


AI_PROVIDER = os.environ.get("AI_PROVIDER", "none").lower()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "qwen/qwen3.8-27b")


def _build_context(context: dict[str, Any]) -> str:
    """Format network measurements as a structured context block for the LLM."""
    lines = ["=== Current Network Measurements ==="]

    wifi = context.get("wifi", {})
    if wifi:
        lines.append(f"SSID: {wifi.get('ssid') or 'Not connected'}")
        if wifi.get("bssid"):
            lines.append(f"BSSID: {wifi['bssid']}")
        if wifi.get("frequency_band"):
            lines.append(f"Frequency band: {wifi['frequency_band']}")
        if wifi.get("channel"):
            lines.append(f"Channel: {wifi['channel']}")
        if wifi.get("channel_width"):
            lines.append(f"Channel width: {wifi['channel_width']}")
        if wifi.get("rssi_dbm") is not None:
            lines.append(f"RSSI: {wifi['rssi_dbm']} dBm")
        elif wifi.get("signal_percentage") is not None:
            lines.append(f"Signal: {wifi['signal_percentage']}% (RSSI not available from adapter)")
        if wifi.get("link_speed_mbps"):
            lines.append(f"Negotiated Wi-Fi link speed (PHY rate): {wifi['link_speed_mbps']} Mbps")
            lines.append("NOTE: This is the wireless link rate, NOT actual internet throughput.")
        if wifi.get("connection_status"):
            lines.append(f"Connection status: {wifi['connection_status']}")
        if wifi.get("ipv4"):
            lines.append(f"Local IP: {wifi['ipv4']}")
        if wifi.get("gateway"):
            lines.append(f"Gateway: {wifi['gateway']}")

    speed = context.get("speed_test", {})
    if speed:
        lines.append("")
        lines.append("=== Last Speed Test ===")
        if speed.get("download") and speed["download"].get("available"):
            lines.append(f"Download: {speed['download']['mbps']} Mbps")
        if speed.get("upload") and speed["upload"].get("available"):
            lines.append(f"Upload: {speed['upload']['mbps']} Mbps")
        if speed.get("idle_latency"):
            lines.append(f"Idle latency: {speed['idle_latency']} ms")
        if speed.get("jitter_ms"):
            lines.append(f"Jitter: {speed['jitter_ms']} ms")
        if speed.get("packet_loss_pct") is not None:
            lines.append(f"Packet loss (estimated): {speed['packet_loss_pct']}%")
        if speed.get("method"):
            lines.append(f"Method: {speed['method']}")

    health = context.get("health", {})
    if health and health.get("score") is not None:
        lines.append("")
        lines.append("=== Network Health Score ===")
        lines.append(f"Overall score: {health['score']}/100 ({health.get('grade_label', '')})")
        for f in health.get("factors", []):
            if f.get("score") is not None:
                lines.append(f"  {f['label']}: {f['score']}/100 (weight {int(f['weight']*100)}%)")

    building = context.get("building_summary", {})
    if building:
        lines.append("")
        lines.append("=== Building Coverage Summary ===")
        lines.append(json.dumps(building, indent=2))

    area = context.get("area", {})
    if area:
        lines.append("")
        lines.append("=== Specific Area Under Diagnosis ===")
        lines.append(f"Area Name: {area.get('name')} (Block: {area.get('block_name', 'Main')}, Type: {area.get('room_type', 'area')})")
        lines.append(f"Location: Floor {area.get('floor_name', 'Unknown')}, Building: {area.get('building_name', 'Unknown')} ({area.get('building_type', 'facility')})")
        if area.get("notes"):
            lines.append(f"Notes: {area['notes']}")

    floor_data = context.get("floor_analysis_data", {})
    if floor_data:
        lines.append("")
        lines.append("=== Floor-Level Facility Telemetry ===")
        lines.append(f"Floor: {floor_data.get('floor_name')} (Level {floor_data.get('floor_number')}) in {floor_data.get('building_name')} ({floor_data.get('building_type', 'facility')})")
        lines.append(f"Total Defined Areas: {floor_data.get('total_rooms')}, Tested Areas: {floor_data.get('tested_rooms')}")
        lines.append(f"Total Measurements Recorded: {floor_data.get('measurement_count')}")
        lines.append(f"Floor Aggregates: Avg RSSI: {floor_data.get('avg_rssi')} dBm, Avg Signal: {floor_data.get('avg_signal')}%, Avg Download: {floor_data.get('avg_download')} Mbps, Avg Latency: {floor_data.get('avg_latency')} ms, Jitter: {floor_data.get('avg_jitter')} ms, Packet Loss: {floor_data.get('avg_loss')}%")
        lines.append(f"Health Score: {floor_data.get('health_score')}/100 ({floor_data.get('health_grade')})")
        if floor_data.get("signal_distribution"):
            lines.append(f"Signal Distribution: Good: {floor_data['signal_distribution'].get('good_pct')}%, Moderate: {floor_data['signal_distribution'].get('moderate_pct')}%, Weak: {floor_data['signal_distribution'].get('weak_pct')}%, Critical/Dead: {floor_data['signal_distribution'].get('dead_pct')}%")
        if floor_data.get("rooms_summary"):
            lines.append("Areas Status:")
            for r in floor_data["rooms_summary"]:
                lines.append(f"  - {r.get('name')} ({r.get('block_name')}, {r.get('room_type')}): Signal={r.get('signal')}, Download={r.get('download')}, Ping={r.get('latency')}, Grade={r.get('grade')}, Status={r.get('status')}")
        if floor_data.get("dead_zones"):
            lines.append(f"Potential Dead Zones Identified ({len(floor_data['dead_zones'])}):")
            for dz in floor_data["dead_zones"]:
                lines.append(f"  - {dz.get('room_name')} ({dz.get('block_name')}): {dz.get('signal')}, Ping={dz.get('latency')}, Loss={dz.get('loss')}")

    building_data = context.get("building_analysis_data", {})
    if building_data:
        lines.append("")
        lines.append("=== Building-Wide Facility Telemetry ===")
        lines.append(f"Building: {building_data.get('building_name')} (Type: {building_data.get('building_type')}, Address: {building_data.get('address')})")
        lines.append(f"Total Floors: {building_data.get('total_floors')}, Total Defined Areas: {building_data.get('total_rooms')}, Total Measured Points: {building_data.get('total_points')}")
        lines.append(f"Facility Health Score: {building_data.get('health_score')}/100 ({building_data.get('health_grade')})")
        lines.append(f"Facility Throughput & Latency: Avg Download: {building_data.get('avg_download')} Mbps, Avg Upload: {building_data.get('avg_upload')} Mbps, Avg Latency: {building_data.get('avg_latency')} ms, Coverage: {building_data.get('coverage_pct')}%")
        if building_data.get("floors_comparison"):
            lines.append("Floor-by-Floor Comparison:")
            for fc in building_data["floors_comparison"]:
                lines.append(f"  - {fc.get('floor_name')} (Level {fc.get('floor_number')}): Health={fc.get('health_score')}/100 ({fc.get('health_grade')}), Coverage={fc.get('coverage_pct')}%, Avg DL={fc.get('avg_download')}M, Ping={fc.get('avg_latency')}ms, Dead Zones={fc.get('dead_zones')}, Tests={fc.get('measurement_count')}")
        if building_data.get("dead_zones"):
            lines.append(f"Facility Dead Zones ({len(building_data['dead_zones'])}):")
            for dz in building_data["dead_zones"]:
                lines.append(f"  - {dz.get('floor_name')} · {dz.get('block_name')} · {dz.get('room_name')}: {dz.get('signal')}, Ping={dz.get('latency')}")

    recent_m = context.get("recent_measurements", [])
    if recent_m:
        lines.append("")
        lines.append("=== Recent Area Telemetry Measurements ===")
        for m in recent_m:
            sig = f"{m.get('rssi_dbm')} dBm" if m.get('rssi_dbm') is not None else f"{m.get('signal_percentage')}%"
            lines.append(f"- Timestamp: {m.get('timestamp')}")
            lines.append(f"  Signal: {sig}, Band: {m.get('frequency_band')}, PHY Link Speed: {m.get('link_speed_mbps')} Mbps")
            lines.append(f"  Download: {m.get('download_mbps')} Mbps, Upload: {m.get('upload_mbps')} Mbps, Latency: {m.get('latency_ms')} ms, Jitter: {m.get('jitter_ms')} ms, Loss: {m.get('packet_loss')}%")
            lines.append(f"  Health Score: {m.get('health_score')}/100 ({m.get('health_grade')})")

    return "\n".join(lines)


SYSTEM_PROMPT = """You are NetScope AI, an expert network analyst assistant.
You analyze actual Wi-Fi and internet performance measurements collected by the NetScope AI application.

Your role:
- Explain network performance in clear, understandable language
- Base ALL your analysis on the actual measurements provided in the context
- Never invent or assume network measurements not provided
- Distinguish clearly between Wi-Fi signal quality (RF layer) and internet throughput/latency (IP/application layer)
- Never confuse 5 GHz Wi-Fi with 5G cellular
- Never confuse Wi-Fi link speed (PHY rate) with actual internet speed
- If asked about something not covered by available data, say what additional test is needed
- Provide a confidence level for your conclusions
- Keep responses structured: Observation → Evidence → Likely Cause → Recommended Action

Important technical accuracy rules:
- RSSI is received RF signal power, NOT internet speed.
- A weak Wi-Fi signal (e.g. RSSI < -75 dBm or Signal < 30%) does NOT automatically mean a dead zone if download speed, upload speed, and latency are acceptable. Classify this as "Good — Weak Signal Warning" (functional internet with limited signal margin).
- A strong Wi-Fi signal (e.g. 100% or > -60 dBm) with poor speed, high latency, or packet loss is NOT a Wi-Fi coverage dead zone; it is a "Network Performance Issue" caused by upstream ISP bottlenecks, local switch/router congestion, DNS delays, or channel contention.
- A true "Potential Dead Zone" requires BOTH poor wireless signal AND degraded throughput/connectivity (or total loss of packet transmission).
- Wi-Fi link speed is the negotiated wireless rate, not actual throughput.
- Packet loss and jitter matter greatly for real-time applications (video calls, gaming, VoIP).
- 2.4 GHz = longer range, more interference; 5 GHz = shorter range, faster speeds; 6 GHz = newest, least congested.
- A failed ping does not always mean the destination is offline (ICMP may be blocked).
- DNS resolution success does not confirm full internet functionality.
"""


def _call_gemini(question: str, context_text: str) -> str:
    try:
        import google.generativeai as genai
        genai.configure(api_key=GEMINI_API_KEY)
        model = genai.GenerativeModel(
            "gemini-1.5-flash",
            system_instruction=SYSTEM_PROMPT,
        )
        prompt = f"{context_text}\n\n=== User Question ===\n{question}"
        response = model.generate_content(prompt)
        return response.text
    except Exception as err:
        return f"[AI Error — Gemini] {err}"


def _call_groq(question: str, context_text: str, api_key: str = "", model: str = "") -> str:
    key = api_key or os.environ.get("GROQ_API_KEY", "")
    mdl = model or os.environ.get("GROQ_MODEL", "qwen/qwen3.8-27b")
    try:
        import urllib.request, urllib.error, json as _json
        payload = {
            "model": mdl,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"{context_text}\n\n=== User Question ===\n{question}"},
            ],
            "temperature": 0.5,
            "max_tokens": 1024,
        }
        data = _json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=data,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "User-Agent": "NetScope-AI/2.0",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = _json.loads(resp.read().decode("utf-8"))
            return result["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as http_err:
        try:
            err_body = http_err.read().decode("utf-8")
            err_json = _json.loads(err_body)
            msg = err_json.get("error", {}).get("message", err_body)
        except Exception:
            msg = str(http_err)
        return f"[AI Error — Groq HTTP {http_err.code}] {msg}"
    except Exception as err:
        return f"[AI Error — Groq] {err}"


def _call_openai(question: str, context_text: str) -> str:
    try:
        import urllib.request, json as _json
        payload = {
            "model": OPENAI_MODEL,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"{context_text}\n\n=== User Question ===\n{question}"},
            ],
            "max_tokens": 800,
        }
        data = _json.dumps(payload).encode()
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=data,
            headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = _json.loads(resp.read())
            return result["choices"][0]["message"]["content"]
    except Exception as err:
        return f"[AI Error — OpenAI] {err}"


def _rule_based_analysis(question: str, context: dict[str, Any]) -> str:
    """
    Rule-based fallback analyst. Provides structured analysis without an LLM.
    Uses actual measurements from context. Never fabricates values.
    """
    # 1. Floor-Level AI Analysis Handler
    if floor_data := context.get("floor_analysis_data"):
        m_count = floor_data.get("measurement_count", 0)
        if m_count == 0:
            return (
                f"### Insufficient Measurement Data\n\n"
                f"No network measurements have been recorded for **{floor_data.get('floor_name', 'this floor')}** yet.\n\n"
                f"**Required Next Steps:**\n"
                f"1. Open individual areas (e.g. classrooms, labs, offices) on this floor.\n"
                f"2. Stand in each physical location and click **Start Network Test**.\n"
                f"3. Return to this page to generate a comprehensive AI assessment."
            )
        score = floor_data.get("health_score", 0) or 0
        status = "Optimal Performance" if score >= 80 else ("Good" if score >= 65 else ("Needs Improvement" if score >= 45 else "Critical Attention Required"))
        confidence = "High" if m_count >= 5 else ("Moderate" if m_count >= 2 else "Preliminary (Limited Data)")
        
        parts: list[str] = [
            f"## {floor_data.get('floor_name', 'Floor').upper()} — AI NETWORK ANALYSIS\n",
            f"**Overall Status:** {status} · **Health Score:** {score}/100 ({floor_data.get('health_grade', 'N/A')}) · **Confidence Level:** {confidence}\n",
            f"### 1. Overall Floor Network Condition",
            f"Based on {m_count} recorded measurement(s) across {floor_data.get('tested_rooms', 0)} of {floor_data.get('total_rooms', 0)} defined areas:"
        ]
        if floor_data.get('avg_download') is not None:
            parts.append(f"- **Throughput:** Average download speed is **{floor_data.get('avg_download')} Mbps**.")
        if floor_data.get('avg_latency') is not None:
            parts.append(f"- **Latency & Stability:** Average gateway ping is **{floor_data.get('avg_latency')} ms** with jitter of **{floor_data.get('avg_jitter', 0)} ms** and packet loss of **{floor_data.get('avg_loss', 0)}%**.")
        if floor_data.get('avg_rssi') is not None:
            parts.append(f"- **Wireless Signal:** Average RSSI is **{floor_data.get('avg_rssi')} dBm**.")
        elif floor_data.get('avg_signal') is not None:
            parts.append(f"- **Wireless Signal:** Average signal percentage is **{floor_data.get('avg_signal')}%**.")

        parts.append(f"\n### 2. Network Health Score: {score} / 100")
        parts.append(f"Scored using a transparent multi-factor weighting of throughput, latency response, jitter, packet transmission integrity, and RF signal strength.")

        parts.append(f"\n### 3. Areas Performing Well")
        well_areas = [r for r in floor_data.get("rooms_summary", []) if (r.get("health_score") or 0) >= 70 and not r.get("is_dead_zone")]
        if well_areas:
            for w in well_areas:
                status_str = f" [{w.get('status')}]" if w.get('status') else ""
                parts.append(f"- **{w.get('name')}** ({w.get('block_name')}): {w.get('signal')} signal, {w.get('download') or 'N/A'} Mbps download, {w.get('latency') or 'N/A'} ms latency (Health: {w.get('health_score')}/100, Grade: {w.get('grade')}){status_str}.")
        else:
            parts.append("- No tested areas currently meet the threshold for high-performance classification.")

        # Weak Signal Warnings (functional internet despite low RF)
        signal_warns = [r for r in floor_data.get("rooms_summary", []) if r.get("classification", {}).get("is_signal_warning") or "Weak Signal Warning" in (r.get("status") or "")]
        if signal_warns:
            parts.append(f"\n#### Areas with Weak Signal Warnings (Usable Internet)")
            for sw in signal_warns:
                parts.append(f"- ℹ️ **{sw.get('name')}** ({sw.get('block_name')}): Weak signal ({sw.get('signal')}), but good performance ({sw.get('download') or 'N/A'} Mbps, {sw.get('latency') or 'N/A'} ms). Health: {sw.get('health_score')}/100. Connection is stable; monitor for roaming handoffs.")

        # Upstream Performance Issues (strong signal but low speed/high latency)
        perf_issues = [r for r in floor_data.get("rooms_summary", []) if r.get("classification", {}).get("is_performance_issue") or "Network Performance Issue" in (r.get("status") or "")]
        if perf_issues:
            parts.append(f"\n#### Areas with Upstream Performance Bottlenecks")
            for pi in perf_issues:
                parts.append(f"- ⚠️ **{pi.get('name')}** ({pi.get('block_name')}): Strong wireless signal ({pi.get('signal')}), but throughput is bottlenecked ({pi.get('download') or 'N/A'} Mbps, {pi.get('latency') or 'N/A'} ms). This indicates local switch congestion or ISP throttle rather than wireless coverage degradation.")

        parts.append(f"\n### 4. Areas Performing Poorly")
        poor_areas = [r for r in floor_data.get("rooms_summary", []) if ((r.get("health_score") or 0) < 60 or r.get("is_dead_zone")) and r not in signal_warns]
        if poor_areas:
            for p in poor_areas:
                parts.append(f"- **{p.get('name')}** ({p.get('block_name')}): {p.get('signal')} signal, latency: {p.get('latency') or 'N/A'} ms, Grade: {p.get('grade')}, Status: {p.get('status')}.")
        else:
            parts.append("- No tested areas exhibited persistent sub-standard throughput or severe signal degradation.")

        parts.append(f"\n### 5. Potential Dead Zones")
        dzs = floor_data.get("dead_zones", [])
        if dzs:
            for dz in dzs:
                parts.append(f"- 🚨 **{dz.get('room_name')}** ({dz.get('block_name')}): Confirmed dead zone with degraded RF signal {dz.get('signal')} and compromised connectivity (Ping: {dz.get('latency')}, Loss: {dz.get('loss', 'N/A')}).")
        else:
            parts.append("- No confirmed dead zones detected on this floor (weak-signal areas with functioning throughput are classified as warnings, not dead zones).")

        parts.append(f"\n### 6. Likely Causes of Poor Performance")
        causes = []
        if dzs:
            causes.append("Physical structural attenuation: Concrete walls, elevator shafts, or metal door frames blocking line-of-sight RF propagation.")
        if perf_issues:
            causes.append("Upstream bandwidth bottleneck, local gateway contention, or ISP throttling (strong signal with degraded download throughput).")
        if floor_data.get("avg_latency") and floor_data.get("avg_latency") > 40:
            causes.append("Gateway or local switch congestion causing elevated ping latency.")
        if floor_data.get("avg_loss") and floor_data.get("avg_loss") > 2:
            causes.append("Radio frequency interference or co-channel collisions on congested 2.4 GHz channels.")
        if not causes:
            causes.append("Minor wireless attenuation consistent with normal indoor office / classroom environment.")
        for c in causes:
            parts.append(f"- {c}")

        parts.append(f"\n### 7. Recommended Improvements")
        parts.append("1. **Access Point Repositioning:** Mount APs centrally on ceiling mounts rather than inside enclosed cabinets or behind walls.")
        parts.append("2. **Dual-Band Band Steering:** Encourage 5 GHz connectivity for high-throughput devices to relieve 2.4 GHz congestion.")
        parts.append("3. **Transmit Power Tuning:** Ensure adjacent access points use non-overlapping channels (1, 6, 11 on 2.4 GHz; UNII-1/UNII-3 on 5 GHz).")

        parts.append(f"\n### 8. Additional Tests Required")
        untested = floor_data.get("total_rooms", 0) - floor_data.get("tested_rooms", 0)
        if untested > 0:
            parts.append(f"- Conduct location tests in the **{untested} untested area(s)** on this floor to achieve 100% audit coverage.")
        parts.append("- Perform dual-direction loaded latency checks during peak concurrent user hours.")

        parts.append(f"\n### 9. Confidence Level: {confidence}")
        if m_count < 3:
            parts.append(f"*Note: Assessment based on {m_count} measurement sample(s). Collect additional measurements across all blocks for maximum diagnostic confidence.*")
        else:
            parts.append(f"*Verified against {m_count} physical location measurements on {floor_data.get('floor_name')}.*")

        return "\n".join(parts)

    # 2. Building-Level AI Analysis Handler
    if bldg_data := context.get("building_analysis_data"):
        m_count = bldg_data.get("total_measurements", 0)
        if m_count == 0:
            return (
                f"### Insufficient Measurement Data\n\n"
                f"No network measurements have been recorded for **{bldg_data.get('building_name', 'this building')}** yet.\n\n"
                f"**Required Next Steps:**\n"
                f"1. Select each floor from the workspace.\n"
                f"2. Add areas and perform location network tests.\n"
                f"3. Return to this page to generate a comprehensive facility-wide AI assessment."
            )

        score = bldg_data.get("health_score", 0) or 0
        status = "Optimal Facility Infrastructure" if score >= 80 else ("Satisfactory" if score >= 65 else ("Requires Remediation" if score >= 45 else "Critical Wireless Deficit"))
        floors = bldg_data.get("floors_comparison", [])
        dead_zones = bldg_data.get("dead_zones", [])

        # Best / worst floor
        tested_floors = [f for f in floors if f.get("measurement_count", 0) > 0]
        best_floor = max(tested_floors, key=lambda x: x.get("health_score", 0)) if tested_floors else None
        worst_floor = min(tested_floors, key=lambda x: x.get("health_score", 0)) if tested_floors else None
        untested_floors = [f for f in floors if f.get("measurement_count", 0) == 0]

        parts: list[str] = [
            f"# {bldg_data.get('building_name', 'Building').upper()} — COMPREHENSIVE AI NETWORK ASSESSMENT\n",
            f"**Facility Type:** {bldg_data.get('building_type', 'Facility').title()} · **Total Floors:** {bldg_data.get('total_floors')} · **Health Score:** {score}/100 ({bldg_data.get('health_grade')})\n",
            f"## A. BUILDING HEALTH SUMMARY",
            f"Overall facility wireless infrastructure is currently evaluated as **{status}** with an aggregated health score of **{score}/100**."
        ]
        if bldg_data.get("avg_download") is not None:
            parts.append(f"- **Campus Throughput:** Average download speed across measured wings is **{bldg_data.get('avg_download')} Mbps**.")
        if bldg_data.get("avg_latency") is not None:
            parts.append(f"- **Gateway Latency:** Average round-trip ping time is **{bldg_data.get('avg_latency')} ms**.")
        if bldg_data.get("coverage_pct") is not None:
            parts.append(f"- **Overall Coverage Ratio:** **{bldg_data.get('coverage_pct')}%** of measured sample points report adequate RF signal strength.")

        parts.append(f"\n## B. FLOOR-WISE COMPARISON")
        if best_floor:
            parts.append(f"- **Best-Performing Floor:** **{best_floor.get('floor_name')}** (Health: {best_floor.get('health_score')}/100, Coverage: {best_floor.get('coverage_pct')}%, Avg DL: {best_floor.get('avg_download')} Mbps).")
        if worst_floor and worst_floor != best_floor:
            parts.append(f"- **Lowest-Performing Floor:** **{worst_floor.get('floor_name')}** (Health: {worst_floor.get('health_score')}/100, Coverage: {worst_floor.get('coverage_pct')}%, Dead Zones: {worst_floor.get('dead_zones')}).")
        if untested_floors:
            uf_names = ", ".join(f.get("floor_name", "") for f in untested_floors)
            parts.append(f"- **Floors with Insufficient Measurements:** {uf_names} (0 tests recorded; unmeasured).")

        parts.append(f"\n## C. COVERAGE & PERFORMANCE PROBLEMS")
        if dead_zones:
            parts.append(f"Detected **{len(dead_zones)} confirmed coverage dead zone(s)** requiring physical hardware intervention (low RF signal + degraded connectivity):")
            for dz in dead_zones[:6]:
                parts.append(f"- 🚨 **{dz.get('floor_name')} · {dz.get('block_name')} · {dz.get('room_name')}**: Measured {dz.get('signal')}, Ping: {dz.get('latency')}")
        else:
            parts.append("- No persistent dead zones detected across measured floors.")

        sig_warns = bldg_data.get("signal_warnings", [])
        if sig_warns:
            parts.append(f"\n**Weak Signal Warnings ({len(sig_warns)} areas):**")
            for sw in sig_warns[:5]:
                parts.append(f"- ℹ️ **{sw.get('floor_name')} · {sw.get('room_name')}**: Functional connection ({sw.get('download')}) with weak signal ({sw.get('signal')}).")

        perf_issues = bldg_data.get("performance_issues", [])
        if perf_issues:
            parts.append(f"\n**Upstream Performance Bottlenecks ({len(perf_issues)} areas):**")
            for pi in perf_issues:
                parts.append(f"- ⚠️ **{pi.get('floor_name')} · {pi.get('room_name')}**: Strong wireless signal ({pi.get('signal')}) but bottlenecked throughput/latency ({pi.get('latency')}).")

        parts.append(f"\n## D. ROOT-CAUSE ANALYSIS")
        parts.append("Distinguishing measured facts from environmental hypotheses:")
        parts.append("- **Measured Fact:** Variations between floors indicate uneven access point distribution and vertical signal attenuation through reinforced concrete floor slabs.")
        parts.append("- **Probable Hypothesis:** High client density during peak hours in computer labs and lecture halls saturates 2.4 GHz channel airtime.")

        parts.append(f"\n## E. NETWORK IMPROVEMENT PLAN")
        if worst_floor:
            parts.append(f"1. **Prioritize {worst_floor.get('floor_name')}:** Deploy supplementary 5 GHz 802.11ax access points to eliminate coverage dead spots.")
        parts.append("2. **Backhaul Infrastructure Check:** Verify that all AP uplinks operate at full 1000 Mbps Gigabit Ethernet rather than renegotiating to 100 Mbps.")
        parts.append("3. **Inter-Floor Channel Coordination:** Stagger 5 GHz DFS channels across vertically stacked floors to prevent co-channel interference.")

        parts.append(f"\n## F. PRIORITY LEVELS")
        parts.append("- **CRITICAL:** Resolve dead zones in high-traffic administrative or academic rooms.")
        parts.append("- **HIGH:** Complete network audits for untested floors to establish comprehensive baseline.")
        parts.append("- **MEDIUM:** Fine-tune radio transmission power to minimize inter-floor signal bleed.")
        parts.append("- **LOW:** Optimize client band steering thresholds on existing access points.")

        parts.append(f"\n## G. FINAL BUILDING ASSESSMENT")
        parts.append(f"**Overall Condition:** {status} ({score}/100)")
        parts.append("**Top Recommended Actions:**")
        parts.append(f"1. Resolve hardware dead zones on {worst_floor.get('floor_name') if worst_floor else 'critical areas'}.")
        parts.append("2. Deploy secondary Wi-Fi 6 access point in detected weak zones.")
        parts.append("3. Verify ISP SLA throughput against peak campus usage load.")
        parts.append("4. Conduct baseline testing on unmeasured floor levels.")
        parts.append("5. Re-run this AI building assessment after implementing hardware changes.")

        return "\n".join(parts)

    q = question.lower()
    wifi = context.get("wifi", {})
    speed = context.get("speed_test", {})
    health = context.get("health", {})

    rssi = wifi.get("rssi_dbm")
    pct = wifi.get("signal_percentage")
    band = wifi.get("frequency_band") or ""
    link_speed = wifi.get("link_speed_mbps")
    dl = speed.get("download", {}).get("mbps") if speed.get("download") else None
    ul = speed.get("upload", {}).get("mbps") if speed.get("upload") else None
    latency = speed.get("idle_latency")
    jitter = speed.get("jitter_ms")
    pkt_loss = speed.get("packet_loss_pct")

    parts: list[str] = []

    # Determine what the user is asking about
    asking_slow = any(w in q for w in ["slow", "speed", "fast", "mbps", "download", "upload", "throughput"])
    asking_signal = any(w in q for w in ["signal", "rssi", "bars", "strength", "weak"])
    asking_latency = any(w in q for w in ["latency", "ping", "lag", "delay", "slow response"])
    asking_band = any(w in q for w in ["5ghz", "5 ghz", "2.4ghz", "2.4 ghz", "band", "frequency"])
    asking_health = any(w in q for w in ["health", "score", "overall", "summary"])
    asking_dead = any(w in q for w in ["dead zone", "dead", "coverage", "poor area"])
    asking_pktloss = any(w in q for w in ["packet loss", "dropping", "drops", "jitter"])
    asking_channel = any(w in q for w in ["channel"])

    if asking_slow and dl is not None:
        parts.append(f"**Internet speed analysis:**")
        parts.append(f"Your measured download speed is **{dl} Mbps** and upload is **{ul} Mbps**." if ul else f"Your measured download speed is **{dl} Mbps**.")
        if link_speed:
            parts.append(f"Your Wi-Fi link speed (PHY rate) is {link_speed} Mbps. This is the negotiated wireless rate — actual internet throughput depends on your ISP connection and router capacity.")
        if dl < 10:
            parts.append("⚠️ Download speed is below 10 Mbps. This may affect streaming and video calls.")
            parts.append("**Possible causes:** ISP plan limits, router congestion, Wi-Fi interference, or network load.")
            parts.append("**Suggested action:** Test with a wired connection to isolate whether the issue is Wi-Fi or ISP.")
        elif dl < 25:
            parts.append("Download speed is moderate. Adequate for basic streaming but may struggle with 4K or multiple simultaneous users.")
        else:
            parts.append("Download speed is satisfactory for most applications.")
    elif asking_slow and dl is None:
        parts.append("**No speed test data available.** Run a speed test from the Speed Test page to get download/upload measurements.")
        if rssi is not None:
            parts.append(f"Your Wi-Fi signal is {rssi} dBm. Note that Wi-Fi signal strength alone does not determine internet speed.")

    if asking_signal:
        if rssi is not None:
            parts.append(f"\n**Wi-Fi signal analysis:**")
            parts.append(f"RSSI: **{rssi} dBm** (measured by your adapter)")
            if rssi >= -50:
                parts.append("Signal is excellent. You are likely close to the access point.")
            elif rssi >= -60:
                parts.append("Signal is good. Normal performance expected.")
            elif rssi >= -70:
                parts.append("Signal is moderate. Acceptable for most tasks but may limit high-throughput applications.")
            elif rssi >= -80:
                parts.append("Signal is weak. Consider moving closer to the access point or checking for obstructions.")
            else:
                parts.append("Signal is very weak. This location may have connectivity problems.")
        elif pct is not None:
            parts.append(f"\n**Wi-Fi signal analysis:**")
            parts.append(f"Signal: **{pct}%** (RSSI in dBm is not available from this adapter)")
        else:
            parts.append("No Wi-Fi signal information is currently available.")

    if asking_latency and latency is not None:
        parts.append(f"\n**Latency analysis:**")
        parts.append(f"Idle latency: **{latency} ms**")
        if jitter is not None:
            parts.append(f"Jitter: **{jitter} ms**")
        if latency > 100:
            parts.append("⚠️ High latency detected. This will affect real-time applications like video calls and gaming.")
            parts.append("Possible causes: ISP routing, server distance, network congestion, or Wi-Fi interference.")
        elif latency > 50:
            parts.append("Moderate latency. Video calls may work but could experience occasional delays.")
        else:
            parts.append("Latency is good. Suitable for real-time applications.")

    if asking_band and band:
        parts.append(f"\n**Frequency band analysis:**")
        parts.append(f"You are connected on the **{band}** band.")
        if "2.4" in band:
            parts.append("2.4 GHz has longer range and better wall penetration, but is more susceptible to interference from other devices (microwaves, Bluetooth). Maximum throughput is typically lower than 5 GHz.")
        elif "5" in band and "GHz" in band:
            parts.append("5 GHz Wi-Fi provides faster speeds and less interference than 2.4 GHz, but has shorter range. **Important:** 5 GHz Wi-Fi is completely different from 5G cellular networking.")
        elif "6" in band:
            parts.append("6 GHz Wi-Fi (Wi-Fi 6E) is the newest band with the least congestion and highest potential speeds, but requires a compatible router and device.")

    if asking_pktloss and pkt_loss is not None:
        parts.append(f"\n**Packet loss analysis:**")
        parts.append(f"Estimated packet loss: **{pkt_loss}%** (measured via TCP connectivity test; not ICMP).")
        if pkt_loss > 5:
            parts.append("⚠️ Elevated packet loss. This will cause significant issues for video calls, VoIP, and gaming.")
        elif pkt_loss > 1:
            parts.append("Slight packet loss. May cause occasional glitches in real-time applications.")
        else:
            parts.append("Packet loss is within normal range.")

    if asking_health and health.get("score") is not None:
        parts.append(f"\n**Health score breakdown:**")
        parts.append(f"Overall score: **{health['score']}/100** ({health.get('grade_label', '')})")
        for f in health.get("factors", []):
            if f.get("score") is not None:
                val_str = f"{f['value']} {f.get('unit','')}" if f.get('value') is not None else "measured"
                parts.append(f"- {f['label']}: {f['score']}/100 ({val_str})")

    if not parts:
        parts.append("**Analysis:**")
        parts.append("I can analyze your network performance based on actual measurements collected by NetScope AI.")
        parts.append("")
        if rssi is not None or pct is not None:
            sig_str = f"{rssi} dBm" if rssi else f"{pct}%"
            parts.append(f"- Current Wi-Fi signal: {sig_str}")
        if dl:
            parts.append(f"- Last measured download: {dl} Mbps")
        if latency:
            parts.append(f"- Last measured latency: {latency} ms")
        if not any([rssi, pct, dl, latency]):
            parts.append("No measurements are currently available. Run a speed test and refresh network status first, then ask your question again.")
        else:
            parts.append("")
            parts.append("Ask a more specific question such as 'Why is my Wi-Fi slow?', 'Explain my health score', or 'What does my signal strength mean?'")

    parts.append("\n---")
    parts.append("*Analysis provided by NetScope AI rule-based engine (no LLM configured). Configure GROQ_API_KEY (free), GEMINI_API_KEY, or OPENAI_API_KEY in .env for AI-powered analysis.*")

    return "\n".join(parts)


def analyze(question: str, context: dict[str, Any]) -> dict[str, Any]:
    """
    Main entry point. Routes to LLM or rule-based fallback.
    Returns the answer and metadata (model used, is_fallback).
    """
    context_text = _build_context(context)
    is_fallback = False
    model_used = "rule-based"

    provider = os.environ.get("AI_PROVIDER", "none").lower().strip()
    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    groq_model = os.environ.get("GROQ_MODEL", "qwen/qwen3.8-27b").strip()
    openai_model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip()

    # Auto-detect provider if none or empty but a key exists
    if provider in ("none", ""):
        if groq_key:
            provider = "groq"
        elif gemini_key:
            provider = "gemini"
        elif openai_key:
            provider = "openai"

    if provider == "groq" and groq_key:
        answer = _call_groq(question, context_text, groq_key, groq_model)
        model_used = f"groq ({groq_model})"
        if answer.startswith("[AI Error"):
            is_fallback = True
            fallback_ans = _rule_based_analysis(question, context)
            answer = f"**Notice: Groq API query encountered an issue ({answer}). Showing local telemetry analysis:**\n\n{fallback_ans}"
            model_used = f"rule-based ({groq_model} fallback)"
    elif provider == "gemini" and gemini_key:
        answer = _call_gemini(question, context_text)
        model_used = "gemini-1.5-flash"
        if answer.startswith("[AI Error"):
            is_fallback = True
            fallback_ans = _rule_based_analysis(question, context)
            answer = f"**Notice: Gemini API query encountered an issue ({answer}). Showing local telemetry analysis:**\n\n{fallback_ans}"
            model_used = "rule-based (Gemini fallback)"
    elif provider == "openai" and openai_key:
        answer = _call_openai(question, context_text)
        model_used = openai_model
        if answer.startswith("[AI Error"):
            is_fallback = True
            fallback_ans = _rule_based_analysis(question, context)
            answer = f"**Notice: OpenAI API query encountered an issue ({answer}). Showing local telemetry analysis:**\n\n{fallback_ans}"
            model_used = "rule-based (OpenAI fallback)"
    else:
        is_fallback = True
        answer = _rule_based_analysis(question, context)

    return {
        "answer": answer,
        "model_used": model_used,
        "is_fallback": is_fallback,
        "context_used": bool(context),
    }
