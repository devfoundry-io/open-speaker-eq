/**
 * popup/popup.js
 * Interfaz progresiva de OpenSpeaker EQ:
 * - Vista Rápida: Interruptor maestro, Volumen 0-150%, Selector visual, Auto-Sitio, 4 Escenas y 2 controles clave.
 * - Modo Avanzado desplegable: Curva Canvas, 10 bandas ISO, Nivelador, Estéreo, HPF/Limitador y Restablecer en 2 toques.
 */
(function () {
  'use strict';

  const Api = globalThis.OpenSpeakerExtApi;
  const EqCalc = globalThis.OpenSpeakerEqCalculator;
  const PREVIEW_STORAGE_KEY = 'openspeaker_ext_preview_fallback_v2';

  const CATEGORY_LABELS = {
    compact_portable: 'Compacta / Escritorio',
    tower_subwoofer: 'Torre Multimedia',
    party_trolley: 'Cabina de Fiesta'
  };

  const state = {
    activeTabId: null,
    activeTabUrl: '',
    siteHostname: '',
    siteRemembered: false,
    tabEnabled: false,
    tabAudible: false,
    corsBlocked: false,
    engineLabel: Api.getEngineLabel(),
    speakers: EqCalc.EMBEDDED_SPEAKERS.slice(),
    filteredSpeakers: EqCalc.EMBEDDED_SPEAKERS.slice(),
    advancedOpen: false,
    resetConfirmArmed: false,
    resetConfirmTimer: null,
    settings: {
      speakerId: 'cat-compact-passive-radiator',
      customSpeakers: [],
      presetId: 'flat_target',
      userOffsetsDb: new Array(10).fill(0),
      bassBoostPct: 0,
      vocalClarityPct: 0,
      safeLoudnessPct: 0,
      stereoWidthPct: 100,
      tabVolumePct: 100,
      hpfEnabled: true,
      limiterEnabled: true,
      bypassed: false
    },
    currentDsp: null
  };

  const dom = {
    engineBadge: document.getElementById('engineBadge'),
    tabToggleBtn: document.getElementById('tabToggleBtn'),
    bypassBtn: document.getElementById('bypassBtn'),
    statusBanner: document.getElementById('statusBanner'),
    tabStatusLine: document.getElementById('tabStatusLine'),
    corsNotice: document.getElementById('corsNotice'),
    popupError: document.getElementById('popupError'),
    tabVolumeSlider: document.getElementById('tabVolumeSlider'),
    tabVolumeVal: document.getElementById('tabVolumeVal'),
    speakerSearch: document.getElementById('speakerSearch'),
    speakerSelect: document.getElementById('speakerSelect'),
    speakerBadgeLabel: document.getElementById('speakerBadgeLabel'),
    speakerConfidence: document.getElementById('speakerConfidence'),
    speakerSpecsLine: document.getElementById('speakerSpecsLine'),
    siteMemoryToggle: document.getElementById('siteMemoryToggle'),
    siteHostLabel: document.getElementById('siteHostLabel'),
    presetRow: document.getElementById('presetRow'),
    flatResetPresetBtn: document.getElementById('flatResetPresetBtn'),
    fxBassBoost: document.getElementById('fxBassBoost'),
    fxBassVal: document.getElementById('fxBassVal'),
    fxBassSub: document.getElementById('fxBassSub'),
    fxVocalClarity: document.getElementById('fxVocalClarity'),
    fxVocalVal: document.getElementById('fxVocalVal'),
    fxVocalSub: document.getElementById('fxVocalSub'),
    toggleAdvancedBtn: document.getElementById('toggleAdvancedBtn'),
    advancedSection: document.getElementById('advancedSection'),
    eqPreGainReadout: document.getElementById('eqPreGainReadout'),
    eqHpfReadout: document.getElementById('eqHpfReadout'),
    resetEqBtn: document.getElementById('resetEqBtn'),
    popupEqCanvas: document.getElementById('popupEqCanvas'),
    popupEqGrid: document.getElementById('popupEqGrid'),
    fxSafeLoudness: document.getElementById('fxSafeLoudness'),
    fxLoudVal: document.getElementById('fxLoudVal'),
    fxLoudSub: document.getElementById('fxLoudSub'),
    fxStereoWidth: document.getElementById('fxStereoWidth'),
    fxStereoVal: document.getElementById('fxStereoVal'),
    fxStereoSub: document.getElementById('fxStereoSub'),
    fxHpfToggle: document.getElementById('fxHpfToggle'),
    fxLimiterToggle: document.getElementById('fxLimiterToggle')
  };

  const bandSliders = [];
  const bandLabels = [];
  let hasExtensionRuntime = Boolean(Api && Api.ext && Api.ext.runtime && Api.ext.runtime.id);

  function formatHzShort(hz) {
    return hz >= 1000 ? `${hz / 1000}k` : String(hz);
  }

  function extractHostnameSafe(url) {
    if (!url) return '';
    try {
      const parsed = new URL(url);
      if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return '';
      return parsed.hostname.replace(/^www\./i, '').toLowerCase();
    } catch (_) {
      return '';
    }
  }

  function getActiveSpeaker() {
    const all = [...(state.settings.customSpeakers || []), ...state.speakers];
    return all.find((s) => s.id === state.settings.speakerId) || all[0];
  }

  function showError(msg) {
    if (!msg) {
      dom.popupError.hidden = true;
      dom.popupError.textContent = '';
    } else {
      dom.popupError.hidden = false;
      dom.popupError.textContent = msg;
    }
  }

  function setAdvancedExpanded(expanded) {
    state.advancedOpen = Boolean(expanded);
    dom.toggleAdvancedBtn.setAttribute('aria-expanded', String(state.advancedOpen));
    dom.advancedSection.hidden = !state.advancedOpen;
    if (state.advancedOpen && state.currentDsp) {
      requestAnimationFrame(() => drawPopupEqCurve(state.currentDsp));
    }
  }

  function buildBandSliders() {
    dom.popupEqGrid.innerHTML = '';
    bandSliders.length = 0;
    bandLabels.length = 0;

    EqCalc.ISO_BANDS_HZ.forEach((hz, idx) => {
      const col = document.createElement('div');
      col.className = 'band-col';

      const dbSpan = document.createElement('span');
      dbSpan.className = 'band-db tabular';
      dbSpan.textContent = '0.0';

      const input = document.createElement('input');
      input.type = 'range';
      input.className = 'band-slider';
      input.min = '-12';
      input.max = '12';
      input.step = '0.5';
      input.value = '0';
      input.setAttribute('aria-label', `Banda ${formatHzShort(hz)} Hz`);

      input.addEventListener('input', () => {
        const desired = Number(input.value);
        const basePlusPreset = EqCalc.calculateDspProfile(getActiveSpeaker(), {
          presetId: state.settings.presetId,
          userOffsetsDb: new Array(10).fill(0)
        }).finalGains[idx];
        state.settings.userOffsetsDb[idx] = EqCalc.roundToHalfDb(desired - basePlusPreset);
        refreshUiAndSync();
      });

      input.addEventListener('dblclick', () => {
        state.settings.userOffsetsDb[idx] = 0;
        refreshUiAndSync();
      });

      const hzSpan = document.createElement('span');
      hzSpan.className = 'band-hz tabular';
      hzSpan.textContent = formatHzShort(hz);

      col.appendChild(dbSpan);
      col.appendChild(input);
      col.appendChild(hzSpan);
      dom.popupEqGrid.appendChild(col);

      bandSliders.push(input);
      bandLabels.push(dbSpan);
    });
  }

  function renderSpeakersSelect() {
    const all = [...(state.settings.customSpeakers || []), ...state.speakers];
    state.filteredSpeakers = EqCalc.searchSpeakers(all, dom.speakerSearch.value);
    dom.speakerSelect.innerHTML = '';

    if (state.filteredSpeakers.length === 0) {
      const opt = document.createElement('option');
      opt.value = '';
      opt.textContent = 'Sin coincidencias';
      dom.speakerSelect.appendChild(opt);
      return;
    }

    state.filteredSpeakers.forEach((spk) => {
      const opt = document.createElement('option');
      opt.value = spk.id;
      opt.textContent = spk.model_name;
      if (spk.id === state.settings.speakerId) {
        opt.selected = true;
      }
      dom.speakerSelect.appendChild(opt);
    });
  }

  function renderStatusBanner(spk) {
    dom.statusBanner.classList.remove('is-active', 'is-idle', 'is-bypassed');

    if (!state.tabEnabled) {
      dom.statusBanner.classList.add('is-idle');
      dom.tabStatusLine.textContent = 'Ecualizador apagado — pulsa APAGADO para activar en esta pestaña';
    } else if (state.settings.bypassed) {
      dom.statusBanner.classList.add('is-bypassed');
      dom.tabStatusLine.textContent = 'Comparación A/B activa — escuchando sonido original sin EQ';
    } else if (hasExtensionRuntime && !state.tabAudible) {
      dom.statusBanner.classList.add('is-idle');
      dom.tabStatusLine.textContent = 'Pestaña en silencio — reproduce audio para activar';
    } else {
      dom.statusBanner.classList.add('is-active');
      dom.tabStatusLine.textContent = `Ecualizando esta pestaña (${spk.model_name})`;
    }

    dom.corsNotice.hidden = !state.corsBlocked;
  }

  function renderAllControls() {
    const spk = getActiveSpeaker();
    const dsp = EqCalc.calculateDspProfile(spk, {
      presetId: state.settings.presetId,
      userOffsetsDb: state.settings.userOffsetsDb,
      bassBoostPct: state.settings.bassBoostPct,
      vocalClarityPct: state.settings.vocalClarityPct,
      safeLoudnessPct: state.settings.safeLoudnessPct
    });
    state.currentDsp = dsp;

    dom.engineBadge.textContent = state.engineLabel;

    dom.tabToggleBtn.classList.toggle('is-on', state.tabEnabled);
    dom.tabToggleBtn.classList.toggle('is-off', !state.tabEnabled);
    dom.tabToggleBtn.setAttribute('aria-pressed', String(state.tabEnabled));
    dom.tabToggleBtn.textContent = state.tabEnabled ? 'ACTIVADO' : 'APAGADO';

    dom.bypassBtn.classList.toggle('is-bypassed', state.settings.bypassed);
    dom.bypassBtn.setAttribute('aria-pressed', String(state.settings.bypassed));
    dom.bypassBtn.textContent = state.settings.bypassed ? 'A/B: Original' : 'A/B: EQ';

    renderStatusBanner(spk);

    const tabVol = Math.max(0, Math.min(150, Number(state.settings.tabVolumePct ?? 100)));
    dom.tabVolumeSlider.value = String(tabVol);
    dom.tabVolumeVal.textContent = `${tabVol}%`;

    const catText = CATEGORY_LABELS[spk.category] || 'Altavoz';
    const monoTag = spk.channel_mode === 'mono' ? ' · MONO' : '';
    dom.speakerBadgeLabel.textContent = `${catText}${monoTag} · HPF ${dsp.hpfHz} Hz`;
    dom.speakerConfidence.textContent = spk.confidence_level || 'estimado';
    dom.speakerSpecsLine.textContent = `${spk.specs.power_rms_watts} W RMS · ${spk.specs.freq_min_hz}–${spk.specs.freq_max_hz} Hz · HPF ${dsp.hpfHz} Hz`;

    if (state.siteHostname) {
      dom.siteMemoryToggle.disabled = false;
      dom.siteMemoryToggle.checked = state.siteRemembered;
      dom.siteHostLabel.textContent = state.siteRemembered
        ? `Guardado automáticamente para ${state.siteHostname}`
        : state.siteHostname;
    } else {
      dom.siteMemoryToggle.checked = false;
      dom.siteMemoryToggle.disabled = true;
      dom.siteHostLabel.textContent = 'Disponible en páginas web http/https';
    }

    dom.presetRow.querySelectorAll('button[data-preset]').forEach((btn) => {
      btn.classList.toggle('is-selected', btn.getAttribute('data-preset') === state.settings.presetId);
    });
    if (dom.flatResetPresetBtn) {
      dom.flatResetPresetBtn.classList.toggle('is-selected', state.settings.presetId === 'flat_target');
    }

    const fx = dsp.effects;
    dom.fxBassBoost.value = String(state.settings.bassBoostPct);
    dom.fxBassVal.textContent = `${state.settings.bassBoostPct}%`;
    dom.fxBassSub.textContent = `Centrado en ${fx.safeBassHz} Hz · +${fx.safeBassGainDb.toFixed(1)} dB`;

    dom.fxVocalClarity.value = String(state.settings.vocalClarityPct);
    dom.fxVocalVal.textContent = `${state.settings.vocalClarityPct}%`;
    dom.fxVocalSub.textContent = `Voces +${fx.vocalClarityBoostDb.toFixed(1)} dB · Limpieza ${fx.vocalClarityCutDb.toFixed(1)} dB`;

    dom.eqPreGainReadout.textContent = `${dsp.preGainDb.toFixed(1)} dB`;
    dom.eqHpfReadout.textContent = state.settings.hpfEnabled ? `${dsp.hpfHz} Hz` : 'OFF';

    dsp.finalGains.forEach((gain, idx) => {
      if (bandSliders[idx]) bandSliders[idx].value = String(gain);
      if (bandLabels[idx]) {
        const prefix = gain > 0 ? '+' : '';
        bandLabels[idx].textContent = `${prefix}${gain.toFixed(1)}`;
      }
    });

    dom.fxSafeLoudness.value = String(state.settings.safeLoudnessPct);
    dom.fxLoudVal.textContent = `${state.settings.safeLoudnessPct}%`;
    dom.fxLoudSub.textContent = `Compensación: +${fx.safeLoudnessGainDb.toFixed(1)} dB`;

    dom.fxStereoWidth.value = String(state.settings.stereoWidthPct);
    dom.fxStereoVal.textContent = `${state.settings.stereoWidthPct}%`;
    dom.fxStereoSub.textContent = spk.channel_mode === 'mono'
      ? 'Dispositivo MONO: mantén en 100% (neutro)'
      : 'Con compensación RMS';

    dom.fxHpfToggle.checked = state.settings.hpfEnabled !== false;
    dom.fxLimiterToggle.checked = state.settings.limiterEnabled !== false;

    if (state.advancedOpen) {
      drawPopupEqCurve(dsp);
    }
  }

  function drawPopupEqCurve(dsp) {
    const canvas = dom.popupEqCanvas;
    if (!canvas) return;
    const width = canvas.width;
    const height = canvas.height;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const padLeft = 26;
    const padRight = 10;
    const padTop = 10;
    const padBottom = 18;
    const plotW = width - padLeft - padRight;
    const plotH = height - padTop - padBottom;

    ctx.fillStyle = '#070C18';
    ctx.fillRect(0, 0, width, height);

    const minHz = 20;
    const maxHz = 20000;
    const freqToX = (f) => padLeft + (Math.log10(f / minHz) / Math.log10(maxHz / minHz)) * plotW;
    const dbToY = (db) => padTop + ((15 - Math.max(-15, Math.min(15, db))) / 30) * plotH;

    [-12, 0, 12].forEach((db) => {
      const y = dbToY(db);
      ctx.strokeStyle = db === 0 ? '#334155' : '#162032';
      ctx.beginPath();
      ctx.moveTo(padLeft, y);
      ctx.lineTo(width - padRight, y);
      ctx.stroke();

      ctx.fillStyle = '#64748B';
      ctx.font = '9px monospace';
      ctx.textAlign = 'right';
      ctx.textBaseline = 'middle';
      ctx.fillText(`${db > 0 ? '+' : ''}${db}`, padLeft - 4, y);
    });

    if (state.settings.hpfEnabled) {
      const xHpf = freqToX(dsp.hpfHz);
      ctx.save();
      ctx.setLineDash([3, 3]);
      ctx.strokeStyle = 'rgba(244, 63, 94, 0.8)';
      ctx.beginPath();
      ctx.moveTo(xHpf, padTop);
      ctx.lineTo(xHpf, padTop + plotH);
      ctx.stroke();
      ctx.restore();
    }

    ctx.beginPath();
    let started = false;
    for (let i = 0; i < dsp.bandsHz.length; i += 1) {
      const f = dsp.bandsHz[i];
      let g = dsp.combinedGains[i];
      if (state.settings.hpfEnabled && f < dsp.hpfHz) {
        g -= 12 * Math.log2(dsp.hpfHz / f);
      }
      const x = freqToX(f);
      const y = dbToY(g);
      if (!started) {
        ctx.moveTo(x, y);
        started = true;
      } else {
        ctx.lineTo(x, y);
      }
    }
    ctx.strokeStyle = state.settings.bypassed ? '#64748B' : '#38BDF8';
    ctx.lineWidth = 2;
    ctx.stroke();

    dsp.bandsHz.forEach((f, idx) => {
      const x = freqToX(f);
      const y = dbToY(dsp.combinedGains[idx]);
      ctx.beginPath();
      ctx.arc(x, y, 2.5, 0, Math.PI * 2);
      ctx.fillStyle = state.settings.bypassed ? '#94A3B8' : '#7DD3FC';
      ctx.fill();

      if (idx % 2 === 0 || f === 1000) {
        ctx.fillStyle = '#94A3B8';
        ctx.font = '9px monospace';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'top';
        ctx.fillText(formatHzShort(f), x, padTop + plotH + 4);
      }
    });
  }

  async function syncSettingsToBackground() {
    if (!hasExtensionRuntime) {
      try {
        localStorage.setItem(PREVIEW_STORAGE_KEY, JSON.stringify({
          settings: state.settings,
          tabEnabled: state.tabEnabled,
          siteRemembered: state.siteRemembered
        }));
      } catch (_) {
        // Ignorar
      }
      return;
    }

    await Api.runtimeSendMessage({
      type: 'UPDATE_SETTINGS',
      settings: state.settings,
      hostname: state.siteRemembered ? state.siteHostname : ''
    }).catch(() => {});
  }

  function refreshUiAndSync() {
    renderAllControls();
    syncSettingsToBackground();
  }

  function bindEvents() {
    const logoImg = document.getElementById('brandLogoImg');
    if (logoImg) {
      logoImg.addEventListener('error', () => {
        if (!logoImg.dataset.fallbackApplied) {
          logoImg.dataset.fallbackApplied = '1';
          logoImg.src = '../../web-pwa/icons/icon-192.png';
        }
      });
    }

    dom.tabToggleBtn.addEventListener('click', async () => {
      showError('');
      const targetEnable = !state.tabEnabled;
      if (!hasExtensionRuntime) {
        state.tabEnabled = targetEnable;
        state.tabAudible = targetEnable;
        refreshUiAndSync();
        return;
      }

      dom.tabToggleBtn.disabled = true;
      try {
        const res = await Api.runtimeSendMessage({
          type: 'TOGGLE_TAB_EQ',
          tabId: state.activeTabId,
          hostname: state.siteHostname,
          enable: targetEnable
        });
        if (!res || !res.ok) {
          throw new Error((res && res.error) || 'No se pudo activar en esta pestaña.');
        }
        state.tabEnabled = Boolean(res.tabState && res.tabState.enabled);
        state.corsBlocked = Boolean(res.tabState && res.tabState.corsBlocked);
        renderAllControls();
      } catch (err) {
        showError(err.message || 'Esta página interna del navegador no permite capturar audio.');
      } finally {
        dom.tabToggleBtn.disabled = false;
      }
    });

    dom.bypassBtn.addEventListener('click', () => {
      state.settings.bypassed = !state.settings.bypassed;
      refreshUiAndSync();
    });

    dom.tabVolumeSlider.addEventListener('input', () => {
      state.settings.tabVolumePct = Number(dom.tabVolumeSlider.value);
      refreshUiAndSync();
    });

    dom.speakerSearch.addEventListener('input', () => {
      renderSpeakersSelect();
      if (state.filteredSpeakers.length > 0 && !state.filteredSpeakers.some((s) => s.id === state.settings.speakerId)) {
        state.settings.speakerId = state.filteredSpeakers[0].id;
        state.settings.userOffsetsDb = new Array(10).fill(0);
        refreshUiAndSync();
      }
    });

    dom.speakerSelect.addEventListener('change', () => {
      if (!dom.speakerSelect.value) return;
      state.settings.speakerId = dom.speakerSelect.value;
      state.settings.userOffsetsDb = new Array(10).fill(0);
      refreshUiAndSync();
    });

    dom.siteMemoryToggle.addEventListener('change', async () => {
      const enabled = dom.siteMemoryToggle.checked;
      state.siteRemembered = enabled;
      if (!hasExtensionRuntime || !state.siteHostname) {
        refreshUiAndSync();
        return;
      }
      await Api.runtimeSendMessage({
        type: 'SET_SITE_MEMORY',
        enabled,
        hostname: state.siteHostname,
        settings: state.settings
      }).catch(() => {});
      renderAllControls();
    });

    dom.presetRow.addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-preset]');
      if (!btn) return;
      state.settings.presetId = btn.getAttribute('data-preset');
      refreshUiAndSync();
    });

    if (dom.flatResetPresetBtn) {
      dom.flatResetPresetBtn.addEventListener('click', () => {
        state.settings.presetId = 'flat_target';
        refreshUiAndSync();
      });
    }

    dom.fxBassBoost.addEventListener('input', () => {
      state.settings.bassBoostPct = Number(dom.fxBassBoost.value);
      refreshUiAndSync();
    });

    dom.fxVocalClarity.addEventListener('input', () => {
      state.settings.vocalClarityPct = Number(dom.fxVocalClarity.value);
      refreshUiAndSync();
    });

    dom.toggleAdvancedBtn.addEventListener('click', () => {
      setAdvancedExpanded(!state.advancedOpen);
    });

    dom.resetEqBtn.addEventListener('click', () => {
      if (!state.resetConfirmArmed) {
        state.resetConfirmArmed = true;
        dom.resetEqBtn.textContent = '¿Confirmar?';
        dom.resetEqBtn.classList.add('is-confirming');
        clearTimeout(state.resetConfirmTimer);
        state.resetConfirmTimer = setTimeout(() => {
          state.resetConfirmArmed = false;
          dom.resetEqBtn.textContent = 'Restablecer';
          dom.resetEqBtn.classList.remove('is-confirming');
        }, 3000);
        return;
      }

      clearTimeout(state.resetConfirmTimer);
      state.resetConfirmArmed = false;
      dom.resetEqBtn.textContent = 'Restablecer';
      dom.resetEqBtn.classList.remove('is-confirming');

      state.settings.presetId = 'flat_target';
      state.settings.userOffsetsDb = new Array(10).fill(0);
      state.settings.bassBoostPct = 0;
      state.settings.vocalClarityPct = 0;
      state.settings.safeLoudnessPct = 0;
      state.settings.stereoWidthPct = 100;
      state.settings.tabVolumePct = 100;
      state.settings.hpfEnabled = true;
      state.settings.limiterEnabled = true;
      refreshUiAndSync();
    });

    dom.fxSafeLoudness.addEventListener('input', () => {
      state.settings.safeLoudnessPct = Number(dom.fxSafeLoudness.value);
      refreshUiAndSync();
    });

    dom.fxStereoWidth.addEventListener('input', () => {
      state.settings.stereoWidthPct = Number(dom.fxStereoWidth.value);
      refreshUiAndSync();
    });

    dom.fxHpfToggle.addEventListener('change', () => {
      state.settings.hpfEnabled = dom.fxHpfToggle.checked;
      refreshUiAndSync();
    });

    dom.fxLimiterToggle.addEventListener('change', () => {
      state.settings.limiterEnabled = dom.fxLimiterToggle.checked;
      refreshUiAndSync();
    });
  }

  async function init() {
    buildBandSliders();
    bindEvents();

    if (hasExtensionRuntime) {
      try {
        const tabs = await Api.tabsQuery({ active: true, currentWindow: true });
        const activeTab = tabs && tabs[0] ? tabs[0] : null;
        state.activeTabId = activeTab ? activeTab.id : null;
        state.activeTabUrl = activeTab ? (activeTab.url || '') : '';
        state.tabAudible = Boolean(activeTab && activeTab.audible);
        state.siteHostname = extractHostnameSafe(state.activeTabUrl);

        const res = await Api.runtimeSendMessage({
          type: 'GET_POPUP_STATE',
          tabId: state.activeTabId,
          tabUrl: state.activeTabUrl
        });

        if (res && res.ok) {
          state.engineLabel = res.engineLabel || state.engineLabel;
          if (Array.isArray(res.speakers) && res.speakers.length > 0) {
            state.speakers = res.speakers;
          }
          if (res.settings) {
            state.settings = { ...state.settings, ...res.settings };
          }
          if (res.tabState) {
            state.tabEnabled = Boolean(res.tabState.enabled);
            state.corsBlocked = Boolean(res.tabState.corsBlocked);
          }
          state.tabAudible = Boolean(res.tabAudible ?? state.tabAudible);
          state.siteHostname = res.siteHostname || state.siteHostname;
          state.siteRemembered = Boolean(res.siteRemembered);
        }
      } catch (_) {
        hasExtensionRuntime = false;
      }
    } else {
      state.siteHostname = 'youtube.com';
      try {
        const raw = localStorage.getItem(PREVIEW_STORAGE_KEY);
        if (raw) {
          const parsed = JSON.parse(raw);
          if (parsed && parsed.settings) state.settings = { ...state.settings, ...parsed.settings };
          if (parsed) {
            state.tabEnabled = Boolean(parsed.tabEnabled);
            state.tabAudible = Boolean(parsed.tabEnabled);
            state.siteRemembered = Boolean(parsed.siteRemembered);
          }
        }
      } catch (_) {
        // Ignorar
      }
    }

    renderSpeakersSelect();
    renderAllControls();
  }

  document.addEventListener('DOMContentLoaded', init);
})();
