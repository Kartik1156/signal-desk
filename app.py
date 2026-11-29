"""
NetScope AI — Main Application
AI-Powered Network Intelligence, Wi-Fi Coverage Mapping & Optimization System
"""
from __future__ import annotations

import io
import ipaddress
import json
import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template, request, send_file, send_from_directory
from flask_cors import CORS

# Load .env if python-dotenv is available
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Service imports
from services.wifi_service import parse_wifi_interface, classify_signal
from services.health_service import compute_health_score, classify_area_status, classify_signal_quality
from services.ping_service import ping_host, stability_test
from services.dns_service import dns_lookup
from services.traceroute_service import traceroute
from services.tcp_service import tcp_connect
from services.speedtest_service import run_speed_test
from services.ai_service import analyze as ai_analyze
from services.report_service import (
    generate_floor_heatmap_png_bytes,
    generate_floor_heatmap_svg,
    generate_area_report_pdf,
    generate_floor_report_pdf,
    generate_building_report_pdf,
    generate_building_excel,
    generate_building_csv,
    generate_all_floors_heatmap_zip,
    generate_building_full_zip,
    METRICS_CONFIG,
)

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "wifi_analyzer.db"
UPLOAD_DIR = BASE_DIR / "static" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
REPORTS_DIR = BASE_DIR / "static" / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "netscope-dev-key-change-in-production")
CORS(app, resources={r"/api/*": {"origins": ["http://127.0.0.1:5000", "http://localhost:5000"]}})

# In-memory speed test state (one test at a time)
_speed_test_lock = threading.Lock()
_speed_test_state: dict[str, Any] = {"running": False, "result": None, "progress": [], "error": None}


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def db() -> sqlite3.Connection:
    con = sqlite3.connect(DATABASE)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    return con


def init_db() -> None:
    with db() as con:
        con.executescript("""
            -- Legacy tables (kept for backwards compatibility)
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

            -- NetScope AI extended tables
            CREATE TABLE IF NOT EXISTS buildings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                building_type TEXT DEFAULT 'office',
                address TEXT,
                description TEXT,
                num_floors INTEGER DEFAULT 1,
                num_blocks INTEGER DEFAULT 1,
                updated_at TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS floors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                building_id INTEGER REFERENCES buildings(id) ON DELETE CASCADE,
                floor_name TEXT NOT NULL,
                floor_number INTEGER NOT NULL,
                description TEXT,
                layout_data TEXT,
                floor_plan_path TEXT,
                floor_plan_width INTEGER,
                floor_plan_height INTEGER,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS rooms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                floor_id INTEGER REFERENCES floors(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                room_type TEXT DEFAULT 'classroom',
                block_name TEXT DEFAULT 'Block A',
                notes TEXT,
                x REAL, y REAL, w REAL, h REAL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS access_points (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                floor_id INTEGER REFERENCES floors(id) ON DELETE CASCADE,
                bssid TEXT,
                ssid TEXT,
                x REAL NOT NULL,
                y REAL NOT NULL,
                label TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS measurement_points (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                floor_id INTEGER REFERENCES floors(id) ON DELETE CASCADE,
                room_id INTEGER REFERENCES rooms(id) ON DELETE SET NULL,
                x REAL NOT NULL,
                y REAL NOT NULL,
                label TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS point_measurements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                point_id INTEGER REFERENCES measurement_points(id) ON DELETE CASCADE,
                room_id INTEGER,
                ssid TEXT, bssid TEXT,
                signal_percentage INTEGER, rssi_dbm INTEGER,
                frequency_band TEXT, channel INTEGER, channel_width TEXT,
                link_speed_mbps REAL,
                download_mbps REAL, upload_mbps REAL,
                latency_ms REAL, jitter_ms REAL, packet_loss REAL,
                health_score REAL, health_grade TEXT,
                timestamp TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS speed_tests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                download_mbps REAL, upload_mbps REAL,
                idle_latency_ms REAL, jitter_ms REAL, packet_loss_pct REAL,
                server_info TEXT, test_method TEXT,
                health_score REAL, health_grade TEXT,
                ssid TEXT, rssi_dbm INTEGER, signal_percentage INTEGER,
                raw_result TEXT,
                timestamp TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS health_scores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                score REAL NOT NULL, grade TEXT, grade_label TEXT,
                download_score REAL, upload_score REAL,
                latency_score REAL, jitter_score REAL,
                packet_loss_score REAL, signal_score REAL,
                ssid TEXT, details TEXT,
                timestamp TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ai_analysis (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                context_snapshot TEXT,
                model_used TEXT,
                is_fallback INTEGER DEFAULT 0,
                timestamp TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS network_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                description TEXT,
                ssid TEXT,
                details TEXT,
                timestamp TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS facility_ai_assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                building_id INTEGER NOT NULL REFERENCES buildings(id) ON DELETE CASCADE,
                floor_id INTEGER REFERENCES floors(id) ON DELETE CASCADE,
                scope TEXT NOT NULL CHECK (scope IN ('floor', 'building')),
                overall_status TEXT,
                health_score REAL,
                confidence_level TEXT,
                analysis_text TEXT NOT NULL,
                recommendations_json TEXT,
                measurement_snapshot TEXT,
                measurement_count INTEGER DEFAULT 0,
                model_used TEXT,
                is_fallback INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_fac_ai_bldg ON facility_ai_assessments(building_id, scope, floor_id, created_at);

            CREATE TABLE IF NOT EXISTS generated_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                building_id INTEGER NOT NULL REFERENCES buildings(id) ON DELETE CASCADE,
                floor_id INTEGER REFERENCES floors(id) ON DELETE SET NULL,
                room_id INTEGER REFERENCES rooms(id) ON DELETE SET NULL,
                report_type TEXT NOT NULL,
                title TEXT NOT NULL,
                file_format TEXT NOT NULL,
                file_path TEXT NOT NULL,
                file_name TEXT NOT NULL,
                file_size INTEGER DEFAULT 0,
                measurement_count INTEGER DEFAULT 0,
                config_json TEXT,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_gen_reports_bldg ON generated_reports(building_id, created_at);
        """)
        _run_migrations(con)


def _run_migrations(con: sqlite3.Connection) -> None:
    def add_col_if_missing(table: str, col_def: str) -> None:
        try:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col_def}")
        except sqlite3.OperationalError:
            pass

    add_col_if_missing("buildings", "num_blocks INTEGER DEFAULT 1")
    add_col_if_missing("buildings", "updated_at TEXT")
    add_col_if_missing("floors", "description TEXT")
    add_col_if_missing("floors", "layout_data TEXT")
    add_col_if_missing("rooms", "block_name TEXT DEFAULT 'Block A'")
    add_col_if_missing("rooms", "notes TEXT")
    add_col_if_missing("measurement_points", "room_id INTEGER")
    add_col_if_missing("point_measurements", "health_score REAL")
    add_col_if_missing("point_measurements", "health_grade TEXT")
    add_col_if_missing("point_measurements", "room_id INTEGER")


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def validate_host(host: Any) -> str:
    value = str(host or "").strip()
    if not value or len(value) > 253 or any(c.isspace() for c in value):
        raise ValueError("Enter a valid hostname or IP address.")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        if not re.fullmatch(r"[A-Za-z0-9.\-]+", value) or value.startswith("-") or value.endswith("-"):
            raise ValueError("Enter a valid hostname or IP address.")
    return value


def parse_int(val: Any, lo: int, hi: int) -> int | None:
    try:
        n = int(val)
        return n if lo <= n <= hi else None
    except (TypeError, ValueError):
        return None


def allowed_image(filename: str) -> bool:
    return Path(filename).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}


# ---------------------------------------------------------------------------
# System routes
# ---------------------------------------------------------------------------

@app.get("/")
def index():
    return render_template("index.html")


@app.get("/favicon.ico")
def favicon():
    return "", 204


@app.get("/api/status")
def api_status():
    provider = os.environ.get("AI_PROVIDER", "none").lower().strip()
    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()

    if provider in ("none", ""):
        if groq_key:
            provider = "groq"
        elif gemini_key:
            provider = "gemini"
        elif openai_key:
            provider = "openai"

    configured = bool(
        (provider == "groq" and groq_key) or
        (provider == "gemini" and gemini_key) or
        (provider == "openai" and openai_key) or
        groq_key or gemini_key or openai_key
    )

    return jsonify({
        "status": "ok",
        "service": "NetScope AI",
        "version": "2.0.0",
        "timestamp": now(),
        "ai_provider": provider if configured else "rule-based",
        "ai_configured": configured,
        "groq_model": os.environ.get("GROQ_MODEL", "qwen/qwen3.8-27b"),
    })


# ---------------------------------------------------------------------------
# Wi-Fi & Network Intelligence
# ---------------------------------------------------------------------------

