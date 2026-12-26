/** Modular App Shell: dynamic sidebar, hash router, theme/i18n, and accessible native <dialog> modals. */

import { api, escapeHtml, formatDelta } from "/static/api.js";

const SHELL_I18N = {
  en: {
    skip_main: "Skip to main content",
    dashboard: "Dashboard",
    btn_history: "History / Restore",
    safety_pill: "Recycle Bin Only",
    trash_title: "Move selected items to Recycle Bin",
    trash_safety_pre: "Safety: this action ONLY calls",
    trash_safety_post: "No file is permanently deleted — you can restore any batch from History / Restore.",
    trash_prompt: "Type SIM to confirm:",
    btn_dry: "Simulate (Dry-Run)",
    btn_cancel: "Cancel",
    btn_confirm_trash: "Confirm & Move",
    history_title: "Recycle Bin History & Restore",
    history_desc_pre: "Every batch moved to Recycle Bin across all modules is logged in",
    history_desc_post: "and can be reverted via",
    kpi_media: "Active Media",
    kpi_photos: "Photos",
    kpi_videos: "Videos",
    kpi_size: "Catalog Size",
    kpi_runs: "Audit Runs",
    open_module: "Open Module →",
    no_history: "No Recycle Bin batches recorded yet.",
    loading_history: "Loading history…",
    loading_module: "Loading",
    restore_btn: "Restore (ap.restore)",
    restore_title: "Restore batch from Recycle Bin",
    restore_safety_pre: "This action calls",
    restore_safety_post: "to move all files in this batch back out of the Amazon Photos Recycle Bin.",
    btn_confirm_restore: "Confirm & Restore",
    no_items_selected: "No items selected.",
    moved_toast: "Moved {n} items to Recycle Bin ({id}).",
    restored_toast: "Restored {n} items ({id}).",
    retry: "Retry",
    load_error: "Failed to load data",
    batch_label: "Batch",
    theme_to_light: "Switch to light theme",
    theme_to_dark: "Switch to dark theme",
    summary_labels: {
      groups_total: "Groups",
      groups_pending: "Pending",
      selected_count: "Selected",
      selected_human: "Selected size",
      potential_savings_human: "Potential savings",
    },
  },
  pt: {
    skip_main: "Saltar para o conteúdo principal",
    dashboard: "Painel Geral",
    btn_history: "Histórico / Restaurar",
    safety_pill: "Apenas Reciclagem",
    trash_title: "Mover selecionados para a Reciclagem",
    trash_safety_pre: "Segurança: esta ação chama apenas",
    trash_safety_post: "Nenhum ficheiro é eliminado permanentemente — podes restaurar qualquer lote em Histórico / Restaurar.",
    trash_prompt: "Escreve SIM para confirmar:",
    btn_dry: "Simular (Dry-Run)",
    btn_cancel: "Cancelar",
    btn_confirm_trash: "Confirmar e Mover",
    history_title: "Histórico de Reciclagem & Restaurar",
    history_desc_pre: "Cada lote movido para a Reciclagem por qualquer módulo fica registado em",
    history_desc_post: "e pode ser revertido via",
    kpi_media: "Itens Ativos",
    kpi_photos: "Fotos",
    kpi_videos: "Vídeos",
    kpi_size: "Tamanho Catálogo",
    kpi_runs: "Lotes Auditados",
    open_module: "Abrir Módulo →",
    no_history: "Nenhum lote registado ainda.",
    loading_history: "A carregar histórico…",
    loading_module: "A carregar",
    restore_btn: "Restaurar (ap.restore)",
    restore_title: "Restaurar lote da Reciclagem",
    restore_safety_pre: "Esta ação chama",
    restore_safety_post: "para devolver os ficheiros deste lote à biblioteca Amazon Photos.",
    btn_confirm_restore: "Confirmar e Restaurar",
    no_items_selected: "Nenhum item selecionado.",
    moved_toast: "Movidos {n} itens para a Reciclagem ({id}).",
    restored_toast: "Restaurados {n} itens ({id}).",
    retry: "Tentar novamente",
    load_error: "Erro ao carregar dados",
    batch_label: "Lote",
    theme_to_light: "Mudar para tema claro",
    theme_to_dark: "Mudar para tema escuro",
    summary_labels: {
      groups_total: "Grupos",
      groups_pending: "Por rever",
      selected_count: "Selecionados",
      selected_human: "Espaço selecionado",
      potential_savings_human: "Poupança potencial",
    },
  },
};

