/** Accessible 4-mode HD Visual Comparator using native <dialog>, Pointer Events, and keyboard slider. */

export function createComparator(
  container,
  { escapeHtml, t, signal, openDialog, closeDialog, wireDialogCloseRestore, onKeepOnly, onIgnore }
) {
  const q = (sel) => container.querySelector(sel);
  const dialogEl = q("#d-cmp-modal");
  const hdUrl = (nid) => `/api/core/thumb/${encodeURIComponent(nid)}?width=1200`;
  const letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";

  wireDialogCloseRestore(dialogEl);

  const cmp = {
    group: null,
    idxA: 0,
    idxB: 1,
    mode: "side",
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
  };

  function getItemA() { return cmp.group?.items[cmp.idxA] || null; }
  function getItemB() { return cmp.group?.items[cmp.idxB] || null; }

  function setZoom(nextZoom) {
    cmp.zoom = Math.max(1, Math.min(8, nextZoom));
    if (cmp.zoom === 1) {
      cmp.panX = 0;
      cmp.panY = 0;
    }
    applyZoomTransform();
  }

  function applyZoomTransform() {
    q("#d-zoom-pill").textContent = `${t("zoom_label")} ${cmp.zoom.toFixed(1)}×`;
    container.querySelectorAll("#d-cmp-stage .zoom-target").forEach((img) => {
      img.style.transform = `translate(${cmp.panX}px, ${cmp.panY}px) scale(${cmp.zoom})`;
    });
  }

  function updateCurtainPosition(pct) {
    cmp.curtainPct = Math.max(0, Math.min(100, pct));
    const div = q("#d-curtain-divider");
    const top = q("#d-curtain-top");
    if (div) {
      div.style.left = `${cmp.curtainPct}%`;
      div.setAttribute("aria-valuenow", String(Math.round(cmp.curtainPct)));
    }
    if (top) {
      top.style.clipPath = `inset(0 0 0 ${cmp.curtainPct}%)`;
    }
  }

  function renderPickers() {
    const wrap = q("#d-cmp-pickers");
    if (!cmp.group || cmp.group.items.length <= 2) {
      wrap.classList.add("hidden");
      wrap.innerHTML = "";
      return;
    }
    wrap.classList.remove("hidden");
    const opts = (selectedIdx) =>
      cmp.group.items
        .map((it, i) => {
          const l = letters[i] || String(i + 1);
          return `<option value="${i}" ${i === selectedIdx ? "selected" : ""}>${l}: ${escapeHtml(it.name)}</option>`;
        })
        .join("");
    wrap.innerHTML = `
      <select id="d-pick-a" aria-label="${escapeHtml(t("select_a"))}">${opts(cmp.idxA)}</select>
      <select id="d-pick-b" aria-label="${escapeHtml(t("select_b"))}">${opts(cmp.idxB)}</select>
    `;
    q("#d-pick-a").addEventListener("change", (e) => { cmp.idxA = Number(e.target.value); render(); });
    q("#d-pick-b").addEventListener("change", (e) => { cmp.idxB = Number(e.target.value); render(); });
  }

  function render() {
    const itemA = getItemA();
    const itemB = getItemB();
    if (!itemA || !itemB) return;

    const labelA = letters[cmp.idxA] || "A";
    const labelB = letters[cmp.idxB] || "B";
    const otherCount = Math.max(1, cmp.group.items.length - 1);

    container.querySelectorAll(".cmp-mode-btn").forEach((b) => {
      const act = b.dataset.mode === cmp.mode;
      b.classList.toggle("active", act);
      b.setAttribute("aria-pressed", act ? "true" : "false");
    });

    q("#d-diff-amp-wrap").classList.toggle("hidden", cmp.mode !== "diff");
    q("#d-diff-amp-val").textContent = `${cmp.diffAmp}×`;

    q("#d-cmp-info-a").innerHTML = `<strong>${escapeHtml(labelA)}:</strong> ${escapeHtml(itemA.name)} — ${escapeHtml(itemA.size_human)} (${escapeHtml(itemA.width)}×${escapeHtml(itemA.height)}) ${itemA.is_sharpest ? "★" : ""}`;
    q("#d-cmp-info-b").innerHTML = `<strong>${escapeHtml(labelB)}:</strong> ${escapeHtml(itemB.name)} — ${escapeHtml(itemB.size_human)} (${escapeHtml(itemB.width)}×${escapeHtml(itemB.height)}) ${itemB.is_sharpest ? "★" : ""}`;

    q("#d-cmp-keep-a").textContent =
      otherCount > 1
        ? t("keep_other_multi").replace("{letter}", labelA).replace("{n}", String(otherCount))
        : t("keep_a");
    q("#d-cmp-keep-b").textContent =
      otherCount > 1
        ? t("keep_other_multi").replace("{letter}", labelB).replace("{n}", String(otherCount))
        : t("keep_b");

    const srcA = hdUrl(itemA.node_id);
    const srcB = hdUrl(itemB.node_id);
    const stage = q("#d-cmp-stage");

    if (cmp.mode === "side") {
      stage.innerHTML = `
        <div class="cmp-side-grid">
          <div class="cmp-pane"><span class="cmp-pane-label">${escapeHtml(labelA)}</span><img class="zoom-target" src="${srcA}" alt="${escapeHtml(itemA.name)}" /></div>
          <div class="cmp-pane"><span class="cmp-pane-label">${escapeHtml(labelB)}</span><img class="zoom-target" src="${srcB}" alt="${escapeHtml(itemB.name)}" /></div>
        </div>`;
    } else if (cmp.mode === "curtain") {
      stage.innerHTML = `
        <div class="cmp-overlay">
          <span class="cmp-pane-label">${escapeHtml(labelA)} | ${escapeHtml(labelB)}</span>
          <img class="layer zoom-target" src="${srcA}" alt="${escapeHtml(itemA.name)}" />
          <img class="layer zoom-target" id="d-curtain-top" src="${srcB}" alt="${escapeHtml(itemB.name)}" style="clip-path:inset(0 0 0 ${cmp.curtainPct}%);" />
          <div class="curtain-divider" id="d-curtain-divider"
               role="slider" tabindex="0"
               aria-label="${escapeHtml(t("split_slider_label"))}"
               aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(cmp.curtainPct)}"
               style="left:${cmp.curtainPct}%;">
            <div class="curtain-handle" aria-hidden="true">↔</div>
          </div>
        </div>`;
    } else if (cmp.mode === "ab") {
      const activeItem = cmp.abShowB ? itemB : itemA;
      stage.innerHTML = `
        <div class="cmp-overlay">
          <span class="cmp-pane-label">${escapeHtml(cmp.abShowB ? labelB : labelA)} (Space)</span>
          <img class="layer zoom-target" src="${cmp.abShowB ? srcB : srcA}" alt="${escapeHtml(activeItem.name)}" />
        </div>`;
    } else if (cmp.mode === "diff") {
      stage.innerHTML = `
        <div class="cmp-overlay" style="background:#000;">
          <span class="cmp-pane-label">Diff ${escapeHtml(cmp.diffAmp)}×</span>
          <img class="layer zoom-target" src="${srcA}" alt="${escapeHtml(itemA.name)}" />
          <img class="layer zoom-target" src="${srcB}" alt="${escapeHtml(itemB.name)}" style="mix-blend-mode:difference;filter:brightness(${cmp.diffAmp});" />
        </div>`;
    }
    applyZoomTransform();
  }

  function open(group, clickedIdx = 0) {
    if (!group || group.items.length < 2) return;
    Object.assign(cmp, {
      group,
      idxA: 0,
      idxB: clickedIdx === 0 ? 1 : clickedIdx,
      zoom: 1,
      panX: 0,
      panY: 0,
      abShowB: false,
      curtainPct: 50,
    });
    renderPickers();
    openDialog(dialogEl, q("#d-cmp-close"));
    render();
  }

  function close() {
    closeDialog(dialogEl);
  }

  function handleKeydown(e) {
    if (!dialogEl.open) return false;
    const sliderFocused = e.target && e.target.id === "d-curtain-divider";
    if (sliderFocused) {
      if (e.key === "ArrowLeft") { e.preventDefault(); updateCurtainPosition(cmp.curtainPct - 5); return true; }
      if (e.key === "ArrowRight") { e.preventDefault(); updateCurtainPosition(cmp.curtainPct + 5); return true; }
      if (e.key === "Home") { e.preventDefault(); updateCurtainPosition(0); return true; }
      if (e.key === "End") { e.preventDefault(); updateCurtainPosition(100); return true; }
    }
    if (e.target.closest("input, select, textarea")) return true;
    if (e.key === "1") { cmp.mode = "side"; render(); }
    else if (e.key === "2") { cmp.mode = "curtain"; render(); }
    else if (e.key === "3") { cmp.mode = "ab"; render(); }
    else if (e.key === "4") { cmp.mode = "diff"; render(); }
    else if (e.key === "+" || e.key === "=") { setZoom(cmp.zoom * 1.25); }
    else if (e.key === "-") { setZoom(cmp.zoom / 1.25); }
    else if (e.code === "Space") { e.preventDefault(); cmp.mode = "ab"; cmp.abShowB = !cmp.abShowB; render(); }
    return true;
  }

  container.querySelectorAll(".cmp-mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => { cmp.mode = btn.dataset.mode; render(); }, { signal });
  });
  q("#d-diff-amp").addEventListener("input", (e) => { cmp.diffAmp = Number(e.target.value); render(); }, { signal });
  q("#d-zoom-in").addEventListener("click", () => setZoom(cmp.zoom * 1.25), { signal });
  q("#d-zoom-out").addEventListener("click", () => setZoom(cmp.zoom / 1.25), { signal });
  q("#d-zoom-reset").addEventListener("click", () => setZoom(1), { signal });
  q("#d-cmp-close").addEventListener("click", close, { signal });

  q("#d-cmp-keep-a").addEventListener("click", async () => {
    const itemA = getItemA();
    if (cmp.group && itemA) { await onKeepOnly(cmp.group.group_id, itemA.node_id); close(); }
  }, { signal });
  q("#d-cmp-keep-b").addEventListener("click", async () => {
    const itemB = getItemB();
    if (cmp.group && itemB) { await onKeepOnly(cmp.group.group_id, itemB.node_id); close(); }
  }, { signal });
  q("#d-cmp-ignore").addEventListener("click", async () => {
    if (cmp.group) { await onIgnore(cmp.group.group_id); close(); }
  }, { signal });

  const stage = q("#d-cmp-stage");
  stage.addEventListener("error", (e) => {
    if (e.target && e.target.tagName === "IMG") {
      const parent = e.target.parentElement;
      e.target.remove();
      if (parent && !parent.querySelector(".thumb-fallback")) {
        const fb = document.createElement("div");
        fb.className = "thumb-fallback";
        fb.textContent = t("preview_unavailable");
        parent.appendChild(fb);
      }
    }
  }, { capture: true, signal });

  stage.addEventListener("wheel", (e) => {
    if (!dialogEl.open) return;
    e.preventDefault();
    setZoom(cmp.zoom * (e.deltaY < 0 ? 1.15 : 1 / 1.15));
  }, { passive: false, signal });

  stage.addEventListener("pointerdown", (e) => {
    if (e.target.closest("#d-curtain-divider")) {
      cmp.dragCurtain = true;
      stage.setPointerCapture(e.pointerId);
      return;
    }
    cmp.dragging = true;
    cmp.lastX = e.clientX;
    cmp.lastY = e.clientY;
    stage.setPointerCapture(e.pointerId);
  }, { signal });

  stage.addEventListener("pointermove", (e) => {
    if (!dialogEl.open) return;
    if (cmp.dragCurtain) {
      const rect = stage.getBoundingClientRect();
      updateCurtainPosition(((e.clientX - rect.left) / rect.width) * 100);
      return;
    }
    if (cmp.dragging && cmp.zoom > 1) {
      cmp.panX += (e.clientX - cmp.lastX) / cmp.zoom;
      cmp.panY += (e.clientY - cmp.lastY) / cmp.zoom;
      cmp.lastX = e.clientX;
      cmp.lastY = e.clientY;
      applyZoomTransform();
    }
  }, { signal });

  stage.addEventListener("pointerup", () => {
    cmp.dragging = false;
    cmp.dragCurtain = false;
  }, { signal });

  return { open, close, handleKeydown };
}
