from __future__ import annotations

import csv
import io
import ipaddress
import json
import platform
import re
import socket
import sqlite3
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template, request, send_file
from flask_cors import CORS

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "wifi_analyzer.db"
app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": "http://127.0.0.1:5000"}})


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def db_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database() -> None:
    with db_connection() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS coverage_grids (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                size INTEGER NOT NULL CHECK (size IN (5, 8, 10)),
                created_at TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS wifi_measurements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cell_id TEXT,
                ssid TEXT,
                signal_percentage INTEGER,
                rssi_dbm INTEGER,
                latency_ms REAL,
                packet_loss REAL,
                connection_status TEXT,
                timestamp TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS coverage_cells (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                grid_id INTEGER NOT NULL REFERENCES coverage_grids(id) ON DELETE CASCADE,
                cell_id TEXT NOT NULL,
                row_number INTEGER NOT NULL,
                column_number INTEGER NOT NULL,
                signal_percentage INTEGER,
                rssi_dbm INTEGER,
                latency_ms REAL,
                packet_loss REAL,
                timestamp TEXT NOT NULL,
                UNIQUE(grid_id, row_number, column_number)
            );
            CREATE TABLE IF NOT EXISTS diagnostic_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                diagnostic_type TEXT NOT NULL,
                target TEXT NOT NULL,
                result TEXT NOT NULL,
                timestamp TEXT NOT NULL
            );
            """
        )
        legacy = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'measurements'"
        ).fetchone()
        if legacy:
            count = connection.execute("SELECT COUNT(*) FROM wifi_measurements").fetchone()[0]
            if not count:
                for row in connection.execute(
                    "SELECT cell, signal_dbm, latency_ms, packet_loss, created_at FROM measurements"
                ):
                    connection.execute(
                        """
                        INSERT INTO wifi_measurements
                        (ssid, signal_percentage, rssi_dbm, latency_ms, packet_loss, connection_status, timestamp)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (None, None, row["signal_dbm"], row["latency_ms"], row["packet_loss"], "Unknown", row["created_at"]),
                    )


def run_command(command: list[str], timeout: float = 8) -> tuple[str, str, int]:
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout, check=False,
            encoding="utf-8", errors="replace", shell=False,
        )
        return completed.stdout, completed.stderr, completed.returncode
    except (OSError, subprocess.SubprocessError) as error:
        return "", str(error), -1


def parse_int(value: Any, minimum: int, maximum: int) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if minimum <= number <= maximum else None


