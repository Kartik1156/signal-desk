/**
 * NetScope AI — Frontend Application
 * All UI interactions connected to real backend APIs.
 * No fake data displayed as real measurements.
 */

// ============================================================
// STATE
// ============================================================
const state = {
  network: {},
  latestSpeed: null,
  health: {},
  signalHistory: [],
  latencyHistory: [],
  measurements: [],
  summary: {},
  selectedCell: null,
  gridSize: 5,
  charts: { signal: null, latency: null, histSpeed: null, stability: null },

  // Buildings & Facilities Workspace
  buildings: [],
  activeBuilding: null,
  activeFloor: null,
  activeBuildingTab: 'floormap',
  activeBuildingOverview: null,
  activeTool: 'pan',
  floorPlanImage: null,
  floorPlanCtx: null,
  rooms: [],
  selectedRoom: null,
  editingRoom: null,
  measurementPoints: [],
  accessPoints: [],
  heatmapVisible: false,
  heatmapData: [],
  selectedPoint: null,
  canvasScale: 1.0,
  canvasOffsetX: 0,
  canvasOffsetY: 0,
  isPanning: false,
  panStart: { x: 0, y: 0 },
  isDraggingRoom: false,
  draggedRoom: null,
  dragStartMouse: { x: 0, y: 0 },
  dragRoomOrigPos: { x: 0, y: 0 },
  newAreaCoords: null,

  // Speed test
  speedTestPoll: null,

  // AI
  aiMessages: [],
};

// ============================================================
// UTILS
// ============================================================
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

// Safe DOMTokenList helpers to prevent "token must not be empty" exceptions
function safeClassAdd(el, ...tokens) {
  if (!el || !el.classList) return;
  tokens.forEach(t => {
    if (typeof t === 'string' && t.trim()) {
      el.classList.add(t.trim());
    }
  });
}

function safeClassRemove(el, ...tokens) {
  if (!el || !el.classList) return;
  tokens.forEach(t => {
    if (typeof t === 'string' && t.trim()) {
      el.classList.remove(t.trim());
    }
  });
}

function safeClassToggle(el, token, condition) {
  if (!el || !el.classList || typeof token !== 'string' || !token.trim()) return;
  if (condition !== undefined) {
    el.classList.toggle(token.trim(), Boolean(condition));
  } else {
    el.classList.toggle(token.trim());
  }
}

function fmt(val, unit = '', decimals = 1) {
  if (val == null || val === undefined) return '—';
  return `${typeof val === 'number' ? val.toFixed(decimals) : val}${unit}`;
}
function fmtTime(iso) {
  if (!iso) return '—';
  return new Date(iso).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' });
}
function fmtDate(iso) {
  if (!iso) return '—';
  return new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
}

