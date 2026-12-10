/**
 * background.js
 * Orquestador Manifest V3 v2.0 multi-navegador para OpenSpeaker EQ.
 * - Motor A: Chromium (tabCapture + offscreen document).
 * - Motor B: Universal WebExtension (scripting + content/audioHook.js).
 * - Incluye Auto-Sitio por dominio, Posición Acústica, Notch, Mono -3 dB,
 *   Comparador Loudness-Matched y Sleep Timer con fade-out de 5 s.
 */
(function () {
  'use strict';

  if (typeof importScripts === 'function') {
    if (!globalThis.OpenSpeakerExtApi) {
      importScripts('shared/browserApi.js');
    }
    if (!globalThis.EqCalc && !globalThis.OpenSpeakerEqCalculator) {
      importScripts('shared/eqCalculator.js');
    }
  }

  const Api =
    (typeof globalThis !== 'undefined' && globalThis.OpenSpeakerExtApi) ||
    (typeof self !== 'undefined' && self.OpenSpeakerExtApi) ||
    undefined;

  function resolveEqCalc() {
    const calc =
      (typeof globalThis !== 'undefined' && (globalThis.EqCalc || globalThis.OpenSpeakerEqCalculator)) ||
      (typeof window !== 'undefined' && (window.EqCalc || window.OpenSpeakerEqCalculator)) ||
      (typeof self !== 'undefined' && (self.EqCalc || self.OpenSpeakerEqCalculator)) ||
      undefined;
    if (!calc || typeof calc.calculateDspProfile !== 'function') {
      console.error('[OpenSpeaker EQ][background] EqCalc.calculateDspProfile no está disponible en este contexto.');
      return null;
    }
    return calc;
  }

  const EqCalc = resolveEqCalc();
  const ext = Api && Api.ext;

  const STORAGE_SETTINGS_KEY = 'openspeaker_ext_settings_v1';
  const STORAGE_ACTIVE_TABS_KEY = 'openspeaker_ext_active_tabs_v1';
  const STORAGE_SITE_PROFILES_KEY = 'openspeaker_ext_site_profiles_v1';

  const DEFAULT_SETTINGS = {
    speakerId: 'cat-compact-passive-radiator',
    customSpeakers: [],
    presetId: 'flat_target',
    userOffsetsDb: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    bassBoostPct: 0,
    vocalClarityPct: 0,
    safeLoudnessPct: 0,
    stereoWidthPct: 100,
    tabVolumePct: 100,
    hpfEnabled: true,
    limiterEnabled: true,
    bypassed: false,
    placementMode: 'free',
    fitMode: 'sealed',
    crossfeedEnabled: null,
    sibilanceGuardEnabled: null,
    sibilanceGuardHz: null,
    sibilanceCutDb: -3.5,
    notchFilters: [],
    monoMode: false,
    balanceLr: 0,
    swapLr: false,
    invertPolarity: false,
    loudnessMatch: true
  };

  let cachedCatalogSpeakers = null;
  const sleepTimerState = {
    endsAt: 0,
    fadeTimerId: null,
    stopTimerId: null,
    fadeActive: false
  };

  function extractHostname(rawUrl) {
    if (!rawUrl || typeof rawUrl !== 'string') return '';
    try {
      const parsed = new URL(rawUrl);
      if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
        return '';
      }
      return (parsed.hostname || '').replace(/^www\./i, '').toLowerCase();
    } catch (_) {
      return '';
    }
  }

  function normalizeSettings(raw) {
    const saved = raw && typeof raw === 'object' ? raw : {};
    const validPlacements = new Set(['free', 'wall', 'corner', 'outdoor']);
    const placementMode = validPlacements.has(saved.placementMode) ? saved.placementMode : 'free';
    const validFits = new Set(['sealed', 'loose', 'fabric-open', 'commute']);
    const fitMode = validFits.has(saved.fitMode) ? saved.fitMode : 'sealed';
    const eqCalc = EqCalc || resolveEqCalc();
    const notches = eqCalc && typeof eqCalc.normalizeNotchFilters === 'function'
      ? eqCalc.normalizeNotchFilters(saved.notchFilters)
      : [];

    const rawSibHz = saved.sibilanceGuardHz;
    const sibilanceGuardHz = (rawSibHz === null || rawSibHz === undefined || rawSibHz === '')
      ? null
      : Math.max(4500, Math.min(10000, Number(rawSibHz) || 6800));
    const rawSibCut = saved.sibilanceCutDb;
    const sibilanceCutDb = (rawSibCut === null || rawSibCut === undefined || Number.isNaN(Number(rawSibCut)))
      ? -3.5
      : Math.max(-8, Math.min(0, Number(rawSibCut)));

    return {
      ...DEFAULT_SETTINGS,
      ...saved,
      userOffsetsDb: Array.isArray(saved.userOffsetsDb) && saved.userOffsetsDb.length === 10
        ? saved.userOffsetsDb.map((v) => Number(v) || 0)
        : DEFAULT_SETTINGS.userOffsetsDb.slice(),
      customSpeakers: Array.isArray(saved.customSpeakers) ? saved.customSpeakers : [],
      tabVolumePct: Math.max(
        0,
        Math.min(150, Number(saved.tabVolumePct !== undefined ? saved.tabVolumePct : 100))
      ),
      placementMode,
      fitMode,
      crossfeedEnabled: saved.crossfeedEnabled === null || saved.crossfeedEnabled === undefined
        ? null
        : Boolean(saved.crossfeedEnabled),
      sibilanceGuardEnabled: saved.sibilanceGuardEnabled === null || saved.sibilanceGuardEnabled === undefined
        ? null
        : Boolean(saved.sibilanceGuardEnabled),
      sibilanceGuardHz,
      sibilanceCutDb,
      notchFilters: notches.map((n) => ({ fc: n.fc, gainDb: n.gainDb, q: n.q })),
      monoMode: Boolean(saved.monoMode),
      balanceLr: Math.max(-100, Math.min(100, Number(saved.balanceLr) || 0)),
      swapLr: Boolean(saved.swapLr),
      invertPolarity: Boolean(saved.invertPolarity),
      loudnessMatch: saved.loudnessMatch !== false
    };
  }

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
    const eqCalc = EqCalc || resolveEqCalc();
    cachedCatalogSpeakers = eqCalc && Array.isArray(eqCalc.EMBEDDED_SPEAKERS)
      ? eqCalc.EMBEDDED_SPEAKERS.slice()
      : [];
    return cachedCatalogSpeakers;
  }

  async function getSettings() {
    const res = await Api.storageGet(STORAGE_SETTINGS_KEY);
    return normalizeSettings(res && res[STORAGE_SETTINGS_KEY]);
  }

  async function getSiteProfilesMap() {
    const res = await Api.storageGet(STORAGE_SITE_PROFILES_KEY);
    return (res && res[STORAGE_SITE_PROFILES_KEY]) || {};
  }

  async function saveSiteProfile(hostname, settings) {
    if (!hostname) return;
    const map = await getSiteProfilesMap();
    map[hostname] = {
      speakerId: settings.speakerId,
      presetId: settings.presetId,
      userOffsetsDb: settings.userOffsetsDb.slice(),
      bassBoostPct: Number(settings.bassBoostPct) || 0,
      vocalClarityPct: Number(settings.vocalClarityPct) || 0,
      safeLoudnessPct: Number(settings.safeLoudnessPct) || 0,
      stereoWidthPct: Number(settings.stereoWidthPct) || 100,
      tabVolumePct: Number(settings.tabVolumePct !== undefined ? settings.tabVolumePct : 100),
      hpfEnabled: settings.hpfEnabled !== false,
      limiterEnabled: settings.limiterEnabled !== false,
      placementMode: settings.placementMode || 'free',
      fitMode: settings.fitMode || 'sealed',
      crossfeedEnabled: settings.crossfeedEnabled ?? null,
      sibilanceGuardEnabled: settings.sibilanceGuardEnabled ?? null,
      sibilanceGuardHz: settings.sibilanceGuardHz ?? null,
      sibilanceCutDb: settings.sibilanceCutDb ?? -3.5,
      notchFilters: Array.isArray(settings.notchFilters) ? settings.notchFilters.slice(0, 4) : [],
      monoMode: Boolean(settings.monoMode),
      balanceLr: Number(settings.balanceLr) || 0,
      swapLr: Boolean(settings.swapLr),
      invertPolarity: Boolean(settings.invertPolarity),
      loudnessMatch: settings.loudnessMatch !== false,
      updatedAt: Date.now()
    };
    await Api.storageSet({ [STORAGE_SITE_PROFILES_KEY]: map });
  }

  async function removeSiteProfile(hostname) {
    if (!hostname) return;
    const map = await getSiteProfilesMap();
    if (map[hostname]) {
      delete map[hostname];
      await Api.storageSet({ [STORAGE_SITE_PROFILES_KEY]: map });
    }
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

  async function getTabInfoSafe(tabId) {
    if (!tabId || !ext || !ext.tabs || !ext.tabs.get) return null;
    try {
      return await new Promise((resolve) => {
        const res = ext.tabs.get(tabId, (tab) => {
          if (ext.runtime && ext.runtime.lastError) {
            resolve(null);
          } else {
            resolve(tab || null);
          }
        });
        if (res && typeof res.then === 'function') {
          res.then(resolve).catch(() => resolve(null));
        }
      });
    } catch (_) {
      return null;
    }
  }

  async function buildDspPayload(settings, enabled, extraOptions) {
    const catalog = await loadSpeakersCatalog();
    const allSpeakers = [...settings.customSpeakers, ...catalog];
    const activeSpeaker = allSpeakers.find((s) => s.id === settings.speakerId) || allSpeakers[0];

    const eqCalc = EqCalc || resolveEqCalc();
    if (!eqCalc) {
      throw new Error('Motor matemático EqCalc no cargado en background.');
    }

    const deviceClass = typeof eqCalc.inferDeviceClass === 'function'
      ? eqCalc.inferDeviceClass(activeSpeaker)
      : (activeSpeaker && activeSpeaker.deviceClass === 'headphone' ? 'headphone' : 'speaker');

    const dsp = eqCalc.calculateDspProfile(activeSpeaker, {
      deviceClass,
      presetId: settings.presetId,
      userOffsetsDb: settings.userOffsetsDb,
      bassBoostPct: settings.bassBoostPct,
      vocalClarityPct: settings.vocalClarityPct,
      safeLoudnessPct: settings.safeLoudnessPct,
      placementMode: settings.placementMode,
      fitMode: settings.fitMode,
      crossfeedEnabled: settings.crossfeedEnabled,
      sibilanceGuardEnabled: settings.sibilanceGuardEnabled,
      sibilanceGuardHz: settings.sibilanceGuardHz,
      sibilanceCutDb: settings.sibilanceCutDb,
      notchFilters: settings.notchFilters,
      monoMode: settings.monoMode,
      balanceLr: (Number(settings.balanceLr) || 0) / 100,
      swapLr: settings.swapLr,
      invertPolarity: settings.invertPolarity
    });

    let wetTrimLinear = 1.0;
    let dryTrimLinear = 1.0;
    if (settings.loudnessMatch !== false && typeof eqCalc.computeLoudnessMatchedLinear === 'function') {
      const trims = eqCalc.computeLoudnessMatchedLinear({
        wet: { dsp, hpfEnabled: settings.hpfEnabled !== false },
        bypass: { bypassed: true }
      });
      wetTrimLinear = trims.wet || 1.0;
      dryTrimLinear = trims.bypass || 1.0;
    }

    const extra = extraOptions || {};
    return {
      enabled: Boolean(enabled),
      bypassed: Boolean(settings.bypassed),
      hpfEnabled: settings.hpfEnabled !== false,
      limiterEnabled: settings.limiterEnabled !== false,
      stereoWidthPct: Number(settings.stereoWidthPct) || 100,
      tabVolumePct: Math.max(0, Math.min(150, Number(settings.tabVolumePct !== undefined ? settings.tabVolumePct : 100))),
      wetTrimLinear,
      dryTrimLinear,
      sleepFadeSec: extra.sleepFadeSec || 0,
      sleepGain: extra.sleepGain !== undefined ? extra.sleepGain : 1.0,
      speakerId: activeSpeaker.id,
      dsp
    };
  }

  async function applyPayloadToTab(tabId, payload) {
    const mode = Api.detectEngineMode();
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

  async function startTabEqualization(tabId, overrideHostname) {
    const [baseSettings, siteMap, tabInfo] = await Promise.all([
      getSettings(),
      getSiteProfilesMap(),
      getTabInfoSafe(tabId)
    ]);

    const hostname = overrideHostname || extractHostname(tabInfo && tabInfo.url);
    const siteRule = hostname && siteMap[hostname] ? siteMap[hostname] : null;
    const effectiveSettings = siteRule ? normalizeSettings({ ...baseSettings, ...siteRule }) : baseSettings;

    if (siteRule) {
      await Api.storageSet({ [STORAGE_SETTINGS_KEY]: effectiveSettings });
    }

    const payload = await buildDspPayload(effectiveSettings, true);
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
      await updateTabBadge(tabId, true, effectiveSettings.bypassed);
      return tabState;
    }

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
    await updateTabBadge(tabId, true, effectiveSettings.bypassed);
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

  async function broadcastSettingsUpdate(rawNewSettings, optionalHostname, extraOptions) {
    const newSettings = normalizeSettings(rawNewSettings);
    await Api.storageSet({ [STORAGE_SETTINGS_KEY]: newSettings });

    if (optionalHostname) {
      const siteMap = await getSiteProfilesMap();
      if (siteMap[optionalHostname]) {
        await saveSiteProfile(optionalHostname, newSettings);
      }
    }

    const map = await getActiveTabsMap();
    const activeTabIds = Object.keys(map)
      .filter((id) => map[id] && map[id].enabled)
      .map((id) => Number(id));

    if (activeTabIds.length === 0) return;

    const payload = await buildDspPayload(newSettings, true, extraOptions);
    for (const tabId of activeTabIds) {
      await updateTabBadge(tabId, true, newSettings.bypassed);
      await applyPayloadToTab(tabId, payload);
    }
  }

  function clearSleepTimerHandles() {
    if (sleepTimerState.fadeTimerId) {
      clearTimeout(sleepTimerState.fadeTimerId);
      sleepTimerState.fadeTimerId = null;
    }
    if (sleepTimerState.stopTimerId) {
      clearTimeout(sleepTimerState.stopTimerId);
      sleepTimerState.stopTimerId = null;
    }
    sleepTimerState.endsAt = 0;
    sleepTimerState.fadeActive = false;
  }

  async function startGlobalSleepTimer(minutes) {
    clearSleepTimerHandles();
    const mins = Math.max(1, Number(minutes) || 15);
    const totalMs = mins * 60 * 1000;
    sleepTimerState.endsAt = Date.now() + totalMs;

    const currentSettings = await getSettings();
    await broadcastSettingsUpdate(currentSettings, '');

    const fadeLeadMs = Math.min(5000, totalMs);
    const waitFadeMs = Math.max(0, totalMs - fadeLeadMs);

    sleepTimerState.fadeTimerId = setTimeout(async () => {
      sleepTimerState.fadeActive = true;
      const s = await getSettings();
      await broadcastSettingsUpdate(s, '', {
        sleepFadeSec: Math.max(0.5, fadeLeadMs / 1000),
        sleepGain: 0.0001
      });
    }, waitFadeMs);

    sleepTimerState.stopTimerId = setTimeout(async () => {
      clearSleepTimerHandles();
      const map = await getActiveTabsMap();
      const activeTabIds = Object.keys(map)
        .filter((id) => map[id] && map[id].enabled)
        .map((id) => Number(id));
      for (const id of activeTabIds) {
        await stopTabEqualization(id);
      }
    }, totalMs);

    return sleepTimerState.endsAt;
  }

  async function cancelGlobalSleepTimer() {
    clearSleepTimerHandles();
    const s = await getSettings();
    await broadcastSettingsUpdate(s, '', { sleepFadeSec: 0, sleepGain: 1.0 });
    return 0;
  }

  if (ext && ext.tabs && ext.tabs.onRemoved) {
    ext.tabs.onRemoved.addListener((tabId) => {
      stopTabEqualization(tabId).catch(() => {});
    });
  }

  if (ext && ext.tabs && ext.tabs.onUpdated) {
    ext.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
      if (changeInfo.status !== 'complete') return;

      Promise.all([getActiveTabsMap(), getSiteProfilesMap(), getSettings()])
        .then(async ([activeMap, siteMap, baseSettings]) => {
          const hostname = extractHostname((tab && tab.url) || changeInfo.url);
          const siteRule = hostname && siteMap[hostname] ? siteMap[hostname] : null;
          const entry = activeMap[String(tabId)];

          if (siteRule) {
            const merged = normalizeSettings({ ...baseSettings, ...siteRule });
            await Api.storageSet({ [STORAGE_SETTINGS_KEY]: merged });
            if (entry && entry.enabled) {
              if (Api.detectEngineMode() === 'universal-hook') {
                await startTabEqualization(tabId, hostname);
              } else {
                const payload = await buildDspPayload(merged, true);
                await updateTabBadge(tabId, true, merged.bypassed);
                await applyPayloadToTab(tabId, payload);
              }
            }
            return;
          }

          if (entry && entry.enabled && Api.detectEngineMode() === 'universal-hook') {
            await startTabEqualization(tabId, hostname);
          }
        })
        .catch(() => {});
    });
  }

  if (ext && ext.runtime && ext.runtime.onMessage) {
    ext.runtime.onMessage.addListener((msg, sender, sendResponse) => {
      if (!msg || msg.target === 'offscreen' || msg.target === 'content') {
        return false;
      }

      const handle = async () => {
        if (msg.type === 'GET_POPUP_STATE') {
          const tabId = msg.tabId;
          const [rawSettings, speakers, activeTabs, siteMap, tabInfo] = await Promise.all([
            getSettings(),
            loadSpeakersCatalog(),
            getActiveTabsMap(),
            getSiteProfilesMap(),
            getTabInfoSafe(tabId)
          ]);

          const siteHostname = extractHostname((tabInfo && tabInfo.url) || msg.tabUrl);
          const siteRule = siteHostname && siteMap[siteHostname] ? siteMap[siteHostname] : null;
          const settings = siteRule
            ? normalizeSettings({ ...rawSettings, ...siteRule })
            : rawSettings;

          if (siteRule) {
            await Api.storageSet({ [STORAGE_SETTINGS_KEY]: settings });
          }

          const tabState = (tabId && activeTabs[String(tabId)]) || { enabled: false, corsBlocked: false };
          const tabAudible = Boolean(tabInfo && tabInfo.audible);

          return {
            ok: true,
            engineMode: Api.detectEngineMode(),
            engineLabel: Api.getEngineLabel(),
            settings,
            speakers,
            tabState,
            tabAudible,
            siteHostname,
            siteRemembered: Boolean(siteRule),
            sleepTimerEndsAt: sleepTimerState.endsAt
          };
        }

        if (msg.type === 'TOGGLE_TAB_EQ') {
          const tabId = msg.tabId;
          if (!tabId) throw new Error('Pestaña activa no disponible');
          const tabState = msg.enable
            ? await startTabEqualization(tabId, msg.hostname)
            : await stopTabEqualization(tabId);
          return { ok: true, tabState };
        }

        if (msg.type === 'UPDATE_SETTINGS') {
          await broadcastSettingsUpdate(msg.settings, msg.hostname);
          return { ok: true };
        }

        if (msg.type === 'SET_SITE_MEMORY') {
          const hostname = (msg.hostname || '').toLowerCase();
          if (!hostname) throw new Error('Sitio web no compatible con memoria por dominio.');
          if (msg.enabled) {
            const normalized = normalizeSettings(msg.settings);
            await saveSiteProfile(hostname, normalized);
            await broadcastSettingsUpdate(normalized, hostname);
          } else {
            await removeSiteProfile(hostname);
          }
          return { ok: true, siteRemembered: Boolean(msg.enabled) };
        }

        if (msg.type === 'SET_SLEEP_TIMER') {
          const endsAt = await startGlobalSleepTimer(msg.minutes);
          return { ok: true, sleepTimerEndsAt: endsAt };
        }

        if (msg.type === 'CANCEL_SLEEP_TIMER') {
          const endsAt = await cancelGlobalSleepTimer();
          return { ok: true, sleepTimerEndsAt: endsAt };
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
