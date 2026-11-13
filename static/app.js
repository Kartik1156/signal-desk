const state = { network: {}, measurements: [], summary: {}, selectedCell: null, gridSize: 5, chart: null, latencyChart: null, latencyHistory: [], signalHistory: [] };
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

function showToast(message) {
  const toast = $('#toast');
  toast.textContent = message;
  toast.classList.add('show');
  setTimeout(() => toast.classList.remove('show'), 3200);
}

function formatTime(value) {
  if (!value) return '—';
  return new Date(value).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
}

function qualityClass(quality) { return quality.toLowerCase().replace(' ', '-'); }
function signalClass(value) {
  if (value >= -50) return 'excellent';
  if (value >= -60) return 'good';
  if (value >= -70) return 'moderate';
  if (value >= -80) return 'weak';
  return 'very-weak';
}
function percentageClass(value) {
  if (value >= 80) return 'excellent';
  if (value >= 60) return 'good';
  if (value >= 40) return 'moderate';
  if (value >= 20) return 'weak';
  return 'very-weak';
}
function itemSignalClass(item) {
  return item.rssi_dbm != null ? signalClass(item.rssi_dbm) : percentageClass(item.signal_percentage);
}
function signalText(item) {
  if (item?.rssi_dbm != null) return `${item.rssi_dbm} dBm`;
  if (item?.signal_percentage != null) return `${item.signal_percentage}%`;
  return '—';
}

async function api(url, options = {}) {
  const response = await fetch(url, { headers: { 'Content-Type': 'application/json' }, ...options });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Request failed');
  return data;
}

function renderNetwork() {
  const network = state.network;
  const signal = network.rssi_dbm;
  $('#dashboard-ssid').textContent = network.ssid || 'No active Wi-Fi network';
  $('#dashboard-status').textContent = network.connection_status || 'Unavailable';
  $('#dashboard-interface').textContent = network.interface || '—';
  $('#dashboard-scan').textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  $('#stat-signal').textContent = signal == null ? (network.signal_percentage == null ? '—' : `${network.signal_percentage}%`) : `${signal} dBm`;
  $('#stat-signal-note').textContent = signal == null ? (network.availability_message || (network.signal_percentage == null ? 'Adapter data unavailable' : 'RSSI unavailable from adapter')) : 'Measured RSSI';
  const quality = network.quality || (signal == null ? null : signalClass(signal));
  const percentageQuality = signal == null && network.signal_percentage != null ? `${percentageClass(network.signal_percentage)} (percentage)` : '';
  $('#stat-quality').textContent = quality ? quality.replace('-', ' ') : 'Unavailable';
  $('#stat-quality-note').textContent = percentageQuality || (state.summary.rssi_available === false ? 'Based on measured signal percentage' : `${state.summary.weak_cells || 0} weak · ${state.summary.dead_zones || 0} dead zones`);
  $('#stat-latency').textContent = network.latency_ms == null ? '—' : `${network.latency_ms} ms`;
  $('#stat-loss').textContent = network.packet_loss == null ? '—' : `${network.packet_loss}%`;
  $('#info-ssid').textContent = network.ssid || 'No active Wi-Fi network';
  $('#info-status').textContent = network.connection_status || 'Unavailable';
  $('#info-signal').textContent = signal == null ? (network.signal_percentage == null ? '—' : `${network.signal_percentage}%`) : `${signal} dBm`;
  $('#signal-meter-fill').style.width = network.signal_percentage == null ? '0%' : `${network.signal_percentage}%`;
  $('#info-interface').textContent = network.interface || 'Unavailable';
  $('#info-ipv4').textContent = network.ipv4 || 'Unavailable';
  $('#info-ipv6').textContent = network.ipv6 || 'Unavailable';
  $('#info-gateway').textContent = network.gateway || 'Unavailable';
}

function calculateStats() {
  const withLatency = state.measurements.filter(item => item.latency_ms != null);
  const withLoss = state.measurements.filter(item => item.packet_loss != null);
  if (!state.network.latency_ms) $('#stat-latency').textContent = withLatency.length ? `${(withLatency.reduce((sum, item) => sum + Number(item.latency_ms), 0) / withLatency.length).toFixed(1)} ms` : '—';
  if (state.network.packet_loss == null) $('#stat-loss').textContent = withLoss.length ? `${(withLoss.reduce((sum, item) => sum + Number(item.packet_loss), 0) / withLoss.length).toFixed(1)}%` : '—';
}