function toast(msg, type = 'info') {
  const container = $('#toast-container');
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.textContent = msg;
  container.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

async function api(url, options = {}) {
  const r = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}

function markdownToHtml(md) {
  return md
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/^#{1,3}\s+(.+)$/gm, '<strong>$1</strong>')
    .replace(/^- (.+)$/gm, '• $1')
    .replace(/^(\d+)\. (.+)$/gm, '$1. $2')
    .replace(/\n{2,}/g, '</p><p>')
    .replace(/\n/g, '<br>')
    .replace(/^/, '<p>')
    .replace(/$/, '</p>');
}

// ============================================================
// NAVIGATION
// ============================================================
const PAGE_TITLES = {
  overview: 'Overview',
  intelligence: 'Network Intelligence',
  speedtest: 'Speed Test',
  coverage: 'Coverage Mapping',
  buildings: 'Buildings & Floors',
  ai: 'AI Network Analyst',
  diagnostics: 'Diagnostics Center',
  optimization: 'Optimization',
  history: 'Network History',
  reports: 'Reports',
};

function navigate(page) {
  const target = page || 'overview';
  $$('.page').forEach(s => s.classList.toggle('active-page', s.id === `page-${target}`));
  $$('.nav-item').forEach(a => a.classList.toggle('active', a.dataset.page === target));
  $('#page-title').textContent = PAGE_TITLES[target] || target;
  location.hash = target;

  // Lazy-load page data
  if (target === 'overview') loadNetwork();
  if (target === 'intelligence') loadNetwork();
  if (target === 'speedtest') loadSpeedHistory();
  if (target === 'coverage') loadCoverage();
  if (target === 'buildings') loadBuildings();
  if (target === 'diagnostics') loadDiagnosticHistory();
  if (target === 'optimization') loadOptimization();
  if (target === 'history') loadHistory();
  if (target === 'ai') updateAIContext();
  if (target === 'reports') loadReportsHistory();
}

$$('.nav-item').forEach(a => {
  a.addEventListener('click', e => { e.preventDefault(); navigate(a.dataset.page); });
});
document.addEventListener('click', e => {
  const btn = e.target.closest('[data-nav]');
  if (btn) navigate(btn.dataset.nav);
});
window.addEventListener('hashchange', () => navigate(location.hash.slice(1)));

// Sidebar toggle (mobile)
$('#sidebar-toggle').addEventListener('click', () => $('#sidebar').classList.toggle('open'));

// ============================================================
// NETWORK DATA
// ============================================================
async function loadNetwork() {
  try {
    const [network, health] = await Promise.all([
      api('/api/wifi/current'),
      api('/api/health/current').catch(() => null),
    ]);
    state.network = network || {};
    state.health = health || {};

    // Isolated DOM rendering boundary so UI rendering glitches are not falsely reported as network failures
    try {
      renderNetworkBanner();
      renderKPIs();
      renderIntelligence();
      updateAIContext();
    } catch (renderErr) {
      console.error('DOM rendering error in loadNetwork:', renderErr);
    }

    const sigVal = network.rssi_dbm != null ? network.rssi_dbm : network.signal_percentage;
    if (sigVal != null) {
      state.signalHistory.push({ ts: Date.now(), v: sigVal, rssi: network.rssi_dbm != null });
      state.signalHistory = state.signalHistory.slice(-30);
    }
    if (network.latency_ms != null) {
      state.latencyHistory.push({ ts: Date.now(), v: network.latency_ms });
      state.latencyHistory = state.latencyHistory.slice(-30);
    }
    try {
      renderSignalChart();
      renderLatencyChart();
    } catch (chartErr) {
      console.error('Chart rendering error:', chartErr);
    }

    const lastUpdated = $('#last-updated');
    if (lastUpdated) lastUpdated.textContent = `Updated ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;

    // Sidebar status
    const dot = $('#sidebar-status-dot');
    const statusLabel = $('#sidebar-status-label');
    const ssidEl = $('#sidebar-ssid');
    if (ssidEl) ssidEl.textContent = network.ssid || 'Not connected';
    if (dot && statusLabel) {
      if (network.connection_status === 'Connected' && network.internet_status === 'Connected') {
        dot.className = 'status-indicator connected';
        statusLabel.textContent = 'Connected · Internet OK';
      } else if (network.connection_status === 'Connected') {
        dot.className = 'status-indicator degraded';
        statusLabel.textContent = 'Connected · No internet';
      } else {
        dot.className = 'status-indicator disconnected';
        statusLabel.textContent = 'No connection';
      }
    }
  } catch (err) {
    console.error('Backend network error in loadNetwork:', err);
    toast('Failed to load network data: ' + err.message, 'error');
  }
}

function renderNetworkBanner() {
  const n = state.network;
  $('#banner-ssid').textContent = n.ssid || 'No active Wi-Fi connection';
  const meta = [
    n.bssid ? `BSSID: ${n.bssid}` : null,
    n.ipv4 ? `IP: ${n.ipv4}` : null,
    n.interface ? `Interface: ${n.interface}` : null,
  ].filter(Boolean).join(' · ');
  $('#banner-meta').textContent = meta || 'Connection details unavailable';

  const bandEl = $('#bb-band-val');
  bandEl.textContent = n.frequency_band || '—';
  bandEl.className = 'bb-val' + (n.frequency_band ? ' good' : '');

  $('#bb-channel-val').textContent = n.channel ? `${n.channel}` : '—';

  const linkEl = $('#bb-link-val');
  if (n.link_speed_mbps) {
    linkEl.textContent = `${n.link_speed_mbps} Mbps`;
    linkEl.title = 'Negotiated Wi-Fi link speed (PHY rate) — not actual internet throughput';
  } else {
    linkEl.textContent = '—';
  }

  const inetEl = $('#bb-internet-val');
  const inetStatus = n.internet_status || '—';
  inetEl.textContent = inetStatus;
  inetEl.className = 'bb-val' + (inetStatus === 'Connected' ? ' good' : (inetStatus === 'Unreachable' ? ' bad' : ''));

  // Wi-Fi icon tinting
  const iconWrap = $('#banner-wifi-icon');
  const cls = n.signal_classification;
  iconWrap.className = 'wifi-icon-wrap';
  if (cls && cls.tier <= 2) iconWrap.classList.add('weak');
  if (cls && cls.tier <= 1) iconWrap.classList.add('dead');
}

function renderKPIs() {
  const n = state.network;
  const h = state.health;

  // Health score ring
  if (h.score != null) {
    const circumference = 327; // 2 * π * 52
    const dash = (h.score / 100) * circumference;
    $('#health-ring').style.strokeDasharray = `${dash} ${circumference}`;
    const gradeClass = { A: '', B: 'grade-b', C: 'grade-c', D: 'grade-d', F: 'grade-f' }[h.grade] || '';
    $('#health-ring').className = `ring-fill ${gradeClass}`;
    $('#health-score-val').textContent = Math.round(h.score);
    $('#health-grade').textContent = `${h.grade} — ${h.grade_label}`;
    $('#health-note').textContent = h.note || 'Multi-factor score from available measurements';

    // Show breakdown
    if (h.factors && h.factors.length) {
      const panel = $('#health-breakdown');
      panel.style.display = 'block';
      renderFactorBars('#factor-bars', h.factors);
      $('#health-breakdown-note').textContent = h.note || '';
    }
  } else {
    $('#health-score-val').textContent = '—';
    $('#health-grade').textContent = '—';
    $('#health-note').textContent = 'Run a speed test for a complete score';
  }

  // Signal KPI
  const cls = n.signal_classification || {};
  const sigText = n.rssi_dbm != null ? `${n.rssi_dbm} dBm` : (n.signal_percentage != null ? `${n.signal_percentage}%` : '—');
  $('#kpi-signal-val').textContent = sigText;
  $('#kpi-signal-sub').textContent = cls.basis || 'No signal data';
  setKpiClass('kpi-signal', cls.tier);

  // Latency KPI
  const lat = n.latency_ms;
  $('#kpi-latency-val').textContent = lat != null ? `${lat} ms` : '—';
  setKpiClassLatency('kpi-latency', lat);

  // Download/Upload from latest speed test or state
  const spd = state.latestSpeed;
  $('#kpi-download-val').textContent = spd?.download_mbps != null ? `${spd.download_mbps.toFixed(1)}` : '—';
  $('#kpi-download-sub').textContent = spd ? `Mbps · ${fmtTime(spd.timestamp)}` : 'Run speed test';
  $('#kpi-upload-val').textContent = spd?.upload_mbps != null ? `${spd.upload_mbps.toFixed(1)}` : '—';
  $('#kpi-upload-sub').textContent = spd ? 'Mbps upload' : 'Run speed test';

  // Jitter and packet loss
  const jitter = n.jitter_ms;
  $('#kpi-jitter-val').textContent = jitter != null ? `${jitter} ms` : (spd?.jitter_ms != null ? `${spd.jitter_ms} ms` : '—');
  const loss = n.packet_loss || spd?.packet_loss_pct;
  $('#kpi-loss-val').textContent = loss != null ? `${loss}%` : '—';
}

function setKpiClass(id, tier) {
  const el = $(`#${id}`);
  if (!el) return;
  el.className = 'kpi';
  if (tier >= 4) safeClassAdd(el, 'good');
  else if (tier <= 2 && tier > 1) safeClassAdd(el, 'warn');
  else if (tier === 1) safeClassAdd(el, 'bad');
}

function setKpiClassLatency(id, ms) {
  const el = $(`#${id}`);
  if (!el) return;
  el.className = 'kpi';
  if (ms == null) return;
  if (ms <= 30) safeClassAdd(el, 'good');
  else if (ms <= 150 && ms > 80) safeClassAdd(el, 'warn');
  else if (ms > 150) safeClassAdd(el, 'bad');
}

function renderFactorBars(selector, factors) {
  const container = $(selector);
  if (!container) return;
  container.innerHTML = '';
  factors.forEach(f => {
    if (f.score == null) return;
    const pct = f.score;
    const cls = pct >= 80 ? 'excellent' : pct >= 60 ? 'good' : pct >= 40 ? 'moderate' : pct >= 20 ? 'poor' : 'critical';
    const valStr = f.value != null ? ` (${f.value}${f.unit ? ' ' + f.unit : ''})` : '';
    container.innerHTML += `
      <div class="factor-bar">
        <div class="fb-header">
          <span class="fb-label">${f.label}${valStr}</span>
          <span class="fb-score">${Math.round(pct)}/100 · ${Math.round(f.weight * 100)}% weight</span>
        </div>
        <div class="fb-track"><div class="fb-fill ${cls}" style="width:${pct}%"></div></div>
      </div>
    `;
  });
}

function renderIntelligence() {
  const n = state.network;
  const cls = n.signal_classification || {};

  // Signal bar height
  const pct = n.signal_percentage;
  const barPct = pct != null ? pct : (n.rssi_dbm != null ? Math.min(100, Math.max(0, (n.rssi_dbm + 100) * 2)) : 0);
  $('#ni-signal-bar').style.height = `${barPct}%`;
  $('#ni-signal-pct').textContent = n.rssi_dbm != null ? `${n.rssi_dbm} dBm` : (pct != null ? `${pct}%` : '—');
  $('#ni-ssid').textContent = n.ssid || 'Not connected';

  const statusEl = $('#ni-status');
  statusEl.textContent = n.connection_status || 'Unknown';
  statusEl.className = `status-pill ${n.connection_status?.toLowerCase() === 'connected' ? 'connected' : 'disconnected'}`;

  // Classification
  $('#ni-classification').textContent = cls.label ?
    `Signal classification: ${cls.label} · Basis: ${cls.basis}` :
    'Signal classification unavailable';

  // Wireless details
  const na = val => val ? val : '<span class="unavailable">Not available from adapter</span>';
  $('#ni-bssid').innerHTML = n.bssid ? `<span>${n.bssid}</span>` : '<span class="unavailable">Not available</span>';
  $('#ni-band').innerHTML = n.frequency_band ? n.frequency_band : '<span class="unavailable">Not detected</span>';
  $('#ni-channel').innerHTML = n.channel ? `${n.channel}` : '<span class="unavailable">Not available</span>';
  $('#ni-chwidth').innerHTML = n.channel_width || '<span class="unavailable">Not available from adapter</span>';
  $('#ni-linkspeed').innerHTML = n.link_speed_mbps ? `${n.link_speed_mbps} Mbps <span style="color:var(--muted); font-size:9px;">(PHY rate, not internet speed)</span>` : '<span class="unavailable">Not available from adapter</span>';
  $('#ni-rssi').innerHTML = n.rssi_dbm != null ? `${n.rssi_dbm} dBm` : '<span class="unavailable">Not exposed by adapter/driver</span>';
  $('#ni-sigpct').innerHTML = n.signal_percentage != null ? `${n.signal_percentage}%` : '<span class="unavailable">Unavailable</span>';

  // IP config
  $('#ni-iface').textContent = n.interface || '—';
  $('#ni-ipv4').textContent = n.ipv4 || '—';
  $('#ni-ipv6').textContent = n.ipv6 || '—';
  $('#ni-gw').textContent = n.gateway || '—';
  $('#ni-dns').textContent = (n.dns_servers || []).join(', ') || '—';
  $('#ni-mac').textContent = n.mac_address || '—';

  // Live performance
  $('#ni-latency').textContent = n.latency_ms != null ? `${n.latency_ms} ms (gateway ping)` : '—';
  $('#ni-jitter').textContent = n.jitter_ms != null ? `${n.jitter_ms} ms` : '—';
  $('#ni-pktloss').textContent = n.packet_loss != null ? `${n.packet_loss}%` : '—';
  $('#ni-internet').textContent = n.internet_status || '—';
  $('#ni-internetlat').textContent = n.internet_latency_ms != null ? `${n.internet_latency_ms} ms` : '—';
}

// ============================================================
// CHARTS
// ============================================================
function renderSignalChart() {
  const empty = $('#signal-empty');
  if (!state.signalHistory.length) { if (empty) empty.style.display = 'flex'; return; }
  if (empty) empty.style.display = 'none';
  if (state.charts.signal) state.charts.signal.destroy();

  const usesRssi = state.signalHistory.some(p => p.rssi);
  const data = state.signalHistory.map(p => p.v);
  const labels = state.signalHistory.map(p => new Date(p.ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
  const unit = usesRssi ? 'dBm' : '%';
  $('#signal-unit').textContent = unit;

  state.charts.signal = new Chart($('#signal-chart'), {
    type: 'line',
    data: { labels, datasets: [{ data, borderColor: '#2563eb', backgroundColor: 'rgba(37,99,235,.06)', fill: true, tension: .3, pointRadius: 2, pointBackgroundColor: '#2563eb' }] },
    options: {
      maintainAspectRatio: false, animation: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { display: false }, ticks: { color: '#94a3b8', font: { size: 10 }, maxTicksLimit: 6 } },
        y: {
          suggestedMin: usesRssi ? -100 : 0, suggestedMax: usesRssi ? -30 : 100,
          grid: { color: '#e2e8f0' },
          ticks: { color: '#94a3b8', font: { size: 10 }, callback: v => `${v} ${unit}` }
        }
      }
    }
  });
}

function renderLatencyChart() {
  const empty = $('#latency-empty');
  if (!state.latencyHistory.length) { if (empty) empty.style.display = 'flex'; return; }
  if (empty) empty.style.display = 'none';
  if (state.charts.latency) state.charts.latency.destroy();

  const data = state.latencyHistory.map(p => p.v);
  const labels = state.latencyHistory.map(p => new Date(p.ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
  const max = Math.max(...data);

  state.charts.latency = new Chart($('#latency-chart'), {
    type: 'line',
    data: { labels, datasets: [{ data, borderColor: '#64748b', backgroundColor: 'rgba(100,116,139,.06)', fill: true, tension: .3, pointRadius: 2, pointBackgroundColor: '#64748b' }] },
    options: {
      maintainAspectRatio: false, animation: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { display: false }, ticks: { color: '#94a3b8', font: { size: 10 }, maxTicksLimit: 6 } },
        y: { beginAtZero: true, suggestedMax: Math.max(100, max + 20), grid: { color: '#e2e8f0' }, ticks: { color: '#94a3b8', font: { size: 10 }, callback: v => `${v} ms` } }
      }
    }
  });
}

// ============================================================
// SPEED TEST
// ============================================================
let speedTestRunning = false;

$('#st-start-btn').addEventListener('click', async () => {
  if (speedTestRunning) return;
  speedTestRunning = true;
  $('#st-btn-label').textContent = 'Testing…';
  $('#st-start-btn').classList.add('running');
  $('#st-progress').textContent = 'Preparing speed test…';
  $('#st-dl-val').textContent = '—';
  $('#st-ul-val').textContent = '—';
  $('#st-latency-val').textContent = '—';
  $('#st-jitter-val').textContent = '—';
  $('#st-loss-val').textContent = '—';

  try {
    await api('/api/speedtest/start', { method: 'POST' });
    state.speedTestPoll = setInterval(pollSpeedTest, 1000);
  } catch (err) {
    toast('Speed test failed: ' + err.message, 'error');
    speedTestRunning = false;
    $('#st-btn-label').textContent = 'Start Test';
    $('#st-start-btn').classList.remove('running');
  }
});

async function pollSpeedTest() {
  try {
    const status = await api('/api/speedtest/status');

    if (status.progress && status.progress.length) {
      const last = status.progress[status.progress.length - 1];
      $('#st-progress').textContent = last.detail;
    }

    if (status.result) {
      clearInterval(state.speedTestPoll);
      speedTestRunning = false;
      $('#st-btn-label').textContent = 'Start Test';
      $('#st-start-btn').classList.remove('running');
      renderSpeedResult(status.result);
      state.latestSpeed = status.result;
      await loadSpeedHistory();
      toast('Speed test complete!', 'success');
    }

    if (status.error) {
      clearInterval(state.speedTestPoll);
      speedTestRunning = false;
      $('#st-btn-label').textContent = 'Start Test';
      $('#st-start-btn').classList.remove('running');
      toast('Speed test error: ' + status.error, 'error');
      $('#st-progress').textContent = 'Error: ' + status.error;
    }

    if (!status.running && !status.result && !status.error) {
      clearInterval(state.speedTestPoll);
      speedTestRunning = false;
      $('#st-btn-label').textContent = 'Start Test';
      $('#st-start-btn').classList.remove('running');
    }
  } catch (err) {
    clearInterval(state.speedTestPoll);
    speedTestRunning = false;
    $('#st-btn-label').textContent = 'Start Test';
    $('#st-start-btn').classList.remove('running');
  }
}

function renderSpeedResult(result) {
  const dl = result.download;
  const ul = result.upload;
  const dlMbps = dl?.available ? dl.mbps : null;
  const ulMbps = ul?.available ? ul.mbps : null;

  // Gauge arcs (arc path total = 251)
  const maxDl = 200, maxUl = 100;
  const dlArc = dlMbps != null ? Math.min(1, dlMbps / maxDl) * 251 : 0;
  const ulArc = ulMbps != null ? Math.min(1, ulMbps / maxUl) * 251 : 0;
  $('#st-dl-arc').style.strokeDasharray = `${dlArc} 251`;
  $('#st-ul-arc').style.strokeDasharray = `${ulArc} 251`;

  $('#st-dl-val').textContent = dlMbps != null ? dlMbps.toFixed(1) : '—';
  $('#st-ul-val').textContent = ulMbps != null ? ulMbps.toFixed(1) : '—';
  $('#st-latency-val').textContent = result.idle_latency != null ? result.idle_latency.toFixed(1) : '—';
  $('#st-jitter-val').textContent = result.jitter_ms != null ? result.jitter_ms.toFixed(1) : '—';
  $('#st-loss-val').textContent = result.packet_loss_pct != null ? result.packet_loss_pct.toFixed(1) : '—';
  $('#st-loss-note').textContent = result.packet_loss_note || '';
  $('#st-server-val').textContent = result.server || '—';
  $('#st-progress').textContent = 'Test complete.';

  if (result.health) {
    const hrow = $('#st-health-row');
    hrow.style.display = 'block';
    $('#st-health-score').textContent = result.health.score != null ? result.health.score.toFixed(1) : '—';
    const gradeEl = $('#st-health-grade');
    gradeEl.textContent = result.health.grade_label || '—';
    gradeEl.className = 'sth-grade';
    renderFactorBars('#st-factor-bars', result.health.factors || []);

    // Update overview health
    state.health = result.health;
    renderKPIs();
  }
}

async function loadSpeedHistory() {
  try {
    const history = await api('/api/speedtest/history');
    const list = $('#st-history-list');
    if (!history.length) {
      list.innerHTML = '<div class="empty-state">No speed tests recorded yet.</div>';
      return;
    }

    // Store latest
    state.latestSpeed = history[0];

    list.innerHTML = history.map(r => `
      <div class="st-hist-item">
        <div class="sti-row">
          <div>
            <div class="sti-speeds">↓ ${r.download_mbps != null ? r.download_mbps.toFixed(1) : '—'} · ↑ ${r.upload_mbps != null ? r.upload_mbps.toFixed(1) : '—'} Mbps</div>
            <div class="sti-date">${fmtDate(r.timestamp)} · ${r.ssid || '—'}</div>
          </div>
          ${r.health_grade ? `<span class="sti-grade">${r.health_grade}</span>` : ''}
        </div>
        <div style="color:var(--muted);font-size:10px;margin-top:4px;">
          Latency: ${r.idle_latency_ms != null ? r.idle_latency_ms.toFixed(1) + ' ms' : '—'} ·
          Jitter: ${r.jitter_ms != null ? r.jitter_ms.toFixed(1) + ' ms' : '—'} ·
          Loss: ${r.packet_loss_pct != null ? r.packet_loss_pct + '%' : '—'}
        </div>
      </div>
    `).join('');
  } catch (err) {
    console.error('Speed history load error:', err);
  }
}

$('#st-refresh-history').addEventListener('click', loadSpeedHistory);

// ============================================================
// COVERAGE (legacy grid)
// ============================================================
async function loadCoverage() {
  try {
    state.measurements = await api('/api/wifi/history');
    state.summary = await api('/api/coverage/summary');
    buildGrid();
  } catch (err) { console.error('Coverage load error:', err); }
}

function buildGrid() {
  state.selectedCell = null;
  $('#selected-cell').textContent = 'No cell selected';
  $('#grid-empty').style.display = 'none';
  const grid = $('#coverage-grid');
  grid.style.gridTemplateColumns = `repeat(${state.gridSize}, 1fr)`;
  grid.innerHTML = '';
  for (let r = 1; r <= state.gridSize; r++) {
    for (let c = 1; c <= state.gridSize; c++) {
      const key = `${r}-${c}`;
      const m = state.measurements.find(x => x.cell === key);
      const btn = document.createElement('button');
      btn.className = `grid-cell ${m ? signalClass(m) : 'unmeasured'}`;
      btn.textContent = m ? signalText(m) : '';
      btn.dataset.cell = key;
      btn.addEventListener('click', () => selectCell(key));
      grid.appendChild(btn);
    }
  }
}

function signalClass(m) {
  const r = m.rssi_dbm, p = m.signal_percentage;
  if (r != null) {
    if (r >= -50) return 'excellent';
    if (r >= -60) return 'good';
    if (r >= -70) return 'moderate';
    if (r >= -80) return 'weak';
    return 'very-weak';
  }
  if (p != null) {
    if (p >= 80) return 'excellent';
    if (p >= 60) return 'good';
    if (p >= 40) return 'moderate';
    if (p >= 20) return 'weak';
    return 'very-weak';
  }
  return 'unmeasured';
}
function signalText(m) {
  if (m.rssi_dbm != null) return `${m.rssi_dbm}`;
  if (m.signal_percentage != null) return `${m.signal_percentage}%`;
  return '';
}

function selectCell(key) {
  state.selectedCell = key;
  $$('.grid-cell').forEach(c => c.classList.toggle('selected', c.dataset.cell === key));
  $('#selected-cell').textContent = `Cell ${key}`;
  const m = state.measurements.find(x => x.cell === key);
  const mr = $('#measure-result');
  mr.innerHTML = m ?
    `<span>Last reading</span><strong>${signalText(m)}</strong><small>${m.quality || ''} · ${fmtTime(m.created_at)}</small>` :
    '<span>Last reading</span><strong>—</strong><small>Ready to measure</small>';
}

$('#create-grid').addEventListener('click', async () => {
  const size = Number($('#grid-size').value);
  state.gridSize = size;
  try {
    await api('/api/coverage/grid', { method: 'POST', body: JSON.stringify({ size }) });
    await loadCoverage();
    toast('Grid created.', 'success');
  } catch (err) { toast(err.message, 'error'); }
});

$('#measure-signal').addEventListener('click', async () => {
  if (!state.selectedCell) { toast('Select a grid cell first.', 'error'); return; }
  const [row, column] = state.selectedCell.split('-').map(Number);
  try {
    await api('/api/coverage/measure', { method: 'POST', body: JSON.stringify({ row, column }) });
    await loadCoverage();
    selectCell(state.selectedCell);
    toast(`Measurement saved for cell ${state.selectedCell}.`, 'success');
  } catch (err) { toast(err.message, 'error'); }
});

$('#clear-grid').addEventListener('click', async () => {
  try {
    await api('/api/coverage/grid', { method: 'DELETE' });
    await loadCoverage();
    toast('Grid cleared.', 'success');
  } catch (err) { toast(err.message, 'error'); }
});

$('#export-heatmap').addEventListener('click', () => {
  if (!state.measurements.length) { toast('Record a measurement first.', 'error'); return; }
  window.location.href = '/api/heatmap';
});

$('#grid-size').addEventListener('change', () => { state.gridSize = Number($('#grid-size').value); });

// ============================================================
// BUILDINGS, FLOORS, AREAS & COVERAGE HEATMAP
// ============================================================

const ROOM_CATEGORIES = {
  classroom: { label: 'Classroom', color: '#10b981', fill: 'rgba(16, 185, 129, 0.22)', icon: '📚' },
  lab: { label: 'Computer Lab', color: '#3b82f6', fill: 'rgba(59, 130, 246, 0.22)', icon: '💻' },
  office: { label: 'Faculty / Office', color: '#f59e0b', fill: 'rgba(245, 158, 11, 0.22)', icon: '💼' },
  library: { label: 'Library', color: '#8b5cf6', fill: 'rgba(139, 92, 246, 0.22)', icon: '📖' },
  corridor: { label: 'Corridor', color: '#64748b', fill: 'rgba(100, 116, 139, 0.15)', icon: '🚶' },
  server_room: { label: 'Server Room', color: '#ef4444', fill: 'rgba(239, 68, 68, 0.22)', icon: '🖥️' },
  auditorium: { label: 'Auditorium', color: '#ec4899', fill: 'rgba(236, 72, 153, 0.22)', icon: '🎭' },
  cafeteria: { label: 'Cafeteria', color: '#14b8a6', fill: 'rgba(20, 184, 166, 0.22)', icon: '☕' },
  common: { label: 'Common Area', color: '#06b6d4', fill: 'rgba(6, 182, 212, 0.22)', icon: '🛋️' },
  other: { label: 'Other Area', color: '#6366f1', fill: 'rgba(99, 102, 241, 0.22)', icon: '📍' }
};

function getCategoryMeta(type) {
  return ROOM_CATEGORIES[type] || ROOM_CATEGORIES.other;
}

function escHtml(s) {
  return String(s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function gradeBadgeType(grade) {
  if (!grade) return 'neutral';
  const g = String(grade).toUpperCase();
  if (g === 'A') return 'success';
  if (g === 'B') return 'primary';
  if (g === 'C') return 'warning';
  if (g === 'D' || g === 'F') return 'danger';
  return 'neutral';
}

function badgeType(status) {
  if (!status) return 'neutral';
  const s = String(status).toLowerCase();
  if (s.includes('good') || s.includes('optimal')) return 'success';
  if (s.includes('moderate')) return 'primary';
  if (s.includes('weak') || s.includes('critical') || s.includes('deficit')) return 'danger';
  if (s.includes('improve')) return 'warning';
  return 'neutral';
}

// ------------------------------------------------------------
// 1. BUILDINGS LIST & DASHBOARD
// ------------------------------------------------------------
async function loadBuildings() {
  try {
    state.buildings = await api('/api/buildings');
    const badge = $('#building-count-badge');
    if (badge) badge.textContent = state.buildings.length;
    renderBuildingsList();
  } catch (err) {
    toast('Failed to load buildings: ' + err.message, 'error');
  }
}

function renderBuildingsList() {
  const list = $('#buildings-list');
  if (!list) return;
  if (!state.buildings.length) {
    list.innerHTML = '<div class="empty-state">No buildings created yet. Click "+ New Building" to start.</div>';
    return;
  }
  list.innerHTML = state.buildings.map(b => {
    const isSelected = state.activeBuilding?.id === b.id;
    const deadZonesHtml = b.dead_zones > 0
      ? `<span class="badge badge-danger" style="font-size:10px;">⚠️ ${b.dead_zones} Dead Zone(s)</span>`
      : '';
    const avgDl = b.avg_download != null ? `${b.avg_download.toFixed(1)} Mbps` : '—';
    const covPct = b.coverage_pct != null ? `${b.coverage_pct}%` : '—';
    return `
      <div class="building-item${isSelected ? ' active' : ''}" data-id="${b.id}">
        <div style="display:flex; align-items:flex-start; justify-content:space-between; gap:8px;">
          <div>
            <div class="bi-name">${escHtml(b.name)}</div>
            <div class="bi-meta">
              ${b.floor_count || 0} floor(s) · ${b.num_blocks || 1} block(s) · ${b.measurement_count || 0} test(s)
            </div>
          </div>
          <span class="bi-type">${escHtml(b.building_type || 'other')}</span>
        </div>
        ${b.address ? `<div class="bi-meta" style="margin-top:4px;">📍 ${escHtml(b.address)}</div>` : ''}
        <div style="display:flex; align-items:center; gap:8px; margin-top:8px; font-size:11px; color:var(--muted);">
          <span>Avg ↓ <strong>${avgDl}</strong></span>
          <span>·</span>
          <span>Coverage <strong>${covPct}</strong></span>
          ${deadZonesHtml}
        </div>
        <div class="bi-actions" style="margin-top:10px;">
          <button class="btn btn-sm btn-primary" onclick="openBuilding(${b.id})">Open Dashboard →</button>
          <button class="btn btn-sm btn-danger" onclick="deleteBuilding(${b.id})">Delete</button>
        </div>
      </div>
    `;
  }).join('');
}

async function openBuilding(id) {
  try {
    const [b, overview, aiStatus] = await Promise.all([
      api(`/api/buildings/${id}`),
      api(`/api/buildings/${id}/overview`).catch(() => null),
      api(`/api/buildings/${id}/ai-status`).catch(() => null)
    ]);
    state.activeBuilding = b;
    state.activeBuildingOverview = overview;
    state.activeAIStatus = aiStatus;

    // Show dashboard
    const detail = $('#building-detail');
    if (detail) detail.style.display = 'block';

    // Populate header
    $('#bd-name').textContent = b.name;
    const typeBadge = $('#bd-type-badge');
    if (typeBadge) {
      typeBadge.textContent = (b.building_type || 'Facility').toUpperCase();
    }
    const addr = $('#bd-address');
    if (addr) addr.textContent = b.address ? `📍 ${b.address}` : '';
    const desc = $('#bd-desc');
    if (desc) desc.textContent = b.description || 'Facility network assessment, multi-floor coverage heatmap, and AI optimization.';

    // Populate KPIs
    updateBuildingKPIs(b, overview);

    // Setup navigation tabs
    setupBuildingTabs();

    // Render floor tabs
    renderFloorTabs();

    // Update freshness indicators
    updateAIFreshnessBadges(aiStatus);

    // Populate building-wide overview tab
    if (overview) {
      renderBuildingOverview(overview);
    }

    // Default to floormap tab
    switchBuildingTab(state.activeBuildingTab || 'floormap');

    // Open first floor or clear canvas
    if (b.floors && b.floors.length > 0) {
      await openFloor(b.floors[0].id);
    } else {
      clearFloorCanvas();
      showNoPlanOverlay(true, 'No floors added to this building yet. Click "+ Add Floor" above.');
    }

    renderBuildingsList();
  } catch (err) {
    toast('Failed to open building: ' + err.message, 'error');
  }
}

function updateBuildingKPIs(b, ov) {
  const fCount = b.floors ? b.floors.length : (b.floor_count || 0);
  $('#bkpi-floors').textContent = fCount;
  $('#bkpi-blocks').textContent = b.num_blocks || 1;
  $('#bkpi-areas').textContent = ov ? (ov.total_rooms ?? '—') : '—';
  $('#bkpi-points').textContent = ov ? (ov.total_points ?? '—') : '—';
  $('#bkpi-download').textContent = ov && ov.avg_download != null ? `${ov.avg_download.toFixed(1)} Mbps` : '—';
  $('#bkpi-latency').textContent = ov && ov.avg_latency != null ? `${ov.avg_latency} ms` : '—';
  $('#bkpi-coverage').textContent = ov && ov.coverage_pct != null ? `${ov.coverage_pct}%` : '—';
  
  const dzEl = $('#bkpi-deadzones');
  const dzCount = ov ? (ov.dead_zones ?? 0) : 0;
  dzEl.textContent = dzCount;
  dzEl.style.color = dzCount > 0 ? 'var(--danger)' : 'var(--success)';
}

function setupBuildingTabs() {
  const btnFloormap = $('#tab-btn-floormap');
  const btnBldgHeatmap = $('#tab-btn-bldg-heatmap');
  const btnOverview = $('#tab-btn-overview');

  if (btnFloormap) btnFloormap.onclick = () => switchBuildingTab('floormap');
  if (btnBldgHeatmap) btnBldgHeatmap.onclick = () => switchBuildingTab('bldg-heatmap');
  if (btnOverview) btnOverview.onclick = () => switchBuildingTab('overview');

  // Prominent Building Header Action Buttons
  const headerBldgHeatmapBtn = $('#bd-view-bldg-heatmap-btn');
  if (headerBldgHeatmapBtn) {
    headerBldgHeatmapBtn.onclick = () => switchBuildingTab('bldg-heatmap');
  }
  const headerBldgAIBtn = $('#bd-analyze-bldg-ai-btn');
  if (headerBldgAIBtn) {
    headerBldgAIBtn.onclick = () => openBuildingAI(state.activeBuilding?.id);
  }

  // Action buttons inside Overview tab
  const ovViewHeatmapBtn = $('#btn-ov-view-bldg-heatmap');
  if (ovViewHeatmapBtn) {
    ovViewHeatmapBtn.onclick = () => switchBuildingTab('bldg-heatmap');
  }
  const ovAnalyzeAIBtn = $('#btn-ov-analyze-bldg-ai');
  if (ovAnalyzeAIBtn) {
    ovAnalyzeAIBtn.onclick = () => openBuildingAI(state.activeBuilding?.id);
  }
  const heatmapAIBtn = $('#btn-bldg-ai-from-heatmap');
  if (heatmapAIBtn) {
    heatmapAIBtn.onclick = () => openBuildingAI(state.activeBuilding?.id);
  }
}

function switchBuildingTab(tabName) {
  const btnFloormap = $('#tab-btn-floormap');
  const btnBldgHeatmap = $('#tab-btn-bldg-heatmap');
  const btnOverview = $('#tab-btn-overview');
  const viewFloormap = $('#bd-view-floormap');
  const viewBldgHeatmap = $('#bd-view-bldg-heatmap');
  const viewOverview = $('#bd-view-overview');

  safeClassToggle(btnFloormap, 'active', tabName === 'floormap');
  safeClassToggle(btnBldgHeatmap, 'active', tabName === 'bldg-heatmap');
  safeClassToggle(btnOverview, 'active', tabName === 'overview');

  if (viewFloormap) viewFloormap.style.display = tabName === 'floormap' ? 'block' : 'none';
  if (viewBldgHeatmap) viewBldgHeatmap.style.display = tabName === 'bldg-heatmap' ? 'block' : 'none';
  if (viewOverview) viewOverview.style.display = tabName === 'overview' ? 'block' : 'none';

  state.activeBuildingTab = tabName;

  if (tabName === 'floormap') {
    setTimeout(() => renderFloorCanvas(), 50);
  } else if (tabName === 'bldg-heatmap') {
    renderCompleteBuildingHeatmap();
  } else if (tabName === 'overview') {
    refreshBuildingOverview();
  }
}

async function refreshBuildingOverview() {
  if (!state.activeBuilding) return;
  try {
    const [freshOverview, aiStatus] = await Promise.all([
      api(`/api/buildings/${state.activeBuilding.id}/overview`),
      api(`/api/buildings/${state.activeBuilding.id}/ai-status`).catch(() => null)
    ]);
    state.activeBuildingOverview = freshOverview;
    state.activeAIStatus = aiStatus;
    renderBuildingOverview(freshOverview);
    updateBuildingKPIs(state.activeBuilding, freshOverview);
    updateAIFreshnessBadges(aiStatus);
  } catch (e) {}
}

function updateAIFreshnessBadges(statusData) {
  if (!statusData) return;
  const bldgStatus = statusData.building_status || 'Not Analyzed';
  const ovBadge = $('#ov-ai-freshness-badge');
  const ovDesc = $('#ov-ai-status-desc');

  if (ovBadge) {
    ovBadge.textContent = bldgStatus;
    ovBadge.className = 'freshness-badge ' + getFreshnessClass(bldgStatus);
  }
  if (ovDesc) {
    if (bldgStatus === 'New Measurements Available') {
      ovDesc.innerHTML = `<span style="color:#f59e0b; font-weight:600;">⚠️ New location measurements collected since last analysis.</span> Re-run assessment for up-to-date recommendations.`;
    } else if (bldgStatus === 'Analysis Available') {
      ovDesc.textContent = `Up-to-date assessment active (${statusData.analyzed_measurements} measurements analyzed).`;
    } else {
      ovDesc.textContent = `No facility assessment generated yet. Click to analyze all floors.`;
    }
  }

  // Active Floor Freshness
  if (state.activeFloor && statusData.floors) {
    const fStatus = statusData.floors[String(state.activeFloor.id)]?.status || 'Not Analyzed';
    const flBadge = $('#fl-ai-status-badge');
    if (flBadge) {
      flBadge.textContent = fStatus;
      flBadge.className = 'freshness-badge ' + getFreshnessClass(fStatus);
    }
  }
}

function getFreshnessClass(status) {
  if (status === 'Analysis Available') return 'freshness-fresh';
  if (status === 'New Measurements Available') return 'freshness-outdated';
  return 'freshness-none';
}

// ------------------------------------------------------------
// 2. FLOOR MANAGEMENT
// ------------------------------------------------------------
function renderFloorTabs() {
  const tabs = $('#floor-tabs');
  if (!tabs) return;
  tabs.innerHTML = '';
  if (!state.activeBuilding?.floors?.length) {
    tabs.innerHTML = '<span style="color:var(--muted);font-size:12px;padding:8px 12px;">No floors yet. Add a floor to begin.</span>';
    return;
  }
  state.activeBuilding.floors.forEach(f => {
    const btn = document.createElement('button');
    btn.className = `floor-tab${state.activeFloor?.id === f.id ? ' active' : ''}`;
    btn.textContent = f.floor_name;
    btn.addEventListener('click', () => openFloor(f.id));
    tabs.appendChild(btn);
  });
}

async function openFloor(floorId) {
  try {
    state.activeFloor = await api(`/api/floors/${floorId}`);
    state.rooms = state.activeFloor.rooms || [];
    state.measurementPoints = state.activeFloor.measurement_points || [];
    state.accessPoints = state.activeFloor.access_points || [];
    state.selectedRoom = null;
    state.selectedPoint = null;

    // Update active tab highlight safely
    $$('.floor-tab').forEach(t => {
      safeClassToggle(t, 'active', t.textContent === state.activeFloor.floor_name);
    });

    // Update floor meta bar
    $('#fl-title').textContent = state.activeFloor.floor_name;
    $('#fl-badge').textContent = `Level ${state.activeFloor.floor_number}`;
    $('#fl-desc').textContent = state.activeFloor.description || '';

    // Update floor AI freshness badge
    if (state.activeAIStatus?.floors) {
      const fStatus = state.activeAIStatus.floors[String(floorId)]?.status || 'Not Analyzed';
      const flBadge = $('#fl-ai-status-badge');
      if (flBadge) {
        flBadge.textContent = fStatus;
        flBadge.className = 'freshness-badge ' + getFreshnessClass(fStatus);
      }
    }

    // Floor plan image handling
    const delPlanBtn = $('#fl-delete-plan-btn');
    if (state.activeFloor.floor_plan_path) {
      if (delPlanBtn) delPlanBtn.style.display = 'inline-block';
      showNoPlanOverlay(false);
      await loadFloorPlanImage(state.activeFloor.floor_plan_path);
    } else {
      state.floorPlanImage = null;
      if (delPlanBtn) delPlanBtn.style.display = 'none';
      if (state.rooms.length === 0 && state.measurementPoints.length === 0) {
        showNoPlanOverlay(true);
      } else {
        showNoPlanOverlay(false);
      }
    }

    // Close testing drawer
    const drawer = $('#area-detail-drawer');
    if (drawer) drawer.style.display = 'none';
    const ptDetail = $('#pt-detail');
    if (ptDetail) ptDetail.style.display = 'none';

    // Populate block filter & rooms list
    updateBlockFilterOptions();
    renderRoomsList();

    // Heatmap refresh if toggled on
    if (state.heatmapVisible) {
      await loadHeatmapData();
    }

    renderFloorCanvas();
  } catch (err) {
    toast('Failed to open floor: ' + err.message, 'error');
  }
}

function showNoPlanOverlay(show, customMsg) {
  const noPlan = $('#fe-no-plan');
  if (!noPlan) return;
  noPlan.style.display = show ? 'flex' : 'none';
  if (customMsg) {
    const p = noPlan.querySelector('p');
    if (p) p.textContent = customMsg;
  }
}

function loadFloorPlanImage(path) {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => {
      state.floorPlanImage = img;
      resolve();
    };
    img.onerror = () => {
      state.floorPlanImage = null;
      resolve();
    };
    img.src = `/static/${path}?t=${Date.now()}`;
  });
}

function clearFloorCanvas() {
  state.floorPlanImage = null;
  state.rooms = [];
  state.measurementPoints = [];
  state.accessPoints = [];
  state.heatmapData = [];
  const canvas = $('#floor-canvas');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = '#0b1329';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
}

// ------------------------------------------------------------
// 3. ENTIRE BUILDING HEATMAP (MULTI-FLOOR ARCHITECTURAL STACK)
// ------------------------------------------------------------
async function renderCompleteBuildingHeatmap() {
  if (!state.activeBuilding) return;
  const stack = $('#bldg-heatmap-stack');
  const statusBar = $('#bldg-floors-status-bar');
  if (!stack) return;

  const metric = $('#bldg-heatmap-metric')?.value || 'rssi';
  stack.innerHTML = '<div class="empty-state" style="padding:40px;">⏳ Loading multi-floor building coverage datasets...</div>';

  try {
    const data = await api(`/api/buildings/${state.activeBuilding.id}/heatmap-data?metric=${metric}`);
    const floors = data.floors || [];

    if (!floors.length) {
      stack.innerHTML = '<div class="empty-state">No floors added to this building yet. Click "+ Add Floor" above.</div>';
      if (statusBar) statusBar.innerHTML = '';
      return;
    }

    // 1. Populate Floor Status Pills Bar
    if (statusBar) {
      statusBar.innerHTML = floors.map(f => {
        const statusClass = badgeType(f.coverage_status);
        const covText = f.coverage_pct != null ? `${f.coverage_pct}%` : (f.measurement_count > 0 ? 'Measured' : 'Untested');
        return `
          <div class="bfs-pill" onclick="scrollToBldgFloor(${f.floor_id})">
            <span>Level ${f.floor_number}: <strong>${escHtml(f.floor_name)}</strong></span>
            <span class="badge badge-${statusClass}" style="font-size:10px;">${escHtml(f.coverage_status)} (${covText})</span>
          </div>
        `;
      }).join('');
    }

    // 2. Render Vertical Multi-Floor Interactive Visualizer Stack
    stack.innerHTML = floors.map(f => {
      const statusClass = badgeType(f.coverage_status);
      const isUntested = f.measurement_count === 0;
      const avgVal = f.avg_value != null ? `${f.avg_value} ${getMetricUnit(metric)}` : '—';
      const avgDl = f.avg_download != null ? `${f.avg_download} Mbps` : '—';
      const avgLat = f.avg_latency != null ? `${f.avg_latency} ms` : '—';
      const avgSig = f.avg_rssi != null ? `${f.avg_rssi} dBm` : (f.avg_signal != null ? `${f.avg_signal}%` : '—');
      const healthBadge = f.health_score != null
        ? `<span class="badge badge-${gradeBadgeType(f.health_grade)}">Health: ${Math.round(f.health_score)}/100 (${f.health_grade})</span>`
        : '<span class="badge badge-neutral">Health: Untested</span>';

      return `
        <div class="bldg-floor-card" id="bldg-floor-sec-${f.floor_id}">
          <div class="bfc-header">
            <div class="bfc-title-row">
              <h4>Level ${f.floor_number} · ${escHtml(f.floor_name)}</h4>
              <span class="badge badge-${statusClass}">${escHtml(f.coverage_status)}</span>
              ${healthBadge}
              <small style="color:var(--muted)">${f.point_count} point(s) · ${f.measurement_count} test(s)</small>
            </div>
            <div style="display:flex; gap:8px;">
              <button class="btn btn-sm btn-secondary" onclick="jumpToFloor(${f.floor_id})">Floor Workspace →</button>
              <button class="btn btn-sm btn-primary" onclick="openFloorAI(${f.floor_id})">🤖 Analyze Floor with AI</button>
            </div>
          </div>

          <div class="bfc-canvas-wrap">
            <canvas id="bldg-floor-canvas-${f.floor_id}" width="900" height="340"></canvas>
            ${isUntested ? `
              <div style="position:absolute; inset:0; display:flex; align-items:center; justify-content:center; pointer-events:none;">
                <div style="background:rgba(15, 23, 42, 0.85); border:1px solid rgba(148,163,184,0.25); border-radius:8px; padding:14px 22px; text-align:center;">
                  <span style="font-size:24px;">📍</span>
                  <div style="font-weight:600; margin-top:4px;">Untested Floor — No Measurements Recorded</div>
                  <small style="color:var(--muted);">Areas and physical layout are displayed, but no simulated data is generated.</small>
                </div>
              </div>
            ` : ''}
          </div>

          <div class="bfc-stats-row">
            <div class="bfc-stats-group">
              <span>Avg ${getMetricLabel(metric)}: <strong>${avgVal}</strong></span>
              <span>·</span>
              <span>Throughput: <strong>${avgDl}</strong></span>
              <span>·</span>
              <span>Ping: <strong>${avgLat}</strong></span>
              <span>·</span>
              <span>Signal: <strong>${avgSig}</strong></span>
              <span>·</span>
              <span>Dead Zones: <strong style="color:${f.dead_zones > 0 ? 'var(--danger)' : 'var(--text)'}">${f.dead_zones}</strong></span>
            </div>
            <small style="color:var(--muted)">${escHtml(f.description || 'Facility Level Slice')}</small>
          </div>
        </div>
      `;
    }).join('');

    // 3. Render Canvas for Each Floor independently
    floors.forEach(f => {
      renderMiniFloorCanvas(f, metric);
    });

  } catch (err) {
    stack.innerHTML = `<div class="empty-state" style="color:var(--danger)">Failed to load building heatmap: ${escHtml(err.message)}</div>`;
  }
}

function getMetricLabel(metric) {
  const map = {
    rssi: 'Signal Strength',
    signal: 'Signal %',
    download: 'Download Throughput',
    upload: 'Upload Throughput',
    latency: 'Ping Latency',
    loss: 'Packet Loss',
    health: 'Health Score'
  };
  return map[metric] || 'Metric';
}

function getMetricUnit(metric) {
  const map = {
    rssi: 'dBm',
    signal: '%',
    download: 'Mbps',
    upload: 'Mbps',
    latency: 'ms',
    loss: '%',
    health: '/100'
  };
  return map[metric] || '';
}

window.scrollToBldgFloor = function(floorId) {
  const el = $(`#bldg-floor-sec-${floorId}`);
  if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
};

function renderMiniFloorCanvas(floor, metric) {
  const canvas = $(`#bldg-floor-canvas-${floor.floor_id}`);
  if (!canvas) return;
  const ctx = canvas.getContext('2d');

  const wrap = canvas.parentElement;
  if (wrap && wrap.offsetWidth > 0) {
    canvas.width = wrap.offsetWidth;
    canvas.height = 340;
  }

  const cw = canvas.width;
  const ch = canvas.height;

  // Background
  ctx.clearRect(0, 0, cw, ch);
  ctx.fillStyle = '#0b1329';
  ctx.fillRect(0, 0, cw, ch);

  // Geometry
  const geom = { cw, ch, ox: 0, oy: 0, iw: cw, ih: ch };

  // Draw blueprint frame
  ctx.fillStyle = '#0f172a';
  ctx.fillRect(0, 0, cw, ch);
  ctx.strokeStyle = '#1e293b';
  ctx.lineWidth = 1;
  ctx.strokeRect(0, 0, cw, ch);

  // Fine grid
  const step = 35;
  ctx.lineWidth = 0.5;
  ctx.strokeStyle = 'rgba(51, 65, 85, 0.3)';
  ctx.beginPath();
  for (let x = step; x < cw; x += step) {
    ctx.moveTo(x, 0); ctx.lineTo(x, ch);
  }
  for (let y = step; y < ch; y += step) {
    ctx.moveTo(0, y); ctx.lineTo(cw, y);
  }
  ctx.stroke();

  // Watermark
  ctx.fillStyle = 'rgba(148, 163, 184, 0.12)';
  ctx.font = '700 13px Inter, sans-serif';
  ctx.fillText(`LEVEL ${floor.floor_number} · ${floor.floor_name.toUpperCase()}`, 16, 24);

  // Draw Rooms / Areas
  (floor.rooms || []).forEach(r => {
    const rx = (r.x || 0.1) * cw;
    const ry = (r.y || 0.1) * ch;
    const rw = (r.w || 0.2) * cw;
    const rh = (r.h || 0.15) * ch;
    const meta = getCategoryMeta(r.room_type);

    ctx.fillStyle = meta.fill;
    drawRoundedRect(ctx, rx, ry, rw, rh, 4);
    ctx.fill();
    ctx.strokeStyle = meta.color;
    ctx.lineWidth = 1;
    ctx.stroke();

    ctx.fillStyle = 'rgba(255, 255, 255, 0.85)';
    ctx.font = '600 11px Inter, sans-serif';
    ctx.fillText(`${meta.icon} ${r.name}`, rx + 8, ry + 16);
  });

  // Draw Access Points
  (floor.access_points || []).forEach(ap => {
    const ax = ap.x * cw;
    const ay = ap.y * ch;

    ctx.beginPath();
    ctx.arc(ax, ay, 7, 0, Math.PI * 2);
    ctx.fillStyle = '#0284c7';
    ctx.fill();
    ctx.strokeStyle = '#fff';
    ctx.lineWidth = 1.5;
    ctx.stroke();

    ctx.fillStyle = '#fff';
    ctx.font = '700 8px Inter, sans-serif';
    ctx.fillText('AP', ax - 5, ay + 3);
  });

  // Continuous IDW Heatmap (only if measured points exist)
  const pts = (floor.points || []).filter(p => p.value != null);
  if (pts.length > 0) {
    drawMiniFloorHeatmap(ctx, pts, metric, cw, ch);
  }

  // Draw Measurement Points
  (floor.points || []).forEach(pt => {
    const px = pt.x * cw;
    const py = pt.y * ch;
    const hasVal = pt.value != null;

    ctx.beginPath();
    ctx.arc(px, py, 6, 0, Math.PI * 2);
    ctx.fillStyle = hasVal ? metricColorFromValue(pt.value, metric) : 'rgba(255,255,255,0.4)';
    ctx.fill();
    ctx.strokeStyle = '#ffffff';
    ctx.lineWidth = 1.5;
    ctx.stroke();
  });
}

function drawMiniFloorHeatmap(ctx, pts, metric, cw, ch) {
  const gw = 60, gh = 35;
  const offCanvas = document.createElement('canvas');
  offCanvas.width = gw;
  offCanvas.height = gh;
  const octx = offCanvas.getContext('2d');
  const imgData = octx.createImageData(gw, gh);

  const vals = pts.map(p => p.value);
  const minVal = Math.min(...vals);
  const maxVal = Math.max(...vals);
  const lowerIsBetter = ['latency', 'loss', 'jitter'].includes(metric);
  const maxInfluenceNorm = 0.40;

  for (let gy = 0; gy < gh; gy++) {
    const ny = gy / gh;
    for (let gx = 0; gx < gw; gx++) {
      const nx = gx / gw;
      let wSum = 0, vSum = 0, minDist = 999;

      for (let i = 0; i < pts.length; i++) {
        const pt = pts[i];
        const dx = (nx - pt.x);
        const dy = (ny - pt.y);
        const d = Math.sqrt(dx * dx + dy * dy);
        if (d < minDist) minDist = d;
        if (d < 0.001) { wSum = 1; vSum = pt.value; break; }
        const w = 1 / (d * d);
        wSum += w;
        vSum += w * pt.value;
      }

      if (wSum === 0 || minDist > maxInfluenceNorm) continue;
      const interp = vSum / wSum;
      let t = 0.5;

      if (metric === 'rssi') t = (interp - (-90)) / (-30 - (-90));
      else if (metric === 'signal' || metric === 'health') t = interp / 100;
      else if (metric === 'download') t = Math.min(1, interp / 100);
      else if (metric === 'upload') t = Math.min(1, interp / 50);
      else if (metric === 'latency') t = 1 - Math.min(1, Math.max(0, (interp - 5) / 145));
      else if (metric === 'jitter') t = 1 - Math.min(1, Math.max(0, interp / 50));
      else if (metric === 'loss') t = 1 - Math.min(1, interp / 15);
      else {
        const span = maxVal - minVal || 1;
        t = (interp - minVal) / span;
        if (lowerIsBetter) t = 1 - t;
      }

      t = Math.max(0, Math.min(1, t));
      const alphaFactor = Math.max(0, 1 - (minDist / maxInfluenceNorm));
      const alpha = Math.round(135 * alphaFactor);
      const [r, g, b] = getHeatmapColorRGB(t);

      const idx = (gy * gw + gx) * 4;
      imgData.data[idx] = r;
      imgData.data[idx + 1] = g;
      imgData.data[idx + 2] = b;
      imgData.data[idx + 3] = alpha;
    }
  }

  octx.putImageData(imgData, 0, 0);
  ctx.save();
  ctx.imageSmoothingEnabled = true;
  ctx.drawImage(offCanvas, 0, 0, cw, ch);
  ctx.restore();
}

// ------------------------------------------------------------
// 4. BLOCK AND AREA MANAGEMENT
// ------------------------------------------------------------
function updateBlockFilterOptions() {
  const sel = $('#block-filter-select');
  if (!sel) return;
  const currentVal = sel.value;
  const blocks = new Set();
  (state.rooms || []).forEach(r => {
    if (r.block_name) blocks.add(r.block_name.trim());
  });

  let opts = '<option value="all">All Blocks</option>';
  Array.from(blocks).sort().forEach(b => {
    opts += `<option value="${escHtml(b)}">${escHtml(b)}</option>`;
  });
  sel.innerHTML = opts;
  if (Array.from(blocks).includes(currentVal)) {
    sel.value = currentVal;
  }
}

function classifyClientSignal(rssi, pct) {
  if (rssi != null) {
    if (rssi >= -50) return 'Excellent';
    if (rssi >= -60) return 'Good';
    if (rssi >= -67) return 'Fair';
    if (rssi >= -75) return 'Weak';
    return 'Very Weak / Critical';
  }
  if (pct != null) {
    if (pct >= 80) return 'Excellent';
    if (pct >= 60) return 'Good';
    if (pct >= 40) return 'Fair';
    if (pct >= 20) return 'Weak';
    return 'Very Weak / Critical';
  }
  return 'Unknown';
}

function renderRoomsList() {
  const container = $('#floor-rooms-list');
  const countEl = $('#fap-count');
  if (!container) return;

  const filter = $('#block-filter-select')?.value || 'all';
  const filtered = (state.rooms || []).filter(r => {
    if (filter === 'all') return true;
    return (r.block_name || '').trim() === filter;
  });

  if (countEl) {
    countEl.textContent = `${state.rooms.length} area(s) · ${filtered.length} shown`;
  }

  if (!filtered.length) {
    container.innerHTML = `
      <div class="empty-state" style="padding:16px; font-size:12px;">
        No areas found. Click "+ Area" above to define rooms, labs, or wings.
      </div>
    `;
    return;
  }

  container.innerHTML = filtered.map(r => {
    const meta = getCategoryMeta(r.room_type);
    const m = r.latest_measurement;
    const clf = m?.classification || r.classification;
    const isSelected = state.selectedRoom?.id === r.id;

    let perfSnippet = '<div style="color:var(--muted); font-size:11px; margin-top:6px;">Not tested yet</div>';
    let statusBadge = '<span class="badge badge-neutral" style="font-size:10px;">Untested</span>';

    if (m) {
      const health = m.health_score != null ? Math.round(m.health_score) : (clf?.health_score != null ? Math.round(clf.health_score) : null);
      const grade = m.health_grade || clf?.health_grade || 'C';
      const sigPct = m.signal_percentage != null ? `${Math.round(m.signal_percentage)}%` : (m.rssi_dbm != null ? `${m.rssi_dbm} dBm` : '—');
      const dl = m.download_mbps != null ? `${m.download_mbps.toFixed(1)}M` : '—';
      const ul = m.upload_mbps != null ? `${m.upload_mbps.toFixed(1)}M` : '—';
      const lat = m.latency_ms != null ? `${Math.round(m.latency_ms)}ms` : '—';
      const loss = m.packet_loss != null ? `${m.packet_loss.toFixed(1)}%` : '0%';

      // Status badge styling
      const isDz = clf?.is_potential_dead_zone;
      const isWarn = clf?.is_signal_warning;
      const isPerf = clf?.is_performance_issue;

      if (isDz) {
        statusBadge = '<span class="badge badge-danger" style="font-size:10px;">⚠️ Potential Dead Zone</span>';
      } else if (isWarn) {
        statusBadge = '<span class="badge badge-warning" style="font-size:10px; background:rgba(234,179,8,0.18); color:#facc15; border:1px solid rgba(234,179,8,0.35);">⚠️ Weak Signal Warning</span>';
      } else if (isPerf) {
        statusBadge = '<span class="badge badge-warning" style="font-size:10px; background:rgba(249,115,22,0.18); color:#fb923c; border:1px solid rgba(249,115,22,0.35);">⚡ Network Perf Issue</span>';
      } else if (health != null && health >= 80) {
        statusBadge = '<span class="badge badge-success" style="font-size:10px;">Optimal</span>';
      } else if (health != null && health >= 65) {
        statusBadge = '<span class="badge badge-success" style="font-size:10px;">Good</span>';
      } else {
        statusBadge = `<span class="badge badge-neutral" style="font-size:10px;">${clf?.status || 'Fair'}</span>`;
      }

      const healthColor = metricColorFromValue(health, 'health');
      const sigColor = signalColorFromMeasurement(m);

      perfSnippet = `
        <div style="margin-top:6px; font-size:11px;">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
            <span>Experience: <strong style="color:${healthColor};">${health != null ? `${health}/100` : '—'}</strong> (${grade})</span>
            <span>Signal: <strong style="color:${sigColor};">${sigPct}</strong></span>
          </div>
          <div style="display:grid; grid-template-columns:1fr 1fr; gap:2px 8px; font-size:10px; color:var(--muted); background:rgba(255,255,255,0.03); padding:4px 6px; border-radius:4px;">
            <span>↓ DL: <strong style="color:var(--text);">${dl}</strong></span>
            <span>↑ UL: <strong style="color:var(--text);">${ul}</strong></span>
            <span>🏓 Lat: <strong style="color:var(--text);">${lat}</strong></span>
            <span>📉 Loss: <strong style="color:var(--text);">${loss}</strong></span>
          </div>
        </div>
      `;
    }

    return `
      <div class="room-card${isSelected ? ' active' : ''}" data-room-id="${r.id}" onclick="selectRoomById(${r.id})">
        <div class="room-card-top" style="display:flex; justify-content:space-between; align-items:flex-start;">
          <div style="display:flex; align-items:center; gap:6px;">
            <span style="font-size:14px;">${meta.icon}</span>
            <div>
              <strong class="rc-name">${escHtml(r.name)}</strong>
              <div style="font-size:10px; color:var(--muted);">${escHtml(r.block_name || 'Block A')}</div>
            </div>
          </div>
          ${statusBadge}
        </div>
        ${perfSnippet}
      </div>
    `;
  }).join('');
}

window.selectRoomById = function(id) {
  const room = (state.rooms || []).find(r => r.id === id);
  if (room) selectRoom(room);
};

function selectRoom(room) {
  state.selectedRoom = room;
  state.selectedPoint = null;

  // Highlight in room list safely
  $$('.room-card').forEach(c => {
    safeClassToggle(c, 'active', Number(c.dataset.roomId) === room.id);
  });

  // Open area drawer
  const drawer = $('#area-detail-drawer');
  if (!drawer) return;
  drawer.style.display = 'block';
  const ptDetail = $('#pt-detail');
  if (ptDetail) ptDetail.style.display = 'none';

  $('#add-name').textContent = room.name;
  $('#add-block-tag').textContent = room.block_name || 'Block A';
  const typeMeta = getCategoryMeta(room.room_type);
  $('#add-type-tag').textContent = `${typeMeta.icon} ${typeMeta.label}`;

  // Update Telemetry Grid
  const m = room.latest_measurement;
  if (m) {
    $('#atb-dl').textContent = m.download_mbps != null ? `${m.download_mbps.toFixed(1)} Mbps` : '—';
    $('#atb-ul').textContent = m.upload_mbps != null ? `${m.upload_mbps.toFixed(1)} Mbps` : '—';
    $('#atb-lat').textContent = m.latency_ms != null ? `${m.latency_ms} ms` : '—';
    $('#atb-sig').textContent = m.rssi_dbm != null ? `${m.rssi_dbm} dBm (${m.signal_percentage || 0}%)` : (m.signal_percentage != null ? `${m.signal_percentage}%` : '—');
    $('#atb-jit').textContent = m.jitter_ms != null ? `${m.jitter_ms} ms` : '—';
    $('#atb-loss').textContent = m.packet_loss != null ? `${m.packet_loss}%` : '0%';
    $('#atb-band').textContent = m.frequency_band || state.network?.frequency_band || '—';
    $('#atb-link').textContent = m.link_speed_mbps != null ? `${m.link_speed_mbps} Mbps` : '—';

    const hVal = $('#add-health-val');
    const hGrade = $('#add-health-grade');
    hVal.textContent = m.health_score != null ? `${Math.round(m.health_score)} / 100` : '—';
    hGrade.textContent = m.health_grade || '—';
    hGrade.className = `badge badge-${gradeBadgeType(m.health_grade)}`;
  } else {
    $('#atb-dl').textContent = 'Not tested';
    $('#atb-ul').textContent = 'Not tested';
    $('#atb-lat').textContent = 'Not tested';
    $('#atb-sig').textContent = 'Not tested';
    $('#atb-jit').textContent = '—';
    $('#atb-loss').textContent = '—';
    $('#atb-band').textContent = '—';
    $('#atb-link').textContent = '—';
    $('#add-health-val').textContent = '—';
    $('#add-health-grade').textContent = 'Untested';
    $('#add-health-grade').className = 'badge badge-neutral';
  }

  // Update Dual Quality Indicators
  const wifiQualEl = $('#add-wifi-qual');
  const netQualEl = $('#add-net-qual');
  const statusBadgeEl = $('#add-status-badge');
  const diagNoteEl = $('#add-diagnosis-note');

  if (m) {
    const clf = m.classification || room.classification;
    const sigQuality = clf?.signal_quality || classifyClientSignal(m.rssi_dbm, m.signal_percentage);
    const netQuality = clf?.net_experience_quality || (m.health_score >= 80 ? 'Optimal' : (m.health_score >= 65 ? 'Good' : (m.health_score >= 45 ? 'Fair' : 'Poor')));
    const sigColor = signalColorFromMeasurement(m);
    const netColor = metricColorFromValue(m.health_score, 'health');

    if (wifiQualEl) {
      const sigVal = m.signal_percentage != null ? `${m.signal_percentage}%` : (m.rssi_dbm != null ? `${m.rssi_dbm} dBm` : '—');
      wifiQualEl.innerHTML = `<span style="color:${sigColor};">${sigVal}</span> · <span style="color:var(--text);">${sigQuality}</span>`;
    }
    if (netQualEl) {
      const hVal = m.health_score != null ? `${Math.round(m.health_score)}/100` : '—';
      netQualEl.innerHTML = `<span style="color:${netColor};">${hVal}</span> · <span style="color:var(--text);">${netQuality}</span>`;
    }
    if (statusBadgeEl) {
      const st = clf?.status || 'Good';
      const isDz = clf?.is_potential_dead_zone;
      const isWarn = clf?.is_signal_warning;
      const isPerf = clf?.is_performance_issue;
      let badgeClass = 'badge-neutral';
      let badgeStyle = '';
      if (isDz) {
        badgeClass = 'badge-danger';
      } else if (isWarn) {
        badgeClass = 'badge-warning';
        badgeStyle = 'background:rgba(234,179,8,0.2); color:#facc15; border:1px solid rgba(234,179,8,0.4);';
      } else if (isPerf) {
        badgeClass = 'badge-warning';
        badgeStyle = 'background:rgba(249,115,22,0.2); color:#fb923c; border:1px solid rgba(249,115,22,0.4);';
      } else if (m.health_score >= 65) {
        badgeClass = 'badge-success';
      }
      statusBadgeEl.className = `badge ${badgeClass}`;
      statusBadgeEl.textContent = st;
      if (badgeStyle) statusBadgeEl.style.cssText = badgeStyle;
      else statusBadgeEl.removeAttribute('style');
    }
    if (diagNoteEl) {
      const diag = clf?.diagnosis || 'Telemetry recorded within standard operational parameters.';
      diagNoteEl.textContent = diag;
      diagNoteEl.style.display = 'block';
    }
  } else {
    if (wifiQualEl) wifiQualEl.textContent = 'Untested';
    if (netQualEl) netQualEl.textContent = 'Untested';
    if (statusBadgeEl) {
      statusBadgeEl.className = 'badge badge-neutral';
      statusBadgeEl.textContent = 'Untested';
      statusBadgeEl.removeAttribute('style');
    }
    if (diagNoteEl) diagNoteEl.style.display = 'none';
  }

  // Load area measurement history
  loadAreaMeasurementsHistory(room);

  // Redraw canvas with selected halo
  renderFloorCanvas();
}

async function loadAreaMeasurementsHistory(room) {
  const container = $('#add-history-list');
  if (!container) return;
  container.innerHTML = '<small style="color:var(--muted)">Loading measurement history...</small>';

  try {
    const pt = (state.measurementPoints || []).find(p => p.room_id === room.id);
    if (!pt || !pt.measurements || !pt.measurements.length) {
      if (room.latest_measurement) {
        const m = room.latest_measurement;
        container.innerHTML = `
          <div class="sti-row" style="padding:6px 0; border-bottom:1px solid rgba(255,255,255,0.05); font-size:11px;">
            <div>
              <strong>${m.rssi_dbm != null ? `${m.rssi_dbm} dBm` : `${m.signal_percentage}%`}</strong>
              <span> · Ping ${m.latency_ms || '—'}ms · Health ${Math.round(m.health_score || 0)}</span>
              <div style="color:var(--muted); font-size:10px;">${fmtDate(m.timestamp)}</div>
            </div>
            <span class="badge badge-${gradeBadgeType(m.health_grade)}" style="font-size:10px;">${m.health_grade || '—'}</span>
          </div>
        `;
        return;
      }
      container.innerHTML = '<small style="color:var(--muted)">No tests recorded yet. Stand here and click "Start Network Test".</small>';
      return;
    }

    container.innerHTML = pt.measurements.map(m => `
      <div class="sti-row" style="padding:6px 0; border-bottom:1px solid rgba(255,255,255,0.05); font-size:11px;">
        <div>
          <strong>${m.rssi_dbm != null ? `${m.rssi_dbm} dBm` : `${m.signal_percentage}%`}</strong>
          <span> · Ping ${m.latency_ms || '—'}ms · Health ${Math.round(m.health_score || 0)}</span>
          <div style="color:var(--muted); font-size:10px;">${fmtDate(m.timestamp)}</div>
        </div>
        <span class="badge badge-${gradeBadgeType(m.health_grade)}" style="font-size:10px;">${m.health_grade || '—'}</span>
      </div>
    `).join('');
  } catch (e) {
    container.innerHTML = '<small style="color:var(--muted)">No past test records.</small>';
  }
}

// ------------------------------------------------------------
// 5. LIVE LOCATION NETWORK TESTING
// ------------------------------------------------------------
async function runAreaNetworkTest() {
  if (!state.selectedRoom) {
    toast('Please select an area to test.', 'error');
    return;
  }
  const room = state.selectedRoom;
  const btn = $('#btn-run-area-test');
  const spinner = $('#area-test-spinner');
  const label = $('#area-test-label');

  try {
    btn.disabled = true;
    if (spinner) spinner.style.display = 'inline-block';
    if (label) label.textContent = 'Probing Wi-Fi & Gateway...';

    const res = await api(`/api/rooms/${room.id}/test`, { method: 'POST' });
    if (res.error) throw new Error(res.error);

    room.latest_measurement = res.measurement;
    const rIdx = state.rooms.findIndex(r => r.id === room.id);
    if (rIdx >= 0) state.rooms[rIdx].latest_measurement = res.measurement;

    // Refresh telemetry drawer
    selectRoom(room);
    renderRoomsList();

    // Reload heatmap data if visible
    if (state.heatmapVisible) {
      await loadHeatmapData();
    }
    renderFloorCanvas();

    // Recheck AI freshness
    if (state.activeBuilding) {
      api(`/api/buildings/${state.activeBuilding.id}/ai-status`).then(st => {
        state.activeAIStatus = st;
        updateAIFreshnessBadges(st);
      }).catch(() => {});
    }

    const m = res.measurement;
    const sigStr = m.rssi_dbm != null ? `${m.rssi_dbm} dBm` : `${m.signal_percentage}%`;
    toast(`Tested "${room.name}": ${sigStr}, ${m.latency_ms}ms ping, Health ${Math.round(m.health_score)}/100`, 'success');
  } catch (err) {
    toast('Network test failed: ' + err.message, 'error');
  } finally {
    btn.disabled = false;
    if (spinner) spinner.style.display = 'none';
    if (label) label.textContent = '📡 Start Network Test in this Area';
  }
}

// ------------------------------------------------------------
// 6. AI FLOOR ASSESSMENT (WITH FRESHNESS, HISTORY & COMPARE)
// ------------------------------------------------------------
window.openFloorAI = async function(floorId) {
  const modal = $('#floor-ai-modal');
  if (!modal) return;
  modal.style.display = 'flex';
  state.currentAIFloorId = floorId;

  // Setup sub-tabs
  setupFloorAIMmodalTabs();

  // Find floor details
  let f = (state.activeBuilding?.floors || []).find(x => x.id === floorId);
  if (!f && state.activeFloor?.id === floorId) f = state.activeFloor;

  $('#fam-title').textContent = `${f?.floor_name || 'Floor'} — AI Network Assessment`;
  $('#fam-meta').textContent = `Level ${f?.floor_number ?? 0} · ${state.activeBuilding?.name || 'Facility'}`;

  // Fetch status & load current assessment
  await loadFloorAIAssessment(floorId, false);
};

function setupFloorAIMmodalTabs() {
  const tabCurrent = $('#fam-tab-btn-current');
  const tabHist = $('#fam-tab-btn-history');
  const tabComp = $('#fam-tab-btn-compare');
  const paneCurrent = $('#fam-pane-current');
  const paneHist = $('#fam-pane-history');
  const paneComp = $('#fam-pane-compare');

  const setTab = (activeTab, activePane) => {
    [tabCurrent, tabHist, tabComp].forEach(t => t?.classList.remove('active'));
    [paneCurrent, paneHist, paneComp].forEach(p => { if (p) p.style.display = 'none'; });
    activeTab?.classList.add('active');
    if (activePane) activePane.style.display = 'block';
  };

  if (tabCurrent) tabCurrent.onclick = () => setTab(tabCurrent, paneCurrent);
  if (tabHist) tabHist.onclick = () => {
    setTab(tabHist, paneHist);
    loadFloorAIHistory(state.currentAIFloorId);
  };
  if (tabComp) tabComp.onclick = () => {
    setTab(tabComp, paneComp);
    loadFloorAIComparison(state.currentAIFloorId);
  };
}

async function loadFloorAIAssessment(floorId, forceRegenerate = false) {
  const contentEl = $('#fam-content');
  const kpisEl = $('#fam-quick-kpis');
  const badgeEl = $('#fam-freshness-badge');

  contentEl.innerHTML = `
    <div style="padding:28px; text-align:center;">
      <div style="font-size:32px; margin-bottom:12px;">🤖</div>
      <div style="font-weight:600; margin-bottom:6px;">Analyzing Floor Wi-Fi Telemetry & Structural Performance...</div>
      <p style="color:var(--muted); font-size:12px;">Evaluating RSSI distributions, latency stability, packet loss, coverage dead spots, and equipment density.</p>
    </div>
  `;

  try {
    let assessment = null;
    let floorData = null;

    if (!forceRegenerate) {
      // Check if existing assessment is available
      const history = await api(`/api/floors/${floorId}/ai-history`).catch(() => ({ history: [] }));
      if (history.history && history.history.length > 0) {
        assessment = history.history[0];
        try { floorData = JSON.parse(assessment.measurement_snapshot); } catch (e) {}
      }
    }

    if (!assessment || forceRegenerate) {
      const res = await api(`/api/floors/${floorId}/ai-analyze`, { method: 'POST' });
      assessment = res.assessment;
      floorData = res.floor_data;
    }

    state.lastFloorAssessment = assessment;

    // Render Quick KPIs
    if (kpisEl && floorData) {
      kpisEl.style.display = 'grid';
      kpisEl.innerHTML = `
        <div class="ai-kpi-pill">
          <small>Health Score</small>
          <strong>${floorData.health_score != null ? Math.round(floorData.health_score) : '—'}/100</strong>
        </div>
        <div class="ai-kpi-pill">
          <small>Coverage Status</small>
          <strong>${escHtml(assessment.overall_status || 'Adequate')}</strong>
        </div>
        <div class="ai-kpi-pill">
          <small>Tested Areas</small>
          <strong>${floorData.tested_rooms || 0} / ${floorData.total_rooms || 0}</strong>
        </div>
        <div class="ai-kpi-pill">
          <small>Avg Download</small>
          <strong>${floorData.avg_download != null ? floorData.avg_download + 'M' : '—'}</strong>
        </div>
        <div class="ai-kpi-pill">
          <small>Avg Latency</small>
          <strong>${floorData.avg_latency != null ? floorData.avg_latency + 'ms' : '—'}</strong>
        </div>
        <div class="ai-kpi-pill">
          <small>Dead Zones</small>
          <strong style="color:${(floorData.dead_zones?.length || 0) > 0 ? 'var(--danger)' : 'var(--success)'}">${floorData.dead_zones?.length || 0}</strong>
        </div>
      `;
    }

    // Freshness check
    const statusData = await api(`/api/buildings/${state.activeBuilding?.id}/ai-status`).catch(() => null);
    if (statusData && badgeEl) {
      const fStatus = statusData.floors?.[String(floorId)]?.status || 'Analysis Available';
      badgeEl.textContent = fStatus;
      badgeEl.className = 'freshness-badge ' + getFreshnessClass(fStatus);
    }

    contentEl.innerHTML = renderMarkdownToHtml(assessment.analysis_text);
  } catch (err) {
    contentEl.innerHTML = `<div class="empty-state" style="color:var(--danger)">AI Assessment failed: ${escHtml(err.message)}</div>`;
  }
}

async function loadFloorAIHistory(floorId) {
  const container = $('#fam-history-list');
  if (!container) return;
  container.innerHTML = '<small style="color:var(--muted)">Loading historical analyses...</small>';

  try {
    const res = await api(`/api/floors/${floorId}/ai-history`);
    const history = res.history || [];
    if (!history.length) {
      container.innerHTML = '<div class="empty-state">No previous floor assessments recorded.</div>';
      return;
    }

    container.innerHTML = history.map((item, idx) => `
      <div class="dead-zone-card" style="padding:14px; margin-bottom:10px; background:rgba(15,23,42,0.5); border:1px solid var(--border); border-radius:8px;">
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <div>
            <strong>Assessment #${item.id} · ${fmtDate(item.created_at)}</strong>
            <div style="font-size:12px; color:var(--muted); margin-top:2px;">
              Status: <span class="badge badge-${badgeType(item.overall_status)}">${escHtml(item.overall_status || 'Completed')}</span>
              · Score: <strong>${item.health_score != null ? Math.round(item.health_score) : '—'}/100</strong>
              · Tests Analyzed: <strong>${item.measurement_count}</strong>
              · Model: ${escHtml(item.model_used || 'Groq')}
            </div>
          </div>
          <button class="btn btn-sm btn-secondary" onclick="viewHistoricalFloorAssessment(${item.id})">View Output →</button>
        </div>
      </div>
    `).join('');
  } catch (e) {
    container.innerHTML = '<div class="empty-state">Failed to load history.</div>';
  }
}

window.viewHistoricalFloorAssessment = async function(id) {
  const res = await api(`/api/floors/${state.currentAIFloorId}/ai-history`);
  const item = (res.history || []).find(x => x.id === id);
  if (!item) return;

  $('#fam-tab-btn-current')?.click();
  $('#fam-content').innerHTML = `
    <div style="padding:10px 14px; background:rgba(56,189,248,0.1); border:1px solid rgba(56,189,248,0.25); border-radius:6px; margin-bottom:14px; font-size:12px;">
      Showing historical assessment from <strong>${fmtDate(item.created_at)}</strong> (Based on ${item.measurement_count} measurements).
    </div>
    ${renderMarkdownToHtml(item.analysis_text)}
  `;
};

async function loadFloorAIComparison(floorId) {
  const select = $('#fam-compare-select');
  const output = $('#fam-compare-output');
  if (!select || !output) return;

  try {
    const res = await api(`/api/floors/${floorId}/ai-history`);
    const history = res.history || [];
    if (history.length < 2) {
      output.innerHTML = '<div class="empty-state">At least 2 historical analyses are needed to perform a comparative delta.</div>';
      select.innerHTML = '<option value="">No earlier assessments</option>';
      return;
    }

    const current = history[0];
    const earlierList = history.slice(1);
    select.innerHTML = earlierList.map(h => `<option value="${h.id}">${fmtDate(h.created_at)} (Score: ${h.health_score || '—'})</option>`).join('');

    const renderComparison = (earlierId) => {
      const earlier = earlierList.find(x => x.id === Number(earlierId)) || earlierList[0];
      const curScore = current.health_score || 0;
      const prevScore = earlier.health_score || 0;
      const delta = curScore - prevScore;
      const deltaColor = delta > 0 ? 'var(--success)' : (delta < 0 ? 'var(--danger)' : 'var(--muted)');
      const deltaSign = delta > 0 ? `+${delta.toFixed(1)}` : delta.toFixed(1);

      output.innerHTML = `
        <div class="compare-col">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
            <strong style="color:var(--primary)">Current Assessment (${fmtDate(current.created_at)})</strong>
            <span class="badge badge-success">Latest</span>
          </div>
          <div style="font-size:13px; margin-bottom:10px;">
            Health: <strong>${Math.round(curScore)}/100</strong>
            · Measurements: <strong>${current.measurement_count}</strong>
          </div>
          <div style="max-height:400px; overflow-y:auto; font-size:12px;">
            ${renderMarkdownToHtml(current.analysis_text)}
          </div>
        </div>

        <div class="compare-col">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
            <strong>Earlier Assessment (${fmtDate(earlier.created_at)})</strong>
            <span style="font-size:12px; font-weight:700; color:${deltaColor};">Score Delta: ${deltaSign}</span>
          </div>
          <div style="font-size:13px; margin-bottom:10px;">
            Health: <strong>${Math.round(prevScore)}/100</strong>
            · Measurements: <strong>${earlier.measurement_count}</strong>
          </div>
          <div style="max-height:400px; overflow-y:auto; font-size:12px;">
            ${renderMarkdownToHtml(earlier.analysis_text)}
          </div>
        </div>
      `;
    };

    select.onchange = () => renderComparison(select.value);
    renderComparison(select.value);
  } catch (e) {
    output.innerHTML = '<div class="empty-state">Failed to compare assessments.</div>';
  }
}

// ------------------------------------------------------------
// 7. BUILDING-WIDE AI ASSESSMENT
// ------------------------------------------------------------
window.openBuildingAI = async function(buildingId) {
  if (!buildingId) buildingId = state.activeBuilding?.id;
  if (!buildingId) return;

  const modal = $('#building-ai-modal');
  if (!modal) return;
  modal.style.display = 'flex';
  state.currentAIBuildingId = buildingId;

  setupBuildingAIModalTabs();

  const b = state.activeBuilding;
  $('#bam-title').textContent = `${b?.name || 'Building'} — Executive AI Network Assessment`;
  $('#bam-meta').textContent = `${b?.building_type || 'Facility'} · ${b?.floors?.length || b?.floor_count || 1} Floors Total`;

  await loadBuildingAIAssessment(buildingId, false);
};

function setupBuildingAIModalTabs() {
  const tabCurrent = $('#bam-tab-btn-current');
  const tabPlan = $('#bam-tab-btn-plan');
  const tabHist = $('#bam-tab-btn-history');
  const paneCurrent = $('#bam-pane-current');
  const panePlan = $('#bam-pane-plan');
  const paneHist = $('#bam-pane-history');

  const setTab = (activeTab, activePane) => {
    [tabCurrent, tabPlan, tabHist].forEach(t => t?.classList.remove('active'));
    [paneCurrent, panePlan, paneHist].forEach(p => { if (p) p.style.display = 'none'; });
    activeTab?.classList.add('active');
    if (activePane) activePane.style.display = 'block';
  };

  if (tabCurrent) tabCurrent.onclick = () => setTab(tabCurrent, paneCurrent);
  if (tabPlan) tabPlan.onclick = () => setTab(tabPlan, panePlan);
  if (tabHist) tabHist.onclick = () => {
    setTab(tabHist, paneHist);
    loadBuildingAIHistory(state.currentAIBuildingId);
  };
}

async function loadBuildingAIAssessment(buildingId, forceRegenerate = false) {
  const contentEl = $('#bam-content');
  const kpisEl = $('#bam-quick-kpis');
  const badgeEl = $('#bam-freshness-badge');
  const planEl = $('#bam-plan-content');

  contentEl.innerHTML = `
    <div style="padding:28px; text-align:center;">
      <div style="font-size:32px; margin-bottom:12px;">🏢</div>
      <div style="font-weight:600; margin-bottom:6px;">Evaluating Cross-Floor Wireless Architecture & RF Attenuation...</div>
      <p style="color:var(--muted); font-size:12px;">Comparing multi-floor throughput, gateway response disparities, channel interference, and potential dead zones.</p>
    </div>
  `;

  try {
    let assessment = null;
    let bldgData = null;

    if (!forceRegenerate) {
      const history = await api(`/api/buildings/${buildingId}/ai-history`).catch(() => ({ history: [] }));
      if (history.history && history.history.length > 0) {
        assessment = history.history[0];
        try { bldgData = JSON.parse(assessment.measurement_snapshot); } catch (e) {}
      }
    }

    if (!assessment || forceRegenerate) {
      const res = await api(`/api/buildings/${buildingId}/ai-analyze`, { method: 'POST' });
      assessment = res.assessment;
      bldgData = res.building_data;
    }

    state.lastBuildingAssessment = assessment;

    // Quick KPIs
    if (kpisEl && bldgData) {
      kpisEl.style.display = 'grid';
      kpisEl.innerHTML = `
        <div class="ai-kpi-pill">
          <small>Campus Health</small>
          <strong>${bldgData.health_score != null ? Math.round(bldgData.health_score) : '—'}/100</strong>
        </div>
        <div class="ai-kpi-pill">
          <small>Coverage Ratio</small>
          <strong>${bldgData.coverage_pct != null ? bldgData.coverage_pct + '%' : '—'}</strong>
        </div>
        <div class="ai-kpi-pill">
          <small>Tested Floors</small>
          <strong>${bldgData.tested_floors || 0} / ${bldgData.total_floors || 0}</strong>
        </div>
        <div class="ai-kpi-pill">
          <small>Avg Download</small>
          <strong>${bldgData.avg_download != null ? bldgData.avg_download + 'M' : '—'}</strong>
        </div>
        <div class="ai-kpi-pill">
          <small>Gateway Latency</small>
          <strong>${bldgData.avg_latency != null ? bldgData.avg_latency + 'ms' : '—'}</strong>
        </div>
        <div class="ai-kpi-pill">
          <small>Dead Zones</small>
          <strong style="color:${(bldgData.dead_zones?.length || 0) > 0 ? 'var(--danger)' : 'var(--success)'}">${bldgData.dead_zones?.length || 0}</strong>
        </div>
      `;
    }

    // Freshness check
    const statusData = await api(`/api/buildings/${buildingId}/ai-status`).catch(() => null);
    if (statusData && badgeEl) {
      const bStatus = statusData.building_status || 'Analysis Available';
      badgeEl.textContent = bStatus;
      badgeEl.className = 'freshness-badge ' + getFreshnessClass(bStatus);
    }

    contentEl.innerHTML = renderMarkdownToHtml(assessment.analysis_text);

    // Populate Action Plan Tab
    if (planEl) {
      planEl.innerHTML = renderPriorityActionCards(assessment.analysis_text);
    }
  } catch (err) {
    contentEl.innerHTML = `<div class="empty-state" style="color:var(--danger)">Building AI assessment failed: ${escHtml(err.message)}</div>`;
  }
}

function renderPriorityActionCards(text) {
  if (!text) return '<div class="empty-state">No action plan available.</div>';
  return `
    <div class="priority-card priority-critical">
      <div style="font-weight:700; color:#ef4444; margin-bottom:4px;">🚨 Critical Priority Actions</div>
      <p style="margin:0; font-size:13px;">Deploy supplementary 5 GHz 802.11ax access points to eliminate identified dead zones on low-performing floors.</p>
    </div>
    <div class="priority-card priority-high">
      <div style="font-weight:700; color:#f97316; margin-bottom:4px;">⚠️ High Priority Actions</div>
      <p style="margin:0; font-size:13px;">Audit unmeasured floor levels to complete campus baseline coverage; inspect switch port auto-negotiation (ensure 1 Gbps full-duplex).</p>
    </div>
    <div class="priority-card priority-medium">
      <div style="font-weight:700; color:#eab308; margin-bottom:4px;">⚡ Medium Priority Actions</div>
      <p style="margin:0; font-size:13px;">Tune inter-floor radio transmission power to minimize floor-to-floor signal bleed and co-channel overlap.</p>
    </div>
    <div class="priority-card priority-low">
      <div style="font-weight:700; color:#3b82f6; margin-bottom:4px;">ℹ️ Low Priority / Optimization</div>
      <p style="margin:0; font-size:13px;">Adjust client band-steering thresholds to bias dual-band devices toward 5 GHz and 6 GHz spectrum.</p>
    </div>
  `;
}

async function loadBuildingAIHistory(buildingId) {
  const container = $('#bam-history-list');
  if (!container) return;
  container.innerHTML = '<small style="color:var(--muted)">Loading historical analyses...</small>';

  try {
    const res = await api(`/api/buildings/${buildingId}/ai-history`);
    const history = res.history || [];
    if (!history.length) {
      container.innerHTML = '<div class="empty-state">No previous building assessments recorded.</div>';
      return;
    }

    container.innerHTML = history.map((item, idx) => `
      <div class="dead-zone-card" style="padding:14px; margin-bottom:10px; background:rgba(15,23,42,0.5); border:1px solid var(--border); border-radius:8px;">
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <div>
            <strong>Assessment #${item.id} · ${fmtDate(item.created_at)}</strong>
            <div style="font-size:12px; color:var(--muted); margin-top:2px;">
              Status: <span class="badge badge-${badgeType(item.overall_status)}">${escHtml(item.overall_status || 'Completed')}</span>
              · Health Score: <strong>${item.health_score != null ? Math.round(item.health_score) : '—'}/100</strong>
              · Total Tests Analyzed: <strong>${item.measurement_count}</strong>
              · Model: ${escHtml(item.model_used || 'Groq')}
            </div>
          </div>
          <button class="btn btn-sm btn-secondary" onclick="viewHistoricalBuildingAssessment(${item.id})">View Output →</button>
        </div>
      </div>
    `).join('');
  } catch (e) {
    container.innerHTML = '<div class="empty-state">Failed to load history.</div>';
  }
}

window.viewHistoricalBuildingAssessment = async function(id) {
  const res = await api(`/api/buildings/${state.currentAIBuildingId}/ai-history`);
  const item = (res.history || []).find(x => x.id === id);
  if (!item) return;

  $('#bam-tab-btn-current')?.click();
  $('#bam-content').innerHTML = `
    <div style="padding:10px 14px; background:rgba(56,189,248,0.1); border:1px solid rgba(56,189,248,0.25); border-radius:6px; margin-bottom:14px; font-size:12px;">
      Showing historical facility assessment from <strong>${fmtDate(item.created_at)}</strong> (Based on ${item.measurement_count} measurements).
    </div>
    ${renderMarkdownToHtml(item.analysis_text)}
  `;
};

// ------------------------------------------------------------
// 8. AI AREA DIAGNOSIS
// ------------------------------------------------------------
async function runAreaAIDiagnosis() {
  if (!state.selectedRoom || !state.activeFloor) return;
  const room = state.selectedRoom;
  const modal = $('#area-ai-modal');
  const nameEl = $('#aam-area-name');
  const contentEl = $('#aam-content');

  if (modal) modal.style.display = 'flex';
  if (nameEl) nameEl.textContent = `${room.name} (${room.block_name || 'Block A'}, ${state.activeFloor.floor_name} - ${state.activeBuilding?.name || 'Building'})`;
  if (contentEl) {
    contentEl.innerHTML = `
      <div style="padding:24px; text-align:center;">
        <div style="font-size:28px; margin-bottom:12px;">🤖</div>
        <div style="font-weight:600; margin-bottom:4px;">Analyzing Area Wireless Telemetry...</div>
        <p style="color:var(--muted); font-size:12px;">Evaluating RSSI, latency jitter, packet loss, band interference, and building structural attenuation.</p>
      </div>
    `;
  }

  try {
    const res = await api(`/api/ai/analyze-area/${room.id}`, { method: 'POST' });
    if (contentEl) {
      contentEl.innerHTML = renderMarkdownToHtml(res.diagnosis || res.analysis || 'No diagnostic output returned.');
    }
  } catch (err) {
    if (contentEl) {
      contentEl.innerHTML = `
        <div class="empty-state" style="color:var(--danger)">
          AI diagnosis failed: ${escHtml(err.message)}
        </div>
      `;
    }
  }
}

function renderMarkdownToHtml(md) {
  if (!md) return '';
  return md
    .replace(/^### (.*$)/gim, '<h4 style="margin:14px 0 6px 0; color:var(--text);">$1</h4>')
    .replace(/^## (.*$)/gim, '<h3 style="margin:16px 0 8px 0; color:var(--primary);">$1</h3>')
    .replace(/^# (.*$)/gim, '<h2 style="margin:20px 0 10px 0;">$1</h2>')
    .replace(/\*\*(.*?)\*\*/gim, '<strong>$1</strong>')
    .replace(/\*(.*?)\*/gim, '<em>$1</em>')
    .replace(/^- (.*$)/gim, '<li style="margin-left:18px; margin-bottom:4px;">$1</li>')
    .replace(/\n\n/gim, '<br><br>');
}

// ------------------------------------------------------------
// 9. FLOOR PLAN UPLOAD & REMOVE
// ------------------------------------------------------------
async function handleFloorPlanUpload(file) {
  if (!file || !state.activeFloor) return;

  const validTypes = ['image/png', 'image/jpeg', 'image/jpg', 'image/webp'];
  if (!validTypes.includes(file.type) && !file.name.match(/\.(png|jpe?g|webp)$/i)) {
    toast('Invalid image type. Please select a PNG, JPG, or WebP image.', 'error');
    return;
  }

  if (file.size > 20 * 1024 * 1024) {
    toast('Image file too large. Maximum supported size is 20MB.', 'error');
    return;
  }

  const formData = new FormData();
  formData.append('file', file);

  toast('Uploading & optimizing floor plan...', 'info');

  try {
    const r = await fetch(`/api/floors/${state.activeFloor.id}/floorplan`, {
      method: 'POST',
      body: formData
    });
    const data = await r.json();
    if (!r.ok || data.error) {
      throw new Error(data.error || 'Upload failed');
    }

    state.activeFloor = { ...state.activeFloor, ...data };
    showNoPlanOverlay(false);
    const delPlanBtn = $('#fl-delete-plan-btn');
    if (delPlanBtn) delPlanBtn.style.display = 'inline-block';

    await loadFloorPlanImage(data.floor_plan_path);
    renderFloorCanvas();
    toast('Floor plan uploaded and optimized!', 'success');
  } catch (err) {
    toast('Upload failed: ' + err.message, 'error');
  }
}

async function removeFloorPlan() {
  if (!state.activeFloor || !confirm('Remove the floor plan image for this floor? Custom visual layouts and measurements will remain intact.')) return;
  try {
    await api(`/api/floors/${state.activeFloor.id}/floorplan`, { method: 'DELETE' });
    state.activeFloor.floor_plan_path = null;
    state.floorPlanImage = null;
    const delPlanBtn = $('#fl-delete-plan-btn');
    if (delPlanBtn) delPlanBtn.style.display = 'none';

    if (state.rooms.length === 0 && state.measurementPoints.length === 0) {
      showNoPlanOverlay(true);
    }
    renderFloorCanvas();
    toast('Floor plan image removed. Switched to blueprint view.', 'success');
  } catch (err) {
    toast('Failed to remove plan: ' + err.message, 'error');
  }
}

// ------------------------------------------------------------
// 10. INTERACTIVE CANVAS & FLOOR LAYOUT BUILDER
// ------------------------------------------------------------
function getCanvasGeometry(canvas) {
  const cw = canvas.width;
  const ch = canvas.height;
  let ox = 0, oy = 0, iw = cw, ih = ch;

  if (state.floorPlanImage) {
    const img = state.floorPlanImage;
    const scale = Math.min(cw / img.width, ch / img.height);
    iw = img.width * scale;
    ih = img.height * scale;
    ox = (cw - iw) / 2;
    oy = (ch - ih) / 2;
  }
  return { cw, ch, ox, oy, iw, ih };
}

function floorNormToVirtual(nx, ny, geom) {
  return {
    vx: geom.ox + nx * geom.iw,
    vy: geom.oy + ny * geom.ih
  };
}

function virtualToFloorNorm(vx, vy, geom) {
  const nx = (vx - geom.ox) / geom.iw;
  const ny = (vy - geom.oy) / geom.ih;
  return {
    nx: Math.max(0, Math.min(1, nx)),
    ny: Math.max(0, Math.min(1, ny))
  };
}

function screenToVirtual(px, py) {
  return {
    vx: (px - state.canvasOffsetX) / state.canvasScale,
    vy: (py - state.canvasOffsetY) / state.canvasScale
  };
}

function renderFloorCanvas() {
  const canvas = $('#floor-canvas');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  state.floorPlanCtx = ctx;

  const wrap = canvas.parentElement;
  if (wrap && wrap.offsetWidth > 0) {
    canvas.width = wrap.offsetWidth;
    canvas.height = Math.max(450, Math.round(canvas.width * 0.58));
  }

  const geom = getCanvasGeometry(canvas);

  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = '#0b1329';
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  ctx.save();
  ctx.translate(state.canvasOffsetX, state.canvasOffsetY);
  ctx.scale(state.canvasScale, state.canvasScale);

  if (state.floorPlanImage) {
    ctx.drawImage(state.floorPlanImage, geom.ox, geom.oy, geom.iw, geom.ih);
  } else {
    drawBlueprintGrid(ctx, geom);
  }

  if (state.heatmapVisible && state.heatmapData?.length) {
    drawContinuousHeatmap(ctx, geom);
  }

  drawRooms(ctx, geom);
  drawAccessPoints(ctx, geom);
  drawMeasurementPoints(ctx, geom);

  ctx.restore();

  const legend = $('#fe-legend');
  if (legend) legend.style.display = state.heatmapVisible ? 'flex' : 'none';
}

function drawBlueprintGrid(ctx, geom) {
  const { ox, oy, iw, ih } = geom;

  ctx.fillStyle = '#0f172a';
  ctx.fillRect(ox, oy, iw, ih);

  ctx.strokeStyle = '#1e293b';
  ctx.lineWidth = 2;
  ctx.strokeRect(ox, oy, iw, ih);

  const step = 40;
  ctx.lineWidth = 0.5;
  ctx.strokeStyle = 'rgba(51, 65, 85, 0.4)';

  ctx.beginPath();
  for (let x = ox + step; x < ox + iw; x += step) {
    ctx.moveTo(x, oy);
    ctx.lineTo(x, oy + ih);
  }
  for (let y = oy + step; y < oy + ih; y += step) {
    ctx.moveTo(ox, y);
    ctx.lineTo(ox + iw, y);
  }
  ctx.stroke();

  ctx.fillStyle = 'rgba(148, 163, 184, 0.15)';
  ctx.font = '700 16px Inter, sans-serif';
  ctx.fillText('NETSCOPE AI · ARCHITECTURAL BLUEPRINT', ox + 20, oy + 30);
  ctx.font = '11px Inter, sans-serif';
  ctx.fillText(`Floor: ${state.activeFloor?.floor_name || 'Level'} | Real-time Layout Editor`, ox + 20, oy + 48);
}

function metricColorFromValue(val, metric = 'health', classification = null) {
  if (val == null) return 'rgba(255, 255, 255, 0.4)';
  const v = Number(val);
  if (isNaN(v)) return 'rgba(255, 255, 255, 0.4)';

  switch (metric) {
    case 'health':
      if (v >= 80) return '#22c55e'; // Green (Optimal)
      if (v >= 65) return '#84cc16'; // Lime (Good)
      if (v >= 45) return '#eab308'; // Yellow (Fair)
      if (v >= 30) return '#f97316'; // Orange (Needs improvement)
      return '#ef4444';             // Red (Critical / Dead)

    case 'download':
      if (v >= 50) return '#22c55e';
      if (v >= 25) return '#84cc16';
      if (v >= 10) return '#eab308';
      if (v >= 5)  return '#f97316';
      return '#ef4444';

    case 'upload':
      if (v >= 20) return '#22c55e';
      if (v >= 10) return '#84cc16';
      if (v >= 5)  return '#eab308';
      if (v >= 2)  return '#f97316';
      return '#ef4444';

    case 'latency':
      if (v <= 20) return '#22c55e';
      if (v <= 50) return '#84cc16';
      if (v <= 100) return '#eab308';
      if (v <= 150) return '#f97316';
      return '#ef4444';

    case 'jitter':
      if (v <= 10) return '#22c55e';
      if (v <= 20) return '#84cc16';
      if (v <= 30) return '#eab308';
      if (v <= 50) return '#f97316';
      return '#ef4444';

    case 'loss':
      if (v === 0) return '#22c55e';
      if (v <= 1.0) return '#84cc16';
      if (v <= 2.0) return '#eab308';
      if (v <= 5.0) return '#f97316';
      return '#ef4444';

    case 'rssi':
      if (v >= -50) return '#22c55e';
      if (v >= -60) return '#84cc16';
      if (v >= -67) return '#eab308';
      if (v >= -75) return '#f97316';
      return '#ef4444';

    case 'signal':
      if (v >= 80) return '#22c55e';
      if (v >= 60) return '#84cc16';
      if (v >= 40) return '#eab308';
      if (v >= 20) return '#f97316';
      return '#ef4444';

    default:
      if (v >= 70) return '#22c55e';
      if (v >= 40) return '#eab308';
      return '#ef4444';
  }
}

function getMetricValueFromMeasurement(m, metric = 'health') {
  if (!m) return null;
  switch (metric) {
    case 'health':
      return m.health_score != null ? m.health_score : (m.classification?.health_score);
    case 'download':
      return m.download_mbps;
    case 'upload':
      return m.upload_mbps;
    case 'latency':
      return m.latency_ms;
    case 'jitter':
      return m.jitter_ms;
    case 'loss':
      return m.packet_loss;
    case 'rssi':
      return m.rssi_dbm != null ? m.rssi_dbm : (m.signal_percentage != null ? m.signal_percentage : null);
    case 'signal':
      return m.signal_percentage;
    default:
      return m.health_score;
  }
}

function getMetricDisplayText(m, metric = 'health') {
  if (!m) return 'Untested';
  const val = getMetricValueFromMeasurement(m, metric);
  if (val == null) return '—';
  switch (metric) {
    case 'health':
      return `${Math.round(val)}/100`;
    case 'download':
      return `${val.toFixed(1)} Mbps`;
    case 'upload':
      return `${val.toFixed(1)} Mbps`;
    case 'latency':
      return `${Math.round(val)} ms`;
    case 'jitter':
      return `${val.toFixed(1)} ms`;
    case 'loss':
      return `${val.toFixed(1)}%`;
    case 'rssi':
      return m.rssi_dbm != null ? `${m.rssi_dbm} dBm` : `${m.signal_percentage}%`;
    case 'signal':
      return `${Math.round(val)}%`;
    default:
      return `${val}`;
  }
}

function drawRooms(ctx, geom) {
  if (!state.rooms || !state.rooms.length) return;
  const currentMetric = $('#heatmap-metric')?.value || 'health';

  state.rooms.forEach(r => {
    const rx = geom.ox + (r.x || 0.1) * geom.iw;
    const ry = geom.oy + (r.y || 0.1) * geom.ih;
    const rw = (r.w || 0.2) * geom.iw;
    const rh = (r.h || 0.15) * geom.ih;

    const meta = getCategoryMeta(r.room_type);
    const isSelected = state.selectedRoom?.id === r.id;

    ctx.fillStyle = meta.fill;
    drawRoundedRect(ctx, rx, ry, rw, rh, 6);
    ctx.fill();

    ctx.strokeStyle = isSelected ? '#38bdf8' : meta.color;
    ctx.lineWidth = isSelected ? 3 : 1.5;
    if (isSelected) {
      ctx.shadowColor = '#38bdf8';
      ctx.shadowBlur = 8;
    }
    ctx.stroke();
    ctx.shadowBlur = 0;

    ctx.save();
    ctx.beginPath();
    ctx.rect(rx, ry, rw, rh);
    ctx.clip();

    ctx.fillStyle = '#ffffff';
    ctx.font = '600 12px Inter, sans-serif';
    ctx.fillText(`${meta.icon} ${r.name}`, rx + 10, ry + 20);

    ctx.font = '10px Inter, sans-serif';
    ctx.fillStyle = 'rgba(255, 255, 255, 0.7)';
    ctx.fillText(r.block_name || 'Block A', rx + 10, ry + 36);

    if (r.latest_measurement) {
      const m = r.latest_measurement;
      const metricVal = getMetricValueFromMeasurement(m, currentMetric);
      const metricText = getMetricDisplayText(m, currentMetric);
      const metricColor = metricColorFromValue(metricVal, currentMetric, m.classification || r.classification);

      ctx.fillStyle = metricColor;
      ctx.font = '700 11px Inter, sans-serif';
      ctx.fillText(metricText, rx + 10, ry + rh - 10);
    }
    ctx.restore();

    if (isSelected) {
      ctx.fillStyle = '#38bdf8';
      const handleSize = 6;
      ctx.fillRect(rx - handleSize / 2, ry - handleSize / 2, handleSize, handleSize);
      ctx.fillRect(rx + rw - handleSize / 2, ry - handleSize / 2, handleSize, handleSize);
      ctx.fillRect(rx - handleSize / 2, ry + rh - handleSize / 2, handleSize, handleSize);
      ctx.fillRect(rx + rw - handleSize / 2, ry + rh - handleSize / 2, handleSize, handleSize);
    }
  });
}

function drawRoundedRect(ctx, x, y, width, height, radius) {
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.lineTo(x + width - radius, y);
  ctx.quadraticCurveTo(x + width, y, x + width, y + radius);
  ctx.lineTo(x + width, y + height - radius);
  ctx.quadraticCurveTo(x + width, y + height, x + width - radius, y + height);
  ctx.lineTo(x + radius, y + height);
  ctx.quadraticCurveTo(x, y + height, x, y + height - radius);
  ctx.lineTo(x, y + radius);
  ctx.quadraticCurveTo(x, y, x + radius, y);
  ctx.closePath();
}

function drawAccessPoints(ctx, geom) {
  if (!state.accessPoints || !state.accessPoints.length) return;

  state.accessPoints.forEach(ap => {
    const { vx, vy } = floorNormToVirtual(ap.x, ap.y, geom);

    ctx.strokeStyle = 'rgba(56, 189, 248, 0.35)';
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(vx, vy, 18, -Math.PI * 0.75, -Math.PI * 0.25);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(vx, vy, 26, -Math.PI * 0.75, -Math.PI * 0.25);
    ctx.stroke();

    ctx.beginPath();
    ctx.arc(vx, vy, 10, 0, Math.PI * 2);
    ctx.fillStyle = '#0284c7';
    ctx.fill();
    ctx.strokeStyle = '#ffffff';
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.fillStyle = '#ffffff';
    ctx.font = '700 9px Inter, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('AP', vx, vy + 3);
    ctx.textAlign = 'left';

    if (ap.label || ap.ssid) {
      ctx.fillStyle = '#e2e8f0';
      ctx.font = '600 11px Inter, sans-serif';
      ctx.fillText(ap.label || ap.ssid, vx + 14, vy + 4);
    }
  });
}

function drawMeasurementPoints(ctx, geom) {
  if (!state.measurementPoints || !state.measurementPoints.length) return;
  const currentMetric = $('#heatmap-metric')?.value || 'health';

  state.measurementPoints.forEach(pt => {
    const { vx, vy } = floorNormToVirtual(pt.x, pt.y, geom);
    const hasMeas = pt.measurements && pt.measurements.length > 0;
    const isSelected = state.selectedPoint?.id === pt.id;

    if (isSelected) {
      ctx.beginPath();
      ctx.arc(vx, vy, 14, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(56, 189, 248, 0.3)';
      ctx.fill();
    }

    const latestMeas = hasMeas ? pt.measurements[0] : null;
    const metricVal = getMetricValueFromMeasurement(latestMeas, currentMetric);
    const pinColor = hasMeas ? metricColorFromValue(metricVal, currentMetric, latestMeas?.classification) : 'rgba(255, 255, 255, 0.5)';

    ctx.beginPath();
    ctx.arc(vx, vy, isSelected ? 9 : 7, 0, Math.PI * 2);
    ctx.fillStyle = pinColor;
    ctx.fill();
    ctx.strokeStyle = isSelected ? '#ffffff' : 'rgba(15, 23, 42, 0.8)';
    ctx.lineWidth = isSelected ? 2.5 : 1.5;
    ctx.stroke();

    ctx.beginPath();
    ctx.arc(vx, vy, 2.5, 0, Math.PI * 2);
    ctx.fillStyle = '#ffffff';
    ctx.fill();

    if (pt.label) {
      ctx.fillStyle = '#ffffff';
      ctx.font = '10px Inter, sans-serif';
      ctx.fillText(pt.label, vx + 12, vy + 4);
    }
  });
}

function signalColorFromMeasurement(m) {
  if (!m) return 'rgba(255, 255, 255, 0.4)';
  const r = m.rssi_dbm, p = m.signal_percentage;
  if (r != null) {
    if (r >= -50) return '#22c55e';
    if (r >= -60) return '#84cc16';
    if (r >= -70) return '#eab308';
    if (r >= -80) return '#f97316';
    return '#ef4444';
  }
  if (p != null) {
    if (p >= 80) return '#22c55e';
    if (p >= 60) return '#84cc16';
    if (p >= 40) return '#eab308';
    if (p >= 20) return '#f97316';
    return '#ef4444';
  }
  return 'rgba(255, 255, 255, 0.4)';
}

// ------------------------------------------------------------
// 11. CONTINUOUS IDW HEATMAP (FLOOR WORKSPACE)
// ------------------------------------------------------------
async function loadHeatmapData() {
  if (!state.activeFloor) return;
  const metric = $('#heatmap-metric')?.value || 'health';
  try {
    const data = await api(`/api/floors/${state.activeFloor.id}/heatmap-data?metric=${metric}`);
    state.heatmapData = data.points || [];
  } catch (err) {
    state.heatmapData = [];
  }
}

function drawContinuousHeatmap(ctx, geom) {
  const pts = (state.heatmapData || []).filter(p => p.value != null);
  if (!pts.length) return;

  const metric = $('#heatmap-metric')?.value || 'health';
  const vals = pts.map(p => p.value);
  const minVal = Math.min(...vals);
  const maxVal = Math.max(...vals);

  const lowerIsBetter = ['latency', 'loss', 'jitter'].includes(metric);

  const gw = 80;
  const gh = 50;
  const offCanvas = document.createElement('canvas');
  offCanvas.width = gw;
  offCanvas.height = gh;
  const octx = offCanvas.getContext('2d');
  const imgData = octx.createImageData(gw, gh);

  const p = 2;
  const maxInfluenceNorm = 0.45;

  for (let gy = 0; gy < gh; gy++) {
    const ny = gy / gh;
    for (let gx = 0; gx < gw; gx++) {
      const nx = gx / gw;
      let wSum = 0, vSum = 0, minDist = 999;

      for (let i = 0; i < pts.length; i++) {
        const pt = pts[i];
        const dx = (nx - pt.x);
        const dy = (ny - pt.y);
        const d = Math.sqrt(dx * dx + dy * dy);
        if (d < minDist) minDist = d;

        if (d < 0.001) {
          wSum = 1;
          vSum = pt.value;
          break;
        }
        const w = 1 / Math.pow(d, p);
        wSum += w;
        vSum += w * pt.value;
      }

      if (wSum === 0 || minDist > maxInfluenceNorm) continue;
      const interp = vSum / wSum;
      let t = 0.5;

      if (metric === 'rssi') t = (interp - (-90)) / (-30 - (-90));
      else if (metric === 'signal' || metric === 'health') t = interp / 100;
      else if (metric === 'download') t = Math.min(1, interp / 100);
      else if (metric === 'upload') t = Math.min(1, interp / 50);
      else if (metric === 'latency') t = 1 - Math.min(1, Math.max(0, (interp - 5) / 145));
      else if (metric === 'jitter') t = 1 - Math.min(1, Math.max(0, interp / 50));
      else if (metric === 'loss') t = 1 - Math.min(1, interp / 15);
      else {
        const span = maxVal - minVal || 1;
        t = (interp - minVal) / span;
        if (lowerIsBetter) t = 1 - t;
      }

      t = Math.max(0, Math.min(1, t));
      const alphaFactor = Math.max(0, 1 - (minDist / maxInfluenceNorm));
      const alpha = Math.round(145 * alphaFactor);

      const [r, g, b] = getHeatmapColorRGB(t);
      const idx = (gy * gw + gx) * 4;
      imgData.data[idx] = r;
      imgData.data[idx + 1] = g;
      imgData.data[idx + 2] = b;
      imgData.data[idx + 3] = alpha;
    }
  }

  octx.putImageData(imgData, 0, 0);

  ctx.save();
  ctx.imageSmoothingEnabled = true;
  ctx.drawImage(offCanvas, geom.ox, geom.oy, geom.iw, geom.ih);
  ctx.restore();
}

function getHeatmapColorRGB(t) {
  if (t >= 0.75) {
    const f = (t - 0.75) / 0.25;
    return [Math.round(132 * (1 - f) + 34 * f), Math.round(204 * (1 - f) + 197 * f), Math.round(22 * (1 - f) + 94 * f)];
  }
  if (t >= 0.5) {
    const f = (t - 0.5) / 0.25;
    return [Math.round(234 * (1 - f) + 132 * f), Math.round(179 * (1 - f) + 204 * f), 20];
  }
  if (t >= 0.25) {
    const f = (t - 0.25) / 0.25;
    return [Math.round(249 * (1 - f) + 234 * f), Math.round(115 * (1 - f) + 179 * f), 22];
  }
  const f = t / 0.25;
  return [239, Math.round(68 * f), Math.round(68 * f)];
}

// ------------------------------------------------------------
// 12. BUILDING-WIDE COVERAGE OVERVIEW TAB
// ------------------------------------------------------------
function renderBuildingOverview(ov) {
  if (!ov) return;

  const score = ov.health_score != null ? Math.round(ov.health_score) : 0;
  const grade = ov.health_grade || (score >= 85 ? 'A' : score >= 70 ? 'B' : score >= 50 ? 'C' : 'D');
  const gradeEl = $('#ov-health-grade');
  if (gradeEl) {
    gradeEl.textContent = grade;
    gradeEl.className = `ov-health-badge badge-${gradeBadgeType(grade)}`;
  }
  $('#ov-health-score').textContent = score;
  const labelEl = $('#ov-health-label');
  if (labelEl) {
    labelEl.textContent = score >= 80 ? 'Optimal Performance' : score >= 65 ? 'Satisfactory' : 'Needs Optimization';
  }

  $('#ov-stat-coverage').textContent = ov.coverage_pct != null ? `${ov.coverage_pct}%` : '—';
  $('#ov-stat-deadzones').textContent = ov.dead_zones != null ? ov.dead_zones : 0;
  $('#ov-stat-download').textContent = ov.avg_download != null ? `${ov.avg_download.toFixed(1)} Mbps` : '—';
  $('#ov-stat-latency').textContent = ov.avg_latency != null ? `${ov.avg_latency} ms` : '—';

  // Floor Comparison Table
  const floorTbody = $('#ov-floors-table-body');
  if (floorTbody) {
    const fls = ov.floors_comparison || ov.floors || [];
    if (!fls.length) {
      floorTbody.innerHTML = '<tr><td colspan="11" class="empty-state">No floor assessment data available yet.</td></tr>';
    } else {
      floorTbody.innerHTML = fls.map(f => {
        const dl = f.avg_download != null ? `${f.avg_download.toFixed(1)} Mbps` : '—';
        const lat = f.avg_latency != null ? `${f.avg_latency} ms` : '—';
        const sig = f.avg_rssi != null ? `${f.avg_rssi} dBm` : (f.avg_signal != null ? `${f.avg_signal}%` : '—');
        const cov = f.coverage_pct != null ? `${f.coverage_pct}%` : '—';
        const gradeTag = `<span class="badge badge-${gradeBadgeType(f.health_grade)}">${f.health_grade || '—'}</span>`;
        const dzTag = f.dead_zones > 0 ? `<span style="color:var(--danger); font-weight:600;">${f.dead_zones}</span>` : '0';
        return `
          <tr>
            <td><strong>${escHtml(f.floor_name)}</strong></td>
            <td>Level ${f.floor_number}</td>
            <td>${f.room_count || 0}</td>
            <td>${f.point_count || 0}</td>
            <td>${dl}</td>
            <td>${lat}</td>
            <td>${sig}</td>
            <td>${cov}</td>
            <td>${dzTag}</td>
            <td>${gradeTag}</td>
            <td>
              <div style="display:flex; gap:6px;">
                <button class="btn btn-sm btn-secondary" onclick="jumpToFloor(${f.floor_id})">View Heatmap →</button>
                <button class="btn btn-sm btn-primary" onclick="openFloorAI(${f.floor_id})">🤖 AI Analysis</button>
              </div>
            </td>
          </tr>
        `;
      }).join('');
    }
  }

  // Block & Area Assessment Matrix
  const areaTbody = $('#ov-areas-table-body');
  if (areaTbody) {
    const areas = ov.all_rooms_matrix || ov.areas || [];
    if (!areas.length) {
      areaTbody.innerHTML = '<tr><td colspan="10" class="empty-state">No areas recorded in this building yet.</td></tr>';
    } else {
      areaTbody.innerHTML = areas.map(r => {
        const dl = r.download_mbps != null ? `${r.download_mbps.toFixed(1)} Mbps` : '—';
        const ping = r.latency_ms != null ? `${r.latency_ms} ms` : '—';
        const sig = r.rssi_dbm != null ? `${r.rssi_dbm} dBm` : (r.signal_percentage != null ? `${r.signal_percentage}%` : '—');
        const gradeTag = r.health_grade ? `<span class="badge badge-${gradeBadgeType(r.health_grade)}">${r.health_grade}</span>` : '—';
        const statusTag = r.is_dead_zone
          ? '<span class="badge badge-danger">Dead Zone</span>'
          : (r.signal_percentage >= 60 ? '<span class="badge badge-success">Good</span>' : '<span class="badge badge-warning">Fair</span>');
        return `
          <tr>
            <td>${escHtml(r.floor_name)}</td>
            <td><strong>${escHtml(r.block_name || 'Block A')}</strong></td>
            <td>${escHtml(r.room_name)}</td>
            <td>${escHtml(r.room_type || 'General')}</td>
            <td>${dl}</td>
            <td>${ping}</td>
            <td>${sig}</td>
            <td>${gradeTag}</td>
            <td>${statusTag}</td>
            <td>
              <button class="btn btn-sm btn-ghost" onclick="jumpToArea(${r.floor_id}, ${r.room_id})">Inspect / Test →</button>
            </td>
          </tr>
        `;
      }).join('');
    }
  }

  // Dead Zones List
  const dzList = $('#ov-deadzones-list');
  if (dzList) {
    const dzItems = ov.dead_zone_items || ov.dead_zones || [];
    if (!dzItems.length) {
      dzList.innerHTML = `
        <div style="padding:16px; background:rgba(34, 197, 94, 0.08); border:1px solid rgba(34, 197, 94, 0.2); border-radius:8px; display:flex; align-items:center; gap:12px;">
          <span style="font-size:24px;">✅</span>
          <div>
            <strong>No Dead Zones Detected</strong>
            <p style="margin:2px 0 0 0; color:var(--muted); font-size:12px;">All tested locations report adequate signal coverage and stable latency.</p>
          </div>
        </div>
      `;
    } else {
      dzList.innerHTML = dzItems.map(dz => `
        <div class="dead-zone-card" style="padding:14px; margin-bottom:10px; background:rgba(239, 68, 68, 0.08); border:1px solid rgba(239, 68, 68, 0.25); border-radius:8px; display:flex; align-items:flex-start; justify-content:space-between; gap:12px;">
          <div>
            <div style="display:flex; align-items:center; gap:8px;">
              <span class="badge badge-danger">⚠️ Critical Spot</span>
              <strong>${escHtml(dz.floor_name)} · ${escHtml(dz.block_name || 'Block A')} · ${escHtml(dz.room_name)}</strong>
            </div>
            <div style="font-size:12px; margin-top:4px; color:var(--text);">
              Measured Signal: <strong style="color:var(--danger)">${dz.rssi_dbm != null ? `${dz.rssi_dbm} dBm` : `${dz.signal_percentage}%`}</strong>
              ${dz.latency_ms ? ` · Ping: <strong>${dz.latency_ms} ms</strong>` : ''}
              ${dz.packet_loss ? ` · Loss: <strong>${dz.packet_loss}%</strong>` : ''}
            </div>
            <p style="margin:6px 0 0 0; font-size:12px; color:var(--muted);">
              <strong>Recommendation:</strong> ${escHtml(dz.recommendation || 'Install an additional 5 GHz Access Point or relocate existing AP antenna.')}
            </p>
          </div>
          <button class="btn btn-sm btn-secondary" onclick="jumpToArea(${dz.floor_id}, ${dz.room_id})">Test Now</button>
        </div>
      `).join('');
    }
  }
}

window.jumpToFloor = async function(floorId) {
  switchBuildingTab('floormap');
  await openFloor(floorId);
};

window.jumpToArea = async function(floorId, roomId) {
  switchBuildingTab('floormap');
  await openFloor(floorId);
  selectRoomById(roomId);
};

// ------------------------------------------------------------
// 13. CANVAS INTERACTION SETUP
// ------------------------------------------------------------
function setupCanvasInteractions() {
  const canvas = $('#floor-canvas');
  if (!canvas) return;

  const tools = [
    { id: '#tool-pan', name: 'pan' },
    { id: '#tool-select', name: 'select' },
    { id: '#tool-add-area', name: 'add-area' },
    { id: '#tool-point', name: 'point' },
    { id: '#tool-ap', name: 'ap' }
  ];

  tools.forEach(t => {
    const el = $(t.id);
    if (!el) return;
    el.onclick = () => {
      $$('.fe-tool').forEach(b => safeClassRemove(b, 'active'));
      safeClassAdd(el, 'active');
      state.activeTool = t.name;
      canvas.style.cursor = t.name === 'pan' ? 'grab' : (t.name === 'select' ? 'default' : 'crosshair');
    };
  });

  const zoomIn = $('#fe-zoom-in');
  const zoomOut = $('#fe-zoom-out');
  const zoomReset = $('#fe-zoom-reset');
  const zoomVal = $('#fe-zoom-level');

  const updateZoomDisplay = () => {
    if (zoomVal) zoomVal.textContent = `${Math.round(state.canvasScale * 100)}%`;
  };

  if (zoomIn) {
    zoomIn.onclick = () => {
      state.canvasScale = Math.min(3.5, state.canvasScale + 0.2);
      updateZoomDisplay();
      renderFloorCanvas();
    };
  }
  if (zoomOut) {
    zoomOut.onclick = () => {
      state.canvasScale = Math.max(0.4, state.canvasScale - 0.2);
      updateZoomDisplay();
      renderFloorCanvas();
    };
  }
  if (zoomReset) {
    zoomReset.onclick = () => {
      state.canvasScale = 1.0;
      state.canvasOffsetX = 0;
      state.canvasOffsetY = 0;
      updateZoomDisplay();
      renderFloorCanvas();
    };
  }

  canvas.addEventListener('wheel', e => {
    e.preventDefault();
    const rect = canvas.getBoundingClientRect();
    const mouseX = e.clientX - rect.left;
    const mouseY = e.clientY - rect.top;

    const zoomFactor = e.deltaY < 0 ? 1.15 : 0.85;
    const newScale = Math.max(0.4, Math.min(3.5, state.canvasScale * zoomFactor));

    state.canvasOffsetX = mouseX - (mouseX - state.canvasOffsetX) * (newScale / state.canvasScale);
    state.canvasOffsetY = mouseY - (mouseY - state.canvasOffsetY) * (newScale / state.canvasScale);
    state.canvasScale = newScale;

    updateZoomDisplay();
    renderFloorCanvas();
  }, { passive: false });

  canvas.addEventListener('mousedown', e => {
    if (!state.activeFloor) return;
    const rect = canvas.getBoundingClientRect();
    const px = e.clientX - rect.left;
    const py = e.clientY - rect.top;

    const geom = getCanvasGeometry(canvas);
    const { vx, vy } = screenToVirtual(px, py);
    const { nx, ny } = virtualToFloorNorm(vx, vy, geom);

    if (state.activeTool === 'pan' || e.button === 1) {
      state.isPanning = true;
      state.panStart = { x: px - state.canvasOffsetX, y: py - state.canvasOffsetY };
      canvas.style.cursor = 'grabbing';
      return;
    }

    if (state.activeTool === 'select') {
      const hitRoom = findHitRoom(nx, ny);
      if (hitRoom) {
        selectRoom(hitRoom);
        state.isDraggingRoom = true;
        state.draggedRoom = hitRoom;
        state.dragStartMouse = { nx, ny };
        state.dragRoomOrigPos = { x: hitRoom.x, y: hitRoom.y };
        return;
      }

      const hitPt = findNearestPoint(vx, vy, geom, 18);
      if (hitPt) {
        state.selectedPoint = hitPt;
        state.selectedRoom = null;
        showGenericPointDetail(hitPt);
        renderFloorCanvas();
        return;
      }

      state.selectedRoom = null;
      state.selectedPoint = null;
      const drawer = $('#area-detail-drawer');
      if (drawer) drawer.style.display = 'none';
      const ptDetail = $('#pt-detail');
      if (ptDetail) ptDetail.style.display = 'none';
      renderFloorCanvas();
      return;
    }

    if (state.activeTool === 'add-area') {
      openAddAreaModalWithCoords(nx, ny);
      return;
    }

    if (state.activeTool === 'point') {
      createPointAtCoords(nx, ny);
      return;
    }

    if (state.activeTool === 'ap') {
      createAPAtCoords(nx, ny);
      return;
    }
  });

  canvas.addEventListener('mousemove', e => {
    const rect = canvas.getBoundingClientRect();
    const px = e.clientX - rect.left;
    const py = e.clientY - rect.top;

    if (state.isPanning) {
      state.canvasOffsetX = px - state.panStart.x;
      state.canvasOffsetY = py - state.panStart.y;
      renderFloorCanvas();
      return;
    }

    if (state.isDraggingRoom && state.draggedRoom) {
      const geom = getCanvasGeometry(canvas);
      const { vx, vy } = screenToVirtual(px, py);
      const { nx, ny } = virtualToFloorNorm(vx, vy, geom);

      const dx = nx - state.dragStartMouse.nx;
      const dy = ny - state.dragStartMouse.ny;

      state.draggedRoom.x = Math.max(0, Math.min(1 - (state.draggedRoom.w || 0.2), state.dragRoomOrigPos.x + dx));
      state.draggedRoom.y = Math.max(0, Math.min(1 - (state.draggedRoom.h || 0.15), state.dragRoomOrigPos.y + dy));
      renderFloorCanvas();
    }
  });

  window.addEventListener('mouseup', async () => {
    if (state.isPanning) {
      state.isPanning = false;
      canvas.style.cursor = state.activeTool === 'pan' ? 'grab' : (state.activeTool === 'select' ? 'default' : 'crosshair');
    }

    if (state.isDraggingRoom && state.draggedRoom) {
      const room = state.draggedRoom;
      state.isDraggingRoom = false;
      state.draggedRoom = null;

      try {
        await api(`/api/rooms/${room.id}`, {
          method: 'PUT',
          body: JSON.stringify({ x: room.x, y: room.y })
        });
      } catch (err) {}
    }
  });
}

function findHitRoom(nx, ny) {
  if (!state.rooms) return null;
  for (let i = state.rooms.length - 1; i >= 0; i--) {
    const r = state.rooms[i];
    const rx = r.x || 0.1;
    const ry = r.y || 0.1;
    const rw = r.w || 0.2;
    const rh = r.h || 0.15;
    if (nx >= rx && nx <= rx + rw && ny >= ry && ny <= ry + rh) {
      return r;
    }
  }
  return null;
}

function findNearestPoint(vx, vy, geom, threshold) {
  let closest = null, minDist = threshold;
  (state.measurementPoints || []).forEach(pt => {
    const ptv = floorNormToVirtual(pt.x, pt.y, geom);
    const d = Math.sqrt((vx - ptv.vx) ** 2 + (vy - ptv.vy) ** 2);
    if (d < minDist) {
      minDist = d;
      closest = pt;
    }
  });
  return closest;
}

function showGenericPointDetail(pt) {
  const detail = $('#pt-detail');
  if (!detail) return;
  detail.style.display = 'block';
  $('#pt-label').textContent = pt.label || `Point at (${pt.x.toFixed(2)}, ${pt.y.toFixed(2)})`;
  $('#pt-coords').textContent = `Coordinates: (${pt.x.toFixed(3)}, ${pt.y.toFixed(3)})`;

  const list = $('#pt-measurements-list');
  if (!pt.measurements || !pt.measurements.length) {
    list.innerHTML = '<div class="empty-state">No measurements. Stand at this location and click Measure Here.</div>';
    return;
  }
  list.innerHTML = pt.measurements.map(m => `
    <div class="st-hist-item">
      <div class="sti-row">
        <div>
          <div class="sti-speeds">
            ${m.rssi_dbm != null ? `RSSI: ${m.rssi_dbm} dBm` : m.signal_percentage != null ? `Signal: ${m.signal_percentage}%` : '—'}
            ${m.download_mbps != null ? ` · ↓ ${m.download_mbps.toFixed(1)} Mbps` : ''}
            ${m.latency_ms != null ? ` · ${m.latency_ms} ms` : ''}
          </div>
          <div class="sti-date">${fmtDate(m.timestamp)}</div>
        </div>
        ${m.frequency_band ? `<span class="badge badge-neutral">${m.frequency_band}</span>` : ''}
      </div>
    </div>
  `).join('');
}

async function createPointAtCoords(nx, ny) {
  try {
    const pt = await api(`/api/floors/${state.activeFloor.id}/points`, {
      method: 'POST',
      body: JSON.stringify({ x: nx, y: ny })
    });
    state.measurementPoints.push({ ...pt, measurements: [] });
    renderFloorCanvas();
    toast('Measurement point placed. Select it and click Measure Here.', 'success');
  } catch (err) {
    toast(err.message, 'error');
  }
}

async function createAPAtCoords(nx, ny) {
  const label = prompt('Access Point Label / Identifier (e.g. AP-Floor1-East):');
  if (label === null) return;
  try {
    const ap = await api(`/api/floors/${state.activeFloor.id}/access-points`, {
      method: 'POST',
      body: JSON.stringify({
        x: nx,
        y: ny,
        label: label.trim() || null,
        ssid: state.network?.ssid || null
      })
    });
    state.accessPoints.push(ap);
    renderFloorCanvas();
    toast(`Access Point "${label || 'AP'}" placed.`, 'success');
  } catch (err) {
    toast(err.message, 'error');
  }
}

// ------------------------------------------------------------
// 14. AREA MODALS & ACTIONS
// ------------------------------------------------------------
function openAddAreaModalWithCoords(nx, ny) {
  state.editingRoom = null;
  state.newAreaCoords = { nx, ny };
  $('#area-modal-title').textContent = 'Add Area / Room';
  $('#am-name').value = '';
  $('#am-block').value = 'Block A';
  $('#am-type').value = 'classroom';
  $('#am-notes').value = '';
  $('#area-modal').style.display = 'flex';
}

function openEditAreaModal(room) {
  state.editingRoom = room;
  $('#area-modal-title').textContent = 'Edit Area Details';
  $('#am-name').value = room.name || '';
  $('#am-block').value = room.block_name || 'Block A';
  $('#am-type').value = room.room_type || 'classroom';
  $('#am-notes').value = room.notes || '';
  $('#area-modal').style.display = 'flex';
}

async function saveAreaModal() {
  const name = $('#am-name').value.trim();
  if (!name) {
    toast('Area name is required.', 'error');
    return;
  }
  const block = $('#am-block').value.trim() || 'Block A';
  const type = $('#am-type').value;
  const notes = $('#am-notes').value.trim() || null;

  try {
    if (state.editingRoom) {
      const updated = await api(`/api/rooms/${state.editingRoom.id}`, {
        method: 'PUT',
        body: JSON.stringify({ name, block_name: block, room_type: type, notes })
      });
      const idx = state.rooms.findIndex(r => r.id === state.editingRoom.id);
      if (idx >= 0) state.rooms[idx] = { ...state.rooms[idx], ...updated };
      if (state.selectedRoom?.id === updated.id) selectRoom(state.rooms[idx]);
      toast('Area updated.', 'success');
    } else {
      let x = 0.1, y = 0.1;
      if (state.newAreaCoords) {
        x = state.newAreaCoords.nx;
        y = state.newAreaCoords.ny;
      } else {
        const count = state.rooms.length;
        x = 0.05 + ((count % 4) * 0.23);
        y = 0.08 + (Math.floor(count / 4) * 0.26);
      }
      const newRoom = await api(`/api/floors/${state.activeFloor.id}/rooms`, {
        method: 'POST',
        body: JSON.stringify({
          name,
          block_name: block,
          room_type: type,
          notes,
          x: Math.min(0.75, x),
          y: Math.min(0.75, y),
          w: 0.20,
          h: 0.18
        })
      });
      state.rooms.push({ ...newRoom, latest_measurement: null });
      showNoPlanOverlay(false);
      selectRoom(state.rooms[state.rooms.length - 1]);
      toast(`Area "${name}" added to ${block}.`, 'success');
    }

    $('#area-modal').style.display = 'none';
    updateBlockFilterOptions();
    renderRoomsList();
    renderFloorCanvas();
  } catch (err) {
    toast('Failed to save area: ' + err.message, 'error');
  }
}

async function deleteSelectedArea() {
  if (!state.selectedRoom) return;
  const room = state.selectedRoom;
  if (!confirm(`Delete area "${room.name}" and its measurements?`)) return;

  try {
    await api(`/api/rooms/${room.id}`, { method: 'DELETE' });
    state.rooms = state.rooms.filter(r => r.id !== room.id);
    state.selectedRoom = null;
    $('#area-detail-drawer').style.display = 'none';

    updateBlockFilterOptions();
    renderRoomsList();
    renderFloorCanvas();
    toast('Area deleted.', 'success');
  } catch (err) {
    toast('Failed to delete area: ' + err.message, 'error');
  }
}

async function saveFloorLayout() {
  if (!state.activeFloor) return;
  const layout = {
    rooms: (state.rooms || []).map(r => ({
      id: r.id, name: r.name, block_name: r.block_name,
      room_type: r.room_type, x: r.x, y: r.y, w: r.w, h: r.h
    })),
    canvasScale: state.canvasScale,
    savedAt: new Date().toISOString()
  };

  try {
    await api(`/api/floors/${state.activeFloor.id}/layout`, {
      method: 'PUT',
      body: JSON.stringify({ layout_data: layout })
    });
    toast('Floor layout adjustments saved persistently!', 'success');
  } catch (err) {
    toast('Failed to save layout: ' + err.message, 'error');
  }
}

// ------------------------------------------------------------
// 15. DOM LISTENERS & INITIALIZATION
// ------------------------------------------------------------
function initBuildingsWorkspace() {
  // Building Modal
  $('#new-building-btn')?.addEventListener('click', () => { $('#new-building-modal').style.display = 'flex'; });
  $('#modal-close-building')?.addEventListener('click', () => { $('#new-building-modal').style.display = 'none'; });
  $('#nb-cancel')?.addEventListener('click', () => { $('#new-building-modal').style.display = 'none'; });
  $('#nb-create')?.addEventListener('click', async () => {
    const name = $('#nb-name').value.trim();
    if (!name) { toast('Building name is required.', 'error'); return; }
    try {
      const b = await api('/api/buildings', {
        method: 'POST',
        body: JSON.stringify({
          name,
          building_type: $('#nb-type').value,
          num_floors: parseInt($('#nb-floors').value) || 1,
          num_blocks: parseInt($('#nb-blocks').value) || 1,
          address: $('#nb-address').value.trim() || null,
          description: $('#nb-desc').value.trim() || null,
        })
      });
      $('#new-building-modal').style.display = 'none';
      $('#nb-name').value = '';
      toast(`Building "${b.name}" created.`, 'success');
      await loadBuildings();
      openBuilding(b.id);
    } catch (err) { toast(err.message, 'error'); }
  });

  // Edit Building
  $('#bd-edit-btn')?.addEventListener('click', () => {
    if (!state.activeBuilding) return;
    const b = state.activeBuilding;
    $('#eb-name').value = b.name || '';
    $('#eb-type').value = b.building_type || 'college';
    $('#eb-floors').value = b.num_floors || b.floors?.length || 1;
    $('#eb-blocks').value = b.num_blocks || 1;
    $('#eb-address').value = b.address || '';
    $('#eb-desc').value = b.description || '';
    $('#edit-building-modal').style.display = 'flex';
  });
  $('#modal-close-edit-bldg')?.addEventListener('click', () => { $('#edit-building-modal').style.display = 'none'; });
  $('#eb-cancel')?.addEventListener('click', () => { $('#edit-building-modal').style.display = 'none'; });
  $('#eb-save')?.addEventListener('click', async () => {
    if (!state.activeBuilding) return;
    const name = $('#eb-name').value.trim();
    if (!name) { toast('Building name is required.', 'error'); return; }
    try {
      const updated = await api(`/api/buildings/${state.activeBuilding.id}`, {
        method: 'PUT',
        body: JSON.stringify({
          name,
          building_type: $('#eb-type').value,
          num_floors: parseInt($('#eb-floors').value) || 1,
          num_blocks: parseInt($('#eb-blocks').value) || 1,
          address: $('#eb-address').value.trim() || null,
          description: $('#eb-desc').value.trim() || null,
        })
      });
      state.activeBuilding = { ...state.activeBuilding, ...updated };
      $('#edit-building-modal').style.display = 'none';
      toast('Building updated.', 'success');
      await openBuilding(state.activeBuilding.id);
      loadBuildings();
    } catch (err) { toast(err.message, 'error'); }
  });

  $('#bd-delete-btn')?.addEventListener('click', () => {
    if (state.activeBuilding) deleteBuilding(state.activeBuilding.id);
  });

  $('#bd-close')?.addEventListener('click', () => {
    state.activeBuilding = null;
    state.activeFloor = null;
    $('#building-detail').style.display = 'none';
  });

  // Add Floor Modals
  const openAddFloor = () => {
    if (!state.activeBuilding) return;
    const nextLevel = state.activeBuilding.floors ? state.activeBuilding.floors.length : 0;
    $('#af-name').value = nextLevel === 0 ? 'Ground Floor' : `Floor ${nextLevel}`;
    $('#af-number').value = nextLevel;
    $('#af-desc').value = '';
    $('#add-floor-modal').style.display = 'flex';
  };
  $('#bd-add-floor-btn')?.addEventListener('click', openAddFloor);
  $('#ft-add-floor-inline')?.addEventListener('click', openAddFloor);
  $('#modal-close-floor')?.addEventListener('click', () => { $('#add-floor-modal').style.display = 'none'; });
  $('#af-cancel')?.addEventListener('click', () => { $('#add-floor-modal').style.display = 'none'; });
  $('#af-create')?.addEventListener('click', async () => {
    if (!state.activeBuilding) return;
    const name = $('#af-name').value.trim();
    if (!name) { toast('Floor name is required.', 'error'); return; }
    try {
      const f = await api(`/api/buildings/${state.activeBuilding.id}/floors`, {
        method: 'POST',
        body: JSON.stringify({
          floor_name: name,
          floor_number: parseInt($('#af-number').value) || 0,
          description: $('#af-desc').value.trim() || null
        })
      });
      $('#add-floor-modal').style.display = 'none';
      toast(`Floor "${name}" created.`, 'success');
      state.activeBuilding = await api(`/api/buildings/${state.activeBuilding.id}`);
      renderFloorTabs();
      await openFloor(f.id);
    } catch (err) { toast(err.message, 'error'); }
  });

  // Edit Floor
  $('#fl-edit-btn')?.addEventListener('click', () => {
    if (!state.activeFloor) return;
    $('#ef-name').value = state.activeFloor.floor_name || '';
    $('#ef-number').value = state.activeFloor.floor_number ?? 0;
    $('#ef-desc').value = state.activeFloor.description || '';
    $('#edit-floor-modal').style.display = 'flex';
  });
  $('#modal-close-edit-fl')?.addEventListener('click', () => { $('#edit-floor-modal').style.display = 'none'; });
  $('#ef-cancel')?.addEventListener('click', () => { $('#edit-floor-modal').style.display = 'none'; });
  $('#ef-save')?.addEventListener('click', async () => {
    if (!state.activeFloor) return;
    const name = $('#ef-name').value.trim();
    if (!name) { toast('Floor name is required.', 'error'); return; }
    try {
      const updated = await api(`/api/floors/${state.activeFloor.id}`, {
        method: 'PUT',
        body: JSON.stringify({
          floor_name: name,
          floor_number: parseInt($('#ef-number').value) || 0,
          description: $('#ef-desc').value.trim() || null
        })
      });
      state.activeFloor = { ...state.activeFloor, ...updated };
      $('#edit-floor-modal').style.display = 'none';
      toast('Floor updated.', 'success');
      state.activeBuilding = await api(`/api/buildings/${state.activeBuilding.id}`);
      renderFloorTabs();
      openFloor(state.activeFloor.id);
    } catch (err) { toast(err.message, 'error'); }
  });

  // Delete Floor
  $('#fl-delete-btn')?.addEventListener('click', async () => {
    if (!state.activeFloor || !confirm(`Delete floor "${state.activeFloor.floor_name}" and all its areas?`)) return;
    try {
      await api(`/api/floors/${state.activeFloor.id}`, { method: 'DELETE' });
      toast('Floor deleted.', 'success');
      state.activeBuilding = await api(`/api/buildings/${state.activeBuilding.id}`);
      renderFloorTabs();
      if (state.activeBuilding.floors?.length) {
        openFloor(state.activeBuilding.floors[0].id);
      } else {
        clearFloorCanvas();
        showNoPlanOverlay(true, 'No floors remaining. Click "+ Add Floor" above.');
      }
    } catch (err) { toast(err.message, 'error'); }
  });

  // Upload plan
  const uploadInput = $('#fl-upload-input');
  if (uploadInput) {
    uploadInput.addEventListener('change', e => {
      if (e.target.files && e.target.files[0]) {
        handleFloorPlanUpload(e.target.files[0]);
      }
      e.target.value = '';
    });
  }
  $('#fl-delete-plan-btn')?.addEventListener('click', removeFloorPlan);
  $('#no-plan-quick-layout')?.addEventListener('click', () => openAddAreaModalWithCoords(0.2, 0.2));

  // Area buttons
  $('#fl-add-area-btn')?.addEventListener('click', () => openAddAreaModalWithCoords(0.2, 0.2));
  $('#btn-add-area-quick')?.addEventListener('click', () => openAddAreaModalWithCoords(0.2, 0.2));
  $('#modal-close-area')?.addEventListener('click', () => { $('#area-modal').style.display = 'none'; });
  $('#am-cancel')?.addEventListener('click', () => { $('#area-modal').style.display = 'none'; });
  $('#am-save')?.addEventListener('click', saveAreaModal);

  // Area drawer
  $('#add-close-btn')?.addEventListener('click', () => {
    state.selectedRoom = null;
    $('#area-detail-drawer').style.display = 'none';
    renderFloorCanvas();
  });
  $('#btn-run-area-test')?.addEventListener('click', runAreaNetworkTest);
  $('#btn-area-ai-diagnose')?.addEventListener('click', runAreaAIDiagnosis);
  $('#btn-edit-area')?.addEventListener('click', () => {
    if (state.selectedRoom) openEditAreaModal(state.selectedRoom);
  });
  $('#btn-delete-area')?.addEventListener('click', deleteSelectedArea);
  $('#modal-close-area-ai')?.addEventListener('click', () => { $('#area-ai-modal').style.display = 'none'; });
  $('#aam-close')?.addEventListener('click', () => { $('#area-ai-modal').style.display = 'none'; });

  // Floor AI Modal Listeners
  $('#fl-analyze-ai-btn')?.addEventListener('click', () => {
    if (state.activeFloor) openFloorAI(state.activeFloor.id);
  });
  $('#modal-close-floor-ai')?.addEventListener('click', () => { $('#floor-ai-modal').style.display = 'none'; });
  $('#fam-close-btn')?.addEventListener('click', () => { $('#floor-ai-modal').style.display = 'none'; });
  $('#fam-regenerate-btn')?.addEventListener('click', () => {
    if (state.currentAIFloorId) loadFloorAIAssessment(state.currentAIFloorId, true);
  });
  $('#fam-copy-btn')?.addEventListener('click', () => {
    if (state.lastFloorAssessment?.analysis_text) {
      navigator.clipboard.writeText(state.lastFloorAssessment.analysis_text);
      toast('Floor AI report copied to clipboard!', 'success');
    }
  });

  // Building AI Modal Listeners
  $('#modal-close-building-ai')?.addEventListener('click', () => { $('#building-ai-modal').style.display = 'none'; });
  $('#bam-close-btn')?.addEventListener('click', () => { $('#building-ai-modal').style.display = 'none'; });
  $('#bam-regenerate-btn')?.addEventListener('click', () => {
    if (state.currentAIBuildingId) loadBuildingAIAssessment(state.currentAIBuildingId, true);
  });
  $('#bam-copy-btn')?.addEventListener('click', () => {
    if (state.lastBuildingAssessment?.analysis_text) {
      navigator.clipboard.writeText(state.lastBuildingAssessment.analysis_text);
      toast('Building AI report copied to clipboard!', 'success');
    }
  });

  // Measurement points
  $('#pt-measure-btn')?.addEventListener('click', async () => {
    if (!state.selectedPoint) return;
    try {
      const result = await api(`/api/points/${state.selectedPoint.id}/measure`, { method: 'POST' });
      const idx = state.measurementPoints.findIndex(p => p.id === state.selectedPoint.id);
      if (idx >= 0) {
        if (!state.measurementPoints[idx].measurements) state.measurementPoints[idx].measurements = [];
        state.measurementPoints[idx].measurements.unshift(result.measurement);
        state.selectedPoint = state.measurementPoints[idx];
      }
      renderFloorCanvas();
      showGenericPointDetail(state.selectedPoint);
      toast('Measurement saved!', 'success');
    } catch (err) { toast(err.message, 'error'); }
  });
  $('#pt-delete-btn')?.addEventListener('click', async () => {
    if (!state.selectedPoint || !confirm('Delete this measurement point?')) return;
    try {
      await api(`/api/points/${state.selectedPoint.id}`, { method: 'DELETE' });
      state.measurementPoints = state.measurementPoints.filter(p => p.id !== state.selectedPoint.id);
      state.selectedPoint = null;
      $('#pt-detail').style.display = 'none';
      renderFloorCanvas();
      toast('Point deleted.', 'success');
    } catch (err) { toast(err.message, 'error'); }
  });

  // Filter & Layout saving
  $('#block-filter-select')?.addEventListener('change', () => renderRoomsList());
  $('#fe-save-layout')?.addEventListener('click', saveFloorLayout);

  // Heatmap toggles
  $('#fe-toggle-heatmap')?.addEventListener('click', async () => {
    if (!state.activeFloor) return;
    state.heatmapVisible = !state.heatmapVisible;
    const btn = $('#fe-toggle-heatmap');
    if (btn) btn.textContent = state.heatmapVisible ? 'Hide Heatmap' : '🔥 Show Heatmap';
    if (state.heatmapVisible) await loadHeatmapData();
    renderFloorCanvas();
  });

  $('#heatmap-metric')?.addEventListener('change', async () => {
    if (state.activeFloor) {
      if (state.heatmapVisible) await loadHeatmapData();
      renderFloorCanvas();
      renderRoomsList();
    }
  });

  // Building Heatmap Metric Change & Refresh
  $('#bldg-heatmap-metric')?.addEventListener('change', () => {
    if (state.activeBuildingTab === 'bldg-heatmap') renderCompleteBuildingHeatmap();
  });
  $('#btn-refresh-bldg-heatmap')?.addEventListener('click', () => {
    renderCompleteBuildingHeatmap();
  });

  setupCanvasInteractions();
}

window.openBuilding = openBuilding;
window.deleteBuilding = async (id) => {
  if (!confirm('Delete this building and all its floors, areas, and measurements?')) return;
  try {
    await api(`/api/buildings/${id}`, { method: 'DELETE' });
    state.buildings = state.buildings.filter(b => b.id !== id);
    renderBuildingsList();
    if (state.activeBuilding?.id === id) {
      state.activeBuilding = null;
      state.activeFloor = null;
      $('#building-detail').style.display = 'none';
    }
    toast('Building deleted.', 'success');
  } catch (err) {
    toast(err.message, 'error');
  }
};

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initBuildingsWorkspace);
} else {
  initBuildingsWorkspace();
}


// ============================================================
// AI ANALYST
// ============================================================
function updateAIContext() {
  const n = state.network;
  const spd = state.latestSpeed;
  $('#ctx-ssid').textContent = n.ssid || '—';
  const sig = n.rssi_dbm != null ? `${n.rssi_dbm} dBm` : (n.signal_percentage != null ? `${n.signal_percentage}%` : '—');
  $('#ctx-signal').textContent = sig;
  $('#ctx-dl').textContent = spd?.download_mbps != null ? `${spd.download_mbps.toFixed(1)} Mbps` : 'Not tested';
  $('#ctx-lat').textContent = n.latency_ms != null ? `${n.latency_ms} ms` : '—';
}

async function loadAISuggestions() {
  try {
    const suggestions = await api('/api/ai/suggestions');
    const row = $('#ai-suggestions-row');
    row.innerHTML = suggestions.slice(0, 5).map(s =>
      `<button class="ai-suggestion-btn">${escHtml(s)}</button>`
    ).join('');
    $$('.ai-suggestion-btn', row).forEach(btn => {
      btn.addEventListener('click', () => {
        $('#ai-input').value = btn.textContent;
        sendAIQuestion();
      });
    });
  } catch (err) {}
}

async function sendAIQuestion() {
  const q = $('#ai-input').value.trim();
  if (!q) return;
  $('#ai-input').value = '';

  // Add user message
  addAIMessage(q, 'user');
  const typingEl = addAITyping();

  try {
    const result = await api('/api/ai/analyze', { method: 'POST', body: JSON.stringify({ question: q }) });
    typingEl.remove();
    addAIMessage(result.answer, 'bot', result.model_used, result.is_fallback);
  } catch (err) {
    typingEl.remove();
    addAIMessage('Failed to get analysis: ' + err.message, 'bot', 'error');
  }
}

function addAIMessage(text, role, model = '', isFallback = false) {
  const container = $('#ai-messages');
  const row = document.createElement('div');
  row.className = `ai-msg-row ${role}`;

  const avatar = document.createElement('div');
  avatar.className = 'ai-avatar';
  avatar.textContent = role === 'user' ? '👤' : '🤖';

  const bubble = document.createElement('div');
  bubble.className = `ai-bubble ai-bubble-${role}`;
  bubble.innerHTML = markdownToHtml(text);

  if (model && role === 'bot') {
    const meta = document.createElement('div');
    meta.style.cssText = 'color:var(--muted-2);font-size:9px;margin-top:8px;';
    meta.textContent = `${isFallback ? '📋 Rule-based' : '🤖 AI'}: ${model}`;
    bubble.appendChild(meta);
  }

  row.appendChild(avatar);
  row.appendChild(bubble);
  container.appendChild(row);
  container.scrollTop = container.scrollHeight;
  return row;
}

function addAITyping() {
  const container = $('#ai-messages');
  const row = document.createElement('div');
  row.className = 'ai-msg-row bot';
  row.innerHTML = `
    <div class="ai-avatar">🤖</div>
    <div class="ai-bubble ai-typing">
      Analyzing your network
      <div class="ai-typing-dots"><span>·</span><span>·</span><span>·</span></div>
    </div>
  `;
  container.appendChild(row);
  container.scrollTop = container.scrollHeight;
  return row;
}

$('#ai-send').addEventListener('click', sendAIQuestion);
$('#ai-input').addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendAIQuestion(); }
});

$('#ai-load-history').addEventListener('click', async () => {
  try {
    const history = await api('/api/ai/history');
    const list = $('#ai-history-list');
    if (!history.length) { list.innerHTML = '<div class="empty-state">No previous analyses.</div>'; return; }
    list.innerHTML = history.slice(0, 20).map(h => `
      <div class="ai-hist-item" title="${escHtml(h.question)}">
        <div class="ai-hist-q">${escHtml(h.question)}</div>
        <div class="ai-hist-t">${fmtTime(h.timestamp)} · ${h.model_used}</div>
      </div>
    `).join('');
    $$('.ai-hist-item', list).forEach((item, i) => {
      item.addEventListener('click', () => {
        $('#ai-input').value = history[i].question;
      });
    });
  } catch (err) {}
});

// ============================================================
// DIAGNOSTICS
// ============================================================
$$('.diag-card').forEach(card => {
  const tool = card.dataset.tool;
  const runBtn = $('.diag-run', card);
  if (!runBtn) return;

  runBtn.addEventListener('click', async () => {
    const host = $('.diag-host', card)?.value.trim() || '';
    const port = $('.diag-port', card)?.value;
    const count = $('.diag-count', card)?.value;
    const duration = $('.diag-duration', card)?.value;
    const resultEl = $(`.diag-result`, card) || $(`#diag-${tool}-result`);

    if (!resultEl) return;
    resultEl.className = 'diag-result running';
    resultEl.textContent = 'Running…';
    runBtn.disabled = true;

    try {
      let result;
      if (tool === 'internet') {
        // Run connectivity checks
        const [gw, cf] = await Promise.allSettled([
          api('/api/diagnostics/ping', { method: 'POST', body: JSON.stringify({ host: state.network?.gateway || '8.8.8.8', count: 3 }) }),
          api('/api/diagnostics/ping', { method: 'POST', body: JSON.stringify({ host: '1.1.1.1', count: 3 }) }),
        ]);
        const gwRes = gw.status === 'fulfilled' ? gw.value : { status: 'error', error: gw.reason.message };
        const cfRes = cf.status === 'fulfilled' ? cf.value : { status: 'error', error: cf.reason.message };
        const lines = [
          `Local network (gateway): ${gwRes.status === 'success' ? `✓ Reachable · ${gwRes.avg_ms} ms avg` : `✗ ${gwRes.status}`}`,
          `External internet (Cloudflare 1.1.1.1): ${cfRes.status === 'success' ? `✓ Reachable · ${cfRes.avg_ms} ms avg` : `✗ Unreachable`}`,
          '',
          'Note: Gateway ping tests local network. Cloudflare ping tests external internet.',
          'A gateway failure means local network or Wi-Fi is down.',
          'A gateway success but Cloudflare failure means ISP or routing issue.',
        ];
        resultEl.textContent = lines.join('\n');
        resultEl.className = `diag-result ${cfRes.status}`;
        runBtn.disabled = false;
        return;
      }

      const body = { host };
      if (port) body.port = parseInt(port);
      if (count) body.count = parseInt(count);
      if (duration) body.duration = parseInt(duration);

      result = await api(`/api/diagnostics/${tool}`, { method: 'POST', body: JSON.stringify(body) });
      resultEl.className = `diag-result ${result.status}`;

      if (tool === 'ping') {
        resultEl.textContent = [
          `Target: ${result.target}`,
          `Packets: ${result.packets_sent} sent, ${result.packets_received} received`,
          `Packet loss: ${result.packet_loss_pct}%`,
          `Min: ${result.min_ms != null ? result.min_ms + ' ms' : '—'}  Avg: ${result.avg_ms != null ? result.avg_ms + ' ms' : '—'}  Max: ${result.max_ms != null ? result.max_ms + ' ms' : '—'}`,
          result.jitter_ms != null ? `Jitter: ${result.jitter_ms} ms` : '',
        ].filter(Boolean).join('\n');
      } else if (tool === 'dns') {
        resultEl.textContent = result.status === 'success' ?
          `Resolved ${result.target} in ${result.response_ms} ms\nIPv4: ${result.ipv4.join(', ') || '—'}\nIPv6: ${result.ipv6.join(', ') || '—'}` :
          `Failed: ${result.error}`;
      } else if (tool === 'traceroute') {
        const lines = [`Traceroute to ${result.target} — ${result.hop_count} hops\n`];
        result.hops.forEach(h => {
          lines.push(`${String(h.hop).padStart(3)}  ${h.timeout ? '* * *' : (h.ip || '?').padEnd(18) + ' ' + (h.avg_ms != null ? h.avg_ms + ' ms' : '—')}`);
        });
        resultEl.textContent = lines.join('\n');
      } else if (tool === 'tcp') {
        resultEl.textContent = result.status === 'success' ?
          `✓ Connected to ${result.target}:${result.port} in ${result.response_ms} ms\n${result.note}` :
          `✗ Failed: ${result.error}\n${result.note}`;
      } else if (tool === 'stability') {
        resultEl.textContent = [
          `Stability test to ${result.target} — ${result.count} samples`,
          `Avg latency: ${result.avg_latency_ms != null ? result.avg_latency_ms + ' ms' : '—'}`,
          `Min: ${result.min_latency_ms != null ? result.min_latency_ms + ' ms' : '—'}  Max: ${result.max_latency_ms != null ? result.max_latency_ms + ' ms' : '—'}`,
          `Jitter: ${result.jitter_ms != null ? result.jitter_ms + ' ms' : '—'}`,
          `Packet loss: ${result.packet_loss_pct != null ? result.packet_loss_pct + '%' : '—'}`,
        ].join('\n');

        // Draw stability chart
        if (result.samples?.length) {
          $('#stability-chart-wrap').style.display = 'block';
          if (state.charts.stability) state.charts.stability.destroy();
          const labels = result.samples.map((_, i) => `${i + 1}`);
          const data = result.samples.map(s => s.latency_ms);
          state.charts.stability = new Chart($('#stability-chart'), {
            type: 'line',
            data: { labels, datasets: [{ data, borderColor: '#2563eb', backgroundColor: 'rgba(37,99,235,.06)', fill: true, tension: .2, pointRadius: 1 }] },
            options: {
              maintainAspectRatio: false, animation: false,
              plugins: { legend: { display: false } },
              scales: {
                x: { grid: { display: false }, ticks: { color: '#94a3b8', font: { size: 9 } } },
                y: { beginAtZero: true, ticks: { color: '#94a3b8', font: { size: 9 }, callback: v => v + ' ms' } }
              }
            }
          });
        }
      }

      await loadDiagnosticHistory();
    } catch (err) {
      resultEl.className = 'diag-result error';
      resultEl.textContent = 'Error: ' + err.message;
    }
    runBtn.disabled = false;
  });
});

async function loadDiagnosticHistory() {
  try {
    const rows = await api('/api/diagnostics/history');
    const tbody = $('#diag-history-body');
    const empty = $('#diag-history-empty');
    if (!rows.length) {
      tbody.innerHTML = '';
      empty.style.display = 'block';
      return;
    }
    empty.style.display = 'none';
    tbody.innerHTML = rows.slice(0, 30).map(r => `
      <tr>
        <td><span class="badge badge-neutral">${r.diagnostic_type}</span></td>
        <td class="mono">${escHtml(r.target)}</td>
        <td><span class="badge ${r.result.status === 'success' ? 'badge-success' : 'badge-danger'}">${r.result.status || '—'}</span></td>
        <td>${fmtTime(r.timestamp)}</td>
      </tr>
    `).join('');
  } catch (err) {}
}

$('#clear-diag-history').addEventListener('click', async () => {
  try {
    await api('/api/diagnostics/history', { method: 'DELETE' });
    await loadDiagnosticHistory();
    toast('Diagnostic history cleared.', 'success');
  } catch (err) { toast(err.message, 'error'); }
});

// ============================================================
// OPTIMIZATION
// ============================================================
async function loadOptimization() {
  try {
    const data = await api('/api/optimization/recommendations');
    renderOptimization(data);
    $('#oq-speed').textContent = data.based_on.speed_test ? '✓ Available' : '— Not tested';
    $('#oq-wifi').textContent = data.based_on.wifi_data ? '✓ Detected' : '— Not detected';
    const bCount = state.buildings.length || 0;
    $('#oq-building').textContent = bCount ? `✓ ${bCount} building(s)` : '— No buildings';
  } catch (err) {
    $('#opt-recommendations').innerHTML = '<div class="empty-state">Failed to load recommendations.</div>';
  }
}

function renderOptimization(data) {
  const container = $('#opt-recommendations');
  container.innerHTML = data.recommendations.map(r => `
    <div class="opt-rec-card">
      <div class="opt-rec-header">
        <div>
          <div class="opt-rec-title">${escHtml(r.title)}</div>
          <div class="opt-rec-cat">${escHtml(r.category)}</div>
        </div>
        <span class="opt-priority ${r.priority}">${r.priority}</span>
      </div>
      <div class="opt-rec-detail">${escHtml(r.detail)}</div>
      <div class="opt-rec-action">→ ${escHtml(r.action)}</div>
      <div class="opt-rec-basis">Based on: ${escHtml(r.basis)}</div>
    </div>
  `).join('');
}

$('#opt-refresh').addEventListener('click', loadOptimization);

// ============================================================
// HISTORY
// ============================================================
async function loadHistory() {
  const from = $('#hist-from').value;
  const to = $('#hist-to').value;
  try {
    const params = new URLSearchParams();
    if (from) params.set('since', from + 'T00:00:00Z');
    if (to) params.set('until', to + 'T23:59:59Z');
    const data = await api(`/api/history/all?${params}`);

    // Speed tests
    const speedBody = $('#hist-speed-body');
    const speedEmpty = $('#hist-speed-empty-tbl');
    if (!data.speed_tests.length) {
      speedBody.innerHTML = '';
      speedEmpty.style.display = 'block';
      $('#hist-speed-empty').style.display = 'flex';
    } else {
      speedEmpty.style.display = 'none';
      speedBody.innerHTML = data.speed_tests.map(r => `
        <tr>
          <td>${fmtTime(r.timestamp)}</td>
          <td class="mono">${r.download_mbps != null ? r.download_mbps.toFixed(1) + ' Mbps' : '—'}</td>
          <td class="mono">${r.upload_mbps != null ? r.upload_mbps.toFixed(1) + ' Mbps' : '—'}</td>
          <td class="mono">${r.idle_latency_ms != null ? r.idle_latency_ms.toFixed(1) + ' ms' : '—'}</td>
          <td class="mono">${r.jitter_ms != null ? r.jitter_ms.toFixed(1) + ' ms' : '—'}</td>
          <td>${r.health_score != null ? r.health_score.toFixed(1) + ' (' + (r.health_grade || '—') + ')' : '—'}</td>
          <td>${escHtml(r.ssid || '—')}</td>
        </tr>
      `).join('');

      // History chart
      $('#hist-speed-empty').style.display = 'none';
      if (state.charts.histSpeed) state.charts.histSpeed.destroy();
      const labels = data.speed_tests.map(r => fmtTime(r.timestamp)).reverse();
      const dlData = data.speed_tests.map(r => r.download_mbps).reverse();
      const ulData = data.speed_tests.map(r => r.upload_mbps).reverse();
      state.charts.histSpeed = new Chart($('#history-speed-chart'), {
        type: 'line',
        data: {
          labels,
          datasets: [
            { label: 'Download (Mbps)', data: dlData, borderColor: '#2563eb', tension: .3, pointRadius: 3, fill: false },
            { label: 'Upload (Mbps)', data: ulData, borderColor: '#0ea5e9', tension: .3, pointRadius: 3, fill: false },
          ]
        },
        options: {
          maintainAspectRatio: false, animation: false,
          plugins: { legend: { display: true, labels: { font: { size: 10 } } } },
          scales: {
            x: { grid: { display: false }, ticks: { color: '#94a3b8', font: { size: 10 }, maxTicksLimit: 8 } },
            y: { beginAtZero: true, ticks: { color: '#94a3b8', font: { size: 10 }, callback: v => v + ' Mbps' } }
          }
        }
      });
    }

    // Diagnostic history
    const diagBody = $('#hist-diag-body');
    const diagEmpty = $('#hist-diag-empty');
    if (!data.diagnostics.length) {
      diagBody.innerHTML = '';
      diagEmpty.style.display = 'block';
    } else {
      diagEmpty.style.display = 'none';
      diagBody.innerHTML = data.diagnostics.slice(0, 50).map(r => `
        <tr>
          <td><span class="badge badge-neutral">${r.diagnostic_type}</span></td>
          <td class="mono">${escHtml(r.target)}</td>
          <td><span class="badge ${r.result.status === 'success' ? 'badge-success' : 'badge-danger'}">${r.result.status || '—'}</span></td>
          <td>${fmtTime(r.timestamp)}</td>
        </tr>
      `).join('');
    }
  } catch (err) { toast('Failed to load history: ' + err.message, 'error'); }
}

$('#hist-filter').addEventListener('click', loadHistory);

// ============================================================
// REPORTS
// ============================================================
async function generateReport() {
  const btn = $('#gen-report-btn');
  btn.textContent = 'Generating…';
  btn.disabled = true;
  try {
    const data = await api('/api/reports/network-summary');
    renderReport(data);
    btn.textContent = 'Regenerate Report';
    $('#print-report-btn').style.display = 'block';
  } catch (err) {
    toast('Report generation failed: ' + err.message, 'error');
    btn.textContent = 'Generate Report';
  }
  btn.disabled = false;
}

function renderReport(data) {
  const wifi = data.wifi;
  const health = data.health;
  const speeds = data.speed_tests;
  const diags = data.diagnostic_history;
  const aiHist = data.ai_analysis;
  const buildings = data.buildings;

  const sections = [];

  sections.push(`
    <div class="report-header">
      <div class="report-logo">NS</div>
      <div class="report-title">
        <h1>NetScope AI — Network Assessment Report</h1>
        <p>Generated: ${fmtDate(data.generated_at)}</p>
      </div>
    </div>
  `);

  sections.push(`<h2>Wi-Fi Connection</h2>`);
  sections.push(`<table>
    <tr><th>SSID</th><td>${escHtml(wifi.ssid || '—')}</td></tr>
    <tr><th>BSSID</th><td>${escHtml(wifi.bssid || 'Not available')}</td></tr>
    <tr><th>Frequency band</th><td>${escHtml(wifi.frequency_band || 'Not detected')}</td></tr>
    <tr><th>Channel</th><td>${wifi.channel || '—'}</td></tr>
    <tr><th>RSSI</th><td>${wifi.rssi_dbm != null ? wifi.rssi_dbm + ' dBm' : 'Not available from adapter'}</td></tr>
    <tr><th>Signal %</th><td>${wifi.signal_percentage != null ? wifi.signal_percentage + '%' : '—'}</td></tr>
    <tr><th>Wi-Fi link speed</th><td>${wifi.link_speed_mbps ? wifi.link_speed_mbps + ' Mbps (PHY rate, not internet throughput)' : 'Not available'}</td></tr>
    <tr><th>Local IPv4</th><td>${escHtml(wifi.ipv4 || '—')}</td></tr>
    <tr><th>Gateway</th><td>${escHtml(wifi.gateway || '—')}</td></tr>
    <tr><th>DNS servers</th><td>${(wifi.dns_servers || []).join(', ') || '—'}</td></tr>
    <tr><th>Internet status</th><td>${wifi.internet_status || '—'}</td></tr>
    <tr><th>Connection status</th><td>${wifi.connection_status || '—'}</td></tr>
  </table>`);

  if (health.score != null) {
    sections.push(`<h2>Network Health Score</h2>`);
    sections.push(`<p><strong>Score: ${health.score}/100 (${health.grade} — ${health.grade_label})</strong></p>`);
    if (health.factors) {
      sections.push(`<table>
        <tr><th>Factor</th><th>Score</th><th>Weight</th><th>Value</th></tr>
        ${health.factors.map(f => `<tr><td>${f.label}</td><td>${f.score != null ? f.score.toFixed(1) : 'N/A'}</td><td>${Math.round(f.weight * 100)}%</td><td>${f.value != null ? f.value + ' ' + (f.unit || '') : '—'}</td></tr>`).join('')}
      </table>`);
    }
  }

  if (speeds.length) {
    sections.push(`<h2>Speed Test Results</h2>`);
    sections.push(`<table>
      <tr><th>Date</th><th>Download</th><th>Upload</th><th>Latency</th><th>Jitter</th><th>Score</th><th>SSID</th></tr>
      ${speeds.map(s => `<tr>
        <td>${fmtTime(s.timestamp)}</td>
        <td>${s.download_mbps != null ? s.download_mbps.toFixed(1) + ' Mbps' : '—'}</td>
        <td>${s.upload_mbps != null ? s.upload_mbps.toFixed(1) + ' Mbps' : '—'}</td>
        <td>${s.idle_latency_ms != null ? s.idle_latency_ms.toFixed(1) + ' ms' : '—'}</td>
        <td>${s.jitter_ms != null ? s.jitter_ms.toFixed(1) + ' ms' : '—'}</td>
        <td>${s.health_score != null ? s.health_score.toFixed(1) + ' (' + s.health_grade + ')' : '—'}</td>
        <td>${escHtml(s.ssid || '—')}</td>
      </tr>`).join('')}
    </table>`);
  }

  if (buildings.length) {
    sections.push(`<h2>Buildings</h2>`);
    sections.push(`<table>
      <tr><th>Name</th><th>Type</th><th>Address</th></tr>
      ${buildings.map(b => `<tr><td>${escHtml(b.name)}</td><td>${escHtml(b.building_type || '—')}</td><td>${escHtml(b.address || '—')}</td></tr>`).join('')}
    </table>`);
  }

  if (diags.length) {
    sections.push(`<h2>Recent Diagnostics</h2>`);
    sections.push(`<table>
      <tr><th>Type</th><th>Target</th><th>Status</th><th>Time</th></tr>
      ${diags.slice(0, 20).map(d => `<tr>
        <td>${d.diagnostic_type}</td>
        <td>${escHtml(d.target)}</td>
        <td>${d.result.status || '—'}</td>
        <td>${fmtTime(d.timestamp)}</td>
      </tr>`).join('')}
    </table>`);
  }

  if (aiHist.length) {
    sections.push(`<h2>AI Analysis Summary</h2>`);
    aiHist.forEach(a => {
      sections.push(`<h3>${escHtml(a.question)}</h3>`);
      sections.push(`<div>${markdownToHtml(a.answer)}</div>`);
    });
  }

  const container = $('#report-content');
  container.innerHTML = `<div id="report-generated">${sections.join('\n')}</div>`;
  $('#report-empty').style.display = 'none';
}

// ============================================================
// PROFESSIONAL REPORTING, DOWNLOADING & EXPORT INFRASTRUCTURE
// ============================================================

function triggerBrowserDownload(url, filename) {
  const a = document.createElement('a');
  a.href = url;
  if (filename) a.download = filename;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => {
    if (a.parentElement) document.body.removeChild(a);
  }, 200);
}

