/**
 * api.js — Typed fetch wrapper for all backend endpoints
 */

const BASE = '';   // Same origin — FastAPI serves both frontend and API

async function apiFetch(path, options = {}) {
  const res = await fetch(BASE + path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!res.ok) {
    const msg = await res.text();
    throw new Error(`API ${path} → ${res.status}: ${msg}`);
  }
  return res.json();
}

export const api = {
  getMetrics:    ()         => apiFetch('/api/metrics'),
  getChurn:      (params)   => apiFetch(`/api/churn?${new URLSearchParams(params)}`),
  getChurnTrend: ()         => apiFetch('/api/churn/trend'),
  getInventory:  ()         => apiFetch('/api/inventory'),
  getMrrTrend:   ()         => apiFetch('/api/mrr-trend'),
  getLoginTrend: ()         => apiFetch('/api/login-trend'),
  runPipeline:   ()         => apiFetch('/api/pipeline/run', { method: 'POST' }),
  getPipelineStatus: ()     => apiFetch('/api/pipeline/status'),
};