def parse_wifi_interface() -> dict[str, Any]:
    result: dict[str, Any] = {
        "ssid": None, "interface": None, "signal_percentage": None, "rssi_dbm": None,
        "connection_status": "Unavailable", "frequency_mhz": None, "band": None,
        "gateway": None, "ipv4": None, "ipv6": None, "mac_address": None,
        "rssi_available": False, "source": "Windows WLAN information",
        "availability_message": None,
    }
    if platform.system() != "Windows":
        result["source"] = f"{platform.system()} network information"
        return result

    wlan_output, wlan_error, wlan_code = run_command(["netsh", "wlan", "show", "interfaces"])
    location_restricted = "location" in wlan_output.lower() or "elevation" in wlan_output.lower() or wlan_code != 0
    current: dict[str, str] = {}
    for line in wlan_output.splitlines():
        if ":" not in line:
            continue
        label, value = [part.strip() for part in line.split(":", 1)]
        current[label.lower()] = value
    result["interface"] = current.get("name")
    result["ssid"] = current.get("ssid")
    result["connection_status"] = "Connected" if current.get("state", "").lower() == "connected" else current.get("state", "Unavailable")
    signal_match = re.search(r"(\d+)\s*%", current.get("signal", ""))
    result["signal_percentage"] = int(signal_match.group(1)) if signal_match else None
    channel = parse_int(current.get("channel"), 1, 1000)
    if channel:
        # netsh does not expose frequency on all Windows drivers; channel is a useful
        # factual hint, but is deliberately not labelled as a measured frequency.
        result["channel"] = channel

    # Windows may block netsh WLAN details unless Location is enabled and the
    # process has sufficient rights. The connection profile remains available.
    if location_restricted or not result["ssid"]:
        profile_output, _, _ = run_command([
            "powershell", "-NoProfile", "-Command",
            "Get-NetConnectionProfile | Select-Object -First 1 Name,InterfaceAlias,IPv4Connectivity | ConvertTo-Json -Compress",
        ])
        try:
            profile = json.loads(profile_output)
            result["ssid"] = result["ssid"] or profile.get("Name")
            result["interface"] = result["interface"] or profile.get("InterfaceAlias")
            if profile.get("IPv4Connectivity") not in (None, 0, "Disconnected", "NoTraffic"):
                result["connection_status"] = "Connected"
        except (json.JSONDecodeError, AttributeError):
            pass
    if location_restricted:
        result["availability_message"] = (
            "Windows is blocking WLAN signal details. Enable Settings > Privacy & security > Location "
            "and restart the app as administrator to read signal percentage."
        )

    ipconfig, _, _ = run_command(["ipconfig", "/all"])
    result["gateway"] = next(iter(re.findall(r"Default Gateway[ .]*:\s*([0-9a-fA-F:.]+)", ipconfig)), None)
    result["ipv4"] = next(iter(re.findall(r"IPv4 Address[ .]*:\s*([0-9a-fA-F:.]+)", ipconfig)), None)
    result["ipv6"] = next(iter(re.findall(r"IPv6 Address[ .]*:\s*([0-9a-fA-F:.]+)", ipconfig)), None)
    mac_output, _, _ = run_command(["getmac", "/fo", "csv", "/nh"])
    try:
        rows = list(csv.reader(mac_output.splitlines()))
        result["mac_address"] = next((row[0] for row in rows if row and re.match(r"^[0-9A-Fa-f-]{17}$", row[0])), None)
    except csv.Error:
        result["mac_address"] = None
    if not result["ipv4"] or not result["gateway"]:
        config_output, _, _ = run_command([
            "powershell", "-NoProfile", "-Command",
            "Get-NetIPConfiguration | Where-Object {$_.IPv4DefaultGateway -or $_.IPv4Address} | "
            "Select-Object -First 1 InterfaceAlias,IPv4Address,IPv6Address,IPv4DefaultGateway | ConvertTo-Json -Compress",
        ])
        try:
            config = json.loads(config_output)
            result["interface"] = result["interface"] or config.get("InterfaceAlias")
            ipv4 = config.get("IPv4Address")
            ipv6 = config.get("IPv6Address")
            gateway = config.get("IPv4DefaultGateway")
            result["ipv4"] = result["ipv4"] or (ipv4.get("IPAddress") if isinstance(ipv4, dict) else None)
            result["ipv6"] = result["ipv6"] or (ipv6.get("IPAddress") if isinstance(ipv6, dict) else None)
            result["gateway"] = result["gateway"] or (gateway.get("NextHop") if isinstance(gateway, dict) else None)
        except (json.JSONDecodeError, AttributeError):
            pass
    return result


def quality_for_rssi(rssi: int | None) -> str | None:
    if rssi is None:
        return None
    if rssi >= -50:
        return "Excellent"
    if rssi >= -60:
        return "Good"
    if rssi >= -70:
        return "Moderate"
    if rssi >= -80:
        return "Weak"
    return "Dead Zone"


def quality_for_percentage(signal_percentage: int | None) -> str | None:
    if signal_percentage is None:
        return None
    if signal_percentage >= 80:
        return "Excellent"
    if signal_percentage >= 60:
        return "Good"
    if signal_percentage >= 40:
        return "Moderate"
    if signal_percentage >= 20:
        return "Weak"
    return "Very Weak"


def network_quality(network: dict[str, Any]) -> str | None:
    return quality_for_rssi(network["rssi_dbm"]) or quality_for_percentage(network["signal_percentage"])


