/**
 * charts.js — Chart.js chart definitions & update helpers
 */

// ─── Chart Defaults ───────────────────────────────────────────────────────────
Chart.defaults.color          = '#8b9ec7';
Chart.defaults.borderColor    = 'rgba(255,255,255,0.06)';
Chart.defaults.font.family    = "'Inter', sans-serif";
Chart.defaults.plugins.legend.display = false;
Chart.defaults.animation.duration     = 700;

const PALETTE = {
  violet:  '#7c6dff',
  cyan:    '#00d4ff',
  emerald: '#00e5a0',
  amber:   '#ffb347',
  rose:    '#ff5c8d',
};

const RISK_PALETTE = [
  '#ff5c8d', '#ff7066', '#ffb347', '#ffd166',
  '#a8e6cf', '#7c6dff', '#00d4ff', '#00e5a0',
];

function makeGradient(ctx, colorHex, alphaTop = 0.45, alphaBot = 0.0) {
  const gr = ctx.createLinearGradient(0, 0, 0, ctx.canvas.height);
  gr.addColorStop(0,   hexAlpha(colorHex, alphaTop));
  gr.addColorStop(1,   hexAlpha(colorHex, alphaBot));
  return gr;
}

function hexAlpha(hex, a) {
  const r = parseInt(hex.slice(1,3),16);
  const g = parseInt(hex.slice(3,5),16);
  const b = parseInt(hex.slice(5,7),16);
  return `rgba(${r},${g},${b},${a})`;
}

const TICK_STYLE = {
  color: '#4d608a',
  maxTicksLimit: 7,
  font: { size: 11 },
};

const GRID_STYLE = {
  color: 'rgba(255,255,255,0.045)',
  drawBorder: false,
};


// ── MRR Trend Chart ───────────────────────────────────────────────────────────
export function createMrrChart(canvasId) {
  const ctx = document.getElementById(canvasId).getContext('2d');
  return new Chart(ctx, {
    type: 'line',
    data: { labels: [], datasets: [{
      label: 'Monthly Revenue ($)',
      data: [],
      borderColor: PALETTE.violet,
      borderWidth: 2.5,
      pointBackgroundColor: PALETTE.violet,
      pointRadius: 4,
      pointHoverRadius: 7,
      fill: true,
      backgroundColor: () => makeGradient(ctx, PALETTE.violet),
      tension: 0.45,
    }]},
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {
        tooltip: {
          callbacks: {
            label: c => ` $${c.raw.toLocaleString()}`,
          }
        }
      },
      scales: {
        x: { ticks: TICK_STYLE, grid: GRID_STYLE },
        y: {
          ticks: { ...TICK_STYLE, callback: v => `$${(v/1000).toFixed(0)}k` },
          grid: GRID_STYLE,
        },
      },
    }
  });
}

export function updateMrrChart(chart, data) {
  chart.data.labels   = data.labels;
  chart.data.datasets[0].data = data.values;
  chart.update();
}


// ── Login Trend Chart ─────────────────────────────────────────────────────────
export function createLoginChart(canvasId) {
  const ctx = document.getElementById(canvasId).getContext('2d');
  return new Chart(ctx, {
    type: 'bar',
    data: { labels: [], datasets: [{
      label: 'Logins',
      data: [],
      backgroundColor: hexAlpha(PALETTE.cyan, 0.65),
      hoverBackgroundColor: PALETTE.cyan,
      borderRadius: 6,
      borderSkipped: false,
    }]},
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: { tooltip: { callbacks: { label: c => ` ${c.raw.toLocaleString()} logins` }}},
      scales: {
        x: { ticks: TICK_STYLE, grid: { ...GRID_STYLE, display: false } },
        y: { ticks: TICK_STYLE, grid: GRID_STYLE },
      },
    }
  });
}

export function updateLoginChart(chart, data) {
  chart.data.labels   = data.labels;
  chart.data.datasets[0].data = data.values;
  chart.update();
}


