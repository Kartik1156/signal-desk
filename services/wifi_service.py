"""
NetScope AI — Wi-Fi Service
Reads actual Wi-Fi adapter data from the Windows WLAN subsystem.
Never fabricates values; explicitly marks unavailable metrics.
"""
from __future__ import annotations

import csv
import json
import platform
import re
import subprocess
import time
from typing import Any


def _run(command: list[str], timeout: float = 8) -> tuple[str, str, int]:
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout,
            check=False, encoding="utf-8", errors="replace", shell=False,
        )
        return result.stdout, result.stderr, result.returncode
    except (OSError, subprocess.SubprocessError) as err:
        return "", str(err), -1


def parse_wifi_interface() -> dict[str, Any]:
    """
    Returns the current Wi-Fi state from OS APIs.
    Fields that the adapter or OS does not expose are set to None.
    'availability_message' explains why a field is missing.
    """
    result: dict[str, Any] = {
        "ssid": None,
        "bssid": None,
        "interface": None,
        "signal_percentage": None,
        "rssi_dbm": None,
        "frequency_band": None,
        "channel": None,
        "channel_width": None,
        "link_speed_mbps": None,
        "receive_rate_mbps": None,
        "transmit_rate_mbps": None,
        "connection_status": "Unavailable",
        "gateway": None,
        "ipv4": None,
        "ipv6": None,
        "dns_servers": [],
        "mac_address": None,
        "interface_type": None,
        "rssi_available": False,
        "source": f"{platform.system()} network information",
        "availability_message": None,
        "platform": platform.system(),
    }

    if platform.system() != "Windows":
        result["availability_message"] = (
            f"Detailed WLAN info is only available on Windows. "
            f"Running on {platform.system()}."
        )
        _populate_non_windows(result)
        return result

    # --- netsh wlan show interfaces ---
    wlan_out, _, wlan_code = _run(["netsh", "wlan", "show", "interfaces"])
    location_restricted = (
        "location" in wlan_out.lower()
        or "elevation" in wlan_out.lower()
        or wlan_code != 0
    )
    parsed: dict[str, str] = {}
    for line in wlan_out.splitlines():
        if ":" not in line:
            continue
        label, _, value = line.partition(":")
        parsed[label.strip().lower()] = value.strip()

    result["interface"] = parsed.get("name")
    result["ssid"] = parsed.get("ssid")
    result["bssid"] = parsed.get("bssid")
    state_raw = parsed.get("state", "").lower()
    result["connection_status"] = "Connected" if state_raw == "connected" else (
        state_raw.capitalize() if state_raw else "Unavailable"
    )

    # Signal percentage
    sig_match = re.search(r"(\d+)\s*%", parsed.get("signal", ""))
    result["signal_percentage"] = int(sig_match.group(1)) if sig_match else None

    # Channel
    ch = parsed.get("channel", "")
    ch_match = re.search(r"(\d+)", ch)
    result["channel"] = int(ch_match.group(1)) if ch_match else None

    # Radio type → frequency band
    radio = parsed.get("radio type", "") or parsed.get("radio_type", "")
    if radio:
        result["interface_type"] = radio
        if "802.11a" in radio or "802.11n" in radio or "802.11ac" in radio or "802.11ax" in radio:
            # Channel number helps disambiguate
            ch_num = result["channel"]
            if ch_num and ch_num > 14:
                result["frequency_band"] = "5 GHz"
            elif ch_num and ch_num <= 14 and "802.11ax" in radio:
                result["frequency_band"] = "2.4 GHz or 5 GHz or 6 GHz"
            else:
                result["frequency_band"] = "5 GHz (likely)" if "802.11ac" in radio else "2.4 GHz or 5 GHz"
        elif "802.11b" in radio or "802.11g" in radio:
            result["frequency_band"] = "2.4 GHz"

    # Link/receive/transmit rates
    rx_match = re.search(r"(\d+(?:\.\d+)?)", parsed.get("receive rate (mbps)", "") or parsed.get("receive rate", ""))
    tx_match = re.search(r"(\d+(?:\.\d+)?)", parsed.get("transmit rate (mbps)", "") or parsed.get("transmit rate", ""))
    if rx_match:
        result["receive_rate_mbps"] = float(rx_match.group(1))
    if tx_match:
        result["transmit_rate_mbps"] = float(tx_match.group(1))
    if result["receive_rate_mbps"] and result["transmit_rate_mbps"]:
        result["link_speed_mbps"] = min(result["receive_rate_mbps"], result["transmit_rate_mbps"])

    # Channel width
    chw = parsed.get("channel width", "") or parsed.get("channel_width", "")
    if chw:
        result["channel_width"] = chw

    if location_restricted or not result["ssid"]:
        profile_out, _, _ = _run([
            "powershell", "-NoProfile", "-Command",
            "Get-NetConnectionProfile | Select-Object -First 1 Name,InterfaceAlias,IPv4Connectivity | ConvertTo-Json -Compress",
        ], timeout=5)
        try:
            profile = json.loads(profile_out)
            result["ssid"] = result["ssid"] or profile.get("Name")
            result["interface"] = result["interface"] or profile.get("InterfaceAlias")
            if profile.get("IPv4Connectivity") not in (None, 0, "Disconnected", "NoTraffic"):
                result["connection_status"] = "Connected"
        except (json.JSONDecodeError, AttributeError):
            pass

    if location_restricted:
        result["availability_message"] = (
            "Windows is restricting WLAN signal details. "
            "Enable Settings → Privacy & security → Location and restart as administrator to read RSSI."
        )

    # ipconfig /all — IP, gateway, DNS
    ipconfig_out, _, _ = _run(["ipconfig", "/all"])
    result["gateway"] = next(iter(re.findall(r"Default Gateway[ .]*:\s*([0-9a-fA-F:.]+)", ipconfig_out)), None)
    result["ipv4"] = next(iter(re.findall(r"IPv4 Address[ .]*:\s*([0-9.]+)", ipconfig_out)), None)
    result["ipv6"] = next(iter(re.findall(r"IPv6 Address[ .]*:\s*([0-9a-fA-F:]+(?:%\S+)?)", ipconfig_out)), None)
    dns_raw = re.findall(r"DNS Servers[ .]*:\s*([0-9a-fA-F:.]+)", ipconfig_out)
    if dns_raw:
        result["dns_servers"] = dns_raw

    # MAC address
    mac_out, _, _ = _run(["getmac", "/fo", "csv", "/nh"])
    try:
        rows = list(csv.reader(mac_out.splitlines()))
        result["mac_address"] = next(
            (row[0] for row in rows if row and re.match(r"^[0-9A-Fa-f-]{17}$", row[0])), None
        )
    except csv.Error:
        pass

    # Fallback for IP/gateway via PowerShell
    if not result["ipv4"] or not result["gateway"]:
        ps_out, _, _ = _run([
            "powershell", "-NoProfile", "-Command",
            "Get-NetIPConfiguration | Where-Object {$_.IPv4DefaultGateway -or $_.IPv4Address} | "
            "Select-Object -First 1 InterfaceAlias,IPv4Address,IPv6Address,IPv4DefaultGateway | ConvertTo-Json -Compress",
        ], timeout=5)
        try:
            cfg = json.loads(ps_out)
            result["interface"] = result["interface"] or cfg.get("InterfaceAlias")
            ipv4 = cfg.get("IPv4Address")
            ipv6 = cfg.get("IPv6Address")
            gw = cfg.get("IPv4DefaultGateway")
            result["ipv4"] = result["ipv4"] or (ipv4.get("IPAddress") if isinstance(ipv4, dict) else None)
            result["ipv6"] = result["ipv6"] or (ipv6.get("IPAddress") if isinstance(ipv6, dict) else None)
            result["gateway"] = result["gateway"] or (gw.get("NextHop") if isinstance(gw, dict) else None)
        except (json.JSONDecodeError, AttributeError):
            pass

    result["rssi_available"] = result["rssi_dbm"] is not None
    result["source"] = "Windows WLAN subsystem (netsh, ipconfig, getmac)"
    return result