const shellState = {
  lang: localStorage.getItem("toolkit_lang") || "en",
  theme: localStorage.getItem("toolkit_theme") || "dark",
  modules: [],
  coreStats: null,
  activeRoute: "dashboard",
  activeModuleInstance: null,
  loadedCss: new Set(),
  pendingTrash: null,
  pendingRestoreRunId: null,
  dialogTriggers: new WeakMap(),
};

const $ = (id) => document.getElementById(id);
const st = (k) => (SHELL_I18N[shellState.lang] && SHELL_I18N[shellState.lang][k]) || k;

function showToast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), 3200);
}

function openDialog(dialogEl, initialFocusEl = null) {
  shellState.dialogTriggers.set(dialogEl, document.activeElement);
  if (!dialogEl.open) dialogEl.showModal();
  if (initialFocusEl) initialFocusEl.focus();
}

function closeDialog(dialogEl) {
  if (dialogEl.open) dialogEl.close();
}

function wireDialogCloseRestore(dialogEl) {
  dialogEl.addEventListener("close", () => {
    const trigger = shellState.dialogTriggers.get(dialogEl);
    if (trigger && typeof trigger.focus === "function" && document.contains(trigger)) {
      trigger.focus();
    }
  });
}

async function withPending(btn, fn) {
  if (!btn || btn.getAttribute("aria-busy") === "true") return;
  const wasDisabled = btn.disabled;
  btn.disabled = true;
  btn.setAttribute("aria-busy", "true");
  try {
    return await fn();
  } catch (err) {
    showToast(`${st("load_error")}: ${err.message}`);
  } finally {
    btn.removeAttribute("aria-busy");
    btn.disabled = wasDisabled;
  }
}

function applyThemeAndLang() {
  document.documentElement.setAttribute("data-theme", shellState.theme);
  document.documentElement.setAttribute("lang", shellState.lang);
  const themeBtn = $("btn-theme");
  themeBtn.innerHTML = `<span aria-hidden="true">${shellState.theme === "dark" ? "☀️" : "🌙"}</span>`;
  themeBtn.setAttribute("aria-label", shellState.theme === "dark" ? st("theme_to_light") : st("theme_to_dark"));
  $("btn-lang").textContent = shellState.lang.toUpperCase();
  $("sidebar-safety").textContent = st("safety_pill");
  $("mobile-safety").textContent = st("safety_pill");
  document.querySelectorAll("[data-shell-i18n]").forEach((el) => {
    const k = el.getAttribute("data-shell-i18n");
    if (k && typeof SHELL_I18N[shellState.lang][k] === "string") {
      el.textContent = SHELL_I18N[shellState.lang][k];
    }
  });
}

function modLabel(mod) {
  return shellState.lang === "pt" ? (mod.name_pt || mod.name) : mod.name;
}

function modDesc(mod) {
  return shellState.lang === "pt" ? (mod.description_pt || mod.description) : mod.description;
}

function renderSidebar() {
  const nav = $("sidebar-nav");
  const isDash = shellState.activeRoute === "dashboard";
  const links = [
    `<a class="nav-item ${isDash ? "active" : ""}" href="#/dashboard" ${isDash ? 'aria-current="page"' : ""}>
       <span class="nav-icon" aria-hidden="true">⌂</span><span>${escapeHtml(st("dashboard"))}</span>
     </a>`,
    ...shellState.modules.map((m) => {
      const isAct = shellState.activeRoute === m.id;
      return `
      <a class="nav-item ${isAct ? "active" : ""}" href="#/${escapeHtml(m.id)}" ${isAct ? 'aria-current="page"' : ""}>
        <span class="nav-icon" aria-hidden="true">${escapeHtml(m.icon || "◆")}</span>
        <span>${escapeHtml(modLabel(m))}</span>
      </a>`;
    }),
  ];
  nav.innerHTML = links.join("");
}

