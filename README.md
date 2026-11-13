# Signal Desk — Wi-Fi Coverage Analyzer

Signal Desk is a local Flask application for recording Wi-Fi signal measurements, reviewing coverage history, detecting weak/dead coverage, and running practical network diagnostics.

## Run on Windows

1. Create a virtual environment: `py -m venv .venv`
2. Activate it: `.venv\Scripts\activate`
3. Install dependencies: `pip install -r requirements.txt`
4. Start the app: `py app.py` or double-click `run.bat`
5. Open `http://127.0.0.1:5000`

## Implemented backend

- Live Wi-Fi status from Windows `netsh wlan show interfaces`, `ipconfig`, and `getmac`
- SQLite tables for Wi-Fi history, coverage grids/cells, and diagnostic history
- Manual coverage measurements only; cells are never auto-populated
- Ping packet counts/loss/min/max/average, DNS resolution, traceroute hops, and TCP checks
- Weak/dead-zone summaries based only on measured RSSI
- PNG heatmap export for measured RSSI values, or measured signal percentage when RSSI is unavailable
- Safe subprocess execution with argument lists and no `shell=True`
- REST routes under `/api/status`, `/api/wifi`, `/api/coverage`, and `/api/diagnostics`

Windows `netsh` commonly exposes signal percentage but not RSSI in dBm. The backend stores that percentage as a measured value and leaves `rssi_dbm` null when the adapter/driver does not expose RSSI; it never converts percentage into fake dBm. RSSI-based classifications, history charts, and RSSI heatmap cells therefore remain clearly unavailable on those adapters. Heatmap export uses the measured percentage instead, preserving the adapter's actual value without converting it into fake dBm.
