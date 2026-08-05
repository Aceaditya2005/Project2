/**
 * app.js — Controller & UI binder for ChurnGuard
 */
import { api } from './api.js';
import {
  createMrrChart, updateMrrChart,
  createLoginChart, updateLoginChart,
  createChurnTrendChart, updateChurnTrendChart,
  createInventoryChart, updateInventoryChart,
  createRiskDonutChart, updateRiskDonut,
} from './charts.js';

// ─── State ────────────────────────────────────────────────────────────────────
const state = {
  churnPage: 0,
  churnPageSize: 25,
  churnStatus: '',
  churnTotal: 0,
  pollingInterval: null,
};

let charts = {};

// ─── Toast ────────────────────────────────────────────────────────────────────
function showToast(msg, type = 'info', duration = 3500) {
  const icons = { info: '💡', success: '✅', error: '❌' };
  const div   = document.createElement('div');
  div.className = `toast ${type}`;
  div.innerHTML = `<span>${icons[type] || '💡'}</span><span>${msg}</span>`;
  const container = document.getElementById('toast-container');
  if (container) container.appendChild(div);
  setTimeout(() => div.remove(), duration);
}

// ─── Formatters ───────────────────────────────────────────────────────────────
const fmt$   = v => `$${Number(v).toLocaleString(undefined, {minimumFractionDigits:0, maximumFractionDigits:0})}`;
const fmtPct = v => `${(v * 100).toFixed(1)}%`;
const fmtNum = v => Number(v).toLocaleString();

// ─── Metric Loader ────────────────────────────────────────────────────────────
async function loadMetrics() {
  const m = await api.getMetrics();

  document.getElementById('kpi-customers').textContent = fmtNum(m.total_customers);
  document.getElementById('kpi-mrr').textContent       = fmt$(m.total_mrr);
  document.getElementById('kpi-at-risk').textContent   = fmtNum(m.at_risk_count);
  document.getElementById('kpi-churned').textContent   = fmtNum(m.churned_count);
  document.getElementById('kpi-low-stock').textContent = fmtNum(m.low_stock_count);
  document.getElementById('kpi-avg-risk').textContent  = fmtPct(m.avg_churn_risk);

  // Sidebar badges
  const navAtRisk = document.getElementById('nav-at-risk');
  if (navAtRisk) navAtRisk.textContent = m.at_risk_count;

  const navLowStock = document.getElementById('nav-low-stock');
  if (navLowStock) navLowStock.textContent = m.low_stock_count;

  // Pipeline status UI
  const dot     = document.getElementById('status-dot');
  const lastRun = document.getElementById('pipeline-last-run');
  const btn     = document.getElementById('pipeline-btn');
  const spinner = document.getElementById('btn-spinner');
  const playIcon= document.getElementById('btn-play-icon');
  const btnLabel= document.getElementById('btn-label');
  const ps      = m.pipeline_state || {};

  if (ps.running) {
    if (dot) dot.className = 'pulse-dot running';
    if (lastRun) lastRun.textContent = 'Pipeline running…';
    if (btn) btn.disabled = true;
    if (spinner) spinner.classList.add('active');
    if (playIcon) playIcon.style.display = 'none';
    if (btnLabel) btnLabel.textContent = 'Running…';
  } else {
    if (dot) dot.className = 'pulse-dot';
    if (lastRun) {
      lastRun.textContent = ps.last_run
        ? `Last run: ${new Date(ps.last_run).toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'})}`
        : 'Not run yet';
    }
    if (btn) btn.disabled = false;
    if (spinner) spinner.classList.remove('active');
    if (playIcon) playIcon.style.display = 'block';
    if (btnLabel) btnLabel.textContent = 'Run Pipeline';
  }

  const refreshTime = document.getElementById('refresh-time');
  if (refreshTime) {
    refreshTime.textContent = `Updated ${new Date().toLocaleTimeString([], {hour: '2-digit', minute:'2-digit', second:'2-digit'})}`;
  }

  updateRiskDonut(charts.donut, m);
  return m;
}

