/**
 * background.js
 * Orquestador Manifest V3 multi-navegador para OpenSpeaker EQ.
 * - Motor A: Chromium (tabCapture + offscreen document).
 * - Motor B: Universal WebExtension (scripting + content/audioHook.js).
 */
(function () {
  'use strict';

  if (typeof importScripts === 'function' && !globalThis.OpenSpeakerExtApi) {
    importScripts('shared/browserApi.js', 'shared/eqCalculator.js');
  } else if (typeof importScripts === 'function' && !globalThis.OpenSpeakerEqCalculator) {
    importScripts('shared/eqCalculator.js');
  }

  const Api = globalThis.OpenSpeakerExtApi;
  const EqCalc = globalThis.OpenSpeakerEqCalculator;
  const ext = Api.ext;

  const STORAGE_SETTINGS_KEY = 'openspeaker_ext_settings_v1';
  const STORAGE_ACTIVE_TABS_KEY = 'openspeaker_ext_active_tabs_v1';

  const DEFAULT_SETTINGS = {
    speakerId: 'cat-compact-passive-radiator',
    customSpeakers: [],
    presetId: 'flat_target',
    userOffsetsDb: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    bassBoostPct: 0,
    vocalClarityPct: 0,
    safeLoudnessPct: 0,
    stereoWidthPct: 100,
    hpfEnabled: true,
    limiterEnabled: true,
    bypassed: false
  };

  let cachedCatalogSpeakers = null;

  async function loadSpeakersCatalog() {
    if (cachedCatalogSpeakers) return cachedCatalogSpeakers;
    try {
      const url = Api.runtimeGetURL('data/speakers.json');
      const res = await fetch(url);
      if (res && res.ok) {
        const json = await res.json();
        if (json && Array.isArray(json.speakers) && json.speakers.length > 0) {
          cachedCatalogSpeakers = json.speakers;
          return cachedCatalogSpeakers;
        }
      }
    } catch (_) {
      // Fallback embebido
    }
    cachedCatalogSpeakers = EqCalc.EMBEDDED_SPEAKERS.slice();
    return cachedCatalogSpeakers;
  }

  async function getSettings() {
    const res = await Api.storageGet(STORAGE_SETTINGS_KEY);
    const saved = res && res[STORAGE_SETTINGS_KEY] ? res[STORAGE_SETTINGS_KEY] : {};
    return {
      ...DEFAULT_SETTINGS,
      ...saved,
      userOffsetsDb: Array.isArray(saved.userOffsetsDb) && saved.userOffsetsDb.length === 10
        ? saved.userOffsetsDb
        : DEFAULT_SETTINGS.userOffsetsDb.slice(),
      customSpeakers: Array.isArray(saved.customSpeakers) ? saved.customSpeakers : []
    };
  }

  async function getActiveTabsMap() {
    const res = await Api.storageGet(STORAGE_ACTIVE_TABS_KEY);
    return (res && res[STORAGE_ACTIVE_TABS_KEY]) || {};
  }

  async function setActiveTabState(tabId, patch) {
    const map = await getActiveTabsMap();
    const key = String(tabId);
    if (patch === null) {
      delete map[key];
    } else {
      map[key] = {
        ...(map[key] || { enabled: false, corsBlocked: false }),
        ...patch
      };
    }
    await Api.storageSet({ [STORAGE_ACTIVE_TABS_KEY]: map });
    return map[key] || { enabled: false, corsBlocked: false };
  }

  async function updateTabBadge(tabId, enabled, bypassed) {
    if (!tabId || tabId < 0) return;
    if (enabled) {
      await Api.actionSetBadgeText({ tabId, text: bypassed ? 'BYP' : 'ON' });
      await Api.actionSetBadgeBackgroundColor({
        tabId,
        color: bypassed ? '#F59E0B' : '#22C55E'
      });
      await Api.actionSetBadgeTextColor({ tabId, color: '#052E16' });
    } else {
      await Api.actionSetBadgeText({ tabId, text: '' });
    }
  }

  async function buildDspPayload(settings, enabled) {
    const catalog = await loadSpeakersCatalog();
    const allSpeakers = [...settings.customSpeakers, ...catalog];
    const activeSpeaker = allSpeakers.find((s) => s.id === settings.speakerId) || allSpeakers[0];

    const dsp = EqCalc.calculateDspProfile(activeSpeaker, {
      presetId: settings.presetId,
      userOffsetsDb: settings.userOffsetsDb,
      bassBoostPct: settings.bassBoostPct,
      vocalClarityPct: settings.vocalClarityPct,
      safeLoudnessPct: settings.safeLoudnessPct
    });

    return {
      enabled: Boolean(enabled),
      bypassed: Boolean(settings.bypassed),
      hpfEnabled: settings.hpfEnabled !== false,
      limiterEnabled: settings.limiterEnabled !== false,
      stereoWidthPct: Number(settings.stereoWidthPct) || 100,
      speakerId: activeSpeaker.id,
      dsp
    };
  }

  async function startTabEqualization(tabId) {
    const settings = await getSettings();
    const payload = await buildDspPayload(settings, true);
    const mode = Api.detectEngineMode();

    if (mode === 'chromium-tabcapture') {
      await Api.ensureOffscreenDocument('offscreen.html');
      const streamId = await Api.tabCaptureGetMediaStreamId({ targetTabId: tabId });
      await Api.runtimeSendMessage({
        target: 'offscreen',
        type: 'START_TAB_CAPTURE',
        tabId,
        streamId,
        payload
      });
      const tabState = await setActiveTabState(tabId, { enabled: true, corsBlocked: false });
      await updateTabBadge(tabId, true, settings.bypassed);
      return tabState;
    }

    // Motor B: Universal WebExtension Hook (Firefox, LibreWolf, Floorp, Zen, Safari)
    await Api.scriptingExecute({
      target: { tabId, allFrames: true },
      files: [
        'shared/browserApi.js',
        'shared/eqCalculator.js',
        'shared/dspEngine.js',
        'content/audioHook.js'
      ]
    });

    const hookResult = await Api.tabsSendMessage(tabId, {
      target: 'content',
      type: 'APPLY_DSP',
      payload
    }).catch(() => ({ corsBlocked: false }));

    const tabState = await setActiveTabState(tabId, {
      enabled: true,
      corsBlocked: Boolean(hookResult && hookResult.corsBlocked)
    });
    await updateTabBadge(tabId, true, settings.bypassed);
    return tabState;
  }

  async function stopTabEqualization(tabId) {
    const mode = Api.detectEngineMode();
    if (mode === 'chromium-tabcapture') {
      await Api.runtimeSendMessage({
        target: 'offscreen',
        type: 'STOP_TAB_CAPTURE',
        tabId
      }).catch(() => {});
    } else {
      const settings = await getSettings();
      const payload = await buildDspPayload(settings, false);
      await Api.tabsSendMessage(tabId, {
        target: 'content',
        type: 'STOP_HOOK',
        payload
      }).catch(() => {});
    }
    await setActiveTabState(tabId, null);
    await updateTabBadge(tabId, false, false);
    return { enabled: false, corsBlocked: false };
  }

  async function broadcastSettingsUpdate(newSettings) {
    await Api.storageSet({ [STORAGE_SETTINGS_KEY]: newSettings });
    const map = await getActiveTabsMap();
    const activeTabIds = Object.keys(map)
      .filter((id) => map[id] && map[id].enabled)
      .map((id) => Number(id));

    if (activeTabIds.length === 0) return;

    const payload = await buildDspPayload(newSettings, true);
    const mode = Api.detectEngineMode();

    for (const tabId of activeTabIds) {
      await updateTabBadge(tabId, true, newSettings.bypassed);
      if (mode === 'chromium-tabcapture') {
        await Api.runtimeSendMessage({
          target: 'offscreen',
          type: 'UPDATE_TAB_DSP',
          tabId,
          payload
        }).catch(() => {});
      } else {
        await Api.tabsSendMessage(tabId, {
          target: 'content',
          type: 'APPLY_DSP',
          payload
        }).catch(() => {});
      }
    }
  }

  if (ext && ext.tabs && ext.tabs.onRemoved) {
    ext.tabs.onRemoved.addListener((tabId) => {
      stopTabEqualization(tabId).catch(() => {});
    });
  }

  if (ext && ext.tabs && ext.tabs.onUpdated) {
    ext.tabs.onUpdated.addListener((tabId, changeInfo) => {
      if (changeInfo.status !== 'complete') return;
      if (Api.detectEngineMode() !== 'universal-hook') return;
      getActiveTabsMap().then((map) => {
        const entry = map[String(tabId)];
        if (entry && entry.enabled) {
          startTabEqualization(tabId).catch(() => {});
        }
      }).catch(() => {});
    });
  }

  if (ext && ext.runtime && ext.runtime.onMessage) {
    ext.runtime.onMessage.addListener((msg, sender, sendResponse) => {
      if (!msg || msg.target === 'offscreen' || msg.target === 'content') {
        return false;
      }

      const handle = async () => {
        if (msg.type === 'GET_POPUP_STATE') {
          const [settings, speakers, activeTabs] = await Promise.all([
            getSettings(),
            loadSpeakersCatalog(),
            getActiveTabsMap()
          ]);
          const tabId = msg.tabId;
          const tabState = (tabId && activeTabs[String(tabId)]) || { enabled: false, corsBlocked: false };
          return {
            ok: true,
            engineMode: Api.detectEngineMode(),
            engineLabel: Api.getEngineLabel(),
            settings,
            speakers,
            tabState
          };
        }

        if (msg.type === 'TOGGLE_TAB_EQ') {
          const tabId = msg.tabId;
          if (!tabId) throw new Error('Pestaña activa no disponible');
          const tabState = msg.enable
            ? await startTabEqualization(tabId)
            : await stopTabEqualization(tabId);
          return { ok: true, tabState };
        }

        if (msg.type === 'UPDATE_SETTINGS') {
          await broadcastSettingsUpdate(msg.settings);
          return { ok: true };
        }

        if (msg.type === 'CORS_STATUS_REPORT' && sender && sender.tab && sender.tab.id) {
          const map = await getActiveTabsMap();
          if (map[String(sender.tab.id)] && map[String(sender.tab.id)].enabled) {
            await setActiveTabState(sender.tab.id, { corsBlocked: Boolean(msg.corsBlocked) });
          }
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