function renderChart() {
  const empty = $('#signal-empty');
  if (state.chart) state.chart.destroy();
  const liveSignal = state.signalHistory.length ? state.signalHistory : state.measurements;
  if (!liveSignal.length) { empty.style.display = 'flex'; return; }
  empty.style.display = 'none';
  const usesRssi = liveSignal.some(item => item.rssi_dbm != null);
  const chartMeasurements = liveSignal.filter(item => usesRssi ? item.rssi_dbm != null : item.signal_percentage != null);
  if (!chartMeasurements.length) { empty.textContent = 'Signal history is unavailable from this adapter.'; empty.style.display = 'flex'; return; }
  $('#signal-unit').textContent = usesRssi ? 'dBm' : '%';
  state.chart = new Chart($('#signal-chart'), {
    type: 'line',
    data: { labels: chartMeasurements.map(item => new Date(item.timestamp || item.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })), datasets: [{ data: chartMeasurements.map(item => usesRssi ? item.rssi_dbm : item.signal_percentage), borderColor: '#176b52', backgroundColor: 'rgba(23,107,82,.08)', fill: true, tension: .35, pointRadius: 2, pointBackgroundColor: '#176b52' }] },
    options: { maintainAspectRatio: false, animation: false, plugins: { legend: { display: false } }, scales: { x: { grid: { display: false }, ticks: { color: '#8e9a92', font: { size: 10 }, maxTicksLimit: 6 } }, y: { suggestedMin: usesRssi ? -100 : 0, suggestedMax: usesRssi ? -30 : 100, grid: { color: '#edf0ed' }, ticks: { color: '#8e9a92', font: { size: 10 }, callback: value => usesRssi ? `${value} dBm` : `${value}%` } } } }
  });
}

function renderLatencyChart() {
  const empty = $('#latency-empty');
  if (state.latencyChart) state.latencyChart.destroy();
  if (!state.latencyHistory.length) { empty.style.display = 'flex'; return; }
  empty.style.display = 'none';
  const maximumLatency = Math.max(...state.latencyHistory.map(item => item.value));
  state.latencyChart = new Chart($('#latency-chart'), {
    type: 'line',
    data: {
      labels: state.latencyHistory.map(item => new Date(item.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })),
      datasets: [{ data: state.latencyHistory.map(item => item.value), borderColor: '#64748b', backgroundColor: 'rgba(100,116,139,.10)', fill: true, tension: .35, pointRadius: 2, pointBackgroundColor: '#64748b' }]
    },
    options: {
      maintainAspectRatio: false,
      animation: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { display: false }, ticks: { color: '#8e9a92', font: { size: 10 }, maxTicksLimit: 6 } },
        y: { beginAtZero: true, suggestedMax: Math.max(100, maximumLatency + 20), grid: { color: '#edf0ed' }, ticks: { color: '#8e9a92', font: { size: 10 }, callback: value => `${value} ms` } }
      }
    }
  });
}

function renderHistory() {
  const query = $('#history-search').value.toLowerCase();
  const rows = state.measurements.filter(item => `${item.cell} ${item.quality}`.toLowerCase().includes(query));
  $('#history-count').textContent = `${rows.length} recorded measurement${rows.length === 1 ? '' : 's'}`;
  $('#history-body').innerHTML = rows.map(item => `<tr><td class="mono">${item.cell}</td><td class="mono">${signalText(item)}</td><td><span class="quality ${qualityClass(item.quality || 'Unavailable')}">${item.quality || 'Unavailable'}</span></td><td class="mono">${item.latency_ms == null ? '—' : `${item.latency_ms} ms`}</td><td class="mono">${item.packet_loss == null ? '—' : `${item.packet_loss}%`}</td><td>${formatTime(item.created_at)}</td></tr>`).join('');
  $('#history-empty').style.display = rows.length ? 'none' : 'block';
}

function renderMeasurements() { calculateStats(); renderChart(); renderHistory(); }

function buildGrid() {
  state.gridSize = Number($('#grid-size').value);
  state.selectedCell = null;
  $('#selected-cell').textContent = 'No cell selected';
  $('#grid-empty').style.display = 'none';
  const grid = $('#coverage-grid');
  grid.style.gridTemplateColumns = `repeat(${state.gridSize}, 1fr)`;
  grid.innerHTML = '';
  for (let row = 1; row <= state.gridSize; row += 1) {
    for (let col = 1; col <= state.gridSize; col += 1) {
      const cell = document.createElement('button');
      const key = `${row}-${col}`;
      const measurement = state.measurements.find(item => item.cell === key);
      cell.className = `grid-cell ${measurement ? itemSignalClass(measurement) : 'unmeasured'}`;
      cell.textContent = measurement ? signalText(measurement) : '';
      cell.dataset.cell = key;
      cell.addEventListener('click', () => selectCell(key));
      grid.appendChild(cell);
    }
  }
}

function selectCell(key) {
  state.selectedCell = key;
  $$('.grid-cell').forEach(cell => cell.classList.toggle('selected', cell.dataset.cell === key));
  $('#selected-cell').textContent = `Cell ${key}`;
  const existing = state.measurements.find(item => item.cell === key);
  $('#measure-result').innerHTML = existing ? `<span>Current reading</span><strong>${signalText(existing)}</strong><small>${existing.quality || 'Signal recorded'} · ${formatTime(existing.created_at)}</small>` : '<span>Current reading</span><strong>—</strong><small>Ready to measure this location</small>';
}

