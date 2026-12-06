/**
 * offscreen.js
 * Motor A (Chromium): Captura múltiples pestañas de forma independiente
 * mediante chrome.tabCapture streamId y las procesa en segundo plano.
 */
(function () {
  'use strict';

  const Api = globalThis.OpenSpeakerExtApi;
  const DspEngine = globalThis.OpenSpeakerExtDspEngine;
  const ext = Api.ext;

  const activeTabSessions = new Map();

  async function startCaptureForTab(tabId, streamId, payload) {
    await stopCaptureForTab(tabId);

    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        mandatory: {
          chromeMediaSource: 'tab',
          chromeMediaSourceId: streamId
        }
      },
      video: false
    });

    const ctx = new AudioContext();
    const sourceNode = ctx.createMediaStreamSource(stream);
    const engine = new DspEngine(ctx);
    sourceNode.connect(engine.inputBus);
    engine.applyState(payload);
    await engine.ensureRunning();

    activeTabSessions.set(tabId, { stream, ctx, sourceNode, engine });
  }

  async function stopCaptureForTab(tabId) {
    const session = activeTabSessions.get(tabId);
    if (!session) return;
    activeTabSessions.delete(tabId);

    try {
      session.sourceNode.disconnect();
    } catch (_) {
      // Ignorar
    }

    if (session.stream) {
      session.stream.getTracks().forEach((track) => track.stop());
    }

    await session.engine.close();
  }

  if (ext && ext.runtime && ext.runtime.onMessage) {
    ext.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
      if (!msg || msg.target !== 'offscreen') return false;

      const handle = async () => {
        if (msg.type === 'START_TAB_CAPTURE') {
          await startCaptureForTab(msg.tabId, msg.streamId, msg.payload);
          return { ok: true };
        }
        if (msg.type === 'UPDATE_TAB_DSP') {
          const session = activeTabSessions.get(msg.tabId);
          if (session) {
            session.engine.applyState(msg.payload);
            await session.engine.ensureRunning();
          }
          return { ok: true };
        }
        if (msg.type === 'STOP_TAB_CAPTURE') {
          await stopCaptureForTab(msg.tabId);
          return { ok: true };
        }
        return { ok: false };
      };

      handle()
        .then((res) => sendResponse(res))
        .catch((err) => sendResponse({ ok: false, error: err && err.message ? err.message : String(err) }));

      return true;
    });
  }
})();