// ─── Churn Heatmap ────────────────────────────────────────────────────────────
function riskBarHtml(score) {
  const pct   = Math.round(score * 100);
  const color = score >= 0.65 ? '#ff5c8d' : score >= 0.35 ? '#ffb347' : '#00e5a0';
  return `
    <div class="risk-bar-cell">
      <div class="risk-bar-row">
        <div class="risk-bar-bg">
          <div class="risk-bar-fill" style="width:${pct}%; background:${color}"></div>
        </div>
        <span class="risk-val" style="color:${color}">${fmtPct(score)}</span>
      </div>
    </div>`;
}

function statusPillHtml(status) {
  const icons = { healthy: '●', at_risk: '▲', churned: '✕' };
  return `<span class="pill pill-${status}">${icons[status] || ''} ${status.replace('_',' ')}</span>`;
}

async function loadChurnTable() {
  const params = {
    limit:  state.churnPageSize,
    offset: state.churnPage * state.churnPageSize,
  };
  if (state.churnStatus) params.status = state.churnStatus;

  const data = await api.getChurn(params);
  state.churnTotal = data.total;

  const tbody = document.getElementById('churn-tbody');
  if (!tbody) return;

  if (data.customers.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" class="loading-cell">No customer records match filter.</td></tr>`;
  } else {
    tbody.innerHTML = data.customers.map(c => `
      <tr>
        <td>
          <div class="td-name">${c.name}</div>
          <div class="td-sub">${c.company || c.email}</div>
        </td>
        <td><span class="plan-tag">${c.plan}</span></td>
        <td style="color:var(--sub); font-size:0.75rem">${c.segment}</td>
        <td>${statusPillHtml(c.account_status)}</td>
        <td>${riskBarHtml(c.churn_risk_score)}</td>
        <td><span class="mrr-val">${fmt$(c.mrr)}</span></td>
      </tr>
    `).join('');
  }

  updatePagination();
}

function updatePagination() {
  const totalPages = Math.ceil(state.churnTotal / state.churnPageSize);
  const prev = document.getElementById('page-prev');
  const next = document.getElementById('page-next');
  const info = document.getElementById('page-info');

  if (prev) prev.disabled = state.churnPage === 0;
  if (next) next.disabled = state.churnPage >= totalPages - 1;
  if (info) info.textContent = `${state.churnPage + 1} of ${Math.max(1, totalPages)}`;
}

// ─── Churn Trend ──────────────────────────────────────────────────────────────
async function loadChurnTrend() {
  const data = await api.getChurnTrend();
  const notice = document.getElementById('churn-trend-notice');
  if (data.labels.length === 0) {
    if (notice) notice.style.display = 'block';
    return;
  }
  if (notice) notice.style.display = 'none';
  updateChurnTrendChart(charts.churnTrend, data);
}

// ─── Inventory ────────────────────────────────────────────────────────────────
async function loadInventory() {
  const data     = await api.getInventory();
  const items    = data.items;
  const lowItems = items.filter(i => i.low_stock);

  updateInventoryChart(charts.inventory, items);

  // Replenishment cards
  const alertRow = document.getElementById('replenish-cards');
  if (alertRow) {
    if (lowItems.length === 0) {
      alertRow.innerHTML = `
        <div class="no-alerts-strip">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg>
          <span>All SKUs are adequately stocked for the next 30 days.</span>
        </div>`;
    } else {
      alertRow.innerHTML = lowItems.slice(0, 10).map(i => `
        <div class="alert-pill">
          <div class="alert-pill-icon">📦</div>
          <div>
            <div class="alert-sku">${i.sku} · ${i.category}</div>
            <div class="alert-name">${i.name}</div>
            <div class="alert-detail">
              Stock: ${i.current_stock} | Needed: ~${Math.round(i.demand_30d)} in 30d
            </div>
          </div>
        </div>`).join('');
    }
  }

  // SKU detail grid
  const invGrid = document.getElementById('inventory-cards');
  if (invGrid) {
    invGrid.innerHTML = items.slice(0, 24).map(i => {
      const pct   = Math.min(100, Math.round((i.current_stock / Math.max(i.demand_30d * 1.5, 1)) * 100));
      const cls   = i.low_stock ? 'danger' : pct < 60 ? 'warn' : 'ok';
      const color = cls === 'danger' ? '#ff5c8d' : cls === 'warn' ? '#ffb347' : '#00e5a0';
      return `
        <div class="sku-card ${i.low_stock ? 'alert-card' : ''}">
          <div class="sku-tag">${i.sku} · ${i.category}</div>
          <div class="sku-name">${i.name}</div>
          <div class="sku-stats">
            <div>
              <div class="sku-stat-label">In Stock</div>
              <div class="sku-stat-val ${cls}">${fmtNum(i.current_stock)}</div>
            </div>
            <div>
              <div class="sku-stat-label">30d Demand</div>
              <div class="sku-stat-val">${Math.round(i.demand_30d)}</div>
            </div>
            <div>
              <div class="sku-stat-label">Stock Coverage</div>
              <div class="sku-stat-val ${cls}">${i.days_of_stock}d</div>
            </div>
            <div>
              <div class="sku-stat-label">Daily Run</div>
              <div class="sku-stat-val">${i.daily_avg}</div>
            </div>
          </div>
          <div class="stock-bar-wrap">
            <div class="stock-bar-labels">
              <span>Buffer Ratio</span>
              <span>${pct}%</span>
            </div>
            <div class="stock-bar-bg">
              <div class="stock-bar-fill" style="width:${pct}%; background:${color}"></div>
            </div>
          </div>
        </div>`;
    }).join('');
  }
}