async function measureSignal() {
  if (!state.selectedCell) { showToast('Select a grid cell first.'); return; }
  try {
    const [row, column] = state.selectedCell.split('-').map(Number);
    await api('/api/coverage/measure', { method: 'POST', body: JSON.stringify({ row, column }) });
    await loadMeasurements();
    buildGrid();
    selectCell(state.selectedCell);
    showToast(`Measurement saved for cell ${state.selectedCell}.`);
  } catch (error) { showToast(error.message); }
}

async function loadNetwork() {
  try {
    state.network = await api('/api/wifi/current');
    renderNetwork();
    const signalValue = state.network.rssi_dbm != null || state.network.signal_percentage != null;
    if (signalValue) {
      state.signalHistory.push({
        timestamp: new Date().toISOString(),
        rssi_dbm: state.network.rssi_dbm,
        signal_percentage: state.network.signal_percentage,
      });
      state.signalHistory = state.signalHistory.slice(-30);
    }
    renderChart();
    if (state.network.latency_ms != null) {
      state.latencyHistory.push({ timestamp: new Date().toISOString(), value: Number(state.network.latency_ms) });
      state.latencyHistory = state.latencyHistory.slice(-30);
    }
    renderLatencyChart();
  } catch (error) { showToast(error.message); }
  $('#last-updated').textContent = `Updated ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
}
async function loadMeasurements() {
  try {
    state.measurements = await api('/api/wifi/history');
    state.summary = await api('/api/coverage/summary');
    renderMeasurements();
  } catch (error) { showToast(error.message); }
}

function navigate(page) {
  const target = page || 'dashboard';
  $$('.page').forEach(section => section.classList.toggle('active-page', section.id === target));
  $$('.nav-item').forEach(item => item.classList.toggle('active', item.dataset.page === target));
  $('#page-kicker').textContent = target.replace('-', ' ').replace(/\b\w/g, char => char.toUpperCase());
  if (target === 'mapping' && !$('#coverage-grid').children.length) buildGrid();
}

async function runDiagnostic(card) {
  const tool = card.dataset.tool;
  const host = $('.tool-host', card).value.trim();
  const port = $('.tool-port', card)?.value;
  const result = $('.diagnostic-result', card);
  result.textContent = 'Running…';
  try {
    const data = await api('/api/diagnostics', { method: 'POST', body: JSON.stringify({ tool, host, port: port ? Number(port) : undefined }) });
    result.className = `diagnostic-result ${data.status}`;
    result.textContent = data.status === 'success' ? `${data.response_time_ms ? `Response: ${data.response_time_ms} ms\n` : ''}${Array.isArray(data.details) ? data.details.join('\n') : data.details}` : data.details;
  } catch (error) { result.className = 'diagnostic-result error'; result.textContent = error.message; }
}

document.addEventListener('click', event => {
  const target = event.target.closest('[data-go]');
  if (target) { event.preventDefault(); location.hash = target.dataset.go; navigate(target.dataset.go); }
});
window.addEventListener('hashchange', () => navigate(location.hash.slice(1)));
$('#refresh-button').addEventListener('click', loadNetwork);
$('#network-refresh').addEventListener('click', loadNetwork);
$('#create-grid').addEventListener('click', async () => {
  try {
    await api('/api/coverage/grid', { method: 'POST', body: JSON.stringify({ size: Number($('#grid-size').value) }) });
    await loadMeasurements();
    buildGrid();
    showToast('Grid created.');
  } catch (error) { showToast(error.message); }
});
$('#measure-signal').addEventListener('click', measureSignal);
$('#history-search').addEventListener('input', renderHistory);
$('#clear-grid').addEventListener('click', async () => {
  if (!state.measurements.length) { buildGrid(); return; }
  try {
    await api('/api/coverage/grid', { method: 'DELETE' });
    await loadMeasurements();
    buildGrid();
    showToast('Grid and saved measurements cleared.');
  } catch (error) { showToast(error.message); }
});
$('#clear-history').addEventListener('click', async () => { if (!state.measurements.length) return; try { await api('/api/coverage/grid', { method: 'DELETE' }); await loadMeasurements(); buildGrid(); showToast('Measurement history cleared.'); } catch (error) { showToast(error.message); } });
$('#export-heatmap').addEventListener('click', () => { if (!state.measurements.length) { showToast('Record a measurement before exporting a heatmap.'); return; } window.location.href = '/api/heatmap'; });
$$('.run-tool').forEach(button => button.addEventListener('click', () => runDiagnostic(button.closest('.diagnostic-card'))));

loadNetwork();
loadMeasurements();
navigate(location.hash.slice(1) || 'dashboard');
setInterval(loadNetwork, 7000);