def validate_host(host: Any) -> str:
    value = str(host or "").strip()
    if not value or len(value) > 253 or any(char.isspace() for char in value):
        raise ValueError("Enter a valid hostname or IP address.")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        if not re.fullmatch(r"[A-Za-z0-9.-]+", value) or value.startswith("-") or value.endswith("-"):
            raise ValueError("Enter a valid hostname or IP address.")
    return value


def ping_host(host: str) -> dict[str, Any]:
    command = ["ping", "-n", "4", "-w", "3000", host] if platform.system() == "Windows" else ["ping", "-c", "4", "-W", "3", host]
    started = time.perf_counter()
    stdout, stderr, returncode = run_command(command, timeout=16)
    elapsed = round((time.perf_counter() - started) * 1000, 1)
    times = [float(value) for value in re.findall(r"time[=<]\s*([\d.]+)\s*ms", stdout, re.IGNORECASE)]
    loss_match = re.search(r"(\d+(?:\.\d+)?)%\s*(?:loss|lost)", stdout, re.IGNORECASE)
    loss = float(loss_match.group(1)) if loss_match else round((4 - len(times)) / 4 * 100, 1)
    result = {
        "status": "success" if times else "error", "target": host, "packets_sent": 4,
        "packets_received": len(times), "packet_loss": loss,
        "minimum_latency_ms": min(times) if times else None,
        "maximum_latency_ms": max(times) if times else None,
        "average_latency_ms": round(sum(times) / len(times), 2) if times else None,
        "response_time_ms": round(sum(times) / len(times), 2) if times else None,
        "details": stdout.strip() or stderr.strip() or f"Ping exited with code {returncode}.",
        "elapsed_ms": elapsed,
    }
    return result


def dns_lookup(host: str) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        addresses = sorted({item[4][0] for item in socket.getaddrinfo(host, None)})
        return {"status": "success", "target": host, "addresses": addresses, "response_time_ms": round((time.perf_counter() - started) * 1000, 2), "details": addresses}
    except socket.gaierror as error:
        return {"status": "error", "target": host, "addresses": [], "details": str(error)}


def traceroute(host: str) -> dict[str, Any]:
    command = ["tracert", "-d", "-h", "12", "-w", "1000", host] if platform.system() == "Windows" else ["traceroute", "-m", "12", "-n", host]
    stdout, stderr, returncode = run_command(command, timeout=30)
    hops: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        match = re.match(r"\s*(\d+)\s+(.*)", line)
        if not match:
            continue
        hop_number, details = int(match.group(1)), match.group(2).strip()
        times = re.findall(r"(\d+)\s*ms", details)
        addresses = re.findall(r"(\d{1,3}(?:\.\d{1,3}){3})", details)
        hops.append({"hop": hop_number, "ip_address": addresses[-1] if addresses else None, "response_time_ms": float(times[0]) if times else None, "timeout": not bool(times)})
    return {"status": "success" if hops else "error", "target": host, "hops": hops, "details": stdout.strip() or stderr.strip() or f"Traceroute exited with code {returncode}."}


def tcp_connect(host: str, port: int) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=3):
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            return {"status": "success", "target": host, "port": port, "response_time_ms": elapsed, "details": "TCP connection accepted."}
    except (OSError, socket.gaierror) as error:
        return {"status": "error", "target": host, "port": port, "details": str(error)}


def record_diagnostic(kind: str, target: str, result: dict[str, Any]) -> None:
    with db_connection() as connection:
        connection.execute(
            "INSERT INTO diagnostic_history (diagnostic_type, target, result, timestamp) VALUES (?, ?, ?, ?)",
            (kind, target, json.dumps(result), now()),
        )