// ── Churn Trend Chart ─────────────────────────────────────────────────────────
export function createChurnTrendChart(canvasId) {
  const ctx = document.getElementById(canvasId).getContext('2d');
  return new Chart(ctx, {
    type: 'line',
    data: { labels: [], datasets: [] },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {
        legend: {
          display: true,
          labels: { color: '#8b9ec7', font: { size: 11 }, boxWidth: 12, usePointStyle: true }
        },
        tooltip: {
          callbacks: { label: c => ` ${c.dataset.label}: ${(c.raw*100).toFixed(1)}%` }
        }
      },
      scales: {
        x: { ticks: TICK_STYLE, grid: GRID_STYLE },
        y: {
          min: 0, max: 1,
          ticks: { ...TICK_STYLE, callback: v => `${(v*100).toFixed(0)}%` },
          grid: GRID_STYLE,
        },
      },
    }
  });
}

export function updateChurnTrendChart(chart, data) {
  chart.data.labels   = data.labels;
  chart.data.datasets = data.series.map((s, i) => ({
    label:           s.customer.split(' ').slice(0, 2).join(' '),
    data:            s.scores,
    borderColor:     RISK_PALETTE[i % RISK_PALETTE.length],
    backgroundColor: hexAlpha(RISK_PALETTE[i % RISK_PALETTE.length], 0.08),
    borderWidth:     2,
    pointRadius:     4,
    fill:            false,
    tension:         0.35,
  }));
  chart.update();
}


// ── Inventory Demand vs Stock Chart ───────────────────────────────────────────
export function createInventoryChart(canvasId) {
  const ctx = document.getElementById(canvasId).getContext('2d');
  return new Chart(ctx, {
    type: 'bar',
    data: { labels: [], datasets: [
      {
        label: 'Current Stock',
        data: [],
        backgroundColor: hexAlpha(PALETTE.emerald, 0.75),
        hoverBackgroundColor: PALETTE.emerald,
        borderRadius: 5,
        borderSkipped: false,
      },
      {
        label: '30d Demand Forecast',
        data: [],
        backgroundColor: hexAlpha(PALETTE.rose, 0.65),
        hoverBackgroundColor: PALETTE.rose,
        borderRadius: 5,
        borderSkipped: false,
      }
    ]},
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {
        legend: {
          display: true,
          labels: { color: '#8b9ec7', font: { size: 11 }, boxWidth: 12, usePointStyle: true }
        },
        tooltip: {
          callbacks: { label: c => ` ${c.dataset.label}: ${Math.round(c.raw)} units` }
        }
      },
      scales: {
        x: { ticks: { ...TICK_STYLE, maxRotation: 40 }, grid: { ...GRID_STYLE, display: false } },
        y: { ticks: TICK_STYLE, grid: GRID_STYLE },
      },
    }
  });
}

export function updateInventoryChart(chart, items) {
  // Show top 15 by demand
  const top = [...items].sort((a,b) => b.demand_30d - a.demand_30d).slice(0, 15);
  chart.data.labels                   = top.map(i => i.sku);
  chart.data.datasets[0].data         = top.map(i => i.current_stock);
  chart.data.datasets[1].data         = top.map(i => Math.round(i.demand_30d));
  chart.update();
}


// ── Risk Distribution Doughnut ─────────────────────────────────────────────────
export function createRiskDonutChart(canvasId) {
  const ctx = document.getElementById(canvasId).getContext('2d');
  return new Chart(ctx, {
    type: 'doughnut',
    data: {
      labels: ['High Risk', 'Medium Risk', 'Low Risk'],
      datasets: [{
        data: [0, 0, 0],
        backgroundColor: [
          hexAlpha(PALETTE.rose,    0.9),
          hexAlpha(PALETTE.amber,   0.9),
          hexAlpha(PALETTE.emerald, 0.9),
        ],
        borderColor: 'transparent',
        hoverOffset: 8,
      }]
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      cutout: '68%',
      plugins: {
        legend: {
          display: true,
          position: 'bottom',
          labels: { color: '#8b9ec7', font: { size: 11 }, boxWidth: 12, usePointStyle: true, padding: 14 }
        },
        tooltip: {
          callbacks: { label: c => ` ${c.label}: ${c.raw} customers` }
        }
      },
    }
  });
}

export function updateRiskDonut(chart, metrics) {
  // Derive counts from metrics
  const total  = metrics.total_customers || 1;
  const atRisk = metrics.at_risk_count   || 0;
  const churn  = metrics.churned_count   || 0;
  const high   = Math.round((atRisk + churn) * 0.45);
  const med    = atRisk + churn - high;
  const low    = total - atRisk - churn;
  chart.data.datasets[0].data = [high, med, Math.max(0, low)];
  chart.update();
}
