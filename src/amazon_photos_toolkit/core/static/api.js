/** Shared frontend helpers for Amazon Photos Toolkit modules. */

function getSessionToken() {
  const meta = document.querySelector('meta[name="toolkit-token"]');
  return meta ? meta.getAttribute("content") || "" : "";
}

export async function api(url, opts = {}) {
  const headers = {
    "Content-Type": "application/json",
    "X-Toolkit-Token": getSessionToken(),
    ...(opts.headers || {}),
  };
  const res = await fetch(url, {
    ...opts,
    headers,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = j.detail || detail;
    } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

export function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function formatDelta(sec) {
  if (sec === null || sec === undefined) return "";
  if (sec === 0) return "+0s";
  if (sec < 60) return `+${sec}s`;
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `+${m}m${s}s`;
}