def _populate_non_windows(result: dict[str, Any]) -> None:
    """Best-effort extraction on Linux/macOS."""
    if platform.system() == "Linux":
        out, _, _ = _run(["ip", "route"])
        gw_match = re.search(r"default via (\S+)", out)
        if gw_match:
            result["gateway"] = gw_match.group(1)
        ip_out, _, _ = _run(["hostname", "-I"])
        ips = ip_out.strip().split()
        if ips:
            result["ipv4"] = ips[0]
    elif platform.system() == "Darwin":
        out, _, _ = _run(["ipconfig", "getifaddr", "en0"])
        result["ipv4"] = out.strip() or None


def classify_signal(rssi: int | None, pct: int | None) -> dict[str, Any]:
    """
    Returns a multi-factor signal classification.
    Never converts percentage to fake RSSI dBm values.
    """
    if rssi is not None:
        if rssi >= -50:
            label, tier = "Excellent", 5
        elif rssi >= -60:
            label, tier = "Good", 4
        elif rssi >= -70:
            label, tier = "Moderate", 3
        elif rssi >= -80:
            label, tier = "Weak", 2
        else:
            label, tier = "Very Weak", 1
        basis = "RSSI (dBm)"
    elif pct is not None:
        if pct >= 80:
            label, tier = "Excellent", 5
        elif pct >= 60:
            label, tier = "Good", 4
        elif pct >= 40:
            label, tier = "Moderate", 3
        elif pct >= 20:
            label, tier = "Weak", 2
        else:
            label, tier = "Very Weak", 1
        basis = "Signal percentage (RSSI unavailable from adapter)"
    else:
        return {"label": "Unavailable", "tier": 0, "basis": "No signal data from adapter"}

    return {"label": label, "tier": tier, "basis": basis}
