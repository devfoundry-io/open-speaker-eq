/**
 * content/audioHook.js
 * Motor B (Universal WebExtension para Firefox, LibreWolf, Zen, Floorp y Safari):
 * Se acopla de forma segura a elementos <audio> y <video> sin silenciar nunca
 * flujos bloqueados por políticas estrictas de CORS.
 */
(function () {
  'use strict';

  if (globalThis.__OPEN_SPEAKER_HOOK_INSTALLED__) {
    return;
  }
  globalThis.__OPEN_SPEAKER_HOOK_INSTALLED__ = true;

  const Api = globalThis.OpenSpeakerExtApi;
  const DspEngine = globalThis.OpenSpeakerExtDspEngine;
  const ext = Api && Api.ext;

  const hookedElements = new WeakMap();
  const activeRecords = new Set();

  let sharedCtx = null;
  let sharedEngine = null;
  let lastPayload = null;
  let isHookEnabled = false;
  let corsBlockedDetected = false;
  let observer = null;

  function ensureSharedEngine() {
    if (!sharedCtx) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      sharedCtx = new AudioCtx();
      sharedEngine = new DspEngine(sharedCtx);
    }
    return sharedEngine;
  }

  function isCrossOriginWithoutCors(mediaEl) {
    if (!mediaEl) return false;
    if (mediaEl.srcObject) return false;
    const rawSrc = mediaEl.currentSrc || mediaEl.src || '';
    if (!rawSrc) return false;
    if (rawSrc.startsWith('blob:') || rawSrc.startsWith('data:') || rawSrc.startsWith('mediastream:')) {
      return false;
    }
    try {
      const parsed = new URL(rawSrc, window.location.href);
      if (parsed.origin !== window.location.origin && !mediaEl.crossOrigin) {
        return true;
      }
    } catch (_) {
      return false;
    }
    return false;
  }

  function reportCorsState() {
    if (Api && Api.runtimeSendMessage) {
      Api.runtimeSendMessage({
        type: 'CORS_STATUS_REPORT',
        corsBlocked: corsBlockedDetected
      }).catch(() => {});
    }
  }

  function hookMediaElement(el) {
    if (!el || !isHookEnabled) return;

    if (hookedElements.has(el)) {
      const rec = hookedElements.get(el);
      if (lastPayload) {
        rec.engine.applyState(lastPayload);
        rec.engine.ensureRunning();
      }
      return;
    }

    // Evita silenciar videos externos sin cabecera CORS en Firefox/Safari
    if (isCrossOriginWithoutCors(el)) {
      if (!corsBlockedDetected) {
        corsBlockedDetected = true;
        reportCorsState();
      }
      return;
    }

    try {
      const engine = ensureSharedEngine();
      const source = sharedCtx.createMediaElementSource(el);
      source.connect(engine.inputBus);
      const record = { element: el, source, engine };
      hookedElements.set(el, record);
      activeRecords.add(record);
      if (lastPayload) {
        engine.applyState(lastPayload);
      }
      engine.ensureRunning();
    } catch (_) {
      // Si el navegador o sitio bloquea el acceso al elemento multimedia, dejamos el audio intacto
      if (!corsBlockedDetected) {
        corsBlockedDetected = true;
        reportCorsState();
      }
    }
  }

  function scanDocumentMedia() {
    if (!isHookEnabled) return;
    const mediaList = document.querySelectorAll('audio, video');
    mediaList.forEach((el) => hookMediaElement(el));
  }

  function startObserver() {
    if (observer || !document.documentElement) return;
    observer = new MutationObserver((mutations) => {
      if (!isHookEnabled) return;
      for (const mut of mutations) {
        mut.addedNodes.forEach((node) => {
          if (node.nodeType !== Node.ELEMENT_NODE) return;
          if (node.matches && node.matches('audio, video')) {
            hookMediaElement(node);
          } else if (node.querySelectorAll) {
            node.querySelectorAll('audio, video').forEach((child) => hookMediaElement(child));
          }
        });
      }
    });
    observer.observe(document.documentElement, { childList: true, subtree: true });
  }

  document.addEventListener('play', (event) => {
    if (!isHookEnabled) return;
    const target = event.target;
    if (target && (target.tagName === 'AUDIO' || target.tagName === 'VIDEO')) {
      hookMediaElement(target);
      if (sharedEngine) {
        sharedEngine.ensureRunning();
      }
    }
  }, true);

  if (ext && ext.runtime && ext.runtime.onMessage) {
    ext.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
      if (!msg || msg.target !== 'content') return false;

      if (msg.type === 'APPLY_DSP') {
        isHookEnabled = true;
        lastPayload = msg.payload;
        corsBlockedDetected = false;
        const engine = ensureSharedEngine();
        engine.applyState(lastPayload);
        engine.ensureRunning();
        scanDocumentMedia();
        startObserver();
        sendResponse({ ok: true, corsBlocked: corsBlockedDetected });
        return false;
      }

      if (msg.type === 'STOP_HOOK') {
        isHookEnabled = false;
        if (msg.payload) {
          lastPayload = { ...msg.payload, enabled: false, bypassed: true };
        } else if (lastPayload) {
          lastPayload = { ...lastPayload, enabled: false, bypassed: true };
        }
        if (sharedEngine && lastPayload) {
          sharedEngine.applyState(lastPayload);
        }
        activeRecords.forEach((rec) => {
          if (!rec.element.isConnected) {
            activeRecords.delete(rec);
          }
        });
        sendResponse({ ok: true });
        return false;
      }

      return false;
    });
  }
})();
