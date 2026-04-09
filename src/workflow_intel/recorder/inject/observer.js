// Workflow Intel in-page observer.
// Injected via context.add_init_script — runs on every page/frame creation.
// Forwards user-input events to Python via the bound function `__wfi_emit`.
//
// ============================================================================
// Configuration
// ============================================================================
//
// `window.__wfi_config` is set by RecordingSession before this script runs.
// Recognized fields:
//   pierce_shadow_dom (bool, default false)
//     Walk every open shadow root in the document and attach the same
//     event listeners inside it. Required for Lightning Web Components
//     and any other web-component-based UI where events are scoped to
//     a shadow root and don't bubble to the document.
//
// ============================================================================
// Throttling
// ============================================================================
//
// `input` events fire on every keystroke and would flood the trace. We
// suppress repeated `input` events from the same target element if they
// occur within INPUT_THROTTLE_MS of the last one. `change` events are
// NOT throttled — they mark a definitive value commit (blur, picklist
// select, etc.) and the interpreter relies on them.
//
// ============================================================================
// Deduplication
// ============================================================================
//
// When shadow-DOM piercing is enabled, an event dispatched inside a
// shadow root and bubbling out as a composed event will be observed by
// BOTH the shadow-root listener AND the document-level listener. We use
// a per-event WeakSet to ensure each Event object is processed at most
// once. WeakSet auto-cleans on GC of the Event.