function updateTopbar(title) {
  $("topbar-title").textContent = title;
  const s = shellState.coreStats;
  if (s) {
    $("topbar-meta").textContent = `${s.total_photos} ${st("kpi_photos").toLowerCase()} • ${s.total_videos} ${st("kpi_videos").toLowerCase()} • ${s.total_human}`;
  }
}

function renderDashboard() {
  updateTopbar(st("dashboard"));
  const s = shellState.coreStats || { total_media: 0, total_photos: 0, total_videos: 0, total_human: "—", audit_runs: 0 };
  const root = $("module-root");
  const sumLabels = SHELL_I18N[shellState.lang].summary_labels || {};

  const modCards = shellState.modules
    .map((m) => {
      const summaryPills = Object.entries(m.summary || {})
        .map(([k, v]) => {
          const label = sumLabels[k] || k.replace(/_/g, " ");
          return `<span class="pill">${escapeHtml(label)}: <b>${escapeHtml(String(v))}</b></span>`;
        })
        .join("");
      return `
        <article class="mod-card">
          <div class="mod-card-head">
            <span aria-hidden="true">${escapeHtml(m.icon || "◆")}</span>
            <span>${escapeHtml(modLabel(m))}</span>
          </div>
          <div class="muted">${escapeHtml(modDesc(m))}</div>
          <div style="display:flex;flex-wrap:wrap;gap:6px;">${summaryPills}</div>
          <div class="mod-card-actions">
            <a href="#/${escapeHtml(m.id)}" class="btn accent-btn">${escapeHtml(st("open_module"))}</a>
          </div>
        </article>
      `;
    })
    .join("");

  root.innerHTML = `
    <section class="dash-grid">
      <div class="kpi-card"><div class="kpi-label">${escapeHtml(st("kpi_media"))}</div><div class="kpi-value">${escapeHtml(s.total_media)}</div></div>
      <div class="kpi-card"><div class="kpi-label">${escapeHtml(st("kpi_photos"))}</div><div class="kpi-value">${escapeHtml(s.total_photos)}</div></div>
      <div class="kpi-card"><div class="kpi-label">${escapeHtml(st("kpi_videos"))}</div><div class="kpi-value">${escapeHtml(s.total_videos)}</div></div>
      <div class="kpi-card"><div class="kpi-label">${escapeHtml(st("kpi_size"))}</div><div class="kpi-value">${escapeHtml(s.total_human)}</div></div>
      <div class="kpi-card"><div class="kpi-label">${escapeHtml(st("kpi_runs"))}</div><div class="kpi-value">${escapeHtml(s.audit_runs)}</div></div>
    </section>
    <section class="mod-cards">${modCards}</section>
  `;
}

function ensureModuleCss(href) {
  if (!href || !href.startsWith("/modules/") || shellState.loadedCss.has(href)) return;
  const link = document.createElement("link");
  link.rel = "stylesheet";
  link.href = href;
  document.head.appendChild(link);
  shellState.loadedCss.add(href);
}

function openTrashModal({ nodeIds, moduleId, summaryText, onSuccess }) {
  if (!nodeIds || !nodeIds.length) {
    showToast(st("no_items_selected"));
    return;
  }
  shellState.pendingTrash = { nodeIds, moduleId: moduleId || "core", summaryText, onSuccess };
  $("trash-summary").textContent = summaryText || `${nodeIds.length}`;
  $("trash-confirm-input").value = "";
  $("btn-trash-exec").disabled = true;
  $("trash-dry-result").classList.add("hidden");
  openDialog($("trash-modal"), $("trash-confirm-input"));
}