// ------------------------------------------------------------
// 1. Quick Heatmap Export Modal
// ------------------------------------------------------------

function openQuickHeatmapModal() {
  if (!state.activeFloorId) {
    toast('Please select a floor first to export its heatmap.', 'warning');
    return;
  }
  const curMetric = $('#heatmap-metric')?.value || 'health';
  if ($('#qhm-metric')) $('#qhm-metric').value = curMetric;

  // Reset format to PNG default
  $$('#qhm-format-chips .format-chip').forEach(c => c.classList.remove('selected'));
  const defaultPng = $('#qhm-format-chips .format-chip:first-child');
  if (defaultPng) {
    defaultPng.classList.add('selected');
    const inp = defaultPng.querySelector('input');
    if (inp) inp.checked = true;
  }

  $('#quick-heatmap-modal').style.display = 'flex';
}

function closeQuickHeatmapModal() {
  $('#quick-heatmap-modal').style.display = 'none';
}

// Format chips toggle
$$('#qhm-format-chips .format-chip').forEach(chip => {
  chip.addEventListener('click', () => {
    $$('#qhm-format-chips .format-chip').forEach(c => c.classList.remove('selected'));
    chip.classList.add('selected');
    const input = chip.querySelector('input');
    if (input) input.checked = true;
  });
});

