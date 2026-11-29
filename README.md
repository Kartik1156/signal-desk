# NETSCOPE AI
### AI-Powered Network Intelligence, Wi-Fi Coverage Mapping & Optimization System

NetScope AI is a full-stack, enterprise-grade wireless network intelligence, diagnostics, and spatial coverage optimization platform designed for IT administrators, network engineers, facilities teams, and university campuses.

Unlike simplistic signal-bar tools or demo applications, **NetScope AI is built on rigorous networking engineering principles**:
- **Zero Fabricated Data**: Distinguishes real hardware readings, calculated estimates, and unavailable driver parameters.
- **PHY Rate vs. Throughput Distinction**: Never confuses negotiated Wi-Fi link speed (physical layer) with actual application-layer internet throughput.
- **Multi-Factor Transparent Health Scoring**: Weighs download throughput (25%), upload throughput (15%), latency (20%), jitter (15%), packet loss (15%), and wireless signal quality (10%).
- **Interactive Multi-Floor Heatmap Engine**: High-fidelity continuous Inverse Distance Weighting (IDW) interpolation rendered natively on HTML5 Canvas over user-uploaded architectural floor plans.
- **AI Network Analyst with Grounded Telemetry**: Gemini / OpenAI LLM integration backed by an intelligent offline rule-based fallback expert system.

---

## Architecture Overview

```
NetScope AI Platform
├── Backend (Flask 3.1 + SQLite WAL)
│   ├── services/
│   │   ├── wifi_service.py       # Windows WLAN (netsh, ipconfig, getmac, BSSID, band, PHY rate)
│   │   ├── health_service.py     # 6-factor weighted scoring model (A-F grading)
│   │   ├── speedtest_service.py  # Non-blocking HTTP speed test (Cloudflare CDN)
│   │   ├── ping_service.py       # ICMP probe, jitter calculation, stability test
│   │   ├── dns_service.py        # IPv4/IPv6 resolution & timing
│   │   ├── traceroute_service.py # Hop-by-hop route tracing & delay
│   │   ├── tcp_service.py        # Port-level socket connectivity probe
│   │   └── ai_service.py         # Gemini/OpenAI caller + rule-based offline engine
│   └── app.py                    # RESTful API router & database schema migration
│
├── Frontend (Vanilla JS SPA + Chart.js + HTML5 Canvas)
│   ├── templates/index.html      # 11 distinct operational workspace views
│   ├── static/style.css          # Professional navy/slate design system (Inter font)
│   └── static/app.js             # Reactive state management, IDW heatmap rendering, charts
│
└── Storage (SQLite)
    └── wifi_analyzer.db          # Buildings, floors, APs, points, measurements, speed tests, diags
```

---

## Key Features & Modules

### 1. Complete Network Intelligence Dashboard
- Real-time connection inspection: SSID, BSSID, frequency band (2.4 GHz / 5 GHz / 6 GHz), channel, channel width, signal percentage, and hardware-exposed RSSI.
- Local IPv4, IPv6, Default Gateway, DNS servers, interface name, and physical MAC address.
- Gateway latency probe, jitter, packet loss percentage, and external internet reachability.
- Multi-factor network health gauge (0–100) with detailed factor breakdown bars and A–F grade.

### 2. Advanced Internet Speed Test
- Non-blocking, multithreaded speed testing using Cloudflare CDN endpoints.
- Measures download throughput, upload throughput, idle latency, jitter, and packet loss.
- Animated SVG gauges and historical performance log with trend comparisons.

### 3. Intelligent Wi-Fi Signal Analysis
- Multi-factor signal classification (Excellent, Good, Moderate, Weak, Dead Zone).
- Clear explanatory panels detailing 2.4 GHz vs. 5 GHz vs. 6 GHz Wi-Fi (and clarifying 5 GHz Wi-Fi vs. 5G cellular networking).
- Driver telemetry transparency: displays "Not supported by adapter" when hardware drivers omit raw noise/SNR values rather than inventing fake numbers.

### 4. Architectural Building & Floor-Plan Coverage Mapping
- Hierarchical structure: **Buildings → Floors → Measurement Points & Access Points**.
- Upload custom floor plans (PNG, JPG, WebP) with resolution-independent relative coordinate mapping.
- Interactive Canvas Editor: zoom, pan, mark Access Points (APs), and click-to-measure points.
- Continuous Inverse Distance Weighting (IDW) Heatmap with metric switching:
  - RSSI (dBm)
  - Signal (%)
  - Download Speed (Mbps)
  - Upload Speed (Mbps)
  - Latency (ms)
  - Packet Loss (%)
- Automatic Dead Zone Detection & low-confidence boundary masking for unmeasured regions.

### 5. AI Network Analyst
- Natural language network interrogation grounded exclusively in your actual recorded telemetry.
- Seamless dual-mode intelligence:
  - **Cloud LLM Mode**: Powered by Google Gemini 1.5 or OpenAI GPT-4o-mini via backend environment keys.
  - **Offline Expert Engine**: Rule-based analytical fallback when running air-gapped or without API keys.
- Quick diagnostic prompts ("Why is my Wi-Fi slow?", "Explain my health score", "Is my issue Wi-Fi or ISP?").

### 6. Diagnostics Center
- **Ping Test**: ICMP round-trip latency, jitter, and packet loss metrics.
- **DNS Resolution**: Dual-stack IPv4/IPv6 address lookup with latency profiling.
- **Traceroute**: Step-by-step route visualization showing intermediate router hops.
- **TCP Port Probe**: Fast socket reachability verification for arbitrary host/port combinations.
- **Stability Test**: Configurable continuous ping test (5–120s) with live variance graph.
- **Dual-Stage Connectivity**: Verifies Gateway (local link) vs. Cloudflare (WAN internet).

### 7. Optimization Recommendations & Reports
- Automated contextual recommendations categorizing priority (High, Medium, Low).
- Detects Wi-Fi link speed vs. throughput bottlenecks, band congestion, and high jitter.
- Exportable comprehensive assessment reports formatted for browser printing and PDF generation.

---

## Quick Start (Windows)

### Requirements
- Windows 10 or 11
- Python 3.11, 3.12, or 3.13

### 1. Launch with One Click
Double-click `run.bat` in the project root. It will automatically detect your virtual environment, start the server, and output the URL:
```cmd
http://127.0.0.1:5000
```

### 2. Manual Setup
```powershell
# Open terminal in project directory
cd "c:\Users\Kartik Gupta\Desktop\CN PBL"

# Activate the Python 3.13 virtual environment
.venv313\Scripts\activate

# Or install dependencies in your existing environment
pip install -r requirements.txt

# Run the application
python app.py
```

### 3. Optional: Configure AI Provider (Groq Free Tier Recommended)
Copy `.env.example` to `.env` and set your Groq API key (free at [console.groq.com/keys](https://console.groq.com/keys)):
```ini
AI_PROVIDER=groq
GROQ_API_KEY=gsk_your_groq_api_key_here
GROQ_MODEL=llama-3.3-70b-versatile
```
*(Alternatively, you can configure `gemini` or `openai`. If no API key is provided, NetScope AI operates in zero-configuration offline rule-based mode.)*

---

## Technical Standards & Verification

- **Security**: No `shell=True` subprocess calls; strict host validation prevents injection; API keys never leak to frontend code.
- **Data Integrity**: Clean SQLite schema with foreign key cascades and WAL mode for concurrent read/write stability.
- **Responsiveness**: Fully asynchronous non-blocking speed tests and background diagnostic tasks.