@app.get("/api/wifi/current")
@app.get("/api/network")
def wifi_current():
    network = parse_wifi_interface()
    # Gateway latency
    gateway = network.get("gateway")
    if gateway:
        try:
            probe = ping_host(validate_host(gateway), count=4)
            network["latency_ms"] = probe.get("avg_ms")
            network["packet_loss"] = probe.get("packet_loss_pct")
            network["jitter_ms"] = probe.get("jitter_ms")
        except ValueError:
            network["latency_ms"] = network["packet_loss"] = network["jitter_ms"] = None
    else:
        network["latency_ms"] = network["packet_loss"] = network["jitter_ms"] = None

    network["signal_classification"] = classify_signal(network.get("rssi_dbm"), network.get("signal_percentage"))

    # Basic health score from available real-time data
    network["health"] = compute_health_score(
        latency_ms=network.get("latency_ms"),
        jitter_ms=network.get("jitter_ms"),
        packet_loss_pct=network.get("packet_loss"),
        rssi_dbm=network.get("rssi_dbm"),
        signal_pct=network.get("signal_percentage"),
    )

    # Internet connectivity check (separate from gateway ping)
    try:
        import socket as _sock
        t0 = time.perf_counter()
        with _sock.create_connection(("1.1.1.1", 443), timeout=3):
            pass
        network["internet_latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        network["internet_status"] = "Connected"
    except OSError:
        network["internet_latency_ms"] = None
        network["internet_status"] = "Unreachable"

    # Store event if newly detected
    _record_event("network_check", f"Status: {network['connection_status']}", network.get("ssid"), network)

    return jsonify(network)


@app.get("/api/wifi/history")
@app.get("/api/measurements")
def wifi_history():
    with db() as con:
        rows = con.execute(
            "SELECT * FROM wifi_measurements WHERE signal_percentage IS NOT NULL OR rssi_dbm IS NOT NULL "
            "ORDER BY timestamp DESC LIMIT 500"
        ).fetchall()
    return jsonify([{
        **dict(r),
        "cell": r["cell_id"] or "—",
        "quality": (classify_signal(r["rssi_dbm"], r["signal_percentage"]) or {}).get("label", "Unavailable"),
        "created_at": r["timestamp"],
    } for r in rows])


@app.get("/api/wifi/statistics")
def wifi_statistics():
    with db() as con:
        overall = con.execute("""
            SELECT COUNT(*) AS count,
                   AVG(signal_percentage) AS avg_pct, MIN(signal_percentage) AS min_pct, MAX(signal_percentage) AS max_pct,
                   AVG(rssi_dbm) AS avg_rssi, MIN(rssi_dbm) AS min_rssi, MAX(rssi_dbm) AS max_rssi
            FROM wifi_measurements
        """).fetchone()
        daily = con.execute("""
            SELECT substr(timestamp,1,10) AS day, COUNT(*) AS count,
                   AVG(signal_percentage) AS avg_pct, AVG(rssi_dbm) AS avg_rssi
            FROM wifi_measurements GROUP BY day ORDER BY day DESC LIMIT 30
        """).fetchall()
        speed_history = con.execute("""
            SELECT timestamp, download_mbps, upload_mbps, idle_latency_ms, jitter_ms,
                   packet_loss_pct, health_score, health_grade
            FROM speed_tests ORDER BY timestamp DESC LIMIT 50
        """).fetchall()
    return jsonify({
        "overall": dict(overall),
        "daily": [dict(r) for r in daily],
        "speed_history": [dict(r) for r in speed_history],
    })


# ---------------------------------------------------------------------------
# Speed Test
# ---------------------------------------------------------------------------

@app.post("/api/speedtest/start")
def speedtest_start():
    global _speed_test_state
    with _speed_test_lock:
        if _speed_test_state["running"]:
            return jsonify({"error": "A speed test is already running."}), 409
        _speed_test_state = {"running": True, "result": None, "progress": [], "error": None}

    def _run():
        global _speed_test_state
        try:
            def on_progress(step, detail):
                _speed_test_state["progress"].append({"step": step, "detail": detail, "ts": now()})

            result = run_speed_test(progress_callback=on_progress)

            # Get current Wi-Fi state to store with result
            wifi = parse_wifi_interface()
            dl_mbps = result["download"]["mbps"] if result.get("download") and result["download"].get("available") else None
            ul_mbps = result["upload"]["mbps"] if result.get("upload") and result["upload"].get("available") else None

            health = compute_health_score(
                download_mbps=dl_mbps,
                upload_mbps=ul_mbps,
                latency_ms=result.get("idle_latency"),
                jitter_ms=result.get("jitter_ms"),
                packet_loss_pct=result.get("packet_loss_pct"),
                rssi_dbm=wifi.get("rssi_dbm"),
                signal_pct=wifi.get("signal_percentage"),
            )

            with db() as con:
                con.execute("""
                    INSERT INTO speed_tests (download_mbps, upload_mbps, idle_latency_ms, jitter_ms,
                        packet_loss_pct, server_info, test_method, health_score, health_grade,
                        ssid, rssi_dbm, signal_percentage, raw_result, timestamp)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    dl_mbps, ul_mbps, result.get("idle_latency"), result.get("jitter_ms"),
                    result.get("packet_loss_pct"), result.get("server"), result.get("method"),
                    health.get("score"), health.get("grade"),
                    wifi.get("ssid"), wifi.get("rssi_dbm"), wifi.get("signal_percentage"),
                    json.dumps(result), now(),
                ))

            _speed_test_state["result"] = {**result, "health": health}
        except Exception as err:
            _speed_test_state["error"] = str(err)
        finally:
            _speed_test_state["running"] = False

    threading.Thread(target=_run, daemon=True).start()
    return jsonify({"status": "started"}), 202


@app.get("/api/speedtest/status")
def speedtest_status():
    with _speed_test_lock:
        return jsonify({
            "running": _speed_test_state["running"],
            "progress": _speed_test_state["progress"][-5:],
            "result": _speed_test_state["result"],
            "error": _speed_test_state["error"],
        })


@app.get("/api/speedtest/history")
def speedtest_history():
    with db() as con:
        rows = con.execute("""
            SELECT id, timestamp, download_mbps, upload_mbps, idle_latency_ms,
                   jitter_ms, packet_loss_pct, health_score, health_grade, ssid, server_info
            FROM speed_tests ORDER BY timestamp DESC LIMIT 100
        """).fetchall()
    return jsonify([dict(r) for r in rows])


# ---------------------------------------------------------------------------
# Network Health Score (standalone endpoint)
# ---------------------------------------------------------------------------

@app.get("/api/health/current")
def health_current():
    """Compute current health score using the latest speed test + live Wi-Fi data."""
    wifi = parse_wifi_interface()
    with db() as con:
        latest_speed = con.execute(
            "SELECT * FROM speed_tests ORDER BY timestamp DESC LIMIT 1"
        ).fetchone()

    dl = latest_speed["download_mbps"] if latest_speed else None
    ul = latest_speed["upload_mbps"] if latest_speed else None
    lat = latest_speed["idle_latency_ms"] if latest_speed else None
    jitter = latest_speed["jitter_ms"] if latest_speed else None
    pkt = latest_speed["packet_loss_pct"] if latest_speed else None

    # Also get live gateway latency
    gw = wifi.get("gateway")
    live_lat = None
    if gw:
        try:
            probe = ping_host(validate_host(gw), count=4)
            live_lat = probe.get("avg_ms")
        except ValueError:
            pass

    # Use live latency if no speed test, or blend
    effective_lat = lat if lat else live_lat

    health = compute_health_score(
        download_mbps=dl,
        upload_mbps=ul,
        latency_ms=effective_lat,
        jitter_ms=jitter,
        packet_loss_pct=pkt,
        rssi_dbm=wifi.get("rssi_dbm"),
        signal_pct=wifi.get("signal_percentage"),
    )
    health["last_speed_test"] = dict(latest_speed) if latest_speed else None
    health["live_latency_ms"] = live_lat
    return jsonify(health)


# ---------------------------------------------------------------------------
# Legacy coverage grid (preserved + extended)
# ---------------------------------------------------------------------------

def _active_grid(con: sqlite3.Connection, size: int | None = None) -> sqlite3.Row:
    if size is not None:
        con.execute("UPDATE coverage_grids SET active = 0")
        con.execute("INSERT INTO coverage_grids (size, created_at, active) VALUES (?, ?, 1)", (size, now()))
    row = con.execute("SELECT * FROM coverage_grids WHERE active = 1 ORDER BY id DESC LIMIT 1").fetchone()
    if row is None:
        con.execute("INSERT INTO coverage_grids (size, created_at, active) VALUES (5, ?, 1)", (now(),))
        row = con.execute("SELECT * FROM coverage_grids WHERE active = 1 ORDER BY id DESC LIMIT 1").fetchone()
    return row


def _coverage_payload(con: sqlite3.Connection, grid: sqlite3.Row) -> dict[str, Any]:
    cells = con.execute(
        "SELECT * FROM coverage_cells WHERE grid_id = ? ORDER BY row_number, column_number",
        (grid["id"],)
    ).fetchall()
    return {"grid_id": grid["id"], "size": grid["size"], "cells": [dict(c) for c in cells]}


@app.post("/api/coverage/grid")
def create_grid():
    payload = request.get_json(silent=True) or {}
    size = parse_int(payload.get("size", 5), 1, 10)
    if size not in (5, 8, 10):
        return jsonify({"error": "Grid size must be 5, 8, or 10."}), 400
    with db() as con:
        grid = _active_grid(con, size)
        con.commit()
        return jsonify(_coverage_payload(con, grid)), 201


@app.get("/api/coverage/grid")
def get_grid():
    size = parse_int(request.args.get("size"), 1, 10) if request.args.get("size") else None
    with db() as con:
        grid = _active_grid(con, size)
        return jsonify(_coverage_payload(con, grid))


@app.delete("/api/coverage/grid")
@app.delete("/api/measurements")
def delete_grid():
    with db() as con:
        con.execute("DELETE FROM coverage_cells")
        con.execute("DELETE FROM wifi_measurements")
    return jsonify({"status": "cleared"})


@app.post("/api/coverage/measure")
def measure_coverage():
    payload = request.get_json(silent=True) or {}
    row_n = parse_int(payload.get("row", payload.get("row_number")), 1, 10)
    col_n = parse_int(payload.get("column", payload.get("column_number")), 1, 10)
    if row_n is None or col_n is None:
        return jsonify({"error": "Valid grid row and column required."}), 400

    network = parse_wifi_interface()
    if network["signal_percentage"] is None and network["rssi_dbm"] is None:
        return jsonify({"error": "Wi-Fi signal is unavailable from the adapter. No value saved."}), 503

    ts = now()
    with db() as con:
        grid = _active_grid(con)
        if row_n > grid["size"] or col_n > grid["size"]:
            return jsonify({"error": "Cell is outside the active grid."}), 400
        cell_id = f"{row_n}-{col_n}"
        con.execute("""
            INSERT INTO wifi_measurements
            (cell_id, ssid, signal_percentage, rssi_dbm, latency_ms, packet_loss, connection_status, timestamp)
            VALUES (?,?,?,?,?,?,?,?)
        """, (cell_id, network["ssid"], network["signal_percentage"], network["rssi_dbm"],
              payload.get("latency_ms"), payload.get("packet_loss"), network["connection_status"], ts))
        con.execute("""
            INSERT INTO coverage_cells
            (grid_id, cell_id, row_number, column_number, signal_percentage, rssi_dbm, latency_ms, packet_loss, timestamp)
            VALUES (?,?,?,?,?,?,?,?,?)
            ON CONFLICT(grid_id, row_number, column_number) DO UPDATE SET
              signal_percentage=excluded.signal_percentage, rssi_dbm=excluded.rssi_dbm,
              latency_ms=excluded.latency_ms, packet_loss=excluded.packet_loss, timestamp=excluded.timestamp
        """, (grid["id"], cell_id, row_n, col_n, network["signal_percentage"], network["rssi_dbm"],
              payload.get("latency_ms"), payload.get("packet_loss"), ts))
        cell = con.execute(
            "SELECT * FROM coverage_cells WHERE grid_id=? AND row_number=? AND column_number=?",
            (grid["id"], row_n, col_n)
        ).fetchone()
    return jsonify({"cell": dict(cell), "network": network}), 201


@app.get("/api/coverage/summary")
def coverage_summary():
    with db() as con:
        grid = _active_grid(con)
        cells = con.execute(
            "SELECT * FROM coverage_cells WHERE grid_id=? AND (signal_percentage IS NOT NULL OR rssi_dbm IS NOT NULL)",
            (grid["id"],)
        ).fetchall()
    weak = [c for c in cells if c["rssi_dbm"] is not None and -80 < c["rssi_dbm"] <= -70]
    dead = [c for c in cells if c["rssi_dbm"] is not None and c["rssi_dbm"] <= -80]
    return jsonify({
        "measured_cells": len(cells),
        "weak_cells": len(weak),
        "dead_zones": len(dead),
        "weak_locations": [c["cell_id"] for c in weak],
        "dead_zone_locations": [c["cell_id"] for c in dead],
        "rssi_available": any(c["rssi_dbm"] is not None for c in cells),
    })


# ---------------------------------------------------------------------------
# Buildings & Floors
# ---------------------------------------------------------------------------

@app.get("/api/buildings")
def list_buildings():
    with db() as con:
        buildings = con.execute("SELECT * FROM buildings ORDER BY created_at DESC").fetchall()
        result = []
        for b in buildings:
            b_id = b["id"]
            floors = con.execute("SELECT COUNT(*) AS n FROM floors WHERE building_id=?", (b_id,)).fetchone()["n"]
            rooms = con.execute("""
                SELECT COUNT(*) as total_rooms, COUNT(DISTINCT block_name) as total_blocks
                FROM rooms r JOIN floors f ON r.floor_id = f.id WHERE f.building_id=?
            """, (b_id,)).fetchone()
            pts = con.execute("""
                SELECT COUNT(*) AS n FROM measurement_points mp
                JOIN floors f ON mp.floor_id = f.id WHERE f.building_id=?
            """, (b_id,)).fetchone()["n"]

            stats = con.execute("""
                SELECT AVG(pm.download_mbps) as avg_dl,
                       AVG(pm.upload_mbps) as avg_ul,
                       AVG(pm.latency_ms) as avg_lat,
                       AVG(pm.signal_percentage) as avg_sig,
                       AVG(pm.rssi_dbm) as avg_rssi,
                       COUNT(CASE WHEN pm.rssi_dbm <= -80 OR pm.signal_percentage < 30 OR pm.packet_loss > 5 THEN 1 END) as dead_zones,
                       COUNT(CASE WHEN (pm.rssi_dbm > -75 OR pm.signal_percentage >= 50) THEN 1 END) as good_count,
                       COUNT(*) as total_tests
                FROM point_measurements pm
                JOIN measurement_points mp ON pm.point_id = mp.id
                JOIN floors f ON mp.floor_id = f.id
                WHERE f.building_id=?
            """, (b_id,)).fetchone()

            total_tests = stats["total_tests"] or 0
            good_count = stats["good_count"] or 0
            cov_pct = round((good_count / total_tests * 100), 1) if total_tests > 0 else None

            result.append({
                **dict(b),
                "floor_count": floors,
                "block_count": max(b["num_blocks"] or 1, rooms["total_blocks"] or 1),
                "room_count": rooms["total_rooms"] or 0,
                "measurement_count": pts,
                "avg_download": round(stats["avg_dl"], 1) if stats["avg_dl"] is not None else None,
                "avg_upload": round(stats["avg_ul"], 1) if stats["avg_ul"] is not None else None,
                "avg_latency": round(stats["avg_lat"], 1) if stats["avg_lat"] is not None else None,
                "avg_signal": round(stats["avg_sig"], 1) if stats["avg_sig"] is not None else None,
                "avg_rssi": round(stats["avg_rssi"], 1) if stats["avg_rssi"] is not None else None,
                "dead_zones": stats["dead_zones"] or 0,
                "coverage_pct": cov_pct,
            })
    return jsonify(result)


@app.post("/api/buildings")
def create_building():
    d = request.get_json(silent=True) or {}
    name = str(d.get("name", "")).strip()
    if not name:
        return jsonify({"error": "Building name is required."}), 400
    num_floors = parse_int(d.get("num_floors", 1), 1, 100) or 1
    num_blocks = parse_int(d.get("num_blocks", 1), 1, 50) or 1
    with db() as con:
        cur = con.execute("""
            INSERT INTO buildings (name, building_type, address, description, num_floors, num_blocks, created_at)
            VALUES (?,?,?,?,?,?,?)
        """, (name, d.get("building_type", "college"), d.get("address"), d.get("description"),
              num_floors, num_blocks, now()))
        building = con.execute("SELECT * FROM buildings WHERE id=?", (cur.lastrowid,)).fetchone()
    return jsonify(dict(building)), 201


@app.get("/api/buildings/<int:building_id>")
def get_building(building_id: int):
    with db() as con:
        b = con.execute("SELECT * FROM buildings WHERE id=?", (building_id,)).fetchone()
        if not b:
            return jsonify({"error": "Building not found."}), 404
        floors = con.execute("SELECT * FROM floors WHERE building_id=? ORDER BY floor_number", (building_id,)).fetchall()
        result = dict(b)
        result["floors"] = [dict(f) for f in floors]
    return jsonify(result)


@app.put("/api/buildings/<int:building_id>")
def update_building(building_id: int):
    d = request.get_json(silent=True) or {}
    with db() as con:
        b = con.execute("SELECT * FROM buildings WHERE id=?", (building_id,)).fetchone()
        if not b:
            return jsonify({"error": "Building not found."}), 404
        con.execute("""
            UPDATE buildings SET name=?, building_type=?, address=?, description=?, num_floors=?, num_blocks=?, updated_at=?
            WHERE id=?
        """, (
            d.get("name", b["name"]),
            d.get("building_type", b["building_type"]),
            d.get("address", b["address"]),
            d.get("description", b["description"]),
            parse_int(d.get("num_floors", b["num_floors"]), 1, 100) or b["num_floors"],
            parse_int(d.get("num_blocks", b["num_blocks"] or 1), 1, 50) or 1,
            now(),
            building_id
        ))
        updated = con.execute("SELECT * FROM buildings WHERE id=?", (building_id,)).fetchone()
    return jsonify(dict(updated))


@app.delete("/api/buildings/<int:building_id>")
def delete_building(building_id: int):
    with db() as con:
        con.execute("DELETE FROM buildings WHERE id=?", (building_id,))
    return jsonify({"status": "deleted"})


@app.get("/api/buildings/<int:building_id>/overview")
def get_building_overview(building_id: int):
    with db() as con:
        b = con.execute("SELECT * FROM buildings WHERE id=?", (building_id,)).fetchone()
        if not b:
            return jsonify({"error": "Building not found."}), 404

        floors = con.execute("SELECT * FROM floors WHERE building_id=? ORDER BY floor_number", (building_id,)).fetchall()
        floor_summaries = []

        total_pts = 0
        total_good = 0
        total_dead = 0
        all_dls, all_uls, all_lats, all_sigs = [], [], [], []

        for f in floors:
            f_id = f["id"]
            rooms = con.execute("SELECT * FROM rooms WHERE floor_id=?", (f_id,)).fetchall()
            pts = con.execute("SELECT * FROM measurement_points WHERE floor_id=?", (f_id,)).fetchall()

            stats = con.execute("""
                SELECT AVG(pm.download_mbps) as avg_dl,
                       AVG(pm.upload_mbps) as avg_ul,
                       AVG(pm.latency_ms) as avg_lat,
                       AVG(pm.jitter_ms) as avg_jit,
                       AVG(pm.packet_loss) as avg_loss,
                       AVG(pm.signal_percentage) as avg_sig,
                       AVG(pm.rssi_dbm) as avg_rssi,
                       COUNT(CASE WHEN pm.rssi_dbm <= -80 OR pm.signal_percentage < 30 OR pm.packet_loss > 5 THEN 1 END) as dead_count,
                       COUNT(CASE WHEN (pm.rssi_dbm > -75 OR pm.signal_percentage >= 50) THEN 1 END) as good_count,
                       COUNT(*) as total_tests
                FROM point_measurements pm
                JOIN measurement_points mp ON pm.point_id = mp.id
                WHERE mp.floor_id=?
            """, (f_id,)).fetchone()

            f_tests = stats["total_tests"] or 0
            f_good = stats["good_count"] or 0
            f_dead = stats["dead_count"] or 0
            f_cov = round((f_good / f_tests * 100), 1) if f_tests > 0 else None

            total_pts += len(pts)
            total_good += f_good
            total_dead += f_dead

            if stats["avg_dl"] is not None: all_dls.append(stats["avg_dl"])
            if stats["avg_ul"] is not None: all_uls.append(stats["avg_ul"])
            if stats["avg_lat"] is not None: all_lats.append(stats["avg_lat"])
            if stats["avg_sig"] is not None: all_sigs.append(stats["avg_sig"])

            # Compute floor health
            f_health = compute_health_score(
                download_mbps=stats["avg_dl"],
                upload_mbps=stats["avg_ul"],
                latency_ms=stats["avg_lat"],
                jitter_ms=stats["avg_jit"],
                packet_loss_pct=stats["avg_loss"],
                rssi_dbm=round(stats["avg_rssi"]) if stats["avg_rssi"] is not None else None,
                signal_pct=round(stats["avg_sig"]) if stats["avg_sig"] is not None else None,
            )

            floor_summaries.append({
                "id": f["id"],
                "floor_name": f["floor_name"],
                "floor_number": f["floor_number"],
                "description": f["description"],
                "has_floor_plan": bool(f["floor_plan_path"]),
                "room_count": len(rooms),
                "point_count": len(pts),
                "avg_download": round(stats["avg_dl"], 1) if stats["avg_dl"] is not None else None,
                "avg_upload": round(stats["avg_ul"], 1) if stats["avg_ul"] is not None else None,
                "avg_latency": round(stats["avg_lat"], 1) if stats["avg_lat"] is not None else None,
                "avg_signal": round(stats["avg_sig"], 1) if stats["avg_sig"] is not None else None,
                "avg_rssi": round(stats["avg_rssi"], 1) if stats["avg_rssi"] is not None else None,
                "coverage_pct": f_cov,
                "dead_zones": f_dead,
                "health_score": f_health.get("score"),
                "health_grade": f_health.get("grade"),
                "health_label": f_health.get("grade_label")
            })

        # Block & Area comparison matrix across the entire building
        area_rows = con.execute("""
            SELECT r.*, f.floor_name, f.floor_number
            FROM rooms r
            JOIN floors f ON r.floor_id = f.id
            WHERE f.building_id=?
            ORDER BY f.floor_number, r.block_name, r.name
        """, (building_id,)).fetchall()

        area_matrix = []
        dead_zone_items = []
        signal_warning_items = []
        performance_issue_items = []

        for r in area_rows:
            latest_m = con.execute("""
                SELECT * FROM point_measurements WHERE room_id=?
                ORDER BY timestamp DESC LIMIT 1
            """, (r["id"],)).fetchone()

            if latest_m:
                classification = classify_area_status(
                    download_mbps=latest_m["download_mbps"],
                    upload_mbps=latest_m["upload_mbps"],
                    latency_ms=latest_m["latency_ms"],
                    jitter_ms=latest_m["jitter_ms"],
                    packet_loss_pct=latest_m["packet_loss"],
                    rssi_dbm=latest_m["rssi_dbm"],
                    signal_pct=latest_m["signal_percentage"]
                )
            else:
                classification = classify_area_status()

            area_entry = {
                "room_id": r["id"],
                "room_name": r["name"],
                "room_type": r["room_type"],
                "block_name": r["block_name"] or "Main",
                "floor_id": r["floor_id"],
                "floor_name": r["floor_name"],
                "floor_number": r["floor_number"],
                "notes": r["notes"],
                "latest_test": dict(latest_m) if latest_m else None,
                "classification": classification,
                "is_dead_zone": classification["is_potential_dead_zone"],
                "is_signal_warning": classification["is_signal_warning"],
                "is_performance_issue": classification["is_performance_issue"],
            }
            area_matrix.append(area_entry)

            if classification["is_potential_dead_zone"]:
                dead_zone_items.append({
                    "floor_name": r["floor_name"],
                    "floor_number": r["floor_number"],
                    "block_name": r["block_name"] or "Main",
                    "room_name": r["name"],
                    "signal": classification["signal_display"],
                    "latency": f"{latest_m['latency_ms']:.1f} ms" if latest_m and latest_m["latency_ms"] else "N/A",
                    "health_score": classification["experience_score"],
                    "diagnosis": classification["diagnosis_summary"],
                })
            elif classification["is_signal_warning"]:
                signal_warning_items.append({
                    "floor_name": r["floor_name"],
                    "room_name": r["name"],
                    "signal": classification["signal_display"],
                    "health_score": classification["experience_score"],
                    "diagnosis": classification["diagnosis_summary"],
                })
            elif classification["is_performance_issue"]:
                performance_issue_items.append({
                    "floor_name": r["floor_name"],
                    "room_name": r["name"],
                    "signal": classification["signal_display"],
                    "health_score": classification["experience_score"],
                    "diagnosis": classification["diagnosis_summary"],
                })

        # Recalculate floor dead zone counts from area classifications
        for fs in floor_summaries:
            fid = fs["id"]
            fs["dead_zones"] = sum(1 for a in area_matrix if a["floor_id"] == fid and a["is_dead_zone"])
            fs["signal_warnings"] = sum(1 for a in area_matrix if a["floor_id"] == fid and a["is_signal_warning"])
            fs["performance_issues"] = sum(1 for a in area_matrix if a["floor_id"] == fid and a["is_performance_issue"])

        total_dead = len(dead_zone_items)

        # Overall building health
        building_avg_dl = round(sum(all_dls) / len(all_dls), 1) if all_dls else None
        building_avg_ul = round(sum(all_uls) / len(all_uls), 1) if all_uls else None
        building_avg_lat = round(sum(all_lats) / len(all_lats), 1) if all_lats else None
        building_avg_sig = round(sum(all_sigs) / len(all_sigs), 1) if all_sigs else None

        building_health = compute_health_score(
            download_mbps=building_avg_dl,
            upload_mbps=building_avg_ul,
            latency_ms=building_avg_lat,
            signal_pct=round(building_avg_sig) if building_avg_sig is not None else None
        )

        overall_cov = round(((total_good) / max(1, total_good + total_dead) * 100), 1) if (total_good + total_dead) > 0 else 85.0

        return jsonify({
            "building": dict(b),
            "floors": floor_summaries,
            "floors_comparison": floor_summaries,
            "areas": area_matrix,
            "all_rooms_matrix": area_matrix,
            "dead_zones": total_dead,
            "dead_zone_items": dead_zone_items,
            "signal_warning_items": signal_warning_items,
            "performance_issue_items": performance_issue_items,
            "total_floors": len(floors),
            "total_rooms": len(area_rows),
            "total_points": total_pts,
            "coverage_pct": overall_cov,
            "avg_download": building_avg_dl,
            "avg_upload": building_avg_ul,
            "avg_latency": building_avg_lat,
            "avg_signal": building_avg_sig,
            "health_score": building_health.get("score"),
            "health_grade": building_health.get("grade"),
            "health_label": building_health.get("grade_label"),
            "metrics": {
                "total_floors": len(floors),
                "total_areas": len(area_rows),
                "total_points": total_pts,
                "dead_zone_count": total_dead,
                "coverage_pct": overall_cov,
                "avg_download": building_avg_dl,
                "avg_upload": building_avg_ul,
                "avg_latency": building_avg_lat,
                "avg_signal": building_avg_sig,
                "health_score": building_health.get("score"),
                "health_grade": building_health.get("grade"),
                "health_label": building_health.get("grade_label")
            }
        })


# ---------------------------------------------------------------------------
# Floors
# ---------------------------------------------------------------------------

@app.post("/api/buildings/<int:building_id>/floors")
def create_floor(building_id: int):
    d = request.get_json(silent=True) or {}
    name = str(d.get("floor_name", "")).strip()
    if not name:
        return jsonify({"error": "Floor name is required."}), 400
    with db() as con:
        b = con.execute("SELECT id FROM buildings WHERE id=?", (building_id,)).fetchone()
        if not b:
            return jsonify({"error": "Building not found."}), 404
        num = parse_int(d.get("floor_number", 0), -10, 200)
        desc = str(d.get("description", "")).strip() or None
        cur = con.execute("""
            INSERT INTO floors (building_id, floor_name, floor_number, description, created_at)
            VALUES (?,?,?,?,?)
        """, (building_id, name, num if num is not None else 0, desc, now()))
        floor = con.execute("SELECT * FROM floors WHERE id=?", (cur.lastrowid,)).fetchone()
    return jsonify(dict(floor)), 201


@app.get("/api/floors/<int:floor_id>")
def get_floor(floor_id: int):
    with db() as con:
        f = con.execute("SELECT * FROM floors WHERE id=?", (floor_id,)).fetchone()
        if not f:
            return jsonify({"error": "Floor not found."}), 404
        pts = con.execute(
            "SELECT * FROM measurement_points WHERE floor_id=? ORDER BY created_at",
            (floor_id,)
        ).fetchall()
        aps = con.execute("SELECT * FROM access_points WHERE floor_id=?", (floor_id,)).fetchall()
        rooms = con.execute("SELECT * FROM rooms WHERE floor_id=? ORDER BY block_name, name", (floor_id,)).fetchall()

        # Attach latest measurement & multi-metric classification to each room/area
        room_data = []
        for r in rooms:
            latest_m = con.execute("""
                SELECT * FROM point_measurements WHERE room_id=?
                ORDER BY timestamp DESC LIMIT 1
            """, (r["id"],)).fetchone()
            if latest_m:
                classification = classify_area_status(
                    download_mbps=latest_m["download_mbps"],
                    upload_mbps=latest_m["upload_mbps"],
                    latency_ms=latest_m["latency_ms"],
                    jitter_ms=latest_m["jitter_ms"],
                    packet_loss_pct=latest_m["packet_loss"],
                    rssi_dbm=latest_m["rssi_dbm"],
                    signal_pct=latest_m["signal_percentage"]
                )
            else:
                classification = classify_area_status()

            room_data.append({
                **dict(r),
                "latest_measurement": dict(latest_m) if latest_m else None,
                "classification": classification
            })

        point_data = []
        for pt in pts:
            measurements = con.execute(
                "SELECT * FROM point_measurements WHERE point_id=? ORDER BY timestamp DESC LIMIT 10",
                (pt["id"],)
            ).fetchall()
            pt_meas = [dict(m) for m in measurements]
            pt_class = classify_area_status(
                download_mbps=pt_meas[0]["download_mbps"] if pt_meas else None,
                upload_mbps=pt_meas[0]["upload_mbps"] if pt_meas else None,
                latency_ms=pt_meas[0]["latency_ms"] if pt_meas else None,
                jitter_ms=pt_meas[0]["jitter_ms"] if pt_meas else None,
                packet_loss_pct=pt_meas[0]["packet_loss"] if pt_meas else None,
                rssi_dbm=pt_meas[0]["rssi_dbm"] if pt_meas else None,
                signal_pct=pt_meas[0]["signal_percentage"] if pt_meas else None,
            ) if pt_meas else None
            point_data.append({
                **dict(pt),
                "measurements": pt_meas,
                "classification": pt_class
            })

    return jsonify({
        **dict(f),
        "measurement_points": point_data,
        "access_points": [dict(a) for a in aps],
        "rooms": room_data,
    })


@app.put("/api/floors/<int:floor_id>")
def update_floor(floor_id: int):
    d = request.get_json(silent=True) or {}
    with db() as con:
        f = con.execute("SELECT * FROM floors WHERE id=?", (floor_id,)).fetchone()
        if not f:
            return jsonify({"error": "Floor not found."}), 404
        con.execute("""
            UPDATE floors SET floor_name=?, floor_number=?, description=?, layout_data=?
            WHERE id=?
        """, (
            d.get("floor_name", f["floor_name"]),
            parse_int(d.get("floor_number", f["floor_number"]), -10, 200) or f["floor_number"],
            d.get("description", f["description"]),
            d.get("layout_data", f["layout_data"]),
            floor_id
        ))
        updated = con.execute("SELECT * FROM floors WHERE id=?", (floor_id,)).fetchone()
    return jsonify(dict(updated))


@app.delete("/api/floors/<int:floor_id>")
def delete_floor(floor_id: int):
    with db() as con:
        f = con.execute("SELECT floor_plan_path FROM floors WHERE id=?", (floor_id,)).fetchone()
        if f and f["floor_plan_path"]:
            try:
                (BASE_DIR / "static" / f["floor_plan_path"]).unlink(missing_ok=True)
            except Exception:
                pass
        con.execute("DELETE FROM floors WHERE id=?", (floor_id,))
    return jsonify({"status": "deleted"})


# ---------------------------------------------------------------------------
# Floor Plan Upload, Optimization & Deletion
# ---------------------------------------------------------------------------

@app.post("/api/floors/<int:floor_id>/floorplan")
def upload_floorplan(floor_id: int):
    with db() as con:
        f = con.execute("SELECT * FROM floors WHERE id=?", (floor_id,)).fetchone()
        if not f:
            return jsonify({"error": "Floor not found."}), 404

    if "file" not in request.files:
        return jsonify({"error": "No file provided in upload."}), 400
    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "No file selected."}), 400

    suffix = Path(file.filename).suffix.lower()
    if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
        return jsonify({"error": "Unsupported image format. Please upload PNG, JPG, JPEG, or WebP."}), 400

    # Ensure uploads directory exists
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    safe_name = f"floor_{floor_id}_{int(time.time())}{suffix}"
    save_path = UPLOAD_DIR / safe_name

    width, height = None, None
    try:
        from PIL import Image
        with Image.open(file.stream) as img:
            # Convert RGBA/Palette to RGB if saving as JPEG, but keep PNG/WebP native
            orig_w, orig_h = img.size
            max_dim = 2048
            if orig_w > max_dim or orig_h > max_dim:
                img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            width, height = img.size
            img.save(str(save_path), optimize=True)
    except Exception as err:
        # Fallback to direct save if PIL resize fails
        file.seek(0)
        file.save(str(save_path))

    # Remove previous floor plan image if it exists
    if f["floor_plan_path"]:
        try:
            (BASE_DIR / "static" / f["floor_plan_path"]).unlink(missing_ok=True)
        except Exception:
            pass

    relative_path = f"uploads/{safe_name}"
    with db() as con:
        con.execute("""
            UPDATE floors SET floor_plan_path=?, floor_plan_width=?, floor_plan_height=?
            WHERE id=?
        """, (relative_path, width, height, floor_id))
        updated = con.execute("SELECT * FROM floors WHERE id=?", (floor_id,)).fetchone()

    return jsonify(dict(updated)), 200


@app.delete("/api/floors/<int:floor_id>/floorplan")
def delete_floorplan(floor_id: int):
    with db() as con:
        f = con.execute("SELECT * FROM floors WHERE id=?", (floor_id,)).fetchone()
        if not f:
            return jsonify({"error": "Floor not found."}), 404

        if f["floor_plan_path"]:
            try:
                (BASE_DIR / "static" / f["floor_plan_path"]).unlink(missing_ok=True)
            except Exception:
                pass

        con.execute("""
            UPDATE floors SET floor_plan_path=NULL, floor_plan_width=NULL, floor_plan_height=NULL
            WHERE id=?
        """, (floor_id,))
        updated = con.execute("SELECT * FROM floors WHERE id=?", (floor_id,)).fetchone()

    return jsonify(dict(updated)), 200


@app.put("/api/floors/<int:floor_id>/layout")
def save_floor_layout(floor_id: int):
    d = request.get_json(silent=True) or {}
    with db() as con:
        f = con.execute("SELECT id FROM floors WHERE id=?", (floor_id,)).fetchone()
        if not f:
            return jsonify({"error": "Floor not found."}), 404

        layout_json = json.dumps(d.get("layout", d))
        con.execute("UPDATE floors SET layout_data=? WHERE id=?", (layout_json, floor_id))
    return jsonify({"status": "saved", "floor_id": floor_id})


# ---------------------------------------------------------------------------
# Blocks & Areas (Rooms)
# ---------------------------------------------------------------------------

@app.post("/api/floors/<int:floor_id>/rooms")
def add_room(floor_id: int):
    d = request.get_json(silent=True) or {}
    name = str(d.get("name", "Area")).strip()
    if not name:
        return jsonify({"error": "Area name is required."}), 400

    room_type = str(d.get("room_type", "classroom")).strip()
    block_name = str(d.get("block_name", "Block A")).strip()
    notes = str(d.get("notes", "")).strip() or None

    try:
        x = float(d.get("x", 0.1))
        y = float(d.get("y", 0.1))
        w = float(d.get("w", 0.2))
        h = float(d.get("h", 0.15))
    except (ValueError, TypeError):
        x, y, w, h = 0.1, 0.1, 0.2, 0.15

    with db() as con:
        cur = con.execute("""
            INSERT INTO rooms (floor_id, name, room_type, block_name, notes, x, y, w, h, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (floor_id, name, room_type, block_name, notes, x, y, w, h, now()))
        room = con.execute("SELECT * FROM rooms WHERE id=?", (cur.lastrowid,)).fetchone()

    return jsonify(dict(room)), 201


@app.put("/api/rooms/<int:room_id>")
def update_room(room_id: int):
    d = request.get_json(silent=True) or {}
    with db() as con:
        r = con.execute("SELECT * FROM rooms WHERE id=?", (room_id,)).fetchone()
        if not r:
            return jsonify({"error": "Area not found."}), 404

        con.execute("""
            UPDATE rooms SET name=?, room_type=?, block_name=?, notes=?, x=?, y=?, w=?, h=?
            WHERE id=?
        """, (
            d.get("name", r["name"]),
            d.get("room_type", r["room_type"]),
            d.get("block_name", r["block_name"]),
            d.get("notes", r["notes"]),
            float(d.get("x", r["x"])),
            float(d.get("y", r["y"])),
            float(d.get("w", r["w"])),
            float(d.get("h", r["h"])),
            room_id
        ))
        updated = con.execute("SELECT * FROM rooms WHERE id=?", (room_id,)).fetchone()
    return jsonify(dict(updated))


@app.delete("/api/rooms/<int:room_id>")
def delete_room(room_id: int):
    with db() as con:
        con.execute("DELETE FROM rooms WHERE id=?", (room_id,))
    return jsonify({"status": "deleted"})


@app.get("/api/rooms/<int:room_id>/measurements")
def get_room_measurements(room_id: int):
    with db() as con:
        rows = con.execute("""
            SELECT * FROM point_measurements WHERE room_id=?
            ORDER BY timestamp DESC LIMIT 50
        """, (room_id,)).fetchall()
    return jsonify([dict(r) for r in rows])


@app.post("/api/rooms/<int:room_id>/test")
def test_room(room_id: int):
    """
    Location-Based Network Test:
    User stands in this designated block/area and clicks 'Start Network Test'.
    Measures live Wi-Fi telemetry + gateway latency + packet loss + speed throughput.
    """
    with db() as con:
        room = con.execute("""
            SELECT r.*, f.floor_name, f.building_id
            FROM rooms r
            JOIN floors f ON r.floor_id = f.id
            WHERE r.id=?
        """, (room_id,)).fetchone()
        if not room:
            return jsonify({"error": "Area not found."}), 404

    # Live hardware & network probe
    network = parse_wifi_interface()
    gw = network.get("gateway")
    gw_probe = ping_host(validate_host(gw), count=4) if gw else {"avg_ms": None, "packet_loss_pct": None, "jitter_ms": None}

    # Retrieve latest speed test for throughput comparison
    with db() as con:
        latest_speed = con.execute("SELECT * FROM speed_tests ORDER BY timestamp DESC LIMIT 1").fetchone()

    dl = latest_speed["download_mbps"] if latest_speed else None
    ul = latest_speed["upload_mbps"] if latest_speed else None
    lat = gw_probe.get("avg_ms") or (latest_speed["idle_latency_ms"] if latest_speed else None)
    jitter = gw_probe.get("jitter_ms") or (latest_speed["jitter_ms"] if latest_speed else None)
    loss = gw_probe.get("packet_loss_pct") or (latest_speed["packet_loss_pct"] if latest_speed else None)

    health = compute_health_score(
        download_mbps=dl,
        upload_mbps=ul,
        latency_ms=lat,
        jitter_ms=jitter,
        packet_loss_pct=loss,
        rssi_dbm=network.get("rssi_dbm"),
        signal_pct=network.get("signal_percentage")
    )

    # Calculate center coordinates of this room for the floor heatmap
    center_x = min(1.0, max(0.0, float(room["x"]) + float(room["w"]) / 2))
    center_y = min(1.0, max(0.0, float(room["y"]) + float(room["h"]) / 2))

    with db() as con:
        pt = con.execute("SELECT id FROM measurement_points WHERE room_id=?", (room_id,)).fetchone()
        if not pt:
            cur = con.execute("""
                INSERT INTO measurement_points (floor_id, x, y, label, room_id, created_at)
                VALUES (?,?,?,?,?,?)
            """, (room["floor_id"], center_x, center_y, room["name"], room_id, now()))
            pt_id = cur.lastrowid
        else:
            pt_id = pt["id"]

        cur = con.execute("""
            INSERT INTO point_measurements
            (point_id, room_id, ssid, bssid, signal_percentage, rssi_dbm, frequency_band, channel, channel_width,
             link_speed_mbps, download_mbps, upload_mbps, latency_ms, jitter_ms, packet_loss, health_score, health_grade, timestamp)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            pt_id, room_id, network.get("ssid"), network.get("bssid"),
            network.get("signal_percentage"), network.get("rssi_dbm"),
            network.get("frequency_band"), network.get("channel"), network.get("channel_width"),
            network.get("link_speed_mbps"), dl, ul,
            lat, jitter, loss, health.get("score"), health.get("grade"), now()
        ))
        m = con.execute("SELECT * FROM point_measurements WHERE id=?", (cur.lastrowid,)).fetchone()

        classification = classify_area_status(
            download_mbps=dl,
            upload_mbps=ul,
            latency_ms=lat,
            jitter_ms=jitter,
            packet_loss_pct=loss,
            rssi_dbm=network.get("rssi_dbm"),
            signal_pct=network.get("signal_percentage")
        )

    return jsonify({
        "room": dict(room),
        "measurement": dict(m),
        "health": health,
        "classification": classification,
        "network": network,
        "status": "success"
    }), 201


# ---------------------------------------------------------------------------
# Measurement Points & Heatmap Data
# ---------------------------------------------------------------------------

@app.post("/api/floors/<int:floor_id>/points")
def add_measurement_point(floor_id: int):
    d = request.get_json(silent=True) or {}
    try:
        x, y = float(d["x"]), float(d["y"])
    except (KeyError, ValueError, TypeError):
        return jsonify({"error": "x and y coordinates (0.0–1.0 relative) are required."}), 400
    if not (0 <= x <= 1 and 0 <= y <= 1):
        return jsonify({"error": "x and y must be in range 0.0 to 1.0."}), 400

    room_id = parse_int(d.get("room_id"), 1, 1000000)

    with db() as con:
        f = con.execute("SELECT id FROM floors WHERE id=?", (floor_id,)).fetchone()
        if not f:
            return jsonify({"error": "Floor not found."}), 404
        cur = con.execute("""
            INSERT INTO measurement_points (floor_id, room_id, x, y, label, created_at)
            VALUES (?,?,?,?,?,?)
        """, (floor_id, room_id, x, y, d.get("label"), now()))
        pt = con.execute("SELECT * FROM measurement_points WHERE id=?", (cur.lastrowid,)).fetchone()
    return jsonify(dict(pt)), 201


@app.delete("/api/points/<int:point_id>")
def delete_point(point_id: int):
    with db() as con:
        con.execute("DELETE FROM measurement_points WHERE id=?", (point_id,))
    return jsonify({"status": "deleted"})


@app.post("/api/points/<int:point_id>/measure")
def measure_point(point_id: int):
    """Take a live Wi-Fi measurement at this specific floor-plan point."""
    d = request.get_json(silent=True) or {}
    with db() as con:
        pt = con.execute("SELECT * FROM measurement_points WHERE id=?", (point_id,)).fetchone()
        if not pt:
            return jsonify({"error": "Measurement point not found."}), 404

    network = parse_wifi_interface()
    gw = network.get("gateway")
    gw_probe = ping_host(validate_host(gw), count=4) if gw else {"avg_ms": None, "packet_loss_pct": None, "jitter_ms": None}

    with db() as con:
        latest_speed = con.execute("SELECT * FROM speed_tests ORDER BY timestamp DESC LIMIT 1").fetchone()

    dl = d.get("download_mbps") or (latest_speed["download_mbps"] if latest_speed else None)
    ul = d.get("upload_mbps") or (latest_speed["upload_mbps"] if latest_speed else None)
    lat = gw_probe.get("avg_ms")
    jitter = gw_probe.get("jitter_ms")
    loss = gw_probe.get("packet_loss_pct")

    health = compute_health_score(
        download_mbps=dl,
        upload_mbps=ul,
        latency_ms=lat,
        jitter_ms=jitter,
        packet_loss_pct=loss,
        rssi_dbm=network.get("rssi_dbm"),
        signal_pct=network.get("signal_percentage")
    )

    with db() as con:
        cur = con.execute("""
            INSERT INTO point_measurements
            (point_id, room_id, ssid, bssid, signal_percentage, rssi_dbm, frequency_band, channel, channel_width,
             link_speed_mbps, download_mbps, upload_mbps, latency_ms, jitter_ms, packet_loss, health_score, health_grade, timestamp)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            point_id, pt["room_id"], network.get("ssid"), network.get("bssid"),
            network.get("signal_percentage"), network.get("rssi_dbm"),
            network.get("frequency_band"), network.get("channel"), network.get("channel_width"),
            network.get("link_speed_mbps"), dl, ul,
            lat, jitter, loss, health.get("score"), health.get("grade"),
            now(),
        ))
        m = con.execute("SELECT * FROM point_measurements WHERE id=?", (cur.lastrowid,)).fetchone()
    return jsonify({"measurement": dict(m), "network": network, "health": health}), 201


@app.get("/api/floors/<int:floor_id>/heatmap-data")
def floor_heatmap_data(floor_id: int):
    """
    Returns all measurement points and room areas for the floor with selected metric.
    Default metric: 'health' (Overall Network Experience Score).
    Metrics supported: health, rssi, signal, download, upload, latency, jitter, loss.
    """
    metric = request.args.get("metric", "health").lower().strip()
    with db() as con:
        pts = con.execute("""
            SELECT mp.*, r.name as room_name, r.block_name, r.room_type
            FROM measurement_points mp
            LEFT JOIN rooms r ON mp.room_id = r.id
            WHERE mp.floor_id=?
        """, (floor_id,)).fetchall()

        result = []
        for pt in pts:
            latest = con.execute("""
                SELECT * FROM point_measurements WHERE point_id=?
                ORDER BY timestamp DESC LIMIT 1
            """, (pt["id"],)).fetchone()

            if latest:
                val = None
                if metric in ("health", "experience"):
                    val = latest["health_score"]
                elif metric == "rssi":
                    val = latest["rssi_dbm"] if latest["rssi_dbm"] is not None else latest["signal_percentage"]
                elif metric == "signal":
                    val = latest["signal_percentage"]
                elif metric == "download":
                    val = latest["download_mbps"]
                elif metric == "upload":
                    val = latest["upload_mbps"]
                elif metric == "latency":
                    val = latest["latency_ms"]
                elif metric == "jitter":
                    val = latest["jitter_ms"]
                elif metric == "loss":
                    val = latest["packet_loss"]

                classification = classify_area_status(
                    download_mbps=latest["download_mbps"],
                    upload_mbps=latest["upload_mbps"],
                    latency_ms=latest["latency_ms"],
                    jitter_ms=latest["jitter_ms"],
                    packet_loss_pct=latest["packet_loss"],
                    rssi_dbm=latest["rssi_dbm"],
                    signal_pct=latest["signal_percentage"]
                )

                result.append({
                    "id": pt["id"],
                    "x": pt["x"],
                    "y": pt["y"],
                    "label": pt["label"] or pt["room_name"] or f"Point #{pt['id']}",
                    "room_id": pt["room_id"],
                    "room_name": pt["room_name"],
                    "block_name": pt["block_name"] or "Main",
                    "room_type": pt["room_type"] or "area",
                    "value": val,
                    "metric": metric,
                    "rssi_dbm": latest["rssi_dbm"],
                    "signal_percentage": latest["signal_percentage"],
                    "download_mbps": latest["download_mbps"],
                    "upload_mbps": latest["upload_mbps"],
                    "latency_ms": latest["latency_ms"],
                    "jitter_ms": latest["jitter_ms"],
                    "packet_loss": latest["packet_loss"],
                    "health_score": latest["health_score"],
                    "health_grade": latest["health_grade"],
                    "frequency_band": latest["frequency_band"],
                    "timestamp": latest["timestamp"],
                    "classification": classification,
                })

    return jsonify({"points": result, "metric": metric})


# ---------------------------------------------------------------------------
# Access Points
# ---------------------------------------------------------------------------

@app.post("/api/floors/<int:floor_id>/access-points")
def add_access_point(floor_id: int):
    d = request.get_json(silent=True) or {}
    try:
        x, y = float(d["x"]), float(d["y"])
    except (KeyError, ValueError, TypeError):
        return jsonify({"error": "x and y are required."}), 400
    with db() as con:
        cur = con.execute("""
            INSERT INTO access_points (floor_id, bssid, ssid, x, y, label, created_at)
            VALUES (?,?,?,?,?,?,?)
        """, (floor_id, d.get("bssid"), d.get("ssid"), x, y, d.get("label"), now()))
        ap = con.execute("SELECT * FROM access_points WHERE id=?", (cur.lastrowid,)).fetchone()
    return jsonify(dict(ap)), 201


@app.delete("/api/access-points/<int:ap_id>")
def delete_access_point(ap_id: int):
    with db() as con:
        con.execute("DELETE FROM access_points WHERE id=?", (ap_id,))
    return jsonify({"status": "deleted"})


# ---------------------------------------------------------------------------
# AI Area Diagnosis Integration
# ---------------------------------------------------------------------------

@app.post("/api/ai/analyze-area/<int:room_id>")
def ai_analyze_area(room_id: int):
    """
    Connects area measurements to the existing AI Network Analyst.
    Provides structured diagnosis: Issue → Evidence → Probable Causes → Improvement Plan.
    """
    with db() as con:
        room = con.execute("""
            SELECT r.*, f.floor_name, f.floor_number, b.name as building_name, b.building_type
            FROM rooms r
            JOIN floors f ON r.floor_id = f.id
            JOIN buildings b ON f.building_id = b.id
            WHERE r.id=?
        """, (room_id,)).fetchone()
        if not room:
            return jsonify({"error": "Area not found."}), 404

        measurements = con.execute("""
            SELECT * FROM point_measurements WHERE room_id=? ORDER BY timestamp DESC LIMIT 5
        """, (room_id,)).fetchall()

    if not measurements:
        question = (
            f"Explain how to optimize Wi-Fi coverage for '{room['name']}' ({room['block_name']} / {room['room_type']}) "
            f"on {room['floor_name']} in {room['building_name']}. No measurements have been recorded yet in this area."
        )
    else:
        latest = dict(measurements[0])
        sig = f"{latest['rssi_dbm']} dBm" if latest.get("rssi_dbm") is not None else f"{latest.get('signal_percentage')}%"
        question = (
            f"Perform a professional Wi-Fi diagnosis for area '{room['name']}' (Block: {room['block_name']}, Type: {room['room_type']}) "
            f"on {room['floor_name']} of building '{room['building_name']}'.\n"
            f"Latest telemetry readings:\n"
            f"- Signal: {sig}\n"
            f"- Frequency Band: {latest.get('frequency_band') or 'Not reported'}\n"
            f"- Wi-Fi PHY Link Speed: {latest.get('link_speed_mbps')} Mbps\n"
            f"- Measured Download: {latest.get('download_mbps')} Mbps, Upload: {latest.get('upload_mbps')} Mbps\n"
            f"- Gateway Latency: {latest.get('latency_ms')} ms, Jitter: {latest.get('jitter_ms')} ms\n"
            f"- Packet Loss: {latest.get('packet_loss')}%\n"
            f"- Health Score: {latest.get('health_score')}/100 ({latest.get('health_grade')})\n"
            f"Please diagnose the primary bottleneck, analyze potential physical/architectural causes, and suggest concrete fixes."
        )

    context = {
        "area": dict(room),
        "recent_measurements": [dict(m) for m in measurements],
        "wifi": parse_wifi_interface(),
    }
    result = ai_analyze(question, context)
    return jsonify({
        "area": dict(room),
        "analysis": result["answer"],
        "diagnosis": result["answer"],
        "model_used": result["model_used"],
        "is_fallback": result["is_fallback"]
    })


# ---------------------------------------------------------------------------
# Multi-Floor Building Heatmap & Facility AI Assessments
# ---------------------------------------------------------------------------

@app.get("/api/buildings/<int:building_id>/heatmap-data")
def building_heatmap_data(building_id: int):
    """
    Returns combined multi-floor heatmap dataset for the entire building.
    Includes all floors, their respective layouts, measurement points with selected metric,
    and floor-level status indicators (Good / Moderate / Weak / Untested).
    """
    metric = request.args.get("metric", "rssi")
    with db() as con:
        b = con.execute("SELECT * FROM buildings WHERE id=?", (building_id,)).fetchone()
        if not b:
            return jsonify({"error": "Building not found."}), 404

        floors = con.execute("SELECT * FROM floors WHERE building_id=? ORDER BY floor_number DESC", (building_id,)).fetchall()
        floor_data = []

        total_pts = 0
        total_tests = 0

        for f in floors:
            f_id = f["id"]
            pts = con.execute("""
                SELECT mp.*, r.name as room_name, r.block_name, r.room_type
                FROM measurement_points mp
                LEFT JOIN rooms r ON mp.room_id = r.id
                WHERE mp.floor_id=?
            """, (f_id,)).fetchall()

            rooms = con.execute("SELECT * FROM rooms WHERE floor_id=?", (f_id,)).fetchall()
            aps = con.execute("SELECT * FROM access_points WHERE floor_id=?", (f_id,)).fetchall()

            pt_list = []
            f_vals = []
            for pt in pts:
                latest = con.execute("""
                    SELECT * FROM point_measurements WHERE point_id=?
                    ORDER BY timestamp DESC LIMIT 1
                """, (pt["id"],)).fetchone()

                if latest:
                    total_tests += 1
                    val = None
                    if metric == "rssi":
                        val = latest["rssi_dbm"] if latest["rssi_dbm"] is not None else latest["signal_percentage"]
                    elif metric == "signal":
                        val = latest["signal_percentage"]
                    elif metric == "download":
                        val = latest["download_mbps"]
                    elif metric == "upload":
                        val = latest["upload_mbps"]
                    elif metric == "latency":
                        val = latest["latency_ms"]
                    elif metric == "loss":
                        val = latest["packet_loss"]
                    elif metric == "health":
                        val = latest["health_score"]

                    if val is not None:
                        f_vals.append(val)

                    pt_list.append({
                        "id": pt["id"],
                        "x": pt["x"],
                        "y": pt["y"],
                        "label": pt["label"] or pt["room_name"] or f"Point #{pt['id']}",
                        "room_name": pt["room_name"],
                        "block_name": pt["block_name"],
                        "room_type": pt["room_type"],
                        "value": val,
                        "health_score": latest["health_score"],
                        "health_grade": latest["health_grade"],
                        "timestamp": latest["timestamp"]
                    })
                else:
                    pt_list.append({
                        "id": pt["id"],
                        "x": pt["x"],
                        "y": pt["y"],
                        "label": pt["label"] or pt["room_name"] or f"Point #{pt['id']}",
                        "room_name": pt["room_name"],
                        "block_name": pt["block_name"],
                        "room_type": pt["room_type"],
                        "value": None,
                        "health_score": None,
                        "health_grade": None,
                        "timestamp": None
                    })

            # Calculate floor coverage status from real measurements
            floor_stats = con.execute("""
                SELECT AVG(pm.download_mbps) as avg_dl,
                       AVG(pm.upload_mbps) as avg_ul,
                       AVG(pm.latency_ms) as avg_lat,
                       AVG(pm.signal_percentage) as avg_sig,
                       AVG(pm.rssi_dbm) as avg_rssi,
                       COUNT(CASE WHEN pm.rssi_dbm <= -80 OR pm.signal_percentage < 30 OR pm.packet_loss > 5 THEN 1 END) as dead_count,
                       COUNT(CASE WHEN (pm.rssi_dbm > -75 OR pm.signal_percentage >= 50) THEN 1 END) as good_count,
                       COUNT(*) as total_m
                FROM point_measurements pm
                JOIN measurement_points mp ON pm.point_id = mp.id
                WHERE mp.floor_id=?
            """, (f_id,)).fetchone()

            t_count = floor_stats["total_m"] or 0
            if t_count == 0:
                coverage_status = "Untested"
                health_grade = None
                health_score = None
                cov_pct = None
            else:
                good_c = floor_stats["good_count"] or 0
                cov_pct = round((good_c / t_count * 100), 1)
                f_rssi = floor_stats["avg_rssi"]
                f_sig = floor_stats["avg_sig"]
                f_lat = floor_stats["avg_lat"]
                f_dl = floor_stats["avg_dl"]

                f_health = compute_health_score(
                    download_mbps=f_dl,
                    upload_mbps=floor_stats["avg_ul"],
                    latency_ms=f_lat,
                    rssi_dbm=round(f_rssi) if f_rssi is not None else None,
                    signal_pct=round(f_sig) if f_sig is not None else None
                )
                health_score = f_health.get("score")
                health_grade = f_health.get("grade")

                if health_score is not None:
                    if health_score >= 80:
                        coverage_status = "Good"
                    elif health_score >= 60:
                        coverage_status = "Moderate"
                    elif health_score >= 40:
                        coverage_status = "Needs Improvement"
                    else:
                        coverage_status = "Weak"
                else:
                    coverage_status = "Moderate"

            total_pts += len(pts)
            floor_data.append({
                "floor_id": f_id,
                "floor_name": f["floor_name"],
                "floor_number": f["floor_number"],
                "description": f["description"],
                "floor_plan_path": f["floor_plan_path"],
                "layout_data": json.loads(f["layout_data"]) if f["layout_data"] else None,
                "rooms": [dict(r) for r in rooms],
                "access_points": [dict(ap) for ap in aps],
                "points": pt_list,
                "coverage_status": coverage_status,
                "coverage_pct": cov_pct,
                "health_score": health_score,
                "health_grade": health_grade,
                "dead_zones": floor_stats["dead_count"] or 0,
                "point_count": len(pts),
                "measurement_count": t_count,
                "avg_value": round(sum(f_vals) / len(f_vals), 1) if f_vals else None,
                "avg_download": round(floor_stats["avg_dl"], 1) if floor_stats["avg_dl"] is not None else None,
                "avg_latency": round(floor_stats["avg_lat"], 1) if floor_stats["avg_lat"] is not None else None,
                "avg_rssi": round(floor_stats["avg_rssi"], 1) if floor_stats["avg_rssi"] is not None else None,
                "avg_signal": round(floor_stats["avg_sig"], 1) if floor_stats["avg_sig"] is not None else None
            })

    return jsonify({
        "building_id": building_id,
        "building_name": b["name"],
        "metric": metric,
        "total_floors": len(floors),
        "total_points": total_pts,
        "total_measurements": total_tests,
        "floors": floor_data
    })


@app.post("/api/floors/<int:floor_id>/ai-analyze")
def ai_analyze_floor(floor_id: int):
    """
    Produces a comprehensive, structured AI floor assessment.
    Analyzes all real measurements for the floor and stores the assessment.
    """
    with db() as con:
        f = con.execute("""
            SELECT f.*, b.name as building_name, b.building_type
            FROM floors f
            JOIN buildings b ON f.building_id = b.id
            WHERE f.id=?
        """, (floor_id,)).fetchone()
        if not f:
            return jsonify({"error": "Floor not found."}), 404

        rooms = con.execute("SELECT * FROM rooms WHERE floor_id=?", (floor_id,)).fetchall()
        measurements = con.execute("""
            SELECT pm.*, mp.label as point_label, r.name as room_name, r.block_name, r.room_type
            FROM point_measurements pm
            JOIN measurement_points mp ON pm.point_id = mp.id
            LEFT JOIN rooms r ON pm.room_id = r.id
            WHERE mp.floor_id=?
            ORDER BY pm.timestamp DESC
        """, (floor_id,)).fetchall()

    m_count = len(measurements)
    all_dls = [m["download_mbps"] for m in measurements if m["download_mbps"] is not None]
    all_uls = [m["upload_mbps"] for m in measurements if m["upload_mbps"] is not None]
    all_lats = [m["latency_ms"] for m in measurements if m["latency_ms"] is not None]
    all_jits = [m["jitter_ms"] for m in measurements if m["jitter_ms"] is not None]
    all_losses = [m["packet_loss"] for m in measurements if m["packet_loss"] is not None]
    all_rssis = [m["rssi_dbm"] for m in measurements if m["rssi_dbm"] is not None]
    all_sigs = [m["signal_percentage"] for m in measurements if m["signal_percentage"] is not None]

    avg_dl = round(sum(all_dls) / len(all_dls), 1) if all_dls else None
    avg_ul = round(sum(all_uls) / len(all_uls), 1) if all_uls else None
    avg_lat = round(sum(all_lats) / len(all_lats), 1) if all_lats else None
    avg_jit = round(sum(all_jits) / len(all_jits), 1) if all_jits else None
    avg_loss = round(sum(all_losses) / len(all_losses), 1) if all_losses else None
    avg_rssi = round(sum(all_rssis) / len(all_rssis), 1) if all_rssis else None
    avg_sig = round(sum(all_sigs) / len(all_sigs), 1) if all_sigs else None

    good_sigs = len([s for s in all_sigs if s >= 60]) + len([r for r in all_rssis if r >= -65])
    mod_sigs = len([s for s in all_sigs if 40 <= s < 60]) + len([r for r in all_rssis if -75 <= r < -65])
    weak_sigs = len([s for s in all_sigs if 20 <= s < 40]) + len([r for r in all_rssis if -85 <= r < -75])
    dead_sigs = len([s for s in all_sigs if s < 20]) + len([r for r in all_rssis if r < -85])
    total_sig_samples = max(1, len(all_sigs) + len(all_rssis))

    sig_dist = {
        "good_pct": round(good_sigs / total_sig_samples * 100),
        "moderate_pct": round(mod_sigs / total_sig_samples * 100),
        "weak_pct": round(weak_sigs / total_sig_samples * 100),
        "dead_pct": round(dead_sigs / total_sig_samples * 100)
    }

    rooms_summary = []
    tested_room_ids = set()
    for r in rooms:
        with db() as con:
            latest_m = con.execute("""
                SELECT * FROM point_measurements WHERE room_id=? ORDER BY timestamp DESC LIMIT 1
            """, (r["id"],)).fetchone()

        if latest_m:
            tested_room_ids.add(r["id"])
            sig_val = f"{latest_m['rssi_dbm']} dBm" if latest_m["rssi_dbm"] is not None else (f"{latest_m['signal_percentage']}%" if latest_m["signal_percentage"] is not None else "N/A")
            clf = classify_area_status(
                download_mbps=latest_m["download_mbps"],
                upload_mbps=latest_m["upload_mbps"],
                latency_ms=latest_m["latency_ms"],
                jitter_ms=latest_m["jitter_ms"],
                packet_loss_pct=latest_m["packet_loss"],
                rssi_dbm=latest_m["rssi_dbm"],
                signal_pct=latest_m["signal_percentage"]
            )
            is_dz = clf["is_potential_dead_zone"]
            rooms_summary.append({
                "id": r["id"],
                "name": r["name"],
                "block_name": r["block_name"] or "Main",
                "room_type": r["room_type"] or "area",
                "signal": sig_val,
                "signal_percentage": latest_m["signal_percentage"],
                "download": latest_m["download_mbps"],
                "upload": latest_m["upload_mbps"],
                "latency": latest_m["latency_ms"],
                "jitter": latest_m["jitter_ms"],
                "packet_loss": latest_m["packet_loss"],
                "health_score": clf["health_score"] if clf["health_score"] is not None else latest_m["health_score"],
                "grade": clf["health_grade"] if clf["health_grade"] is not None else latest_m["health_grade"],
                "status": clf["status"],
                "status_category": clf["status_category"],
                "diagnosis": clf["diagnosis"],
                "is_dead_zone": is_dz,
                "classification": clf
            })
        else:
            rooms_summary.append({
                "id": r["id"],
                "name": r["name"],
                "block_name": r["block_name"] or "Main",
                "room_type": r["room_type"] or "area",
                "signal": "Untested",
                "signal_percentage": None,
                "download": None,
                "upload": None,
                "latency": None,
                "jitter": None,
                "packet_loss": None,
                "health_score": None,
                "grade": None,
                "status": "Untested",
                "status_category": "untested",
                "diagnosis": "No physical measurement data recorded for this area.",
                "is_dead_zone": False,
                "classification": {"status": "Untested", "is_potential_dead_zone": False}
            })

    dead_zones = [r for r in rooms_summary if r["is_dead_zone"]]

    floor_health = compute_health_score(
        download_mbps=avg_dl,
        upload_mbps=avg_ul,
        latency_ms=avg_lat,
        jitter_ms=avg_jit,
        packet_loss_pct=avg_loss,
        rssi_dbm=round(avg_rssi) if avg_rssi is not None else None,
        signal_pct=round(avg_sig) if avg_sig is not None else None
    )

    floor_analysis_data = {
        "floor_id": floor_id,
        "floor_name": f["floor_name"],
        "floor_number": f["floor_number"],
        "building_name": f["building_name"],
        "building_type": f["building_type"],
        "total_rooms": len(rooms),
        "tested_rooms": len(tested_room_ids),
        "measurement_count": m_count,
        "avg_download": avg_dl,
        "avg_upload": avg_ul,
        "avg_latency": avg_lat,
        "avg_jitter": avg_jit,
        "avg_loss": avg_loss,
        "avg_rssi": avg_rssi,
        "avg_signal": avg_sig,
        "health_score": floor_health.get("score"),
        "health_grade": floor_health.get("grade"),
        "signal_distribution": sig_dist,
        "rooms_summary": rooms_summary,
        "dead_zones": dead_zones
    }

    question = (
        f"Perform an exhaustive technical Wi-Fi and network intelligence analysis for '{f['floor_name']}' (Level {f['floor_number']}) "
        f"of building '{f['building_name']}'.\n"
        f"Strictly format your response with the following 9 numbered sections:\n"
        f"1. Overall floor network condition\n"
        f"2. Network health score\n"
        f"3. Areas performing well\n"
        f"4. Areas performing poorly\n"
        f"5. Potential dead zones\n"
        f"6. Likely causes of poor performance\n"
        f"7. Recommended improvements\n"
        f"8. Additional tests required\n"
        f"9. Confidence level\n"
        f"Base your analysis solely on the actual measurements provided."
    )

    context = {
        "floor_analysis_data": floor_analysis_data,
        "wifi": parse_wifi_interface()
    }

    ai_res = ai_analyze(question, context)

    score_val = floor_health.get("score")
    overall_status = "Optimal" if (score_val and score_val >= 80) else ("Good" if (score_val and score_val >= 65) else ("Needs Improvement" if (score_val and score_val >= 45) else "Critical Deficit"))
    confidence_level = "High" if m_count >= 5 else ("Moderate" if m_count >= 2 else "Preliminary / Low")

    with db() as con:
        cur = con.execute("""
            INSERT INTO facility_ai_assessments
            (building_id, floor_id, scope, overall_status, health_score, confidence_level,
             analysis_text, measurement_snapshot, measurement_count, model_used, is_fallback, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            f["building_id"], floor_id, "floor", overall_status, score_val, confidence_level,
            ai_res["answer"], json.dumps(floor_analysis_data), m_count, ai_res["model_used"],
            1 if ai_res.get("is_fallback") else 0, now()
        ))
        assessment_id = cur.lastrowid
        saved_rec = con.execute("SELECT * FROM facility_ai_assessments WHERE id=?", (assessment_id,)).fetchone()

    return jsonify({
        "status": "success",
        "assessment": dict(saved_rec),
        "floor_data": floor_analysis_data
    }), 201


@app.get("/api/floors/<int:floor_id>/ai-history")
def floor_ai_history(floor_id: int):
    with db() as con:
        records = con.execute("""
            SELECT * FROM facility_ai_assessments
            WHERE floor_id=? AND scope='floor'
            ORDER BY created_at DESC LIMIT 20
        """, (floor_id,)).fetchall()
    return jsonify({"history": [dict(r) for r in records]})


@app.post("/api/buildings/<int:building_id>/ai-analyze")
def ai_analyze_building(building_id: int):
    """
    Produces a comprehensive, comparative building-wide AI network assessment.
    Aggregates all floors, identifies disparities, coverage problems, and action plans.
    """
    with db() as con:
        b = con.execute("SELECT * FROM buildings WHERE id=?", (building_id,)).fetchone()
        if not b:
            return jsonify({"error": "Building not found."}), 404

        floors = con.execute("SELECT * FROM floors WHERE building_id=? ORDER BY floor_number DESC", (building_id,)).fetchall()
        floor_summaries = []
        total_pts = 0
        total_tests = 0
        all_dls, all_uls, all_lats, all_sigs = [], [], [], []

        dead_zones = []
        signal_warnings = []
        performance_issues = []

        for f in floors:
            f_id = f["id"]
            pts = con.execute("SELECT id FROM measurement_points WHERE floor_id=?", (f_id,)).fetchall()
            stats = con.execute("""
                SELECT AVG(pm.download_mbps) as avg_dl,
                       AVG(pm.upload_mbps) as avg_ul,
                       AVG(pm.latency_ms) as avg_lat,
                       AVG(pm.signal_percentage) as avg_sig,
                       AVG(pm.rssi_dbm) as avg_rssi,
                       COUNT(CASE WHEN (pm.rssi_dbm > -75 OR pm.signal_percentage >= 50) THEN 1 END) as good_count,
                       COUNT(*) as total_m
                FROM point_measurements pm
                JOIN measurement_points mp ON pm.point_id = mp.id
                WHERE mp.floor_id=?
            """, (f_id,)).fetchone()

            t_count = stats["total_m"] or 0
            total_tests += t_count
            total_pts += len(pts)

            if stats["avg_dl"] is not None: all_dls.append(stats["avg_dl"])
            if stats["avg_ul"] is not None: all_uls.append(stats["avg_ul"])
            if stats["avg_lat"] is not None: all_lats.append(stats["avg_lat"])
            if stats["avg_sig"] is not None: all_sigs.append(stats["avg_sig"])

            # Evaluate rooms for dead zones vs warnings vs performance issues using multi-metric logic
            floor_rooms = con.execute("SELECT id, name, block_name, room_type FROM rooms WHERE floor_id=?", (f_id,)).fetchall()
            floor_dead_count = 0
            for r in floor_rooms:
                lm = con.execute("SELECT * FROM point_measurements WHERE room_id=? ORDER BY timestamp DESC LIMIT 1", (r["id"],)).fetchone()
                if lm:
                    clf = classify_area_status(
                        download_mbps=lm["download_mbps"],
                        upload_mbps=lm["upload_mbps"],
                        latency_ms=lm["latency_ms"],
                        jitter_ms=lm["jitter_ms"],
                        packet_loss_pct=lm["packet_loss"],
                        rssi_dbm=lm["rssi_dbm"],
                        signal_pct=lm["signal_percentage"]
                    )
                    sig_label = f"{lm['rssi_dbm']} dBm" if lm["rssi_dbm"] is not None else (f"{lm['signal_percentage']}%" if lm["signal_percentage"] is not None else "N/A")
                    if clf["is_potential_dead_zone"]:
                        floor_dead_count += 1
                        dead_zones.append({
                            "floor_name": f["floor_name"],
                            "block_name": r["block_name"] or "Main",
                            "room_name": r["name"],
                            "signal": sig_label,
                            "latency": f"{lm['latency_ms']} ms" if lm["latency_ms"] is not None else "N/A",
                            "download": f"{lm['download_mbps']} Mbps" if lm["download_mbps"] is not None else "N/A",
                            "diagnosis": clf["diagnosis"]
                        })
                    elif clf["is_signal_warning"]:
                        signal_warnings.append({
                            "floor_name": f["floor_name"],
                            "block_name": r["block_name"] or "Main",
                            "room_name": r["name"],
                            "signal": sig_label,
                            "download": f"{lm['download_mbps']} Mbps" if lm["download_mbps"] is not None else "N/A",
                            "status": clf["status"]
                        })
                    elif clf["is_performance_issue"]:
                        performance_issues.append({
                            "floor_name": f["floor_name"],
                            "block_name": r["block_name"] or "Main",
                            "room_name": r["name"],
                            "signal": sig_label,
                            "latency": f"{lm['latency_ms']} ms" if lm["latency_ms"] is not None else "N/A",
                            "status": clf["status"]
                        })

            f_health = compute_health_score(
                download_mbps=stats["avg_dl"],
                upload_mbps=stats["avg_ul"],
                latency_ms=stats["avg_lat"],
                rssi_dbm=round(stats["avg_rssi"]) if stats["avg_rssi"] is not None else None,
                signal_pct=round(stats["avg_sig"]) if stats["avg_sig"] is not None else None
            )

            cov = round(stats["good_count"] / t_count * 100, 1) if t_count > 0 else 0
            floor_summaries.append({
                "floor_id": f_id,
                "floor_name": f["floor_name"],
                "floor_number": f["floor_number"],
                "measurement_count": t_count,
                "point_count": len(pts),
                "avg_download": round(stats["avg_dl"], 1) if stats["avg_dl"] is not None else None,
                "avg_upload": round(stats["avg_ul"], 1) if stats["avg_ul"] is not None else None,
                "avg_latency": round(stats["avg_lat"], 1) if stats["avg_lat"] is not None else None,
                "avg_signal": round(stats["avg_sig"], 1) if stats["avg_sig"] is not None else None,
                "coverage_pct": cov,
                "dead_zones": floor_dead_count,
                "health_score": f_health.get("score"),
                "health_grade": f_health.get("grade")
            })

    building_avg_dl = round(sum(all_dls) / len(all_dls), 1) if all_dls else None
    building_avg_ul = round(sum(all_uls) / len(all_uls), 1) if all_uls else None
    building_avg_lat = round(sum(all_lats) / len(all_lats), 1) if all_lats else None
    building_avg_sig = round(sum(all_sigs) / len(all_sigs), 1) if all_sigs else None

    bldg_health = compute_health_score(
        download_mbps=building_avg_dl,
        upload_mbps=building_avg_ul,
        latency_ms=building_avg_lat,
        signal_pct=round(building_avg_sig) if building_avg_sig is not None else None
    )

    tested_f_count = len([f for f in floor_summaries if f["measurement_count"] > 0])
    cov_sum = sum(f["coverage_pct"] for f in floor_summaries if f["measurement_count"] > 0)
    overall_cov = round(cov_sum / tested_f_count, 1) if tested_f_count > 0 else 0

    building_analysis_data = {
        "building_id": building_id,
        "building_name": b["name"],
        "building_type": b["building_type"] or "facility",
        "address": b["address"],
        "total_floors": len(floors),
        "tested_floors": tested_f_count,
        "total_rooms": sum(f.get("point_count", 0) for f in floor_summaries),
        "total_points": total_pts,
        "total_measurements": total_tests,
        "health_score": bldg_health.get("score"),
        "health_grade": bldg_health.get("grade"),
        "coverage_pct": overall_cov,
        "avg_download": building_avg_dl,
        "avg_upload": building_avg_ul,
        "avg_latency": building_avg_lat,
        "avg_signal": building_avg_sig,
        "floors_comparison": floor_summaries,
        "dead_zones": dead_zones,
        "signal_warnings": signal_warnings,
        "performance_issues": performance_issues
    }

    question = (
        f"Perform an executive, building-wide network architecture and Wi-Fi assessment for '{b['name']}' ({b['building_type']}).\n"
        f"Strictly format your response with the following 7 lettered sections:\n"
        f"A. BUILDING HEALTH SUMMARY\n"
        f"B. FLOOR-WISE COMPARISON\n"
        f"C. COVERAGE PROBLEMS\n"
        f"D. ROOT-CAUSE ANALYSIS\n"
        f"E. NETWORK IMPROVEMENT PLAN\n"
        f"F. PRIORITY LEVELS\n"
        f"G. FINAL BUILDING ASSESSMENT\n"
        f"Base your analysis solely on the actual measurements provided."
    )

    context = {
        "building_analysis_data": building_analysis_data,
        "wifi": parse_wifi_interface()
    }

    ai_res = ai_analyze(question, context)

    score_val = bldg_health.get("score")
    overall_status = "Optimal Facility" if (score_val and score_val >= 80) else ("Good" if (score_val and score_val >= 65) else ("Needs Remediation" if (score_val and score_val >= 45) else "Critical Deficit"))
    confidence_level = "High" if total_tests >= 8 else ("Moderate" if total_tests >= 3 else "Preliminary / Low")

    with db() as con:
        cur = con.execute("""
            INSERT INTO facility_ai_assessments
            (building_id, floor_id, scope, overall_status, health_score, confidence_level,
             analysis_text, measurement_snapshot, measurement_count, model_used, is_fallback, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            building_id, None, "building", overall_status, score_val, confidence_level,
            ai_res["answer"], json.dumps(building_analysis_data), total_tests, ai_res["model_used"],
            1 if ai_res.get("is_fallback") else 0, now()
        ))
        assessment_id = cur.lastrowid
        saved_rec = con.execute("SELECT * FROM facility_ai_assessments WHERE id=?", (assessment_id,)).fetchone()

    return jsonify({
        "status": "success",
        "assessment": dict(saved_rec),
        "building_data": building_analysis_data
    }), 201


@app.get("/api/buildings/<int:building_id>/ai-history")
def building_ai_history(building_id: int):
    with db() as con:
        records = con.execute("""
            SELECT * FROM facility_ai_assessments
            WHERE building_id=? AND scope='building'
            ORDER BY created_at DESC LIMIT 20
        """, (building_id,)).fetchall()
    return jsonify({"history": [dict(r) for r in records]})


@app.get("/api/buildings/<int:building_id>/ai-status")
def building_ai_status(building_id: int):
    """
    Returns live freshness indicators for building and all its floors:
    - 'Not Analyzed'
    - 'Analysis Available' (fresh)
    - 'New Measurements Available' (outdated indicator)
    """
    with db() as con:
        b = con.execute("SELECT id FROM buildings WHERE id=?", (building_id,)).fetchone()
        if not b:
            return jsonify({"error": "Building not found."}), 404

        bldg_m = con.execute("""
            SELECT COUNT(pm.id) as cnt
            FROM point_measurements pm
            JOIN measurement_points mp ON pm.point_id = mp.id
            JOIN floors f ON mp.floor_id = f.id
            WHERE f.building_id=?
        """, (building_id,)).fetchone()
        current_bldg_m = bldg_m["cnt"] if bldg_m else 0

        latest_bldg_ai = con.execute("""
            SELECT * FROM facility_ai_assessments
            WHERE building_id=? AND scope='building'
            ORDER BY created_at DESC LIMIT 1
        """, (building_id,)).fetchone()

        if not latest_bldg_ai:
            bldg_status = "Not Analyzed"
        elif current_bldg_m > (latest_bldg_ai["measurement_count"] or 0):
            bldg_status = "New Measurements Available"
        else:
            bldg_status = "Analysis Available"

        floors = con.execute("SELECT id, floor_name, floor_number FROM floors WHERE building_id=?", (building_id,)).fetchall()
        floors_status = {}

        for f in floors:
            f_id = f["id"]
            fm = con.execute("""
                SELECT COUNT(pm.id) as cnt
                FROM point_measurements pm
                JOIN measurement_points mp ON pm.point_id = mp.id
                WHERE mp.floor_id=?
            """, (f_id,)).fetchone()
            current_f_m = fm["cnt"] if fm else 0

            latest_f_ai = con.execute("""
                SELECT * FROM facility_ai_assessments
                WHERE floor_id=? AND scope='floor'
                ORDER BY created_at DESC LIMIT 1
            """, (f_id,)).fetchone()

            if not latest_f_ai:
                f_status = "Not Analyzed"
            elif current_f_m > (latest_f_ai["measurement_count"] or 0):
                f_status = "New Measurements Available"
            else:
                f_status = "Analysis Available"

            floors_status[str(f_id)] = {
                "floor_id": f_id,
                "floor_name": f["floor_name"],
                "status": f_status,
                "current_measurements": current_f_m,
                "analyzed_measurements": latest_f_ai["measurement_count"] if latest_f_ai else 0,
                "latest_assessment": dict(latest_f_ai) if latest_f_ai else None
            }

    return jsonify({
        "building_id": building_id,
        "building_status": bldg_status,
        "current_measurements": current_bldg_m,
        "analyzed_measurements": latest_bldg_ai["measurement_count"] if latest_bldg_ai else 0,
        "latest_building_assessment": dict(latest_bldg_ai) if latest_bldg_ai else None,
        "floors": floors_status
    })


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------

def _record_diagnostic(kind: str, target: str, result: dict) -> None:
    with db() as con:
        con.execute("""
            INSERT INTO diagnostic_history (diagnostic_type, target, result, timestamp)
            VALUES (?,?,?,?)
        """, (kind, target, json.dumps(result), now()))


@app.post("/api/diagnostics/ping")
def run_ping():
    d = request.get_json(silent=True) or {}
    try:
        host = validate_host(d.get("host", d.get("target", "8.8.8.8")))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    count = parse_int(d.get("count", 4), 1, 20) or 4
    result = ping_host(host, count=count)
    _record_diagnostic("ping", host, result)
    return jsonify(result)


@app.post("/api/diagnostics/dns")
def run_dns():
    d = request.get_json(silent=True) or {}
    try:
        host = validate_host(d.get("host", d.get("target", "example.com")))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    result = dns_lookup(host)
    _record_diagnostic("dns", host, result)
    return jsonify(result)


@app.post("/api/diagnostics/traceroute")
def run_traceroute():
    d = request.get_json(silent=True) or {}
    try:
        host = validate_host(d.get("host", d.get("target", "example.com")))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    result = traceroute(host)
    _record_diagnostic("traceroute", host, result)
    return jsonify(result)


@app.post("/api/diagnostics/port")
@app.post("/api/diagnostics/tcp")
def run_tcp():
    d = request.get_json(silent=True) or {}
    try:
        host = validate_host(d.get("host", "localhost"))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    port = parse_int(d.get("port", 80), 1, 65535)
    if port is None:
        return jsonify({"error": "Port must be 1–65535."}), 400
    result = tcp_connect(host, port)
    _record_diagnostic("tcp", host, result)
    return jsonify(result)


@app.post("/api/diagnostics/stability")
def run_stability():
    d = request.get_json(silent=True) or {}
    try:
        host = validate_host(d.get("host", "8.8.8.8"))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    duration = parse_int(d.get("duration", 30), 5, 120) or 30
    result = stability_test(host, duration_s=duration)
    _record_diagnostic("stability", host, result)
    return jsonify(result)


# Legacy compatibility
@app.post("/api/diagnostics")
def compat_diagnostic():
    d = request.get_json(silent=True) or {}
    tool = d.get("tool", "ping")
    tool_map = {"tcp": "port"}
    tool = tool_map.get(tool, tool)
    if tool == "ping":
        return run_ping()
    elif tool == "dns":
        return run_dns()
    elif tool in ("traceroute", "tracert"):
        return run_traceroute()
    elif tool in ("port", "tcp"):
        return run_tcp()
    return jsonify({"error": f"Unknown tool: {tool}"}), 400


@app.post("/api/diagnostics/<kind>")
def run_diagnostic_kind(kind: str):
    dispatch = {
        "ping": run_ping, "dns": run_dns,
        "traceroute": run_traceroute, "port": run_tcp, "tcp": run_tcp,
        "stability": run_stability,
    }
    fn = dispatch.get(kind)
    if not fn:
        return jsonify({"error": f"Unsupported diagnostic: {kind}"}), 404
    return fn()


@app.get("/api/diagnostics/history")
def diagnostic_history():
    with db() as con:
        rows = con.execute(
            "SELECT * FROM diagnostic_history ORDER BY timestamp DESC LIMIT 200"
        ).fetchall()
    return jsonify([{**dict(r), "result": json.loads(r["result"])} for r in rows])


@app.delete("/api/diagnostics/history")
def clear_diagnostic_history():
    with db() as con:
        con.execute("DELETE FROM diagnostic_history")
    return jsonify({"status": "cleared"})


# ---------------------------------------------------------------------------
# AI Network Analyst
# ---------------------------------------------------------------------------

@app.post("/api/ai/analyze")
def ai_analyze_endpoint():
    d = request.get_json(silent=True) or {}
    question = str(d.get("question", "")).strip()
    if not question:
        return jsonify({"error": "Question is required."}), 400
    if len(question) > 1000:
        return jsonify({"error": "Question too long (max 1000 characters)."}), 400

    # Build context from actual measurements
    wifi = parse_wifi_interface()
    with db() as con:
        latest_speed = con.execute(
            "SELECT * FROM speed_tests ORDER BY timestamp DESC LIMIT 1"
        ).fetchone()
        buildings_summary = con.execute("""
            SELECT b.id, b.name, COUNT(DISTINCT f.id) as floors,
                   COUNT(DISTINCT mp.id) as points
            FROM buildings b
            LEFT JOIN floors f ON f.building_id = b.id
            LEFT JOIN measurement_points mp ON mp.floor_id = f.id
            GROUP BY b.id ORDER BY b.created_at DESC LIMIT 3
        """).fetchall()

    speed_test_data = dict(latest_speed) if latest_speed else {}
    if speed_test_data.get("raw_result"):
        try:
            speed_test_data = {**speed_test_data, **json.loads(speed_test_data["raw_result"])}
        except Exception:
            pass

    health = compute_health_score(
        download_mbps=speed_test_data.get("download_mbps"),
        upload_mbps=speed_test_data.get("upload_mbps"),
        latency_ms=speed_test_data.get("idle_latency_ms"),
        jitter_ms=speed_test_data.get("jitter_ms"),
        packet_loss_pct=speed_test_data.get("packet_loss_pct"),
        rssi_dbm=wifi.get("rssi_dbm"),
        signal_pct=wifi.get("signal_percentage"),
    )

    context = {
        "wifi": wifi,
        "speed_test": speed_test_data,
        "health": health,
        "building_summary": [dict(b) for b in buildings_summary],
    }

    result = ai_analyze(question, context)

    # Store in history
    with db() as con:
        con.execute("""
            INSERT INTO ai_analysis (question, answer, context_snapshot, model_used, is_fallback, timestamp)
            VALUES (?,?,?,?,?,?)
        """, (question, result["answer"], json.dumps(context, default=str),
              result["model_used"], int(result["is_fallback"]), now()))

    return jsonify(result)


@app.get("/api/ai/history")
def ai_history():
    with db() as con:
        rows = con.execute(
            "SELECT id, question, answer, model_used, is_fallback, timestamp FROM ai_analysis "
            "ORDER BY timestamp DESC LIMIT 50"
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.get("/api/ai/suggestions")
def ai_suggestions():
    """Return suggested questions based on current data availability."""
    suggestions = [
        "Why is my Wi-Fi slow even though the signal looks strong?",
        "Explain my current network health score.",
        "Why does 5 GHz Wi-Fi sometimes show fewer bars than 2.4 GHz?",
        "Is my problem related to Wi-Fi or my internet provider?",
        "What is the difference between Wi-Fi link speed and actual internet speed?",
        "Why am I experiencing high latency?",
        "Why am I getting packet loss?",
        "What do RSSI values mean?",
        "Which floor in my building has the worst Wi-Fi coverage?",
        "Where should I install another access point?",
    ]
    return jsonify(suggestions)


# ---------------------------------------------------------------------------
# Network events
# ---------------------------------------------------------------------------

def _record_event(event_type: str, description: str, ssid: str | None, details: Any) -> None:
    try:
        with db() as con:
            # Keep only last 500 events
            count = con.execute("SELECT COUNT(*) FROM network_events").fetchone()[0]
            if count > 490:
                con.execute("DELETE FROM network_events WHERE id IN (SELECT id FROM network_events ORDER BY timestamp ASC LIMIT 50)")
            con.execute("""
                INSERT INTO network_events (event_type, description, ssid, details, timestamp)
                VALUES (?,?,?,?,?)
            """, (event_type, description, ssid, json.dumps(details, default=str), now()))
    except Exception:
        pass


@app.get("/api/events")
def get_events():
    limit = parse_int(request.args.get("limit", 50), 1, 500) or 50
    with db() as con:
        rows = con.execute(
            "SELECT * FROM network_events ORDER BY timestamp DESC LIMIT ?", (limit,)
        ).fetchall()
    return jsonify([{**dict(r), "details": json.loads(r["details"] or "{}")} for r in rows])


# ---------------------------------------------------------------------------
# Heatmap (legacy PNG export, preserved)
# ---------------------------------------------------------------------------

@app.get("/api/heatmap")
def heatmap_png():
    try:
        import matplotlib.pyplot as plt
        import numpy as np
    except ImportError:
        return jsonify({"error": "matplotlib is not installed."}), 503

    with db() as con:
        grid = _active_grid(con)
        rows = con.execute(
            "SELECT * FROM coverage_cells WHERE grid_id=? AND rssi_dbm IS NOT NULL", (grid["id"],)
        ).fetchall()
        col = "rssi_dbm"
        unit = "RSSI (dBm)"
        if not rows:
            rows = con.execute(
                "SELECT * FROM coverage_cells WHERE grid_id=? AND signal_percentage IS NOT NULL",
                (grid["id"],)
            ).fetchall()
            col = "signal_percentage"
            unit = "Signal (%)"

    if not rows:
        return jsonify({"error": "No signal data. Measure at least one grid cell first."}), 400

    matrix = np.full((grid["size"], grid["size"]), np.nan)
    for r in rows:
        v = r[col]
        if v is not None:
            matrix[r["row_number"] - 1, r["column_number"] - 1] = v

    fig, ax = plt.subplots(figsize=(7, 6))
    vrange = (-100, -30) if col == "rssi_dbm" else (0, 100)
    im = ax.imshow(matrix, cmap="RdYlGn", vmin=vrange[0], vmax=vrange[1])
    fig.colorbar(im, ax=ax, label=unit)
    ax.set_title("NetScope AI — Wi-Fi Coverage Heatmap")
    ax.set_xlabel("Grid column")
    ax.set_ylabel("Grid row")
    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png", dpi=160)
    plt.close(fig)
    buf.seek(0)
    return send_file(buf, mimetype="image/png", as_attachment=True, download_name="netscope-heatmap.png")


# ---------------------------------------------------------------------------
# Optimization recommendations (rule-based)
# ---------------------------------------------------------------------------

@app.get("/api/optimization/recommendations")
def optimization_recommendations():
    wifi = parse_wifi_interface()
    with db() as con:
        latest_speed = con.execute("SELECT * FROM speed_tests ORDER BY timestamp DESC LIMIT 1").fetchone()

    recommendations: list[dict[str, Any]] = []
    priority_map = {"high": 1, "medium": 2, "low": 3}

    # Band recommendations
    band = wifi.get("frequency_band") or ""
    if "2.4" in band:
        recommendations.append({
            "category": "Frequency Band",
            "priority": "medium",
            "title": "Consider switching to 5 GHz",
            "detail": "You are on 2.4 GHz. If your device and router support 5 GHz, it offers higher throughput and less interference. 5 GHz has shorter range but is better for high-bandwidth tasks near the router.",
            "action": "Check if your router broadcasts a 5 GHz network and connect to it.",
            "basis": f"Current band: {band}",
        })

    # Signal recommendations
    rssi = wifi.get("rssi_dbm")
    pct = wifi.get("signal_percentage")
    if rssi is not None and rssi < -75:
        recommendations.append({
            "category": "Signal Strength",
            "priority": "high",
            "title": "Weak Wi-Fi signal detected",
            "detail": f"RSSI is {rssi} dBm, which is below the -75 dBm threshold for reliable connectivity.",
            "action": "Move closer to the access point, check for physical obstructions, or consider a Wi-Fi extender.",
            "basis": f"Measured RSSI: {rssi} dBm",
        })
    elif pct is not None and pct < 40 and rssi is None:
        recommendations.append({
            "category": "Signal Strength",
            "priority": "high",
            "title": "Low signal percentage",
            "detail": f"Signal is {pct}%. RSSI in dBm is not available from this adapter.",
            "action": "Move closer to the access point. If possible, check RSSI using a Wi-Fi analyzer app.",
            "basis": f"Measured signal: {pct}%",
        })

    # Speed recommendations
    if latest_speed:
        dl = latest_speed["download_mbps"]
        ul = latest_speed["upload_mbps"]
        lat = latest_speed["idle_latency_ms"]
        jitter = latest_speed["jitter_ms"]
        pkt = latest_speed["packet_loss_pct"]
        link_sp = wifi.get("link_speed_mbps")

        if dl is not None and link_sp and dl < link_sp * 0.3:
            recommendations.append({
                "category": "Internet Throughput",
                "priority": "high",
                "title": "Throughput is well below Wi-Fi link speed",
                "detail": f"Download is {dl} Mbps but Wi-Fi link speed is {link_sp} Mbps. This suggests the bottleneck may be your ISP connection or router, not the Wi-Fi link itself.",
                "action": "Test with a wired connection to isolate whether the issue is Wi-Fi or ISP.",
                "basis": f"Download: {dl} Mbps, Link speed: {link_sp} Mbps",
            })

        if lat is not None and lat > 80:
            recommendations.append({
                "category": "Latency",
                "priority": "high" if lat > 150 else "medium",
                "title": f"High latency ({lat} ms)",
                "detail": "High latency affects real-time applications including video calls, VoIP, and gaming.",
                "action": "Check if other devices are consuming bandwidth. Test a wired connection. Contact your ISP if latency is consistently high.",
                "basis": f"Measured latency: {lat} ms",
            })

        if jitter is not None and jitter > 20:
            recommendations.append({
                "category": "Jitter",
                "priority": "medium",
                "title": f"High jitter ({jitter} ms)",
                "detail": "Jitter causes inconsistent voice and video quality. Values below 10 ms are ideal for real-time applications.",
                "action": "Check for Wi-Fi interference, reduce network congestion, or use QoS settings on your router.",
                "basis": f"Measured jitter: {jitter} ms",
            })

        if pkt is not None and pkt > 2:
            recommendations.append({
                "category": "Packet Loss",
                "priority": "high" if pkt > 5 else "medium",
                "title": f"Packet loss detected ({pkt}%)",
                "detail": "Packet loss causes retransmissions, slow connections, and degraded real-time applications.",
                "action": "Move closer to the access point. If using 2.4 GHz, check for interference. Consider a wired connection for critical tasks.",
                "basis": f"Estimated packet loss: {pkt}%",
            })

    if not recommendations:
        recommendations.append({
            "category": "General",
            "priority": "low",
            "title": "No critical issues detected from available measurements",
            "detail": "Run a speed test and collect more measurements to get detailed recommendations.",
            "action": "Go to Speed Test to measure download, upload, latency, and jitter.",
            "basis": "Based on current available data",
        })

    recommendations.sort(key=lambda r: priority_map.get(r["priority"], 99))
    return jsonify({
        "recommendations": recommendations,
        "based_on": {
            "wifi_data": bool(wifi.get("ssid")),
            "speed_test": bool(latest_speed),
        }
    })


# ---------------------------------------------------------------------------
# Report generation (simple JSON report; PDF via browser print)
# ---------------------------------------------------------------------------

@app.get("/api/reports/network-summary")
def network_summary_report():
    """Generate a structured summary report as JSON (rendered to PDF by browser print)."""
    wifi = parse_wifi_interface()
    with db() as con:
        speed_tests = con.execute(
            "SELECT * FROM speed_tests ORDER BY timestamp DESC LIMIT 10"
        ).fetchall()
        buildings = con.execute("SELECT * FROM buildings ORDER BY created_at DESC").fetchall()
        diag_history = con.execute(
            "SELECT * FROM diagnostic_history ORDER BY timestamp DESC LIMIT 20"
        ).fetchall()
        events = con.execute(
            "SELECT * FROM network_events ORDER BY timestamp DESC LIMIT 20"
        ).fetchall()
        ai_hist = con.execute(
            "SELECT question, answer, timestamp FROM ai_analysis ORDER BY timestamp DESC LIMIT 5"
        ).fetchall()

    health = compute_health_score(
        download_mbps=speed_tests[0]["download_mbps"] if speed_tests else None,
        upload_mbps=speed_tests[0]["upload_mbps"] if speed_tests else None,
        latency_ms=speed_tests[0]["idle_latency_ms"] if speed_tests else None,
        jitter_ms=speed_tests[0]["jitter_ms"] if speed_tests else None,
        packet_loss_pct=speed_tests[0]["packet_loss_pct"] if speed_tests else None,
        rssi_dbm=wifi.get("rssi_dbm"),
        signal_pct=wifi.get("signal_percentage"),
    )

    return jsonify({
        "generated_at": now(),
        "wifi": wifi,
        "health": health,
        "speed_tests": [dict(r) for r in speed_tests],
        "buildings": [dict(b) for b in buildings],
        "diagnostic_history": [{**dict(r), "result": json.loads(r["result"])} for r in diag_history],
        "recent_events": [dict(r) for r in events],
        "ai_analysis": [dict(r) for r in ai_hist],
    })


# ---------------------------------------------------------------------------
# Professional Export & Report Generation Infrastructure
# ---------------------------------------------------------------------------

def _get_floor_export_data(floor_id: int) -> Optional[Dict[str, Any]]:
    """Assemble complete telemetry, layout, and AI data for a specific floor."""
    with db() as con:
        fl = con.execute("SELECT * FROM floors WHERE id=?", (floor_id,)).fetchone()
        if not fl:
            return None
        bldg = con.execute("SELECT * FROM buildings WHERE id=?", (fl["building_id"],)).fetchone()
        bldg_name = bldg["name"] if bldg else "NetScope Facility"

        rooms = con.execute("SELECT * FROM rooms WHERE floor_id=? ORDER BY block_name, name", (floor_id,)).fetchall()
        rooms_data = []
        for r in rooms:
            rid = r["id"]
            latest_m = con.execute("""
                SELECT * FROM point_measurements
                WHERE room_id=?
                ORDER BY timestamp DESC LIMIT 1
            """, (rid,)).fetchone()
            m_dict = dict(latest_m) if latest_m else None
            if m_dict:
                m_dict["classification"] = classify_area_status(
                    download_mbps=m_dict.get("download_mbps"),
                    upload_mbps=m_dict.get("upload_mbps"),
                    latency_ms=m_dict.get("latency_ms"),
                    jitter_ms=m_dict.get("jitter_ms"),
                    packet_loss_pct=m_dict.get("packet_loss"),
                    rssi_dbm=m_dict.get("rssi_dbm"),
                    signal_pct=m_dict.get("signal_percentage")
                )
            rooms_data.append({
                **dict(r),
                "latest_measurement": m_dict,
                "classification": m_dict["classification"] if m_dict else {"status": "Untested", "is_potential_dead_zone": False}
            })

        points = con.execute("""
            SELECT mp.*, pm.rssi_dbm, pm.signal_percentage, pm.download_mbps, pm.upload_mbps,
                   pm.latency_ms, pm.jitter_ms, pm.packet_loss, pm.health_score, pm.health_grade
            FROM measurement_points mp
            LEFT JOIN (
                SELECT point_id, rssi_dbm, signal_percentage, download_mbps, upload_mbps,
                       latency_ms, jitter_ms, packet_loss, health_score, health_grade,
                       ROW_NUMBER() OVER(PARTITION BY point_id ORDER BY timestamp DESC) as rn
                FROM point_measurements
            ) pm ON mp.id = pm.point_id AND pm.rn = 1
            WHERE mp.floor_id=?
        """, (floor_id,)).fetchall()

        aps = con.execute("SELECT * FROM access_points WHERE floor_id=?", (floor_id,)).fetchall()

        latest_ai = con.execute("""
            SELECT * FROM facility_ai_assessments
            WHERE floor_id=? AND scope='floor'
            ORDER BY created_at DESC LIMIT 1
        """, (floor_id,)).fetchone()

    return {
        **dict(fl),
        "building_name": bldg_name,
        "building_id": fl["building_id"],
        "rooms": rooms_data,
        "points": [dict(p) for p in points],
        "access_points": [dict(ap) for ap in aps],
        "ai_analysis": latest_ai["analysis_text"] if latest_ai else None,
        "ai_record": dict(latest_ai) if latest_ai else None,
    }


def _get_building_export_data(building_id: int) -> Optional[Dict[str, Any]]:
    """Assemble complete multi-floor telemetry, comparative metrics, and AI intelligence."""
    with db() as con:
        bldg = con.execute("SELECT * FROM buildings WHERE id=?", (building_id,)).fetchone()
        if not bldg:
            return None

        floors = con.execute("SELECT * FROM floors WHERE building_id=? ORDER BY floor_number ASC, id ASC", (building_id,)).fetchall()
        floors_data = []
        all_dls, all_uls, all_lats, all_sigs, all_healths = [], [], [], [], []
        total_pts = 0
        total_rms = 0
        dead_zones = []

        for f in floors:
            fid = f["id"]
            f_export = _get_floor_export_data(fid)
            if not f_export:
                continue

            rms = f_export["rooms"]
            pts = f_export["points"]
            total_rms += len(rms)
            total_pts += len(pts)

            f_dls = [r["latest_measurement"]["download_mbps"] for r in rms if r.get("latest_measurement") and r["latest_measurement"].get("download_mbps") is not None]
            f_lats = [r["latest_measurement"]["latency_ms"] for r in rms if r.get("latest_measurement") and r["latest_measurement"].get("latency_ms") is not None]
            f_sigs = [r["latest_measurement"]["rssi_dbm"] for r in rms if r.get("latest_measurement") and r["latest_measurement"].get("rssi_dbm") is not None]
            f_healths = [r["latest_measurement"]["health_score"] for r in rms if r.get("latest_measurement") and r["latest_measurement"].get("health_score") is not None]

            f_avg_dl = sum(f_dls) / len(f_dls) if f_dls else None
            f_avg_lat = sum(f_lats) / len(f_lats) if f_lats else None
            f_avg_sig = sum(f_sigs) / len(f_sigs) if f_sigs else None
            f_avg_health = sum(f_healths) / len(f_healths) if f_healths else None

            if f_avg_dl is not None: all_dls.append(f_avg_dl)
            if f_avg_lat is not None: all_lats.append(f_avg_lat)
            if f_avg_sig is not None: all_sigs.append(f_avg_sig)
            if f_avg_health is not None: all_healths.append(f_avg_health)

            # Coverage status
            if not pts and not any(r.get("latest_measurement") for r in rms):
                cov_status = "Untested"
            elif f_avg_health is not None and f_avg_health >= 70:
                cov_status = "Good"
            elif f_avg_health is not None and f_avg_health >= 40:
                cov_status = "Moderate"
            else:
                cov_status = "Weak"

            f_export["avg_download"] = f_avg_dl
            f_export["avg_latency"] = f_avg_lat
            f_export["avg_signal"] = f_avg_sig
            f_export["health_score"] = f_avg_health
            f_export["coverage_status"] = cov_status

            # Collect floor dead zones using multi-metric classification
            for r in rms:
                lm = r.get("latest_measurement")
                if lm:
                    clf = lm.get("classification") or classify_area_status(
                        download_mbps=lm.get("download_mbps"),
                        upload_mbps=lm.get("upload_mbps"),
                        latency_ms=lm.get("latency_ms"),
                        jitter_ms=lm.get("jitter_ms"),
                        packet_loss_pct=lm.get("packet_loss"),
                        rssi_dbm=lm.get("rssi_dbm"),
                        signal_pct=lm.get("signal_percentage")
                    )
                    if clf.get("is_potential_dead_zone"):
                        dead_zones.append({
                            "floor_name": f["floor_name"],
                            "floor_number": f["floor_number"],
                            "room_name": r["name"],
                            "block_name": r.get("block_name", "Block A"),
                            "rssi_dbm": lm.get("rssi_dbm"),
                            "signal_percentage": lm.get("signal_percentage"),
                            "health_score": lm.get("health_score"),
                            "status": clf.get("status", "Potential Dead Zone"),
                        })

            floors_data.append(f_export)

        latest_bldg_ai = con.execute("""
            SELECT * FROM facility_ai_assessments
            WHERE building_id=? AND scope='building'
            ORDER BY created_at DESC LIMIT 1
        """, (building_id,)).fetchone()

        timestamps = con.execute("""
            SELECT MIN(pm.timestamp) as min_ts, MAX(pm.timestamp) as max_ts
            FROM point_measurements pm
            JOIN measurement_points mp ON pm.point_id = mp.id
            JOIN floors f ON mp.floor_id = f.id
            WHERE f.building_id=?
        """, (building_id,)).fetchone()

    overall_health = sum(all_healths) / len(all_healths) if all_healths else (latest_bldg_ai["health_score"] if latest_bldg_ai and latest_bldg_ai["health_score"] else 80.0)
    avg_dl = sum(all_dls) / len(all_dls) if all_dls else 0.0
    avg_lat = sum(all_lats) / len(all_lats) if all_lats else 0.0
    good_areas = sum(1 for fl in floors_data for r in fl["rooms"] if r.get("latest_measurement") and (r["latest_measurement"].get("health_score") or 0) >= 60)
    cov_pct = (good_areas / total_rms * 100.0) if total_rms > 0 else 85.0

    return {
        **dict(bldg),
        "floors": floors_data,
        "total_rooms": total_rms,
        "total_points": total_pts,
        "overall_health_score": overall_health,
        "avg_download": avg_dl,
        "avg_latency": avg_lat,
        "coverage_pct": cov_pct,
        "good_areas_count": good_areas,
        "dead_zones": dead_zones,
        "earliest_timestamp": timestamps["min_ts"] if timestamps and timestamps["min_ts"] else "N/A",
        "latest_timestamp": timestamps["max_ts"] if timestamps and timestamps["max_ts"] else now(),
        "ai_analysis": latest_bldg_ai["analysis_text"] if latest_bldg_ai else None,
        "ai_record": dict(latest_bldg_ai) if latest_bldg_ai else None,
    }


def _get_room_export_data(room_id: int) -> Optional[Dict[str, Any]]:
    """Assemble complete telemetry and audit trail for an individual Area/Room."""
    with db() as con:
        r = con.execute("SELECT * FROM rooms WHERE id=?", (room_id,)).fetchone()
        if not r:
            return None
        fl = con.execute("SELECT * FROM floors WHERE id=?", (r["floor_id"],)).fetchone()
        bldg = con.execute("SELECT * FROM buildings WHERE id=?", (fl["building_id"],)).fetchone() if fl else None

        latest_m = con.execute("""
            SELECT * FROM point_measurements
            WHERE room_id=?
            ORDER BY timestamp DESC LIMIT 1
        """, (room_id,)).fetchone()

        history = con.execute("""
            SELECT * FROM point_measurements
            WHERE room_id=?
            ORDER BY timestamp DESC LIMIT 20
        """, (room_id,)).fetchall()

    return {
        **dict(r),
        "floor_name": fl["floor_name"] if fl else "Floor",
        "floor_number": fl["floor_number"] if fl else 0,
        "building_name": bldg["name"] if bldg else "Facility",
        "building_id": bldg["id"] if bldg else 0,
        "latest_measurement": dict(latest_m) if latest_m else None,
        "measurement_history": [dict(h) for h in history],
        "ai_analysis": None,
    }


def _get_live_measurement_count(building_id: int, floor_id: Optional[int] = None) -> int:
    """Return live point_measurements count for freshness checking."""
    with db() as con:
        if floor_id:
            row = con.execute("""
                SELECT COUNT(pm.id) as cnt
                FROM point_measurements pm
                JOIN measurement_points mp ON pm.point_id = mp.id
                WHERE mp.floor_id=?
            """, (floor_id,)).fetchone()
        else:
            row = con.execute("""
                SELECT COUNT(pm.id) as cnt
                FROM point_measurements pm
                JOIN measurement_points mp ON pm.point_id = mp.id
                JOIN floors f ON mp.floor_id = f.id
                WHERE f.building_id=?
            """, (building_id,)).fetchone()
    return row["cnt"] if row else 0


# ---------------------------------------------------------------------------
# Direct Heatmap Download Endpoints (PNG, PDF, SVG)
# ---------------------------------------------------------------------------

@app.get("/api/floors/<int:floor_id>/export-heatmap")
def export_floor_heatmap(floor_id: int):
    """
    Download individual floor heatmap preserving floor plan background,
    overlay, points, labels, and legends in PNG, PDF, or SVG.
    """
    fmt = request.args.get("format", "png").lower().strip()
    metric = request.args.get("metric", "health").lower().strip()
    floor_data = _get_floor_export_data(floor_id)
    if not floor_data:
        return jsonify({"error": "Floor not found."}), 404

    bldg_name = floor_data.get("building_name", "NetScope Facility")
    fname_clean = re.sub(r"[^\w\-]", "_", floor_data.get("floor_name", "Floor"))

    if fmt == "svg":
        svg_content = generate_floor_heatmap_svg(floor_data, metric=metric, building_name=bldg_name)
        buf = io.BytesIO(svg_content.encode("utf-8"))
        filename = f"{fname_clean}_heatmap_{metric}.svg"
        return send_file(buf, mimetype="image/svg+xml", as_attachment=True, download_name=filename)

    elif fmt == "pdf":
        pdf_bytes = generate_floor_report_pdf(floor_data, metric=metric, building_name=bldg_name)
        buf = io.BytesIO(pdf_bytes)
        filename = f"{fname_clean}_heatmap_{metric}.pdf"
        return send_file(buf, mimetype="application/pdf", as_attachment=True, download_name=filename)

    else:  # PNG default
        png_bytes = generate_floor_heatmap_png_bytes(floor_data, metric=metric, building_name=bldg_name)
        buf = io.BytesIO(png_bytes)
        filename = f"{fname_clean}_heatmap_{metric}.png"
        return send_file(buf, mimetype="image/png", as_attachment=True, download_name=filename)


@app.get("/api/buildings/<int:building_id>/export-heatmaps-pdf")
def export_building_heatmaps_pdf(building_id: int):
    """Generate and download multi-page PDF containing heatmap of every floor."""
    metric = request.args.get("metric", "health").lower().strip()
    bldg_data = _get_building_export_data(building_id)
    if not bldg_data:
        return jsonify({"error": "Building not found."}), 404

    bldg_clean = re.sub(r"[^\w\-]", "_", bldg_data.get("name", "Building"))
    pdf_bytes = generate_building_report_pdf(bldg_data, metric=metric)
    buf = io.BytesIO(pdf_bytes)
    filename = f"{bldg_clean}_Complete_Building_Heatmap_{metric}.pdf"
    return send_file(buf, mimetype="application/pdf", as_attachment=True, download_name=filename)


@app.get("/api/buildings/<int:building_id>/export-heatmaps-zip")
def export_building_heatmaps_zip(building_id: int):
    """Generate and download ZIP containing individual high-res PNG heatmaps for all floors."""
    metric = request.args.get("metric", "health").lower().strip()
    bldg_data = _get_building_export_data(building_id)
    if not bldg_data:
        return jsonify({"error": "Building not found."}), 404

    bldg_clean = re.sub(r"[^\w\-]", "_", bldg_data.get("name", "Building"))
    zip_bytes = generate_all_floors_heatmap_zip(bldg_data, metric=metric)
    buf = io.BytesIO(zip_bytes)
    filename = f"{bldg_clean}_All_Floor_Heatmaps_{metric}.zip"
    return send_file(buf, mimetype="application/zip", as_attachment=True, download_name=filename)


# ---------------------------------------------------------------------------
# Direct Assessment Report Downloads
# ---------------------------------------------------------------------------

@app.get("/api/rooms/<int:room_id>/export-report")
def export_room_report(room_id: int):
    """Download individual Area / Room Assessment Report."""
    room_data = _get_room_export_data(room_id)
    if not room_data:
        return jsonify({"error": "Area not found."}), 404

    rname_clean = re.sub(r"[^\w\-]", "_", room_data.get("name", "Area"))
    pdf_bytes = generate_area_report_pdf(room_data)
    buf = io.BytesIO(pdf_bytes)
    filename = f"Area_Assessment_{rname_clean}.pdf"
    return send_file(buf, mimetype="application/pdf", as_attachment=True, download_name=filename)


@app.get("/api/floors/<int:floor_id>/export-report")
def export_floor_report(floor_id: int):
    """Download individual Floor Assessment Report."""
    metric = request.args.get("metric", "health").lower().strip()
    floor_data = _get_floor_export_data(floor_id)
    if not floor_data:
        return jsonify({"error": "Floor not found."}), 404

    fname_clean = re.sub(r"[^\w\-]", "_", floor_data.get("floor_name", "Floor"))
    pdf_bytes = generate_floor_report_pdf(floor_data, metric=metric, building_name=floor_data.get("building_name", "Facility"))
    buf = io.BytesIO(pdf_bytes)
    filename = f"Floor_Assessment_{fname_clean}.pdf"
    return send_file(buf, mimetype="application/pdf", as_attachment=True, download_name=filename)


@app.get("/api/buildings/<int:building_id>/export-report")
def export_building_report(building_id: int):
    """Download Complete Building Network Assessment Report (20-section PDF)."""
    metric = request.args.get("metric", "health").lower().strip()
    bldg_data = _get_building_export_data(building_id)
    if not bldg_data:
        return jsonify({"error": "Building not found."}), 404

    bldg_clean = re.sub(r"[^\w\-]", "_", bldg_data.get("name", "Building"))
    pdf_bytes = generate_building_report_pdf(bldg_data, metric=metric)
    buf = io.BytesIO(pdf_bytes)
    filename = f"Complete_Assessment_Report_{bldg_clean}.pdf"
    return send_file(buf, mimetype="application/pdf", as_attachment=True, download_name=filename)


@app.get("/api/buildings/<int:building_id>/export-excel")
def export_building_excel(building_id: int):
    """Download multi-sheet structured Excel (.xlsx) workbook."""
    bldg_data = _get_building_export_data(building_id)
    if not bldg_data:
        return jsonify({"error": "Building not found."}), 404

    bldg_clean = re.sub(r"[^\w\-]", "_", bldg_data.get("name", "Building"))
    xlsx_bytes = generate_building_excel(bldg_data)
    buf = io.BytesIO(xlsx_bytes)
    filename = f"Network_Data_{bldg_clean}.xlsx"
    return send_file(buf, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", as_attachment=True, download_name=filename)


@app.get("/api/buildings/<int:building_id>/export-csv")
def export_building_csv(building_id: int):
    """Download raw measurement data as CSV."""
    bldg_data = _get_building_export_data(building_id)
    if not bldg_data:
        return jsonify({"error": "Building not found."}), 404

    bldg_clean = re.sub(r"[^\w\-]", "_", bldg_data.get("name", "Building"))
    csv_str = generate_building_csv(bldg_data)
    buf = io.BytesIO(csv_str.encode("utf-8"))
    filename = f"Raw_Measurements_{bldg_clean}.csv"
    return send_file(buf, mimetype="text/csv", as_attachment=True, download_name=filename)


@app.get("/api/buildings/<int:building_id>/export-zip")
def export_building_full_zip(building_id: int):
    """Download comprehensive ZIP package containing PDF report, Excel, CSV, and all floor heatmaps."""
    metric = request.args.get("metric", "health").lower().strip()
    bldg_data = _get_building_export_data(building_id)
    if not bldg_data:
        return jsonify({"error": "Building not found."}), 404

    bldg_clean = re.sub(r"[^\w\-]", "_", bldg_data.get("name", "Building"))
    zip_bytes = generate_building_full_zip(bldg_data, metric=metric)
    buf = io.BytesIO(zip_bytes)
    filename = f"NetScope_{bldg_clean}_Full_Export_Package.zip"
    return send_file(buf, mimetype="application/zip", as_attachment=True, download_name=filename)


# ---------------------------------------------------------------------------
# Report Generator & Persistent History API
# ---------------------------------------------------------------------------

@app.post("/api/reports/generate")
def api_generate_report():
    """
    Generate an assessment document, store persistently on disk and in database,
    and return downloadable record with freshness metadata.
    """
    body = request.get_json(force=True, silent=True) or {}
    bldg_id = body.get("building_id")
    if not bldg_id:
        return jsonify({"error": "Building ID is required."}), 400

    scope = body.get("scope", "building").lower()  # 'building', 'floor', 'area'
    export_fmt = body.get("format", "pdf").lower()  # 'pdf', 'xlsx', 'csv', 'zip', 'png', 'svg'
    metric = body.get("metric", "health").lower()
    floor_id = body.get("floor_id")
    room_id = body.get("room_id")
    include_ai = body.get("include_ai", True)

    bldg_data = _get_building_export_data(bldg_id)
    if not bldg_data:
        return jsonify({"error": "Building not found."}), 404

    bldg_name = bldg_data.get("name", "Facility")
    clean_bldg = re.sub(r"[^\w\-]", "_", bldg_name)
    timestamp_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    file_bytes: Optional[bytes] = None
    file_name = ""
    report_title = ""
    m_count = _get_live_measurement_count(bldg_id, floor_id if scope == "floor" else None)

    # 1. SCOPE: AREA
    if scope == "area":
        if not room_id:
            return jsonify({"error": "room_id is required for area reports."}), 400
        room_data = _get_room_export_data(room_id)
        if not room_data:
            return jsonify({"error": "Area not found."}), 404

        clean_rname = re.sub(r"[^\w\-]", "_", room_data.get("name", "Area"))
        report_title = f"Area Assessment — {room_data.get('name', 'Area')} ({room_data.get('floor_name')})"
        file_name = f"Area_{clean_rname}_{timestamp_tag}.pdf"
        file_bytes = generate_area_report_pdf(room_data)

    # 2. SCOPE: FLOOR
    elif scope == "floor":
        if not floor_id:
            return jsonify({"error": "floor_id is required for floor reports."}), 400
        floor_data = _get_floor_export_data(floor_id)
        if not floor_data:
            return jsonify({"error": "Floor not found."}), 404

        clean_fname = re.sub(r"[^\w\-]", "_", floor_data.get("floor_name", "Floor"))
        report_title = f"Floor Assessment — {floor_data.get('floor_name')} ({metric.upper()})"

        if export_fmt == "png":
            file_name = f"Floor_{clean_fname}_{metric}_{timestamp_tag}.png"
            file_bytes = generate_floor_heatmap_png_bytes(floor_data, metric=metric, building_name=bldg_name)
        elif export_fmt == "svg":
            file_name = f"Floor_{clean_fname}_{metric}_{timestamp_tag}.svg"
            svg_str = generate_floor_heatmap_svg(floor_data, metric=metric, building_name=bldg_name)
            file_bytes = svg_str.encode("utf-8")
        else:  # pdf
            file_name = f"Floor_{clean_fname}_{timestamp_tag}.pdf"
            file_bytes = generate_floor_report_pdf(floor_data, metric=metric, building_name=bldg_name)

    # 3. SCOPE: BUILDING
    else:
        report_title = f"Complete Facility Assessment — {bldg_name}"
        if export_fmt == "xlsx":
            file_name = f"NetScope_{clean_bldg}_Workbook_{timestamp_tag}.xlsx"
            file_bytes = generate_building_excel(bldg_data)
        elif export_fmt == "csv":
            file_name = f"NetScope_{clean_bldg}_Telemetry_{timestamp_tag}.csv"
            file_bytes = generate_building_csv(bldg_data).encode("utf-8")
        elif export_fmt == "zip":
            file_name = f"NetScope_{clean_bldg}_Export_Package_{timestamp_tag}.zip"
            file_bytes = generate_building_full_zip(bldg_data, metric=metric)
        else:  # PDF default
            file_name = f"NetScope_{clean_bldg}_Report_{timestamp_tag}.pdf"
            file_bytes = generate_building_report_pdf(bldg_data, metric=metric)

    if not file_bytes:
        return jsonify({"error": "Failed to generate report content."}), 500

    # Persist file on disk
    file_path = REPORTS_DIR / file_name
    file_path.write_bytes(file_bytes)
    file_size = len(file_bytes)

    # Persist record in database
    with db() as con:
        cur = con.execute("""
            INSERT INTO generated_reports (
                building_id, floor_id, room_id, report_type, title,
                file_format, file_path, file_name, file_size, measurement_count,
                config_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            bldg_id, floor_id, room_id, f"{scope}_{export_fmt}", report_title,
            export_fmt, str(file_path), file_name, file_size, m_count,
            json.dumps(body), now()
        ))
        report_id = cur.lastrowid

    return jsonify({
        "success": True,
        "report": {
            "id": report_id,
            "title": report_title,
            "building_id": bldg_id,
            "file_format": export_fmt,
            "file_name": file_name,
            "file_size": file_size,
            "measurement_count": m_count,
            "is_outdated": False,
            "download_url": f"/api/reports/{report_id}/download"
        }
    })


@app.get("/api/reports")
def list_generated_reports():
    """List previously generated reports with dynamic outdated indicator."""
    bldg_id = request.args.get("building_id")
    with db() as con:
        query = """
            SELECT gr.*, b.name as building_name
            FROM generated_reports gr
            LEFT JOIN buildings b ON gr.building_id = b.id
        """
        params = []
        if bldg_id:
            query += " WHERE gr.building_id = ?"
            params.append(bldg_id)
        query += " ORDER BY gr.created_at DESC LIMIT 50"

        records = con.execute(query, params).fetchall()

        results = []
        for r in records:
            b_id = r["building_id"]
            f_id = r["floor_id"]
            current_m = _get_live_measurement_count(b_id, f_id)
            is_outdated = current_m > (r["measurement_count"] or 0)

            results.append({
                "id": r["id"],
                "building_id": b_id,
                "building_name": r["building_name"] or "Facility",
                "floor_id": f_id,
                "room_id": r["room_id"],
                "report_type": r["report_type"],
                "title": r["title"],
                "file_format": r["file_format"],
                "file_name": r["file_name"],
                "file_size": r["file_size"],
                "measurement_count": r["measurement_count"],
                "current_measurement_count": current_m,
                "is_outdated": is_outdated,
                "created_at": r["created_at"],
                "download_url": f"/api/reports/{r['id']}/download",
            })

    return jsonify({"reports": results})


@app.get("/api/reports/<int:report_id>/download")
def download_generated_report(report_id: int):
    """Securely download previously generated report file."""
    with db() as con:
        r = con.execute("SELECT * FROM generated_reports WHERE id=?", (report_id,)).fetchone()
    if not r:
        return jsonify({"error": "Report not found."}), 404

    fpath = Path(r["file_path"])
    if not fpath.exists():
        return jsonify({"error": "File no longer exists on disk."}), 410

    mimetype_map = {
        "pdf": "application/pdf",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "csv": "text/csv",
        "zip": "application/zip",
        "png": "image/png",
        "svg": "image/svg+xml",
    }
    mtype = mimetype_map.get(r["file_format"].lower(), "application/octet-stream")
    return send_file(fpath, mimetype=mtype, as_attachment=True, download_name=r["file_name"])


@app.delete("/api/reports/<int:report_id>")
def delete_generated_report(report_id: int):
    """Delete a generated report and its file."""
    with db() as con:
        r = con.execute("SELECT * FROM generated_reports WHERE id=?", (report_id,)).fetchone()
        if not r:
            return jsonify({"error": "Report not found."}), 404

        fpath = Path(r["file_path"])
        if fpath.exists():
            try:
                fpath.unlink()
            except Exception:
                pass

        con.execute("DELETE FROM generated_reports WHERE id=?", (report_id,))

    return jsonify({"success": True})


# ---------------------------------------------------------------------------
# History endpoints
# ---------------------------------------------------------------------------

@app.get("/api/history/all")
def all_history():
    since = request.args.get("since", "")
    until = request.args.get("until", "")
    with db() as con:
        where = ""
        params: list[Any] = []
        if since:
            where += " AND timestamp >= ?"
            params.append(since)
        if until:
            where += " AND timestamp <= ?"
            params.append(until)

        speeds = con.execute(
            f"SELECT * FROM speed_tests WHERE 1=1 {where} ORDER BY timestamp DESC LIMIT 100",
            params
        ).fetchall()
        diagnostics = con.execute(
            f"SELECT * FROM diagnostic_history WHERE 1=1 {where} ORDER BY timestamp DESC LIMIT 100",
            params
        ).fetchall()
        health_scores = con.execute(
            f"SELECT * FROM health_scores WHERE 1=1 {where} ORDER BY timestamp DESC LIMIT 100",
            params
        ).fetchall()

    return jsonify({
        "speed_tests": [dict(r) for r in speeds],
        "diagnostics": [{**dict(r), "result": json.loads(r["result"])} for r in diagnostics],
        "health_scores": [dict(r) for r in health_scores],
    })


# ---------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------

init_db()

if __name__ == "__main__":
    debug = os.environ.get("DEBUG", "False").lower() == "true"
    app.run(host="127.0.0.1", port=5000, debug=debug)