$('#fe-download-heatmap-btn')?.addEventListener('click', openQuickHeatmapModal);
$('#modal-close-quick-heatmap')?.addEventListener('click', closeQuickHeatmapModal);
$('#qhm-cancel-btn')?.addEventListener('click', closeQuickHeatmapModal);

$('#qhm-download-btn')?.addEventListener('click', () => {
  const floorId = state.activeFloorId;
  if (!floorId) {
    toast('No floor currently selected.', 'warning');
    return;
  }
  const metric = $('#qhm-metric')?.value || 'rssi';
  const selectedChip = $('#qhm-format-chips .format-chip.selected input');
  const fmt = selectedChip ? selectedChip.value : 'png';

  const downloadUrl = `/api/floors/${floorId}/export-heatmap?format=${fmt}&metric=${metric}`;
  toast(`Generating and downloading high-resolution ${fmt.toUpperCase()} heatmap...`, 'info');
  triggerBrowserDownload(downloadUrl);
  closeQuickHeatmapModal();
});

// Building-level heatmap downloads
$('#btn-bldg-download-pdf')?.addEventListener('click', () => {
  const bldgId = state.activeBuildingId;
  if (!bldgId) {
    toast('Please open a building first.', 'warning');
    return;
  }
  const metric = $('#bldg-heatmap-metric')?.value || 'rssi';
  const url = `/api/buildings/${bldgId}/export-heatmaps-pdf?metric=${metric}`;
  toast('Generating multi-page building heatmap PDF with all floors...', 'info');
  triggerBrowserDownload(url);
});

