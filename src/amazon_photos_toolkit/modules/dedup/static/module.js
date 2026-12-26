/** Dedup Module ES entry point: exports { id, mount(container, ctx), unmount() }. */

import { DEDUP_I18N } from "./i18n.js";
import { createComparator } from "./comparator.js";

let abortCtrl = null;

export default {
  id: "dedup",

  async mount(container, ctx) {
    if (abortCtrl) abortCtrl.abort();
    abortCtrl = new AbortController();
    const { signal } = abortCtrl;
    const {
      api,
      escapeHtml,
      formatDelta,
      getLang,
      showToast,
      openTrashModal,
      openDialog,
      closeDialog,
      wireDialogCloseRestore,
      withPending,
      refreshShell,
    } = ctx;
    const t = (k) => (DEDUP_I18N[getLang()] && DEDUP_I18N[getLang()][k]) || k;

    const state = {
      mode: "grid",
      tier: "all",
      status: "all",
      sort: "savings",
      q: "",
      groups: [],
      stats: null,
      queueIndex: 0,
      undoStack: [],
    };

    container.innerHTML = `
      <section class="dedup-controls-card">
        <div class="dedup-top-row">
          <div class="mode-switch" role="group" aria-label="Review mode">
            <button id="d-mode-grid" type="button" class="active" aria-pressed="true">${escapeHtml(t("mode_grid"))}</button>
            <button id="d-mode-queue" type="button" aria-pressed="false">${escapeHtml(t("mode_queue"))}</button>
          </div>
          <div class="dedup-cta">
            <button id="d-export" type="button">${escapeHtml(t("btn_export"))}</button>
            <button id="d-trash-open" type="button" class="danger-btn" disabled>${escapeHtml(t("btn_trash"))} (0)</button>
          </div>
        </div>

        <div>
          <div class="progress-info">
            <span id="d-progress-label">—</span>
            <span id="d-savings-label">—</span>
          </div>
          <div class="progress-track" id="d-progress-track" role="progressbar" aria-label="${escapeHtml(t("reviewed"))}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">
            <div class="progress-fill" id="d-progress-fill" style="width:0%"></div>
          </div>
        </div>

        <div class="dedup-toolbar">
          <div class="tabs" id="d-tier-tabs" role="group" aria-label="Duplicate tiers">
            <button type="button" class="tab active" data-tier="all" aria-pressed="true">${escapeHtml(t("tier_all"))} <b id="dcnt-all">0</b></button>
            <button type="button" class="tab" data-tier="exact" aria-pressed="false">${escapeHtml(t("tier_exact"))} <b id="dcnt-exact">0</b></button>
            <button type="button" class="tab" data-tier="identical" aria-pressed="false">${escapeHtml(t("tier_identical"))} <b id="dcnt-identical">0</b></button>
            <button type="button" class="tab" data-tier="near" aria-pressed="false">${escapeHtml(t("tier_near"))} <b id="dcnt-near">0</b></button>
            <button type="button" class="tab" data-tier="different" aria-pressed="false">${escapeHtml(t("tier_different"))} <b id="dcnt-different">0</b></button>
            <button type="button" class="tab" data-tier="video" aria-pressed="false">${escapeHtml(t("tier_video"))} <b id="dcnt-video">0</b></button>
          </div>

          <div class="filters">
            <select id="d-filter-status" aria-label="Status">
              <option value="all">${escapeHtml(t("st_all"))}</option>
              <option value="pending">${escapeHtml(t("st_pending"))}</option>
              <option value="selected">${escapeHtml(t("st_selected"))}</option>
              <option value="ignored">${escapeHtml(t("st_ignored"))}</option>
            </select>
            <select id="d-filter-sort" aria-label="Sort">
              <option value="savings">${escapeHtml(t("sort_savings"))}</option>
              <option value="date">${escapeHtml(t("sort_date"))}</option>
              <option value="dist">${escapeHtml(t("sort_dist"))}</option>
            </select>
            <input type="search" id="dedup-search" aria-label="${escapeHtml(t("search_label"))}" placeholder="${escapeHtml(t("search_ph"))}" />
          </div>

          <div class="bulk-actions">
            <button id="d-suggest-safe" type="button">${escapeHtml(t("btn_safe"))}</button>
            <button id="d-suggest-all" type="button">${escapeHtml(t("btn_all"))}</button>
            <button id="d-clear" type="button">${escapeHtml(t("btn_clear"))}</button>
            <button id="d-undo" type="button" disabled><span aria-hidden="true">↶</span> ${escapeHtml(t("btn_undo"))}</button>
          </div>
        </div>
      </section>

      <div id="d-error-slot"></div>
      <div id="d-grid-container"></div>
      <div id="d-queue-container" class="hidden"></div>

      <dialog id="d-cmp-modal" class="cmp-dialog" aria-labelledby="d-cmp-title">
        <div class="cmp-shell">
          <div class="cmp-header">
            <h2 id="d-cmp-title" class="group-heading" style="position:absolute;left:-9999px;">${escapeHtml(t("cmp_title"))}</h2>
            <div class="cmp-modes" role="group" aria-label="Comparator modes">
              <button type="button" class="cmp-mode-btn active" data-mode="side" aria-pressed="true">1 ${escapeHtml(t("cmp_side"))}</button>
              <button type="button" class="cmp-mode-btn" data-mode="curtain" aria-pressed="false">2 ${escapeHtml(t("cmp_curtain"))}</button>
              <button type="button" class="cmp-mode-btn" data-mode="ab" aria-pressed="false">3 ${escapeHtml(t("cmp_ab"))}</button>
              <button type="button" class="cmp-mode-btn" data-mode="diff" aria-pressed="false">4 ${escapeHtml(t("cmp_diff"))}</button>
            </div>
            <div id="d-cmp-pickers" class="cmp-pickers hidden"></div>
            <div class="cmp-controls">
              <label id="d-diff-amp-wrap" class="hidden">
                ${escapeHtml(t("cmp_amp"))}: <b id="d-diff-amp-val">4×</b>
                <input type="range" id="d-diff-amp" min="1" max="12" value="4" step="1" />
              </label>
              <button id="d-zoom-out" type="button" aria-label="${escapeHtml(t("zoom_out"))}">−</button>
              <span class="pill" id="d-zoom-pill">${escapeHtml(t("zoom_label"))} 1.0×</span>
              <button id="d-zoom-in" type="button" aria-label="${escapeHtml(t("zoom_in"))}">+</button>
              <button id="d-zoom-reset" type="button">${escapeHtml(t("btn_reset_zoom"))}</button>
              <button id="d-cmp-close" type="button" aria-label="Close">✕</button>
            </div>
          </div>
          <div class="cmp-meta-bar">
            <div id="d-cmp-info-a" class="cmp-info"></div>
            <div id="d-cmp-info-b" class="cmp-info"></div>
          </div>
          <div id="d-cmp-stage" class="cmp-stage"></div>
          <div class="cmp-footer">
            <span class="muted">${escapeHtml(t("cmp_hint"))}</span>
            <div class="cmp-footer-actions">
              <button id="d-cmp-keep-a" type="button" class="ok-btn">${escapeHtml(t("keep_a"))}</button>
              <button id="d-cmp-keep-b" type="button" class="ok-btn">${escapeHtml(t("keep_b"))}</button>
              <button id="d-cmp-ignore" type="button">${escapeHtml(t("not_dup"))}</button>
            </div>
          </div>
        </div>
      </dialog>
    `;

    const q = (sel) => container.querySelector(sel);

    async function refreshAll() {
      const errorSlot = q("#d-error-slot");
      errorSlot.innerHTML = "";
      try {
        const params = new URLSearchParams({
          tier: state.tier,
          status: state.status,
          sort: state.sort,
          q: state.q,
        });
        const [stats, grpRes] = await Promise.all([
          api("/api/modules/dedup/stats"),
          api(`/api/modules/dedup/groups?${params.toString()}`),
        ]);
        state.stats = stats;
        state.groups = grpRes.groups || [];
        if (state.queueIndex >= state.groups.length) {
          state.queueIndex = Math.max(0, state.groups.length - 1);
        }
        renderStats();
        renderMain();
      } catch (err) {
        errorSlot.innerHTML = `
          <div class="error-banner" role="alert">
            <span>${escapeHtml(t("load_error"))}: ${escapeHtml(err.message)}</span>
            <button type="button" id="d-retry-load">${escapeHtml(t("retry"))}</button>
          </div>`;
        q("#d-retry-load")?.addEventListener("click", refreshAll);
      }
    }

    function renderStats() {
      const s = state.stats;
      if (!s) return;
      const totalAll = s.groups_total + s.groups_ignored;
      const pct = totalAll > 0 ? Math.round((s.groups_reviewed / totalAll) * 100) : 0;
      q("#d-progress-label").textContent = `${t("reviewed")} ${s.groups_reviewed} / ${totalAll} (${pct}%)`;
      q("#d-savings-label").textContent = `${t("savings")}: ${s.selected_human} (${s.selected_count})`;
      q("#d-progress-fill").style.width = `${pct}%`;
      q("#d-progress-track").setAttribute("aria-valuenow", String(pct));

      const trashBtn = q("#d-trash-open");
      trashBtn.textContent = `${t("btn_trash")} (${s.selected_count})`;
      trashBtn.disabled = s.selected_count === 0;

      const tiers = s.groups_by_tier || {};
      ["all", "exact", "identical", "near", "different", "video"].forEach((k) => {
        const el = q(`#dcnt-${k}`);
        if (el) el.textContent = tiers[k] ?? 0;
      });
      q("#d-undo").disabled = state.undoStack.length === 0;
    }

    function renderGroupCard(group) {
      const letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
      const cardsHtml = group.items
        .map((it, idx) => {
          const letter = letters[idx] || String(idx + 1);
          const pills = [
            `<span class="pill">${escapeHtml(it.ext)}</span>`,
            `<span class="pill">${escapeHtml(it.size_human)}</span>`,
          ];
          if (it.size_pct_diff < 0) pills.push(`<span class="pill warn">${escapeHtml(it.size_pct_diff)}%</span>`);
          if (it.width && it.height) pills.push(`<span class="pill">${escapeHtml(it.width)}×${escapeHtml(it.height)}</span>`);
          if (it.duration) pills.push(`<span class="pill"><span aria-hidden="true">⏱</span> ${escapeHtml(it.duration)}s</span>`);
          if (it.delta_seconds !== null && it.delta_seconds !== undefined) pills.push(`<span class="pill">${escapeHtml(formatDelta(it.delta_seconds))}</span>`);
          if (it.is_sharpest) pills.push(`<span class="pill ok" title="Laplacian: ${escapeHtml(it.sharpness)}"><span aria-hidden="true">★</span> ${escapeHtml(t("sharpest"))}</span>`);
          else if (it.sharpness !== null && it.sharpness !== undefined) pills.push(`<span class="pill">${escapeHtml(t("sharp_label"))} ${escapeHtml(it.sharpness)}</span>`);
          if (it.is_lower_res) pills.push(`<span class="pill warn"><span aria-hidden="true">⚠</span> ${escapeHtml(t("lower_res"))}</span>`);
          if (it.phash_dist !== null && it.phash_dist !== undefined) pills.push(`<span class="pill">pHash Δ${escapeHtml(it.phash_dist)}</span>`);

          return `
            <div class="card ${it.selected ? "selected" : ""}" data-card-node="${escapeHtml(it.node_id)}">
              <button type="button" class="thumb-wrap" data-action="compare"
                      data-group="${escapeHtml(group.group_id)}" data-idx="${idx}"
                      aria-label="${escapeHtml(t("compare"))}: ${escapeHtml(it.name)}">
                <img src="${escapeHtml(it.thumb)}" loading="lazy" alt="${escapeHtml(it.name)}" />
                ${!it.suggested_remove ? `<span class="tag-keep">${escapeHtml(t("recommended"))}</span>` : ""}
                <span class="tag-letter" aria-hidden="true">${letter}</span>
              </button>
              <div class="card-body">
                <div class="filename">${escapeHtml(it.name)}</div>
                <div class="pills-row">${pills.join("")}</div>
                <div class="info-row">${escapeHtml(it.date || it.day || "—")}</div>
                <div class="card-actions">
                  <label class="check-label">
                    <input type="checkbox" class="sel-chk" data-group="${escapeHtml(group.group_id)}" data-node="${escapeHtml(it.node_id)}" ${it.selected ? "checked" : ""} />
                    <span>${escapeHtml(t("mark_trash"))}</span>
                  </label>
                  <button type="button" class="ok-btn" data-action="keep-only" data-group="${escapeHtml(group.group_id)}" data-node="${escapeHtml(it.node_id)}">${escapeHtml(t("keep_only"))}</button>
                </div>
              </div>
            </div>`;
        })
        .join("");

      const pairClass = group.items.length === 2 ? "pair" : "";
      const ignoreBtn = group.ignored
        ? `<button type="button" data-action="unignore" data-group="${escapeHtml(group.group_id)}">${escapeHtml(t("unignore"))}</button>`
        : `<button type="button" data-action="ignore" data-group="${escapeHtml(group.group_id)}">${escapeHtml(t("not_dup"))}</button>`;

      return `
        <section class="group ${group.ignored ? "ignored" : ""}">
          <div class="group-header">
            <div class="group-title">
              <span class="badge ${escapeHtml(group.tier)}">${escapeHtml(group.tier.toUpperCase())}</span>
              <h2 class="group-heading">${escapeHtml(group.reason)}</h2>
              <span class="pill">${escapeHtml(group.day || "—")}</span>
              <span class="pill ok"><span aria-hidden="true">💾</span> ${escapeHtml(group.savings_human)}</span>
            </div>
            <div class="group-actions">
              ${group.items.length >= 2 ? `<button type="button" class="accent-btn" data-action="compare" data-group="${escapeHtml(group.group_id)}" data-idx="0"><span aria-hidden="true">🔍</span> ${escapeHtml(t("compare"))}</button>` : ""}
              ${ignoreBtn}
            </div>
          </div>
          <div class="cards ${pairClass}">${cardsHtml}</div>
        </section>`;
    }

    function renderMain() {
      const gridEl = q("#d-grid-container");
      const queueEl = q("#d-queue-container");
      if (state.mode === "grid") {
        gridEl.classList.remove("hidden");
        queueEl.classList.add("hidden");
        gridEl.innerHTML = state.groups.length
          ? state.groups.map((g) => renderGroupCard(g)).join("")
          : `<div class="empty-state">${escapeHtml(t("empty"))}</div>`;
      } else {
        gridEl.classList.add("hidden");
        queueEl.classList.remove("hidden");
        if (!state.groups.length) {
          queueEl.innerHTML = `<div class="empty-state">${escapeHtml(t("empty"))}</div>`;
          return;
        }
        const grp = state.groups[state.queueIndex] || state.groups[0];
        queueEl.innerHTML = `
          <div class="queue-bar">
            <div>
              <button id="d-q-prev" type="button" aria-label="${escapeHtml(t("prev_group"))}" ${state.queueIndex <= 0 ? "disabled" : ""}>←</button>
              <strong style="margin:0 10px;">${state.queueIndex + 1} / ${state.groups.length}</strong>
              <button id="d-q-next" type="button" aria-label="${escapeHtml(t("next_group"))}" ${state.queueIndex >= state.groups.length - 1 ? "disabled" : ""}>→</button>
            </div>
            <div class="shortcut-hints">
              <span><kbd>A</kbd> ${escapeHtml(t("keep_a"))}</span>
              <span><kbd>B</kbd> ${escapeHtml(t("keep_b"))}</span>
              <span><kbd>K</kbd> ${escapeHtml(t("not_dup"))}</span>
              <span><kbd>C</kbd> ${escapeHtml(t("compare"))}</span>
              <span><kbd>Z</kbd> ${escapeHtml(t("btn_undo"))}</span>
              <span><kbd>←</kbd><kbd>→</kbd></span>
            </div>
          </div>
          ${renderGroupCard(grp)}`;
        q("#d-q-prev")?.addEventListener("click", () => moveQueue(-1));
        q("#d-q-next")?.addEventListener("click", () => moveQueue(1));
      }
    }

    function moveQueue(delta) {
      if (!state.groups.length) return;
      state.queueIndex = Math.max(0, Math.min(state.groups.length - 1, state.queueIndex + delta));
      renderMain();
    }

    const findGroup = (groupId) => state.groups.find((g) => g.group_id === groupId);

    function snapshotAllSelections() {
      const items = [];
      for (const g of state.groups) {
        for (const it of g.items) {
          items.push({ node_id: it.node_id, selected: !!it.selected, group_id: g.group_id });
        }
      }
      return items;
    }

    async function updateSelections(group, itemsUpdate, recordUndo = true, inPlace = false) {
      if (recordUndo && group) {
        state.undoStack.push({
          type: "selections",
          items: group.items.map((it) => ({ node_id: it.node_id, selected: !!it.selected, group_id: group.group_id })),
        });
      }
      const res = await api("/api/modules/dedup/selections", {
        method: "POST",
        body: JSON.stringify({ items: itemsUpdate }),
      });

      if (inPlace && state.status === "all" && group) {
        // Update card styling & local state in place to preserve checkbox focus and prevent flicker
        for (const upd of itemsUpdate) {
          const item = group.items.find((it) => it.node_id === upd.node_id);
          if (item) item.selected = upd.selected;
          const card = container.querySelector(`.card[data-card-node="${CSS.escape(upd.node_id)}"]`);
          if (card) card.classList.toggle("selected", upd.selected);
        }
        state.stats = res.stats;
        renderStats();
      } else {
        await refreshAll();
      }
    }

    async function keepOnly(groupId, keepNodeId, autoAdvance = false) {
      const group = findGroup(groupId);
      if (!group) return;
      const updates = group.items.map((it) => ({
        node_id: it.node_id,
        selected: it.node_id !== keepNodeId,
        group_id: group.group_id,
      }));
      await updateSelections(group, updates, true, false);
      if (autoAdvance && state.mode === "queue") {
        // Only advance if the reviewed group is still at queueIndex (fixes skip bug when status === "pending")
        const stillAtIndex = state.groups[state.queueIndex]?.group_id === groupId;
        if (stillAtIndex && state.queueIndex < state.groups.length - 1) {
          state.queueIndex += 1;
          renderMain();
        }
      }
    }

    async function ignoreGroup(groupId, autoAdvance = false) {
      const group = findGroup(groupId);
      if (!group) return;
      state.undoStack.push({
        type: "ignore",
        group_id: groupId,
        prevSelections: group.items.map((it) => ({ node_id: it.node_id, selected: !!it.selected, group_id: group.group_id })),
      });
      await api(`/api/modules/dedup/groups/${encodeURIComponent(groupId)}/ignore`, { method: "POST" });
      showToast(t("not_dup"));
      await refreshAll();
      if (autoAdvance && state.mode === "queue") renderMain();
    }

    async function unignoreGroup(groupId) {
      await api(`/api/modules/dedup/groups/${encodeURIComponent(groupId)}/ignore`, { method: "DELETE" });
      await refreshAll();
    }

    async function performUndo() {
      const action = state.undoStack.pop();
      if (!action) return;
      if (action.type === "selections") {
        await api("/api/modules/dedup/selections", {
          method: "POST",
          body: JSON.stringify({ items: action.items }),
        });
      } else if (action.type === "ignore") {
        await api(`/api/modules/dedup/groups/${encodeURIComponent(action.group_id)}/ignore`, { method: "DELETE" });
        if (action.prevSelections?.length) {
          await api("/api/modules/dedup/selections", {
            method: "POST",
            body: JSON.stringify({ items: action.prevSelections }),
          });
        }
      }
      showToast("↶ " + t("btn_undo"));
      await refreshAll();
    }

    const comparator = createComparator(container, {
      escapeHtml,
      t,
      signal,
      openDialog,
      closeDialog,
      wireDialogCloseRestore,
      onKeepOnly: (gid, nid) => keepOnly(gid, nid, true),
      onIgnore: (gid) => ignoreGroup(gid, true),
    });

    container.addEventListener("error", (e) => {
      if (e.target && e.target.tagName === "IMG" && e.target.closest(".thumb-wrap")) {
        const wrap = e.target.closest(".thumb-wrap");
        e.target.remove();
        if (wrap && !wrap.querySelector(".thumb-fallback")) {
          const fb = document.createElement("span");
          fb.className = "thumb-fallback";
          fb.textContent = t("preview_unavailable");
          wrap.appendChild(fb);
        }
      }
    }, { capture: true, signal });

    container.addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-action]");
      if (!btn) return;
      const { action, group: groupId } = btn.dataset;
      try {
        if (action === "compare") comparator.open(findGroup(groupId), Number(btn.dataset.idx || 0));
        else if (action === "keep-only") await keepOnly(groupId, btn.dataset.node, true);
        else if (action === "ignore") await ignoreGroup(groupId, true);
        else if (action === "unignore") await unignoreGroup(groupId);
      } catch (err) {
        showToast(`${t("load_error")}: ${err.message}`);
      }
    }, { signal });

    container.addEventListener("change", async (e) => {
      const chk = e.target.closest(".sel-chk");
      if (!chk) return;
      try {
        await updateSelections(
          findGroup(chk.dataset.group),
          [{ node_id: chk.dataset.node, selected: chk.checked, group_id: chk.dataset.group }],
          true,
          true
        );
      } catch (err) {
        showToast(`${t("load_error")}: ${err.message}`);
      }
    }, { signal });

    q("#d-mode-grid").addEventListener("click", () => {
      state.mode = "grid";
      q("#d-mode-grid").classList.add("active");
      q("#d-mode-grid").setAttribute("aria-pressed", "true");
      q("#d-mode-queue").classList.remove("active");
      q("#d-mode-queue").setAttribute("aria-pressed", "false");
      renderMain();
    }, { signal });

    q("#d-mode-queue").addEventListener("click", () => {
      state.mode = "queue";
      q("#d-mode-queue").classList.add("active");
      q("#d-mode-queue").setAttribute("aria-pressed", "true");
      q("#d-mode-grid").classList.remove("active");
      q("#d-mode-grid").setAttribute("aria-pressed", "false");
      renderMain();
    }, { signal });

    q("#d-tier-tabs").addEventListener("click", (e) => {
      const tab = e.target.closest(".tab");
      if (!tab) return;
      container.querySelectorAll("#d-tier-tabs .tab").forEach((b) => {
        const act = b === tab;
        b.classList.toggle("active", act);
        b.setAttribute("aria-pressed", act ? "true" : "false");
      });
      state.tier = tab.dataset.tier;
      state.queueIndex = 0;
      refreshAll();
    }, { signal });

    q("#d-filter-status").addEventListener("change", (e) => { state.status = e.target.value; state.queueIndex = 0; refreshAll(); }, { signal });
    q("#d-filter-sort").addEventListener("change", (e) => { state.sort = e.target.value; refreshAll(); }, { signal });

    let searchTimer = null;
    q("#dedup-search").addEventListener("input", (e) => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => { state.q = e.target.value; state.queueIndex = 0; refreshAll(); }, 200);
    }, { signal });

    async function runBulkPreset(btn, preset, toastKey) {
      await withPending(btn, async () => {
        const snap = snapshotAllSelections();
        if (snap.length) state.undoStack.push({ type: "selections", items: snap });
        const res = await api("/api/modules/dedup/selections/bulk", {
          method: "POST",
          body: JSON.stringify({ preset }),
        });
        await refreshAll();
        showToast(t(toastKey).replace("{n}", String(res.stats?.selected_count ?? 0)));
      });
    }

    q("#d-suggest-safe").addEventListener("click", () => runBulkPreset(q("#d-suggest-safe"), "safe", "bulk_safe_toast"), { signal });
    q("#d-suggest-all").addEventListener("click", () => runBulkPreset(q("#d-suggest-all"), "all", "bulk_all_toast"), { signal });
    q("#d-clear").addEventListener("click", () => runBulkPreset(q("#d-clear"), "clear", "bulk_clear_toast"), { signal });

    q("#d-undo").addEventListener("click", () => withPending(q("#d-undo"), performUndo), { signal });

    q("#d-export").addEventListener("click", () => {
      withPending(q("#d-export"), async () => {
        const payload = await api("/api/modules/dedup/export");
        const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "to_trash.json";
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        showToast(t("export_done"));
      });
    }, { signal });

    q("#d-trash-open").addEventListener("click", () => {
      withPending(q("#d-trash-open"), async () => {
        const s = state.stats;
        if (!s || s.selected_count === 0) return;
        const selRes = await api("/api/modules/dedup/selected-ids");
        openTrashModal({
          nodeIds: selRes.node_ids,
          moduleId: "dedup",
          summaryText: t("trash_summary").replace("{n}", String(s.selected_count)).replace("{size}", s.selected_human),
          onSuccess: async () => {
            await refreshAll();
            await refreshShell();
          },
        });
      });
    }, { signal });

    window.addEventListener("keydown", async (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (document.querySelector("dialog[open]")) {
        comparator.handleKeydown(e);
        return;
      }
      if (e.target.closest("input, textarea, select, button, a, [role='slider']")) return;
      if (e.key.toLowerCase() === "z") { await performUndo(); return; }
      if (state.mode === "queue" && state.groups.length > 0) {
        const grp = state.groups[state.queueIndex];
        if (!grp) return;
        const k = e.key.toLowerCase();
        if (k === "arrowright") moveQueue(1);
        else if (k === "arrowleft") moveQueue(-1);
        else if (k === "a" && grp.items[0]) await keepOnly(grp.group_id, grp.items[0].node_id, true);
        else if (k === "b" && grp.items[1]) await keepOnly(grp.group_id, grp.items[1].node_id, true);
        else if (k === "k") await ignoreGroup(grp.group_id, true);
        else if (k === "c") comparator.open(grp, 0);
      }
    }, { signal });

    await refreshAll();
  },

  unmount() {
    if (abortCtrl) {
      abortCtrl.abort();
      abortCtrl = null;
    }
  },
};