// ─── Trend Charts ─────────────────────────────────────────────────────────────
async function loadTrends() {
  const [mrr, logins] = await Promise.all([
    api.getMrrTrend(),
    api.getLoginTrend(),
  ]);
  updateMrrChart(charts.mrr, mrr);
  updateLoginChart(charts.logins, logins);
}

// ─── Pipeline Trigger ─────────────────────────────────────────────────────────
async function handleRunPipeline() {
  const btn = document.getElementById('pipeline-btn');
  if (btn) btn.disabled = true;
  try {
    const res = await api.runPipeline();
    if (res.status === 'started') {
      showToast('ML pipeline execution initiated…', 'info');
      state.pollingInterval = setInterval(async () => {
        const s = await api.getPipelineStatus();
        if (!s.running) {
          clearInterval(state.pollingInterval);
          showToast('Pipeline run completed! Dashboard updated.', 'success', 4000);
          await refreshAll();
        }
      }, 2500);
    } else {
      showToast(res.message, 'info');
      if (btn) btn.disabled = false;
    }
  } catch (err) {
    showToast(`Pipeline execution failed: ${err.message}`, 'error');
    if (btn) btn.disabled = false;
  }
}

// ─── Full Refresh ─────────────────────────────────────────────────────────────
async function refreshAll() {
  try {
    await Promise.all([
      loadMetrics(),
      loadChurnTable(),
      loadChurnTrend(),
      loadInventory(),
      loadTrends(),
    ]);
  } catch (err) {
    showToast(`Error syncing telemetry: ${err.message}`, 'error');
    console.error(err);
  }
}

// ─── DOM Init ─────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  // Chart factories
  charts.mrr        = createMrrChart('chart-mrr');
  charts.logins     = createLoginChart('chart-logins');
  charts.churnTrend = createChurnTrendChart('chart-churn-trend');
  charts.inventory  = createInventoryChart('chart-inventory');
  charts.donut      = createRiskDonutChart('chart-risk-donut');

  // Event handlers
  const pipeBtn = document.getElementById('pipeline-btn');
  if (pipeBtn) pipeBtn.addEventListener('click', handleRunPipeline);

  // Filter tabs
  document.querySelectorAll('.ftab').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.ftab').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      state.churnStatus = btn.dataset.status || '';
      state.churnPage   = 0;
      loadChurnTable();
    });
  });

  // Pagination
  const prevBtn = document.getElementById('page-prev');
  if (prevBtn) {
    prevBtn.addEventListener('click', () => {
      if (state.churnPage > 0) { state.churnPage--; loadChurnTable(); }
    });
  }

  const nextBtn = document.getElementById('page-next');
  if (nextBtn) {
    nextBtn.addEventListener('click', () => {
      const total = Math.ceil(state.churnTotal / state.churnPageSize);
      if (state.churnPage < total - 1) { state.churnPage++; loadChurnTable(); }
    });
  }

  // Smooth scroll nav links
  document.querySelectorAll('.nav-item').forEach(item => {
    item.addEventListener('click', (e) => {
      document.querySelectorAll('.nav-item').forEach(i => i.classList.remove('active'));
      item.classList.add('active');
    });
  });

  refreshAll();
  setInterval(loadMetrics, 60_000);
});