$('#btn-bldg-download-zip')?.addEventListener('click', () => {
  const bldgId = state.activeBuildingId;
  if (!bldgId) {
    toast('Please open a building first.', 'warning');
    return;
  }
  const metric = $('#bldg-heatmap-metric')?.value || 'rssi';
  const url = `/api/buildings/${bldgId}/export-heatmaps-zip?metric=${metric}`;
  toast('Packaging all floor heatmaps into high-resolution ZIP archive...', 'info');
  triggerBrowserDownload(url);
});

// Area Report download
$('#btn-export-area-report')?.addEventListener('click', () => {
  const roomId = state.activeRoomId;
  if (!roomId) {
    toast('Please select an area first.', 'warning');
    return;
  }
  const url = `/api/rooms/${roomId}/export-report`;
  toast('Generating certified Area Assessment Report (PDF)...', 'info');
  triggerBrowserDownload(url);
});

// ------------------------------------------------------------
// 2. Universal Report Configuration Modal
// ------------------------------------------------------------

async function openReportConfigModal(opts = {}) {
  // Ensure buildings list is loaded
  if (!state.buildings.length) {
    try {
      const data = await api('/api/buildings');
      state.buildings = data.buildings || [];
    } catch (err) {}
  }

  const bldgSelect = $('#rcm-building');
  if (bldgSelect) {
    bldgSelect.innerHTML = state.buildings.map(b => `
      <option value="${b.id}" ${b.id === (opts.buildingId || state.activeBuildingId) ? 'selected' : ''}>${escHtml(b.name)}</option>
    `).join('') || '<option value="">No buildings created yet</option>';
  }

  const scopeSelect = $('#rcm-scope');
  if (scopeSelect) {
    scopeSelect.value = opts.scope || 'building';
  }

  const targetBldgId = bldgSelect?.value || opts.buildingId || state.activeBuildingId;
  await handleReportScopeChange(opts.floorId, opts.roomId);

  $('#report-config-modal').style.display = 'flex';
}

