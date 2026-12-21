(() => {
  const I18N = {
    pt: {
      app_title: "Amazon Photos Dedup",
      mode_grid: "Grelha",
      mode_queue: "Fila de Revisão",
      btn_history: "Histórico / Restaurar",
      btn_export: "Exportar to_trash.json",
      btn_trash: "Mover para Reciclagem",
      tier_all: "Todos",
      tier_exact: "Exatos MD5",
      tier_identical: "Idênticas pHash 0",
      tier_near: "Quase iguais 1–4",
      tier_different: "Diferentes 5+",
      tier_video: "Vídeos",
      st_all: "Ativos (Todos)",
      st_pending: "Por rever",
      st_selected: "Selecionados",
      st_ignored: "Ignorados",
      sort_savings: "Maior espaço poupado",
      sort_date: "Data mais recente",
      sort_dist: "Distância pHash",
      search_ph: "Pesquisar ficheiro...",
      btn_safe: "Auto: Idênticos",
      btn_all: "Auto: Todos",
      btn_clear: "Limpar",
      btn_undo: "Desfazer",
      cmp_side: "Lado a Lado",
      cmp_curtain: "Cortina",
      cmp_ab: "Alternar A/B (Espaço)",
      cmp_diff: "Mapa Diferenças",
      cmp_amp: "Amplificação",
      btn_reset_zoom: "Repor Zoom",
      cmp_hint: "Roda do rato: Zoom sincronizado • Arrastar: Pan • 1-4: Modos • Espaço: Alternar A/B • Esc: Fechar",
      keep_a: "Manter A (marcar B)",
      keep_b: "Manter B (marcar A)",
      not_dup: "Não é duplicado",
      unignore: "Restaurar para revisão",
      compare: "Comparar HD",
      keep_only: "Manter só esta",
      mark_trash: "Mover para Reciclagem",
      sharpest: "Mais nítida",
      lower_res: "Menor resolução",
      recommended: "Sugerida manter",
      trash_title: "Mover selecionadas para a Reciclagem",
      trash_safety: "Segurança: esta ação chama apenas ap.trash(). Nenhum ficheiro é eliminado permanentemente — podes restaurar a qualquer momento no painel Histórico / Restaurar.",
      trash_prompt: "Escreve SIM para confirmar:",
      btn_dry: "Simular (Dry-Run)",
      btn_cancel: "Cancelar",
      btn_confirm_trash: "Confirmar e Mover",
      history_title: "Histórico de Reciclagem & Restaurar",
      history_desc: "Cada lote movido para a Reciclagem fica registado em state.db e pode ser revertido via ap.restore().",
      empty: "Nenhum grupo corresponde aos filtros atuais.",
      reviewed: "Revistos",
      savings: "Poupança selecionada",
      potential: "Poupança potencial",
    },
    en: {
      app_title: "Amazon Photos Dedup",
      mode_grid: "Grid",
      mode_queue: "Review Queue",
      btn_history: "History / Restore",
      btn_export: "Export to_trash.json",
      btn_trash: "Move to Recycle Bin",
      tier_all: "All",
      tier_exact: "Exact MD5",
      tier_identical: "Identical pHash 0",
      tier_near: "Near 1–4",
      tier_different: "Different 5+",
      tier_video: "Videos",
      st_all: "Active (All)",
      st_pending: "Pending review",
      st_selected: "Selected",
      st_ignored: "Ignored",
      sort_savings: "Largest space saved",
      sort_date: "Most recent date",
      sort_dist: "pHash distance",
      search_ph: "Search filename...",
      btn_safe: "Auto: Identical",
      btn_all: "Auto: All",
      btn_clear: "Clear",
      btn_undo: "Undo",
      cmp_side: "Side by Side",
      cmp_curtain: "Curtain",
      cmp_ab: "Toggle A/B (Space)",
      cmp_diff: "Difference Map",
      cmp_amp: "Amplification",
      btn_reset_zoom: "Reset Zoom",
      cmp_hint: "Mouse wheel: Sync Zoom • Drag: Pan • 1-4: Modes • Space: Toggle A/B • Esc: Close",
      keep_a: "Keep A (trash B)",
      keep_b: "Keep B (trash A)",
      not_dup: "Not a duplicate",
      unignore: "Restore to review",
      compare: "Compare HD",
      keep_only: "Keep only this",
      mark_trash: "Move to Recycle Bin",
      sharpest: "Sharpest",
      lower_res: "Lower resolution",
      recommended: "Suggested keep",
      trash_title: "Move selected items to Recycle Bin",
      trash_safety: "Safety: this action ONLY calls ap.trash(). No file is permanently deleted — you can restore any batch from History / Restore.",
      trash_prompt: "Type SIM to confirm:",
      btn_dry: "Simulate (Dry-Run)",
      btn_cancel: "Cancel",
      btn_confirm_trash: "Confirm & Move",
      history_title: "Recycle Bin History & Restore",
      history_desc: "Every batch moved to Recycle Bin is logged in state.db and can be reverted via ap.restore().",
      empty: "No groups match the current filters.",
      reviewed: "Reviewed",
      savings: "Selected savings",
      potential: "Potential savings",
    },
  };

  const state = {
    lang: localStorage.getItem("dedup_lang") || "pt",
    theme: localStorage.getItem("dedup_theme") || "dark",
    mode: "grid", // "grid" | "queue"
    tier: "all",
    status: "all",
    sort: "savings",
    q: "",
    groups: [],
    stats: null,
    queueIndex: 0,
    undoStack: [], // { type: 'selections' | 'ignore', ... }
    cmp: {
      open: false,
      group: null,
      itemA: null,
      itemB: null,
      mode: "side", // side | curtain | ab | diff
      abShowB: false,
      curtainPct: 50,
      diffAmp: 4,
      zoom: 1,
      panX: 0,
      panY: 0,
      dragging: false,
      dragCurtain: false,
      lastX: 0,
      lastY: 0,
    },
  };

  const $ = (id) => document.getElementById(id);
  const t = (key) => (I18N[state.lang] && I18N[state.lang][key]) || key;

  function showToast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => el.classList.add("hidden"), 3000);
  }

  function applyThemeAndLang() {
    document.documentElement.setAttribute("data-theme", state.theme);
    $("btn-theme").textContent = state.theme === "dark" ? "☀️" : "🌙";
    $("btn-lang").textContent = state.lang.toUpperCase();
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const k = el.getAttribute("data-i18n");
      if (k && I18N[state.lang][k]) el.textContent = I18N[state.lang][k];
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      const k = el.getAttribute("data-i18n-placeholder");
      if (k && I18N[state.lang][k]) el.setAttribute("placeholder", I18N[state.lang][k]);
    });
    renderStats();
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...opts,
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

  async function refreshAll() {
    const params = new URLSearchParams({
      tier: state.tier,
      status: state.status,
      sort: state.sort,
      q: state.q,
    });
    const [stats, grpRes] = await Promise.all([
      api("/api/stats"),
      api(`/api/groups?${params.toString()}`),
    ]);
    state.stats = stats;
    state.groups = grpRes.groups || [];
    if (state.queueIndex >= state.groups.length) {
      state.queueIndex = Math.max(0, state.groups.length - 1);
    }
    renderStats();
    renderMain();
  }

  function renderStats() {
    const s = state.stats;
    if (!s) return;
    $("header-meta").textContent =
      `${s.total_photos} fotos • ${s.total_videos} vídeos • ${t("potential")}: ${s.potential_savings_human}`;
    const totalAll = s.groups_total + s.groups_ignored;
    const pct = totalAll > 0 ? Math.round((s.groups_reviewed / totalAll) * 100) : 0;
    $("progress-label").textContent = `${t("reviewed")} ${s.groups_reviewed} / ${totalAll} (${pct}%)`;
    $("savings-label").textContent = `${t("savings")}: ${s.selected_human} (${s.selected_count})`;
    $("progress-fill").style.width = `${pct}%`;
    $("btn-trash-open").textContent = `${t("btn_trash")} (${s.selected_count})`;

    const tiers = s.groups_by_tier || {};
    ["all", "exact", "identical", "near", "different", "video"].forEach((k) => {
      const el = $(`cnt-${k}`);
      if (el) el.textContent = tiers[k] ?? 0;
    });
    $("btn-undo").disabled = state.undoStack.length === 0;
  }

  function formatDelta(sec) {
    if (sec === null || sec === undefined) return "";
    if (sec === 0) return "+0s";
    if (sec < 60) return `+${sec}s`;
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `+${m}m${s}s`;
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderGroupCard(group, isQueue = false) {
    const letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
    const cardsHtml = group.items
      .map((it, idx) => {
        const letter = letters[idx] || String(idx + 1);
        const pills = [];
        pills.push(`<span class="pill">${escapeHtml(it.ext)}</span>`);
        pills.push(`<span class="pill">${escapeHtml(it.size_human)}</span>`);
        if (it.size_pct_diff < 0) {
          pills.push(`<span class="pill warn">${it.size_pct_diff}%</span>`);
        }
        if (it.width && it.height) {
          pills.push(`<span class="pill">${it.width}×${it.height}</span>`);
        }
        if (it.duration) {
          pills.push(`<span class="pill">⏱ ${it.duration}s</span>`);
        }
        if (it.delta_seconds !== null && it.delta_seconds !== undefined) {
          pills.push(`<span class="pill">${formatDelta(it.delta_seconds)}</span>`);
        }
        if (it.is_sharpest) {
          pills.push(`<span class="pill ok" title="Laplaciano: ${it.sharpness}">★ ${t("sharpest")}</span>`);
        } else if (it.sharpness !== null && it.sharpness !== undefined) {
          pills.push(`<span class="pill" title="Laplaciano">Nitidez ${it.sharpness}</span>`);
        }
        if (it.is_lower_res) {
          pills.push(`<span class="pill warn">⚠ ${t("lower_res")}</span>`);
        }
        if (it.phash_dist !== null && it.phash_dist !== undefined) {
          pills.push(`<span class="pill">pHash Δ${it.phash_dist}</span>`);
        }

        return `
          <div class="card ${it.selected ? "selected" : ""}" data-node="${escapeHtml(it.node_id)}">
            <div class="thumb-wrap" data-action="compare" data-group="${escapeHtml(group.group_id)}" data-idx="${idx}">
              <img src="${escapeHtml(it.thumb)}" loading="lazy" alt="${escapeHtml(it.name)}" onerror="this.style.opacity=0.2" />
              ${!it.suggested_remove ? `<span class="tag-keep">${t("recommended")}</span>` : ""}
              <span class="tag-letter">${letter}</span>
            </div>
            <div class="card-body">
              <div class="filename">${escapeHtml(it.name)}</div>
              <div class="pills-row">${pills.join("")}</div>
              <div class="info-row">${escapeHtml(it.date || it.day || "—")}</div>
              <div class="card-actions">
                <label class="check-label">
                  <input type="checkbox" class="sel-chk" data-group="${escapeHtml(group.group_id)}" data-node="${escapeHtml(it.node_id)}" ${it.selected ? "checked" : ""} />
                  <span>${t("mark_trash")}</span>
                </label>
                <button class="ok-btn" data-action="keep-only" data-group="${escapeHtml(group.group_id)}" data-node="${escapeHtml(it.node_id)}">${t("keep_only")}</button>
              </div>
            </div>
          </div>
        `;
      })
      .join("");

    const pairClass = group.items.length === 2 ? "pair" : "";
    const ignoreBtn = group.ignored
      ? `<button data-action="unignore" data-group="${escapeHtml(group.group_id)}">${t("unignore")}</button>`
      : `<button data-action="ignore" data-group="${escapeHtml(group.group_id)}">${t("not_dup")}</button>`;

    return `
      <section class="group ${group.ignored ? "ignored" : ""}" data-group="${escapeHtml(group.group_id)}">
        <div class="group-header">
          <div class="group-title">
            <span class="badge ${escapeHtml(group.tier)}">${escapeHtml(group.tier.toUpperCase())}</span>
            <strong>${escapeHtml(group.reason)}</strong>
            <span class="pill">${escapeHtml(group.day || "—")}</span>
            <span class="pill ok">💾 ${escapeHtml(group.savings_human)}</span>
          </div>
          <div class="group-actions">
            ${group.items.length >= 2 ? `<button class="accent-btn" data-action="compare" data-group="${escapeHtml(group.group_id)}" data-idx="0">🔍 ${t("compare")}</button>` : ""}
            ${ignoreBtn}
          </div>
        </div>
        <div class="cards ${pairClass}">${cardsHtml}</div>
      </section>
    `;
  }

  function renderMain() {
    const gridEl = $("grid-container");
    const queueEl = $("queue-container");

    if (state.mode === "grid") {
      gridEl.classList.remove("hidden");
      queueEl.classList.add("hidden");
      if (!state.groups.length) {
        gridEl.innerHTML = `<div class="empty-state">${t("empty")}</div>`;
        return;
      }
      gridEl.innerHTML = state.groups.map((g) => renderGroupCard(g, false)).join("");
    } else {
      gridEl.classList.add("hidden");
      queueEl.classList.remove("hidden");
      if (!state.groups.length) {
        queueEl.innerHTML = `<div class="empty-state">${t("empty")}</div>`;
        return;
      }
      const grp = state.groups[state.queueIndex] || state.groups[0];
      queueEl.innerHTML = `
        <div class="queue-bar">
          <div>
            <button id="q-prev" ${state.queueIndex <= 0 ? "disabled" : ""}>←</button>
            <strong style="margin: 0 10px;">${state.queueIndex + 1} / ${state.groups.length}</strong>
            <button id="q-next" ${state.queueIndex >= state.groups.length - 1 ? "disabled" : ""}>→</button>
          </div>
          <div class="shortcut-hints">
            <span><kbd>A</kbd> ${t("keep_a")}</span>
            <span><kbd>B</kbd> ${t("keep_b")}</span>
            <span><kbd>K</kbd> ${t("not_dup")}</span>
            <span><kbd>C</kbd> ${t("compare")}</span>
            <span><kbd>Z</kbd> ${t("btn_undo")}</span>
            <span><kbd>←</kbd><kbd>→</kbd></span>
          </div>
        </div>
        ${renderGroupCard(grp, true)}
      `;
      $("q-prev")?.addEventListener("click", () => moveQueue(-1));
      $("q-next")?.addEventListener("click", () => moveQueue(1));
    }
  }

  function moveQueue(delta) {
    if (!state.groups.length) return;
    state.queueIndex = Math.max(0, Math.min(state.groups.length - 1, state.queueIndex + delta));
    renderMain();
  }

  function findGroup(groupId) {
    return state.groups.find((g) => g.group_id === groupId);
  }

  async function updateSelections(group, itemsUpdate, recordUndo = true) {
    if (recordUndo && group) {
      const prev = group.items.map((it) => ({
        node_id: it.node_id,
        selected: !!it.selected,
        group_id: group.group_id,
      }));
      state.undoStack.push({ type: "selections", items: prev });
    }
    await api("/api/selections", {
      method: "POST",
      body: JSON.stringify({ items: itemsUpdate }),
    });
    await refreshAll();
  }

  async function keepOnly(groupId, keepNodeId, autoAdvance = false) {
    const group = findGroup(groupId);
    if (!group) return;
    const updates = group.items.map((it) => ({
      node_id: it.node_id,
      selected: it.node_id !== keepNodeId,
      group_id: group.group_id,
    }));
    await updateSelections(group, updates, true);
    if (autoAdvance && state.mode === "queue" && state.queueIndex < state.groups.length - 1) {
      state.queueIndex += 1;
      renderMain();
    }
  }

  async function ignoreGroup(groupId, autoAdvance = false) {
    const group = findGroup(groupId);
    if (!group) return;
    const prev = group.items.map((it) => ({
      node_id: it.node_id,
      selected: !!it.selected,
      group_id: group.group_id,
    }));
    state.undoStack.push({ type: "ignore", group_id: groupId, prevSelections: prev });
    await api(`/api/groups/${encodeURIComponent(groupId)}/ignore`, { method: "POST" });
    showToast(t("not_dup"));
    await refreshAll();
    if (autoAdvance && state.mode === "queue") {
      renderMain();
    }
  }

  async function unignoreGroup(groupId) {
    await api(`/api/groups/${encodeURIComponent(groupId)}/ignore`, { method: "DELETE" });
    await refreshAll();
  }

  async function performUndo() {
    const action = state.undoStack.pop();
    if (!action) return;
    if (action.type === "selections") {
      await api("/api/selections", {
        method: "POST",
        body: JSON.stringify({ items: action.items }),
      });
    } else if (action.type === "ignore") {
      await api(`/api/groups/${encodeURIComponent(action.group_id)}/ignore`, { method: "DELETE" });
      if (action.prevSelections && action.prevSelections.length) {
        await api("/api/selections", {
          method: "POST",
          body: JSON.stringify({ items: action.prevSelections }),
        });
      }
    }
    showToast("↶ " + t("btn_undo"));
    await refreshAll();
  }

  /* === Interactive Visual Comparator === */
  function hdUrl(nodeId) {
    return `/api/thumb/${encodeURIComponent(nodeId)}?width=1200`;
  }

  function openComparator(groupId, clickedIdx = 0) {
    const group = findGroup(groupId);
    if (!group || group.items.length < 2) return;
    const itemA = group.items[0];
    const itemB = group.items[clickedIdx === 0 ? 1 : clickedIdx] || group.items[1];
    Object.assign(state.cmp, {
      open: true,
      group,
      itemA,
      itemB,
      zoom: 1,
      panX: 0,
      panY: 0,
      abShowB: false,
      curtainPct: 50,
    });
    $("cmp-modal").classList.remove("hidden");
    renderComparator();
  }

  function closeComparator() {
    state.cmp.open = false;
    $("cmp-modal").classList.add("hidden");
  }

  function applyZoomTransform() {
    const { zoom, panX, panY } = state.cmp;
    $("zoom-pill").textContent = `Zoom ${zoom.toFixed(1)}×`;
    document.querySelectorAll("#cmp-stage .zoom-target").forEach((img) => {
      img.style.transform = `translate(${panX}px, ${panY}px) scale(${zoom})`;
    });
  }

  function renderComparator() {
    const { itemA, itemB, mode, abShowB, curtainPct, diffAmp } = state.cmp;
    if (!itemA || !itemB) return;

    document.querySelectorAll(".cmp-mode-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.mode === mode);
    });
    $("diff-amp-wrap").classList.toggle("hidden", mode !== "diff");
    $("diff-amp-val").textContent = `${diffAmp}×`;

    $("cmp-info-a").innerHTML = `<strong>A:</strong> ${escapeHtml(itemA.name)} — ${escapeHtml(itemA.size_human)} (${itemA.width}×${itemA.height}) ${itemA.is_sharpest ? "★" : ""}`;
    $("cmp-info-b").innerHTML = `<strong>B:</strong> ${escapeHtml(itemB.name)} — ${escapeHtml(itemB.size_human)} (${itemB.width}×${itemB.height}) ${itemB.is_sharpest ? "★" : ""}`;

    const srcA = hdUrl(itemA.node_id);
    const srcB = hdUrl(itemB.node_id);
    const stage = $("cmp-stage");

    if (mode === "side") {
      stage.innerHTML = `
        <div class="cmp-side-grid">
          <div class="cmp-pane">
            <span class="cmp-pane-label">A</span>
            <img class="zoom-target" src="${srcA}" alt="A" />
          </div>
          <div class="cmp-pane">
            <span class="cmp-pane-label">B</span>
            <img class="zoom-target" src="${srcB}" alt="B" />
          </div>
        </div>
      `;
    } else if (mode === "curtain") {
      stage.innerHTML = `
        <div class="cmp-overlay">
          <span class="cmp-pane-label">A | B</span>
          <img class="layer zoom-target" src="${srcA}" alt="A" />
          <img class="layer zoom-target" id="curtain-top" src="${srcB}" alt="B" style="clip-path: inset(0 0 0 ${curtainPct}%);" />
          <div class="curtain-divider" id="curtain-divider" style="left: ${curtainPct}%;">
            <div class="curtain-handle">↔</div>
          </div>
        </div>
      `;
    } else if (mode === "ab") {
      stage.innerHTML = `
        <div class="cmp-overlay">
          <span class="cmp-pane-label">${abShowB ? "B" : "A"} (Espaço)</span>
          <img class="layer zoom-target" src="${abShowB ? srcB : srcA}" alt="A/B" />
        </div>
      `;
    } else if (mode === "diff") {
      stage.innerHTML = `
        <div class="cmp-overlay" style="background:#000;">
          <span class="cmp-pane-label">Diff ${diffAmp}×</span>
          <img class="layer zoom-target" src="${srcA}" alt="A" />
          <img class="layer zoom-target" src="${srcB}" alt="B" style="mix-blend-mode: difference; filter: brightness(${diffAmp});" />
        </div>
      `;
    }
    applyZoomTransform();
  }

  /* === Event wiring === */
  document.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-action]");
    if (!btn) return;
    const action = btn.dataset.action;
    const groupId = btn.dataset.group;
    try {
      if (action === "compare") {
        openComparator(groupId, Number(btn.dataset.idx || 0));
      } else if (action === "keep-only") {
        await keepOnly(groupId, btn.dataset.node, true);
      } else if (action === "ignore") {
        await ignoreGroup(groupId, true);
      } else if (action === "unignore") {
        await unignoreGroup(groupId);
      }
    } catch (err) {
      showToast(`Erro: ${err.message}`);
    }
  });

  document.addEventListener("change", async (e) => {
    const chk = e.target.closest(".sel-chk");
    if (!chk) return;
    const group = findGroup(chk.dataset.group);
    try {
      await updateSelections(group, [
        { node_id: chk.dataset.node, selected: chk.checked, group_id: chk.dataset.group },
      ]);
    } catch (err) {
      showToast(`Erro: ${err.message}`);
    }
  });

  $("mode-grid").addEventListener("click", () => {
    state.mode = "grid";
    $("mode-grid").classList.add("active");
    $("mode-queue").classList.remove("active");
    renderMain();
  });

  $("mode-queue").addEventListener("click", () => {
    state.mode = "queue";
    $("mode-queue").classList.add("active");
    $("mode-grid").classList.remove("active");
    renderMain();
  });

  $("tier-tabs").addEventListener("click", (e) => {
    const tab = e.target.closest(".tab");
    if (!tab) return;
    document.querySelectorAll("#tier-tabs .tab").forEach((b) => b.classList.remove("active"));
    tab.classList.add("active");
    state.tier = tab.dataset.tier;
    state.queueIndex = 0;
    refreshAll();
  });

  $("filter-status").addEventListener("change", (e) => {
    state.status = e.target.value;
    state.queueIndex = 0;
    refreshAll();
  });

  $("filter-sort").addEventListener("change", (e) => {
    state.sort = e.target.value;
    refreshAll();
  });

  let searchTimer = null;
  $("search-input").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      state.q = e.target.value;
      state.queueIndex = 0;
      refreshAll();
    }, 200);
  });

  $("btn-suggest-safe").addEventListener("click", async () => {
    await api("/api/selections/bulk", { method: "POST", body: JSON.stringify({ preset: "safe" }) });
    showToast("Selecionadas cópias idênticas (MD5 + pHash 0).");
    await refreshAll();
  });

  $("btn-suggest-all").addEventListener("click", async () => {
    await api("/api/selections/bulk", { method: "POST", body: JSON.stringify({ preset: "all" }) });
    showToast("Selecionadas todas as sugestões.");
    await refreshAll();
  });

  $("btn-clear").addEventListener("click", async () => {
    await api("/api/selections/bulk", { method: "POST", body: JSON.stringify({ preset: "clear" }) });
    showToast("Seleção limpa.");
    await refreshAll();
  });

  $("btn-undo").addEventListener("click", () => performUndo());

  $("btn-theme").addEventListener("click", () => {
    state.theme = state.theme === "dark" ? "light" : "dark";
    localStorage.setItem("dedup_theme", state.theme);
    applyThemeAndLang();
  });

  $("btn-lang").addEventListener("click", () => {
    state.lang = state.lang === "pt" ? "en" : "pt";
    localStorage.setItem("dedup_lang", state.lang);
    applyThemeAndLang();
    renderMain();
  });

  $("btn-export").addEventListener("click", () => {
    window.location.href = "/api/export";
  });

  /* Comparator controls */
  document.querySelectorAll(".cmp-mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.cmp.mode = btn.dataset.mode;
      renderComparator();
    });
  });

  $("diff-amp").addEventListener("input", (e) => {
    state.cmp.diffAmp = Number(e.target.value);
    renderComparator();
  });

  $("btn-zoom-reset").addEventListener("click", () => {
    state.cmp.zoom = 1;
    state.cmp.panX = 0;
    state.cmp.panY = 0;
    applyZoomTransform();
  });

  $("btn-cmp-close").addEventListener("click", closeComparator);

  $("cmp-keep-a").addEventListener("click", async () => {
    if (!state.cmp.group || !state.cmp.itemA) return;
    await keepOnly(state.cmp.group.group_id, state.cmp.itemA.node_id, true);
    closeComparator();
  });

  $("cmp-keep-b").addEventListener("click", async () => {
    if (!state.cmp.group || !state.cmp.itemB) return;
    await keepOnly(state.cmp.group.group_id, state.cmp.itemB.node_id, true);
    closeComparator();
  });

  $("cmp-ignore").addEventListener("click", async () => {
    if (!state.cmp.group) return;
    await ignoreGroup(state.cmp.group.group_id, true);
    closeComparator();
  });

  const stage = $("cmp-stage");
  stage.addEventListener("wheel", (e) => {
    if (!state.cmp.open) return;
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
    state.cmp.zoom = Math.max(1, Math.min(8, state.cmp.zoom * factor));
    if (state.cmp.zoom === 1) {
      state.cmp.panX = 0;
      state.cmp.panY = 0;
    }
    applyZoomTransform();
  }, { passive: false });

  stage.addEventListener("mousedown", (e) => {
    if (e.target.closest("#curtain-divider")) {
      state.cmp.dragCurtain = true;
      return;
    }
    state.cmp.dragging = true;
    state.cmp.lastX = e.clientX;
    state.cmp.lastY = e.clientY;
  });

  window.addEventListener("mousemove", (e) => {
    if (!state.cmp.open) return;
    if (state.cmp.dragCurtain) {
      const rect = stage.getBoundingClientRect();
      const pct = Math.max(0, Math.min(100, ((e.clientX - rect.left) / rect.width) * 100));
      state.cmp.curtainPct = pct;
      const div = $("curtain-divider");
      const top = $("curtain-top");
      if (div) div.style.left = `${pct}%`;
      if (top) top.style.clipPath = `inset(0 0 0 ${pct}%)`;
      return;
    }
    if (state.cmp.dragging && state.cmp.zoom > 1) {
      state.cmp.panX += (e.clientX - state.cmp.lastX) / state.cmp.zoom;
      state.cmp.panY += (e.clientY - state.cmp.lastY) / state.cmp.zoom;
      state.cmp.lastX = e.clientX;
      state.cmp.lastY = e.clientY;
      applyZoomTransform();
    }
  });

  window.addEventListener("mouseup", () => {
    state.cmp.dragging = false;
    state.cmp.dragCurtain = false;
  });

  /* Keyboard shortcuts */
  window.addEventListener("keydown", async (e) => {
    if (e.target.matches("input, textarea, select")) return;

    if (state.cmp.open) {
      if (e.key === "Escape") closeComparator();
      else if (e.key === "1") { state.cmp.mode = "side"; renderComparator(); }
      else if (e.key === "2") { state.cmp.mode = "curtain"; renderComparator(); }
      else if (e.key === "3") { state.cmp.mode = "ab"; renderComparator(); }
      else if (e.key === "4") { state.cmp.mode = "diff"; renderComparator(); }
      else if (e.code === "Space") {
        e.preventDefault();
        state.cmp.mode = "ab";
        state.cmp.abShowB = !state.cmp.abShowB;
        renderComparator();
      }
      return;
    }

    if (e.key.toLowerCase() === "z") {
      await performUndo();
      return;
    }

    if (state.mode === "queue" && state.groups.length > 0) {
      const grp = state.groups[state.queueIndex];
      if (!grp) return;
      const k = e.key.toLowerCase();
      if (k === "arrowright") moveQueue(1);
      else if (k === "arrowleft") moveQueue(-1);
      else if (k === "a" && grp.items[0]) await keepOnly(grp.group_id, grp.items[0].node_id, true);
      else if (k === "b" && grp.items[1]) await keepOnly(grp.group_id, grp.items[1].node_id, true);
      else if (k === "k") await ignoreGroup(grp.group_id, true);
      else if (k === "c" || e.key === "Enter") openComparator(grp.group_id, 0);
    }
  });

  /* Trash Modal */
  $("btn-trash-open").addEventListener("click", () => {
    const s = state.stats;
    if (!s || s.selected_count === 0) {
      showToast("Nenhum item selecionado para mover para a Reciclagem.");
      return;
    }
    $("trash-summary").textContent = `${s.selected_count} ficheiros selecionados • Espaço a libertar: ${s.selected_human}`;
    $("trash-confirm-input").value = "";
    $("btn-trash-exec").disabled = true;
    $("trash-dry-result").classList.add("hidden");
    $("trash-modal").classList.remove("hidden");
  });

  $("trash-confirm-input").addEventListener("input", (e) => {
    $("btn-trash-exec").disabled = e.target.value.trim() !== "SIM";
  });

  $("btn-trash-cancel").addEventListener("click", () => {
    $("trash-modal").classList.add("hidden");
  });

  $("btn-trash-dry").addEventListener("click", async () => {
    try {
      const res = await api("/api/trash", {
        method: "POST",
        body: JSON.stringify({ confirm: "", dry_run: true }),
      });
      const box = $("trash-dry-result");
      box.textContent = `[DRY-RUN] ${res.count} ficheiros (${res.total_human}). Preview IDs: ${res.node_ids_preview.join(", ")}`;
      box.classList.remove("hidden");
    } catch (err) {
      showToast(`Erro: ${err.message}`);
    }
  });

  $("btn-trash-exec").addEventListener("click", async () => {
    try {
      const res = await api("/api/trash", {
        method: "POST",
        body: JSON.stringify({ confirm: $("trash-confirm-input").value.trim(), dry_run: false }),
      });
      $("trash-modal").classList.add("hidden");
      showToast(`Movidos ${res.count} ficheiros para a Reciclagem (${res.run_id}).`);
      await refreshAll();
    } catch (err) {
      showToast(`Erro: ${err.message}`);
    }
  });

  /* History / Restore Modal */
  async function loadHistory() {
    const res = await api("/api/audit");
    const list = $("history-list");
    if (!res.runs || !res.runs.length) {
      list.innerHTML = `<div class="muted">Nenhum lote registado ainda.</div>`;
      return;
    }
    list.innerHTML = res.runs
      .map(
        (r) => `
      <div class="history-row">
        <div>
          <strong>${escapeHtml(r.run_id)}</strong>
          <span class="pill">${escapeHtml(r.action.toUpperCase())}</span>
          <span class="pill">${escapeHtml(r.status)}</span>
          <div class="muted">${r.node_count} itens • ${escapeHtml(r.total_human)} • ${escapeHtml(r.created_at)}</div>
        </div>
        ${
          r.action === "trash" && r.status !== "restored"
            ? `<button class="ok-btn restore-run-btn" data-run="${escapeHtml(r.run_id)}">Restaurar (ap.restore)</button>`
            : ""
        }
      </div>
    `
      )
      .join("");
  }

  $("btn-history").addEventListener("click", async () => {
    $("history-modal").classList.remove("hidden");
    await loadHistory();
  });

  $("btn-history-close").addEventListener("click", () => {
    $("history-modal").classList.add("hidden");
  });

  $("history-list").addEventListener("click", async (e) => {
    const btn = e.target.closest(".restore-run-btn");
    if (!btn) return;
    const runId = btn.dataset.run;
    const ans = window.prompt(`Escreve SIM para restaurar o lote ${runId} da Reciclagem:`);
    if (!ans || ans.trim() !== "SIM") return;
    try {
      const res = await api(`/api/restore/${encodeURIComponent(runId)}`, {
        method: "POST",
        body: JSON.stringify({ confirm: "SIM", dry_run: false }),
      });
      showToast(`Restaurados ${res.restored_count} ficheiros (${runId}).`);
      await loadHistory();
      await refreshAll();
    } catch (err) {
      showToast(`Erro: ${err.message}`);
    }
  });

  /* Init */
  applyThemeAndLang();
  refreshAll();
})();