async function loadHistory() {
  const list = $("history-list");
  list.innerHTML = `<div class="muted">${escapeHtml(st("loading_history"))}</div>`;
  try {
    const res = await api("/api/core/audit");
    if (!res.runs || !res.runs.length) {
      list.innerHTML = `<div class="muted">${escapeHtml(st("no_history"))}</div>`;
      return;
    }
    list.innerHTML = res.runs
      .map(
        (r) => `
        <div class="history-row">
          <div>
            <strong>${escapeHtml(r.run_id)}</strong>
            <span class="pill">${escapeHtml(r.module_id || "core")}</span>
            <span class="pill">${escapeHtml(r.action.toUpperCase())}</span>
            <span class="pill">${escapeHtml(r.status)}</span>
            <div class="muted">${escapeHtml(r.node_count)} • ${escapeHtml(r.total_human)} • ${escapeHtml(r.created_at)}</div>
          </div>
          ${
            r.action === "trash" && r.status !== "restored"
              ? `<button type="button" class="ok-btn restore-run-btn" data-run="${escapeHtml(r.run_id)}">${escapeHtml(st("restore_btn"))}</button>`
              : ""
          }
        </div>`
      )
      .join("");
  } catch (err) {
    list.innerHTML = `
      <div class="error-banner" role="alert">
        <span>${escapeHtml(st("load_error"))}: ${escapeHtml(err.message)}</span>
        <button type="button" id="btn-retry-history">${escapeHtml(st("retry"))}</button>
      </div>`;
    $("btn-retry-history")?.addEventListener("click", loadHistory);
  }
}

function openHistoryModal() {
  openDialog($("history-modal"), $("btn-history-close"));
  loadHistory();
}

async function refreshCoreData() {
  const [modsRes, statsRes] = await Promise.all([
    api("/api/core/modules"),
    api("/api/core/stats"),
  ]);
  shellState.modules = modsRes.modules || [];
  shellState.coreStats = statsRes;
  if (modsRes.version) {
    $("shell-version").textContent = `Toolkit v${modsRes.version}`;
  }
  renderSidebar();
}

function buildModuleContext() {
  return {
    api,
    escapeHtml,
    formatDelta,
    getLang: () => shellState.lang,
    showToast,
    openTrashModal,
    openHistoryModal,
    openDialog,
    closeDialog,
    wireDialogCloseRestore,
    withPending,
    refreshShell: refreshCoreData,
  };
}