function closeReportConfigModal() {
  $('#report-config-modal').style.display = 'none';
  const statusBox = $('#rcm-status-box');
  if (statusBox) statusBox.style.display = 'none';
}

async function handleReportScopeChange(targetFloorId = null, targetRoomId = null) {
  const scope = $('#rcm-scope')?.value || 'building';
  const bldgId = $('#rcm-building')?.value;
  const floorField = $('#rcm-floor-field');
  const roomField = $('#rcm-room-field');

  if (scope === 'building') {
    if (floorField) floorField.style.display = 'none';
    if (roomField) roomField.style.display = 'none';
  } else if (scope === 'floor') {
    if (floorField) floorField.style.display = 'block';
    if (roomField) roomField.style.display = 'none';
    if (bldgId) await populateReportFloors(bldgId, targetFloorId);
  } else if (scope === 'area') {
    if (floorField) floorField.style.display = 'block';
    if (roomField) roomField.style.display = 'block';
    if (bldgId) {
      await populateReportFloors(bldgId, targetFloorId);
      const floorId = $('#rcm-floor')?.value;
      if (floorId) await populateReportRooms(floorId, targetRoomId);
    }
  }
}

async function populateReportFloors(buildingId, selectedFloorId = null) {
  const floorSelect = $('#rcm-floor');
  if (!floorSelect) return;
  try {
    const data = await api(`/api/buildings/${buildingId}`);
    const floors = data.floors || [];
    floorSelect.innerHTML = floors.map(f => `
      <option value="${f.id}" ${f.id == (selectedFloorId || state.activeFloorId) ? 'selected' : ''}>${escHtml(f.floor_name)} (Level ${f.floor_number})</option>
    `).join('') || '<option value="">No floors on this building</option>';

    if ($('#rcm-scope')?.value === 'area') {
      const activeFid = floorSelect.value;
      if (activeFid) await populateReportRooms(activeFid);
    }
  } catch (err) {
    floorSelect.innerHTML = '<option value="">Failed to load floors</option>';
  }
}