(function () {
  if (window.__wfi_installed) return;
  window.__wfi_installed = true;

  const config = window.__wfi_config || {};
  const PIERCE_SHADOW_DOM = config.pierce_shadow_dom === true;

  let seq = 0;
  function nextSeq() { return seq++; }

  // Per-element last-input timestamps for throttling.
  const INPUT_THROTTLE_MS = 200;
  const lastInputAt = new WeakMap();

  // Per-event dedup set. WeakSet auto-cleans when the Event object is GC'd.
  const seenEvents = new WeakSet();

  // Track shadow roots we've already attached to so we don't double-bind
  // on rapid MutationObserver callbacks.
  const attachedRoots = new WeakSet();

  function describe(el) {
    if (!el || el.nodeType !== 1) return null;
    let rect = { x: 0, y: 0, width: 0, height: 0 };
    try { rect = el.getBoundingClientRect(); } catch (_) {}

    const attrs = {};
    if (el.attributes) {
      for (const a of el.attributes) {
        if (!a || !a.name) continue;
        if (a.name === "style") continue;
        if (a.name.length > 64) continue;
        const v = a.value == null ? "" : String(a.value);
        attrs[a.name] = v.length > 256 ? v.slice(0, 256) : v;
      }
    }

    const get = (name) => (el.getAttribute ? el.getAttribute(name) : null);
    const text = (el.innerText || el.textContent || "").trim().slice(0, 200);
    const value = ("value" in el) ? String(el.value == null ? "" : el.value).slice(0, 500) : null;

    return {
      tag: el.tagName ? el.tagName.toLowerCase() : null,
      id: el.id || null,
      name: get("name"),
      type: get("type"),
      role: get("role"),
      aria_label: get("aria-label"),
      text: text || null,
      value: value,
      attributes: attrs,
      bounding_box: {
        x: Number(rect.x) || 0,
        y: Number(rect.y) || 0,
        w: Number(rect.width) || 0,
        h: Number(rect.height) || 0,
      },
    };
  }

  function emit(kind, target, extra) {
    const payload = {
      kind: kind,
      client_seq: nextSeq(),
      client_ts: Date.now(),
      url: (function () { try { return window.location.href; } catch (_) { return null; } })(),
      frame_url: (function () { try { return window.location.href; } catch (_) { return null; } })(),
      is_main_frame: (function () { try { return window.top === window.self; } catch (_) { return true; } })(),
      target: target ? describe(target) : null,
      extra: extra || {},
    };
    try {
      if (window.__wfi_emit) {
        // expose_function returns a Promise; we don't need to await.
        window.__wfi_emit(payload);
      }
    } catch (_) {
      // Swallow — recording must never break the page.
    }
  }

  // ==========================================================================
  // Event handlers — used both at document level and inside shadow roots
  // ==========================================================================

  function onClick(e) {
    if (seenEvents.has(e)) return;
    seenEvents.add(e);
    // Use composedPath()[0] when available so we get the actual element
    // inside the shadow root, not the host element. e.target re-points
    // to the host for composed events crossing shadow boundaries.
    const target = (e.composedPath && e.composedPath()[0]) || e.target;
    emit("CLICK", target, { button: e.button });
  }

  function onInput(e) {
    if (seenEvents.has(e)) return;
    seenEvents.add(e);
    const target = (e.composedPath && e.composedPath()[0]) || e.target;
    if (target) {
      const now = Date.now();
      const prev = lastInputAt.get(target);
      if (prev !== undefined && (now - prev) < INPUT_THROTTLE_MS) {
        lastInputAt.set(target, now);
        return;
      }
      lastInputAt.set(target, now);
    }
    emit("INPUT", target, {});
  }

  function onChange(e) {
    if (seenEvents.has(e)) return;
    seenEvents.add(e);
    const target = (e.composedPath && e.composedPath()[0]) || e.target;
    emit("CHANGE", target, {});
  }

  function onSubmit(e) {
    if (seenEvents.has(e)) return;
    seenEvents.add(e);
    const target = (e.composedPath && e.composedPath()[0]) || e.target;
    emit("SUBMIT", target, {});
  }

  function onKeydown(e) {
    if (e.key !== "Enter" && e.key !== "Tab" && e.key !== "Escape") return;
    if (seenEvents.has(e)) return;
    seenEvents.add(e);
    const target = (e.composedPath && e.composedPath()[0]) || e.target;
    emit("KEYDOWN", target, { key: e.key });
  }

  function attachListeners(root) {
    if (!root || attachedRoots.has(root)) return;
    attachedRoots.add(root);
    try {
      root.addEventListener("click", onClick, true);
      root.addEventListener("input", onInput, true);
      root.addEventListener("change", onChange, true);
      root.addEventListener("submit", onSubmit, true);
      root.addEventListener("keydown", onKeydown, true);
    } catch (_) {}
  }

  // Always attach to the document — this catches everything in the light DOM
  // and all composed events that escape shadow roots.
  attachListeners(document);

  // ==========================================================================
  // Shadow DOM piercing
  // ==========================================================================

  function pierceShadowRoots(root) {
    if (!PIERCE_SHADOW_DOM) return;
    if (!root) return;

    // If `root` itself has a shadowRoot (open), attach to it and recurse.
    let shadow = null;
    try { shadow = root.shadowRoot; } catch (_) {}
    if (shadow) {
      attachListeners(shadow);
      // Recurse into the shadow root's children.
      try {
        for (const child of shadow.querySelectorAll("*")) {
          pierceShadowRoots(child);
        }
      } catch (_) {}
      // Watch for new nodes added inside this shadow root.
      watchForNewShadowRoots(shadow);
    }
  }

  function pierceAll(node) {
    if (!PIERCE_SHADOW_DOM) return;
    if (!node) return;
    pierceShadowRoots(node);
    if (node.querySelectorAll) {
      try {
        for (const child of node.querySelectorAll("*")) {
          pierceShadowRoots(child);
        }
      } catch (_) {}
    }
  }

  function watchForNewShadowRoots(root) {
    if (!PIERCE_SHADOW_DOM) return;
    try {
      const observer = new MutationObserver(function (mutations) {
        for (const mut of mutations) {
          for (const node of mut.addedNodes) {
            if (node && node.nodeType === 1) {
              pierceAll(node);
            }
          }
        }
      });
      observer.observe(root, { childList: true, subtree: true });
    } catch (_) {}
  }

  if (PIERCE_SHADOW_DOM) {
    // Initial walk + observer setup. Document.documentElement is the
    // <html> root; pierceAll will recurse through every descendant
    // looking for open shadow roots.
    function start() {
      try {
        pierceAll(document.documentElement || document.body || document);
        watchForNewShadowRoots(document);
      } catch (_) {}
    }
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", start, { once: true });
    } else {
      start();
    }
  }
})();