async function navigate() {
  const hash = (window.location.hash || "#/dashboard").replace(/^#\/?/, "");
  const route = hash || "dashboard";
  shellState.activeRoute = route;
  renderSidebar();

  if (shellState.activeModuleInstance && typeof shellState.activeModuleInstance.unmount === "function") {
    try {
      shellState.activeModuleInstance.unmount();
    } catch (_) {}
    shellState.activeModuleInstance = null;
  }

  const root = $("module-root");
  if (route === "dashboard") {
    try {
      await refreshCoreData();
      renderDashboard();
    } catch (err) {
      root.innerHTML = `
        <div class="error-banner" role="alert">
          <span>${escapeHtml(st("load_error"))}: ${escapeHtml(err.message)}</span>
          <button type="button" id="btn-retry-dash">${escapeHtml(st("retry"))}</button>
        </div>`;
      $("btn-retry-dash")?.addEventListener("click", navigate);
    }
    return;
  }

  const modMeta = shellState.modules.find((m) => m.id === route);
  if (!modMeta || !modMeta.entry_js || !modMeta.entry_js.startsWith("/modules/")) {
    window.location.hash = "#/dashboard";
    return;
  }

  updateTopbar(modLabel(modMeta));
  ensureModuleCss(modMeta.entry_css);
  root.innerHTML = `<div class="muted">${escapeHtml(st("loading_module"))} ${escapeHtml(modLabel(modMeta))}…</div>`;

  try {
    const imported = await import(modMeta.entry_js);
    const modImpl = imported.default;
    shellState.activeModuleInstance = modImpl;
    await modImpl.mount(root, buildModuleContext());
  } catch (err) {
    root.innerHTML = `
      <div class="error-banner" role="alert">
        <span>${escapeHtml(st("load_error"))}: ${escapeHtml(err.message)}</span>
        <button type="button" id="btn-retry-mod">${escapeHtml(st("retry"))}</button>
      </div>`;
    $("btn-retry-mod")?.addEventListener("click", navigate);
  }
}

/* Wire native <dialog> focus restoration */
wireDialogCloseRestore($("trash-modal"));
wireDialogCloseRestore($("history-modal"));
wireDialogCloseRestore($("restore-modal"));

/* Wire shell controls */
$("btn-theme").addEventListener("click", () => {
  shellState.theme = shellState.theme === "dark" ? "light" : "dark";
  localStorage.setItem("toolkit_theme", shellState.theme);
  applyThemeAndLang();
});

$("btn-lang").addEventListener("click", () => {
  shellState.lang = shellState.lang === "en" ? "pt" : "en";
  localStorage.setItem("toolkit_lang", shellState.lang);
  applyThemeAndLang();
  navigate();
});

$("btn-history").addEventListener("click", openHistoryModal);
$("btn-history-close").addEventListener("click", () => closeDialog($("history-modal")));

$("history-list").addEventListener("click", (e) => {
  const btn = e.target.closest(".restore-run-btn");
  if (!btn) return;
  const runId = btn.dataset.run;
  shellState.pendingRestoreRunId = runId;
  $("restore-summary").textContent = `${st("batch_label")}: ${runId}`;
  $("restore-confirm-input").value = "";
  $("btn-restore-exec").disabled = true;
  openDialog($("restore-modal"), $("restore-confirm-input"));
});

$("restore-confirm-input").addEventListener("input", (e) => {
  $("btn-restore-exec").disabled = e.target.value.trim() !== "SIM";
});

$("btn-restore-cancel").addEventListener("click", () => {
  closeDialog($("restore-modal"));
  shellState.pendingRestoreRunId = null;
});
$("btn-restore-x").addEventListener("click", () => {
  closeDialog($("restore-modal"));
  shellState.pendingRestoreRunId = null;
});

$("btn-restore-exec").addEventListener("click", () => {
  const runId = shellState.pendingRestoreRunId;
  if (!runId) return;
  withPending($("btn-restore-exec"), async () => {
    const res = await api(`/api/core/restore/${encodeURIComponent(runId)}`, {
      method: "POST",
      body: JSON.stringify({ confirm: $("restore-confirm-input").value.trim(), dry_run: false }),
    });
    closeDialog($("restore-modal"));
    shellState.pendingRestoreRunId = null;
    showToast(st("restored_toast").replace("{n}", res.restored_count).replace("{id}", runId));
    await loadHistory();
    await refreshCoreData();
    await navigate();
  });
});

$("trash-confirm-input").addEventListener("input", (e) => {
  $("btn-trash-exec").disabled = e.target.value.trim() !== "SIM";
});

$("btn-trash-cancel").addEventListener("click", () => closeDialog($("trash-modal")));
$("btn-trash-x").addEventListener("click", () => closeDialog($("trash-modal")));

$("btn-trash-dry").addEventListener("click", () => {
  const p = shellState.pendingTrash;
  if (!p) return;
  withPending($("btn-trash-dry"), async () => {
    const res = await api("/api/core/trash", {
      method: "POST",
      body: JSON.stringify({ node_ids: p.nodeIds, module_id: p.moduleId, confirm: "", dry_run: true }),
    });
    const box = $("trash-dry-result");
    box.textContent = `[DRY-RUN] ${res.count} (${res.total_human}). IDs: ${res.node_ids_preview.join(", ")}`;
    box.classList.remove("hidden");
  });
});

$("btn-trash-exec").addEventListener("click", () => {
  const p = shellState.pendingTrash;
  if (!p) return;
  withPending($("btn-trash-exec"), async () => {
    const res = await api("/api/core/trash", {
      method: "POST",
      body: JSON.stringify({
        node_ids: p.nodeIds,
        module_id: p.moduleId,
        confirm: $("trash-confirm-input").value.trim(),
        dry_run: false,
      }),
    });
    closeDialog($("trash-modal"));
    showToast(st("moved_toast").replace("{n}", res.count).replace("{id}", res.run_id));
    await refreshCoreData();
    if (typeof p.onSuccess === "function") await p.onSuccess(res);
  });
});

window.addEventListener("hashchange", navigate);

/* Init */
applyThemeAndLang();
refreshCoreData()
  .then(() => {
    if (!window.location.hash) {
      window.location.hash = "#/dashboard";
    } else {
      navigate();
    }
  })
  .catch((err) => {
    const root = $("module-root");
    root.innerHTML = `
      <div class="error-banner" role="alert">
        <span>${escapeHtml(st("load_error"))}: ${escapeHtml(err.message)}</span>
        <button type="button" id="btn-retry-init">${escapeHtml(st("retry"))}</button>
      </div>`;
    $("btn-retry-init")?.addEventListener("click", () => window.location.reload());
  });