async function populateReportRooms(floorId, selectedRoomId = null) {
  const roomSelect = $('#rcm-room');
  if (!roomSelect) return;
  try {
    const data = await api(`/api/floors/${floorId}`);
    const rooms = data.rooms || [];
    roomSelect.innerHTML = rooms.map(r => `
      <option value="${r.id}" ${r.id == (selectedRoomId || state.activeRoomId) ? 'selected' : ''}>${escHtml(r.name)} (${escHtml(r.block_name || 'Block A')})</option>
    `).join('') || '<option value="">No areas added to this floor</option>';
  } catch (err) {
    roomSelect.innerHTML = '<option value="">Failed to load areas</option>';
  }
}

$('#rcm-scope')?.addEventListener('change', () => handleReportScopeChange());
$('#rcm-building')?.addEventListener('change', () => handleReportScopeChange());
$('#rcm-floor')?.addEventListener('change', () => {
  if ($('#rcm-scope')?.value === 'area') {
    populateReportRooms($('#rcm-floor').value);
  }
});

$('#modal-close-report-config')?.addEventListener('click', closeReportConfigModal);
$('#rcm-cancel-btn')?.addEventListener('click', closeReportConfigModal);

$('#rcm-generate-btn')?.addEventListener('click', async () => {
  const btn = $('#rcm-generate-btn');
  const spinner = $('#rcm-spinner');
  const bldgId = $('#rcm-building')?.value;
  if (!bldgId) {
    toast('Please select a building.', 'warning');
    return;
  }

  const scope = $('#rcm-scope')?.value || 'building';
  const format = $('#rcm-format')?.value || 'pdf';
  const metric = $('#rcm-metric')?.value || 'rssi';
  const floorId = $('#rcm-floor')?.value || null;
  const roomId = $('#rcm-room')?.value || null;
  const incAi = $('#rcm-inc-ai')?.checked ?? true;

  btn.disabled = true;
  if (spinner) spinner.style.display = 'inline';

  try {
    const payload = {
      building_id: parseInt(bldgId),
      scope,
      format,
      metric,
      floor_id: floorId ? parseInt(floorId) : null,
      room_id: roomId ? parseInt(roomId) : null,
      include_ai: incAi
    };

    const res = await api('/api/reports/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });

    if (res.success && res.report) {
      toast(`Report "${res.report.title}" generated successfully!`, 'success');
      triggerBrowserDownload(res.report.download_url, res.report.file_name);
      closeReportConfigModal();
      loadReportsHistory();
    } else {
      toast('Failed to generate report.', 'error');
    }
  } catch (err) {
    toast('Error generating report: ' + err.message, 'error');
  } finally {
    btn.disabled = false;
    if (spinner) spinner.style.display = 'none';
  }
});

// Triggering report modal from multiple launch points
$('#bd-gen-report-btn')?.addEventListener('click', () => openReportConfigModal({ buildingId: state.activeBuildingId }));
$('#btn-ov-gen-report')?.addEventListener('click', () => openReportConfigModal({ buildingId: state.activeBuildingId }));
$('#gen-report-btn')?.addEventListener('click', () => openReportConfigModal());

// Quick exports on Reports Page
$('#quick-export-bldg-pdf')?.addEventListener('click', () => {
  const bldgId = state.activeBuildingId || (state.buildings[0] ? state.buildings[0].id : null);
  if (!bldgId) {
    openReportConfigModal({ scope: 'building', format: 'pdf' });
    return;
  }
  toast('Generating Complete Building PDF Report...', 'info');
  triggerBrowserDownload(`/api/buildings/${bldgId}/export-report?format=pdf`);
});

$('#quick-export-bldg-xlsx')?.addEventListener('click', () => {
  const bldgId = state.activeBuildingId || (state.buildings[0] ? state.buildings[0].id : null);
  if (!bldgId) {
    openReportConfigModal({ scope: 'building', format: 'xlsx' });
    return;
  }
  toast('Generating Structured Excel Workbook (.xlsx)...', 'info');
  triggerBrowserDownload(`/api/buildings/${bldgId}/export-excel`);
});

$('#quick-export-bldg-zip')?.addEventListener('click', () => {
  const bldgId = state.activeBuildingId || (state.buildings[0] ? state.buildings[0].id : null);
  if (!bldgId) {
    openReportConfigModal({ scope: 'building', format: 'zip' });
    return;
  }
  toast('Packaging Complete Export ZIP Archive...', 'info');
  triggerBrowserDownload(`/api/buildings/${bldgId}/export-zip`);
});

$('#quick-export-bldg-csv')?.addEventListener('click', () => {
  const bldgId = state.activeBuildingId || (state.buildings[0] ? state.buildings[0].id : null);
  if (!bldgId) {
    openReportConfigModal({ scope: 'building', format: 'csv' });
    return;
  }
  toast('Exporting Raw Telemetry CSV...', 'info');
  triggerBrowserDownload(`/api/buildings/${bldgId}/export-csv`);
});

// ------------------------------------------------------------
// 3. Persistent Reports Archive & History Management
// ------------------------------------------------------------

async function loadReportsHistory(filterBldgId = null) {
  const tbody = $('#reports-history-tbody');
  if (!tbody) return;

  try {
    const url = filterBldgId && filterBldgId !== 'all' ? `/api/reports?building_id=${filterBldgId}` : '/api/reports';
    const data = await api(url);
    const reports = data.reports || [];

    // Update filter dropdown
    const filterSelect = $('#reports-history-filter');
    if (filterSelect && filterSelect.options.length <= 1 && state.buildings.length) {
      filterSelect.innerHTML = '<option value="all">All Facilities</option>' +
        state.buildings.map(b => `<option value="${b.id}">${escHtml(b.name)}</option>`).join('');
    }

    if (!reports.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="empty-state" style="padding:24px;">No assessment reports generated yet. Click "Generate New Report" or use the quick export buttons above.</td></tr>`;
      return;
    }

    tbody.innerHTML = reports.map(r => {
      const fmt = (r.file_format || 'pdf').toLowerCase();
      const badgeCls = `badge-fmt badge-fmt-${fmt}`;
      const sizeStr = r.file_size > 1048576 ? (r.file_size / 1048576).toFixed(1) + ' MB' : Math.round(r.file_size / 1024) + ' KB';
      const freshnessBadge = r.is_outdated ?
        `<span class="freshness-badge freshness-outdated" title="New live measurements have been recorded since generation">⚠️ New Measurements</span>` :
        `<span class="freshness-badge freshness-fresh">🟢 Current</span>`;

      return `
        <tr>
          <td><strong>${escHtml(r.title)}</strong><br><small style="color:var(--muted)">${escHtml(r.file_name)}</small></td>
          <td>${escHtml(r.building_name)}</td>
          <td><span class="${badgeCls}">${fmt.toUpperCase()}</span></td>
          <td style="color:var(--muted); font-size:12px;">${fmtTime(r.created_at)}</td>
          <td>${freshnessBadge}</td>
          <td class="mono" style="font-size:12px;">${sizeStr}</td>
          <td style="text-align:right; white-space:nowrap;">
            <a href="${r.download_url}" class="btn btn-sm btn-primary" download="${r.file_name}" title="Download Report">📥 Download</a>
            <button class="btn btn-sm btn-ghost" style="color:var(--danger)" onclick="deleteReportRecord(${r.id})" title="Delete Report">🗑️</button>
          </td>
        </tr>
      `;
    }).join('');
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" class="empty-state" style="color:var(--danger)">Failed to load reports archive: ${escHtml(err.message)}</td></tr>`;
  }
}

async function deleteReportRecord(reportId) {
  if (!confirm('Are you sure you want to delete this saved report from history?')) return;
  try {
    await api(`/api/reports/${reportId}`, { method: 'DELETE' });
    toast('Report deleted from history.', 'info');
    loadReportsHistory($('#reports-history-filter')?.value);
  } catch (err) {
    toast('Failed to delete report: ' + err.message, 'error');
  }
}

$('#refresh-reports-history-btn')?.addEventListener('click', () => loadReportsHistory());
$('#reports-history-filter')?.addEventListener('change', (e) => loadReportsHistory(e.target.value));

$('#gen-report-btn-2')?.addEventListener('click', generateReport);
$('#print-report-btn')?.addEventListener('click', () => window.print());

// ============================================================
// GLOBAL REFRESH
// ============================================================
$('#global-refresh').addEventListener('click', loadNetwork);
$('#ov-refresh').addEventListener('click', loadNetwork);
$('#ni-refresh').addEventListener('click', loadNetwork);

// Auto-refresh every 10 seconds
setInterval(loadNetwork, 10000);

// ============================================================
// INIT
// ============================================================
async function init() {
  // Check AI status
  try {
    const status = await api('/api/status');
    const aiText = status.ai_configured ?
      `AI: ${status.ai_provider}` : 'AI: Rule-based';
    $('#ai-status-text').textContent = aiText;
    $('#ctx-ai').textContent = status.ai_configured ?
      `${status.ai_provider} (configured)` : 'Rule-based (no API key)';
  } catch (err) {}

  await loadNetwork();
  await loadSpeedHistory();
  await loadAISuggestions();

  navigate(location.hash.slice(1) || 'overview');
}

init();