def active_grid(connection: sqlite3.Connection, size: int | None = None) -> sqlite3.Row:
    if size is not None:
        connection.execute("UPDATE coverage_grids SET active = 0")
        connection.execute("INSERT INTO coverage_grids (size, created_at, active) VALUES (?, ?, 1)", (size, now()))
    row = connection.execute("SELECT * FROM coverage_grids WHERE active = 1 ORDER BY id DESC LIMIT 1").fetchone()
    if row is None:
        connection.execute("INSERT INTO coverage_grids (size, created_at, active) VALUES (5, ?, 1)", (now(),))
        row = connection.execute("SELECT * FROM coverage_grids WHERE active = 1 ORDER BY id DESC LIMIT 1").fetchone()
    return row


def coverage_payload(connection: sqlite3.Connection, grid: sqlite3.Row) -> dict[str, Any]:
    cells = connection.execute("SELECT * FROM coverage_cells WHERE grid_id = ? ORDER BY row_number, column_number", (grid["id"],)).fetchall()
    return {"grid_id": grid["id"], "size": grid["size"], "cells": [dict(row) for row in cells]}


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/favicon.ico")
def favicon():
    return "", 204


@app.get("/api/status")
def status():
    return jsonify({"status": "ok", "service": "Wi-Fi Coverage Analyzer", "timestamp": now()})


@app.get("/api/wifi/current")
@app.get("/api/network")
def wifi_current():
    network = parse_wifi_interface()
    gateway = network.get("gateway")
    if gateway:
        try:
            probe = ping_host(validate_host(gateway))
            network["latency_ms"] = probe["average_latency_ms"]
            network["packet_loss"] = probe["packet_loss"]
        except ValueError:
            network["latency_ms"] = None
            network["packet_loss"] = None
    else:
        network["latency_ms"] = None
        network["packet_loss"] = None
    network["quality"] = network_quality(network)
    return jsonify(network)


@app.get("/api/wifi/history")
@app.get("/api/measurements")
def wifi_history():
    with db_connection() as connection:
        clauses = []
        parameters: list[Any] = []
        ssid = request.args.get("ssid", "").strip()
        since = request.args.get("since", "").strip()
        until = request.args.get("until", "").strip()
        if ssid:
            clauses.append("ssid = ?")
            parameters.append(ssid)
        if since:
            clauses.append("timestamp >= ?")
            parameters.append(since)
        if until:
            clauses.append("timestamp <= ?")
            parameters.append(until)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        signal_filter = "(signal_percentage IS NOT NULL OR rssi_dbm IS NOT NULL)"
        where = f"WHERE {signal_filter}" + (f" AND {' AND '.join(clauses)}" if clauses else "")
        rows = connection.execute(
            f"SELECT * FROM wifi_measurements {where} ORDER BY timestamp DESC LIMIT 500",
            parameters,
        ).fetchall()
    return jsonify([
        {
        **dict(row),
        "cell": row["cell_id"] or "—",
        "signal_dbm": row["rssi_dbm"],
        "quality": quality_for_rssi(row["rssi_dbm"]) or quality_for_percentage(row["signal_percentage"]) or "Unavailable",
        "created_at": row["timestamp"],
        }
        for row in rows
    ])


@app.get("/api/wifi/statistics")
def wifi_statistics():
    with db_connection() as connection:
        overall = connection.execute(
            """
            SELECT COUNT(*) AS count, AVG(signal_percentage) AS average_percentage,
                   MIN(signal_percentage) AS minimum_percentage, MAX(signal_percentage) AS maximum_percentage,
                   AVG(rssi_dbm) AS average_rssi, MIN(rssi_dbm) AS minimum_rssi, MAX(rssi_dbm) AS maximum_rssi
            FROM wifi_measurements
            """
        ).fetchone()
        daily = connection.execute(
            """
            SELECT substr(timestamp, 1, 10) AS day, COUNT(*) AS count,
                   AVG(signal_percentage) AS average_percentage, AVG(rssi_dbm) AS average_rssi
            FROM wifi_measurements GROUP BY day ORDER BY day DESC LIMIT 30
            """
        ).fetchall()
    return jsonify({"overall": dict(overall), "daily": [dict(row) for row in daily]})


@app.post("/api/coverage/grid")
def create_grid():
    payload = request.get_json(silent=True) or {}
    size = parse_int(payload.get("size", 5), 1, 10)
    if size not in (5, 8, 10):
        return jsonify({"error": "Grid size must be 5, 8, or 10."}), 400
    with db_connection() as connection:
        grid = active_grid(connection, size)
        connection.commit()
        return jsonify(coverage_payload(connection, grid)), 201


@app.get("/api/coverage/grid")
def get_grid():
    requested_size = parse_int(request.args.get("size"), 1, 10) if request.args.get("size") else None
    with db_connection() as connection:
        grid = active_grid(connection, requested_size)
        return jsonify(coverage_payload(connection, grid))


@app.delete("/api/coverage/grid")
@app.delete("/api/measurements")
def delete_grid():
    with db_connection() as connection:
        connection.execute("DELETE FROM coverage_cells")
        connection.execute("DELETE FROM wifi_measurements")
    return jsonify({"status": "cleared"})


@app.post("/api/coverage/measure")
def measure_coverage():
    payload = request.get_json(silent=True) or {}
    row_number = parse_int(payload.get("row", payload.get("row_number")), 1, 10)
    column_number = parse_int(payload.get("column", payload.get("column_number")), 1, 10)
    if row_number is None or column_number is None:
        return jsonify({"error": "A valid grid row and column are required."}), 400
    network = parse_wifi_interface()
    if network["signal_percentage"] is None:
        return jsonify({"error": "Wi-Fi signal measurement is unavailable from the active adapter; no value was saved."}), 503
    timestamp = now()
    with db_connection() as connection:
        grid = active_grid(connection)
        if row_number > grid["size"] or column_number > grid["size"]:
            return jsonify({"error": "The selected cell is outside the active grid."}), 400
        cell_id = f"{row_number}-{column_number}"
        values = (
            cell_id, network["ssid"], network["signal_percentage"], network["rssi_dbm"],
            payload.get("latency_ms"), payload.get("packet_loss"),
            network["connection_status"], timestamp,
        )
        connection.execute(
            """
            INSERT INTO wifi_measurements
            (cell_id, ssid, signal_percentage, rssi_dbm, latency_ms, packet_loss, connection_status, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, values,
        )
        connection.execute(
            """
            INSERT INTO coverage_cells
            (grid_id, cell_id, row_number, column_number, signal_percentage, rssi_dbm, latency_ms, packet_loss, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(grid_id, row_number, column_number) DO UPDATE SET
              signal_percentage=excluded.signal_percentage, rssi_dbm=excluded.rssi_dbm,
              latency_ms=excluded.latency_ms, packet_loss=excluded.packet_loss, timestamp=excluded.timestamp
            """,
            (grid["id"], cell_id, row_number, column_number, network["signal_percentage"], network["rssi_dbm"], payload.get("latency_ms"), payload.get("packet_loss"), timestamp),
        )
        cell = connection.execute("SELECT * FROM coverage_cells WHERE grid_id = ? AND row_number = ? AND column_number = ?", (grid["id"], row_number, column_number)).fetchone()
    return jsonify({"cell": dict(cell), "network": network}), 201


@app.get("/api/coverage/summary")
def coverage_summary():
    with db_connection() as connection:
        grid = active_grid(connection)
        cells = connection.execute(
            "SELECT * FROM coverage_cells WHERE grid_id = ? AND (signal_percentage IS NOT NULL OR rssi_dbm IS NOT NULL)",
            (grid["id"],),
        ).fetchall()
    weak = [row for row in cells if row["rssi_dbm"] is not None and -80 <= row["rssi_dbm"] <= -71]
    dead = [row for row in cells if row["rssi_dbm"] is not None and row["rssi_dbm"] < -80]
    return jsonify({"measured_cells": len(cells), "weak_cells": len(weak), "dead_zones": len(dead), "weak_locations": [row["cell_id"] for row in weak], "dead_zone_locations": [row["cell_id"] for row in dead], "rssi_available": any(row["rssi_dbm"] is not None for row in cells)})


def diagnostic_request(kind: str):
    payload = request.get_json(silent=True) or {}
    try:
        host = validate_host(payload.get("host", payload.get("target")))
        if kind == "ping":
            result = ping_host(host)
        elif kind == "dns":
            result = dns_lookup(host)
        elif kind == "traceroute":
            result = traceroute(host)
        else:
            port = parse_int(payload.get("port"), 1, 65535)
            if port is None:
                return jsonify({"error": "Port must be an integer from 1 to 65535."}), 400
            result = tcp_connect(host, port)
        record_diagnostic(kind, host, result)
        return jsonify(result), 200
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@app.post("/api/diagnostics/<kind>")
def run_diagnostic(kind: str):
    if kind not in {"ping", "dns", "traceroute", "port"}:
        return jsonify({"error": "Unsupported diagnostic."}), 404
    return diagnostic_request(kind)


@app.post("/api/diagnostics")
def compatibility_diagnostic():
    payload = request.get_json(silent=True) or {}
    tool = {"tcp": "port"}.get(payload.get("tool"), payload.get("tool"))
    with app.test_request_context(json={"host": payload.get("host"), "port": payload.get("port")}):
        return diagnostic_request(tool)


@app.get("/api/diagnostics/history")
def diagnostic_history():
    with db_connection() as connection:
        rows = connection.execute("SELECT * FROM diagnostic_history ORDER BY timestamp DESC LIMIT 100").fetchall()
    return jsonify([{**dict(row), "result": json.loads(row["result"])} for row in rows])


@app.delete("/api/diagnostics/history")
def clear_diagnostic_history():
    with db_connection() as connection:
        connection.execute("DELETE FROM diagnostic_history")
    return jsonify({"status": "cleared"})


@app.get("/api/heatmap")
def heatmap():
    try:
        import matplotlib.pyplot as plt
        import numpy as np
    except ImportError:
        return jsonify({"error": "Matplotlib is not installed. Run pip install -r requirements.txt."}), 503
    with db_connection() as connection:
        grid = active_grid(connection)
        rows = connection.execute(
            """
            SELECT * FROM coverage_cells
            WHERE grid_id = ? AND rssi_dbm IS NOT NULL
            """,
            (grid["id"],),
        ).fetchall()
        value_column = "rssi_dbm"
        unit = "RSSI (dBm)"
        if not rows:
            rows = connection.execute(
                """
                SELECT * FROM coverage_cells
                WHERE grid_id = ? AND signal_percentage IS NOT NULL
                """,
                (grid["id"],),
            ).fetchall()
            value_column = "signal_percentage"
            unit = "Signal strength (%)"
    if not rows:
        return jsonify({"error": "Signal data is unavailable; measure at least one grid cell before exporting a heatmap."}), 400
    matrix = np.full((grid["size"], grid["size"]), np.nan)
    for row in rows:
        value = row[value_column]
        if value is not None:
            matrix[row["row_number"] - 1, row["column_number"] - 1] = value
    figure, axis = plt.subplots(figsize=(7, 6))
    value_range = (-100, -30) if value_column == "rssi_dbm" else (0, 100)
    image = axis.imshow(matrix, cmap="RdYlGn", vmin=value_range[0], vmax=value_range[1])
    figure.colorbar(image, ax=axis, label=unit)
    axis.set_title("Wi-Fi coverage heatmap")
    axis.set_xlabel("Grid column")
    axis.set_ylabel("Grid row")
    output = io.BytesIO()
    figure.tight_layout()
    figure.savefig(output, format="png", dpi=160)
    plt.close(figure)
    output.seek(0)
    return send_file(output, mimetype="image/png", as_attachment=True, download_name="wifi-coverage-heatmap.png")


initialize_database()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
