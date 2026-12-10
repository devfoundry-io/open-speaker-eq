/**
 * popup/popup.js
 * Interfaz progresiva v2.0 de OpenSpeaker EQ:
 * - Vista Rápida: Loudness-Matched A/B, Volumen 0-150%, Selector visual + Posición Acústica, Auto-Sitio y 4 Escenas.
 * - Modo Avanzado desplegable: Curva analítica v2, 10 bandas ISO, Nivelador, Estéreo, Notches, Mono -3 dB / L-R, HPF/Limitador y Sleep Timer.
 */
(function () {
  'use strict';

  const Api =
    (typeof globalThis !== 'undefined' && globalThis.OpenSpeakerExtApi) ||
    (typeof window !== 'undefined' && window.OpenSpeakerExtApi) ||
    undefined;

  function resolveEqCalc() {
    const calc =
      (typeof globalThis !== 'undefined' && (globalThis.EqCalc || globalThis.OpenSpeakerEqCalculator)) ||
      (typeof window !== 'undefined' && (window.EqCalc || window.OpenSpeakerEqCalculator)) ||
      (typeof self !== 'undefined' && (self.EqCalc || self.OpenSpeakerEqCalculator)) ||
      undefined;
    if (!calc || typeof calc.calculateDspProfile !== 'function') {
      return null;
    }
    return calc;
  }

  const EqCalc = resolveEqCalc();
  const PREVIEW_STORAGE_KEY = 'openspeaker_ext_preview_fallback_v2';

  const CATEGORY_LABELS = {
    compact_portable: 'Compacta / Escritorio',
    tower_subwoofer: 'Torre Multimedia',
    party_trolley: 'Cabina de Fiesta',
    soundbar: 'Barra de Sonido',
    bookshelf: 'Monitores 2.0',
    over_ear_closed: 'Over-Ear Cerrado',
    on_ear_portable: 'On-Ear Portátil',
    iem_wired: 'IEM / Chi-Fi',
    tws_in_ear: 'TWS In-Ear',
    gaming_headset: 'Gaming Headset',
    open_ear_bone: 'Open-Ear / Óseo'
  };

  const SCENE_CARD_META = {
    speaker: [
      { id: 'music', title: 'Música', sub: 'Cuerpo y brillo', icon: '<path d="M9 18V5l12-2v13"></path><circle cx="6" cy="18" r="3"></circle><circle cx="18" cy="16" r="3"></circle>' },
      { id: 'voice', title: 'Voz y Clases', sub: 'Diálogo nítido', icon: '<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"></path><path d="M19 10v2a7 7 0 0 1-14 0v-2"></path><line x1="12" y1="19" x2="12" y2="22"></line>' },
      { id: 'bass_safe', title: 'Graves Seguros', sub: 'Pegada sin daño', icon: '<rect x="4" y="2" width="16" height="20" rx="3"></rect><circle cx="12" cy="14" r="4"></circle><circle cx="12" cy="6" r="1"></circle>' },
      { id: 'night-dialogue', title: 'Modo Noche', sub: 'Suave y claro', icon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"></path>' }
    ],
    headphone: [
      { id: 'harman_smooth', title: 'Harman Suave', sub: 'Balance referencia', icon: '<path d="M3 18v-6a9 9 0 0 1 18 0v6"></path><path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3Z"></path><path d="M3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3Z"></path>' },
      { id: 'anti_fatigue', title: 'Anti-Fatiga', sub: 'Agudos suaves', icon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"></path>' },
      { id: 'clean_deep_bass', title: 'Sub-Grave Limpio', sub: 'Pegada sin retumbo', icon: '<circle cx="12" cy="12" r="9"></circle><circle cx="12" cy="12" r="3"></circle>' },
      { id: 'hp_voice', title: 'Voces / Podcast', sub: 'Diálogo al frente', icon: '<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"></path><path d="M19 10v2a7 7 0 0 1-14 0v-2"></path>' },
      { id: 'gaming_stage', title: 'Gaming / Pasos', sub: 'Escena y detalle', icon: '<rect x="2" y="6" width="20" height="12" rx="4"></rect><line x1="6" y1="12" x2="10" y2="12"></line><line x1="8" y1="10" x2="8" y2="14"></line><circle cx="16" cy="11" r="1"></circle><circle cx="18" cy="13" r="1"></circle>' },
      { id: 'spatial_cinema', title: 'Cine Espacial', sub: 'Amplitud y cuerpo', icon: '<rect x="3" y="4" width="18" height="14" rx="2"></rect><line x1="8" y1="21" x2="16" y2="21"></line><line x1="12" y1="18" x2="12" y2="21"></line>' }
    ]
  };

  const initialSpeakers = EqCalc && Array.isArray(EqCalc.EMBEDDED_SPEAKERS)
    ? EqCalc.EMBEDDED_SPEAKERS.slice()
    : [];

  const state = {
    activeTab: 'inicio',
    activeTabId: null,
    activeTabUrl: '',
    siteHostname: '',
    siteRemembered: false,
    tabEnabled: false,
    tabAudible: false,
    corsBlocked: false,
    engineLabel: Api && typeof Api.getEngineLabel === 'function' ? Api.getEngineLabel() : 'Motor Universal',
    speakers: initialSpeakers,
    filteredSpeakers: initialSpeakers.slice(),
    deviceClassView: 'speaker',
    hpCategoryFilter: 'all',
    advancedOpen: false,
    resetConfirmArmed: false,
    resetConfirmTimer: null,
    sleepTimerEndsAt: 0,
    sleepCountdownInterval: null,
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
    },
    currentDsp: null
  };

  const dom = {
    engineBadge: document.getElementById('engineBadge'),
    loudnessMatchBtn: document.getElementById('loudnessMatchBtn'),
    tabToggleBtn: document.getElementById('tabToggleBtn'),
    bypassBtn: document.getElementById('bypassBtn'),
    statusBanner: document.getElementById('statusBanner'),
    tabStatusLine: document.getElementById('tabStatusLine'),
    corsNotice: document.getElementById('corsNotice'),
    popupError: document.getElementById('popupError'),
    tabVolumeSlider: document.getElementById('tabVolumeSlider'),
    tabVolumeVal: document.getElementById('tabVolumeVal'),
    speakerSectionLabel: document.getElementById('speakerSectionLabel'),
    extDeviceClassSwitcher: document.getElementById('extDeviceClassSwitcher'),
    extHpCategoryRow: document.getElementById('extHpCategoryRow'),
    speakerSearch: document.getElementById('speakerSearch'),
    speakerSelect: document.getElementById('speakerSelect'),
    speakerBadgeLabel: document.getElementById('speakerBadgeLabel'),
    speakerConfidence: document.getElementById('speakerConfidence'),
    speakerSpecsLine: document.getElementById('speakerSpecsLine'),
    placementBlock: document.getElementById('placementBlock'),
    placementReadout: document.getElementById('placementReadout'),
    placementChipRow: document.getElementById('placementChipRow'),
    headphoneFitBlock: document.getElementById('headphoneFitBlock'),
    fitReadout: document.getElementById('fitReadout'),
    fitChipRow: document.getElementById('fitChipRow'),
    extCrossfeedToggle: document.getElementById('extCrossfeedToggle'),
    extSibilanceToggle: document.getElementById('extSibilanceToggle'),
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
    extHeadphoneComfortBlock: document.getElementById('extHeadphoneComfortBlock'),
    extSibilanceReadout: document.getElementById('extSibilanceReadout'),
    extSibilanceFreqVal: document.getElementById('extSibilanceFreqVal'),
    extSibilanceFreqSlider: document.getElementById('extSibilanceFreqSlider'),
    extSibilanceCutVal: document.getElementById('extSibilanceCutVal'),
    extSibilanceCutSlider: document.getElementById('extSibilanceCutSlider'),
    extNotchHintsRow: document.getElementById('extNotchHintsRow'),
    extNotchFreqInput: document.getElementById('extNotchFreqInput'),
    extAddNotchBtn: document.getElementById('extAddNotchBtn'),
    extNotchList: document.getElementById('extNotchList'),
    extMonoToggle: document.getElementById('extMonoToggle'),
    extMonoHint: document.getElementById('extMonoHint'),
    extBalanceSlider: document.getElementById('extBalanceSlider'),
    extBalanceVal: document.getElementById('extBalanceVal'),
    extSwapLrToggle: document.getElementById('extSwapLrToggle'),
    extPolarityToggle: document.getElementById('extPolarityToggle'),
    fxHpfToggle: document.getElementById('fxHpfToggle'),
    fxLimiterToggle: document.getElementById('fxLimiterToggle'),
    extSleepStatus: document.getElementById('extSleepStatus'),
    extSleepCancelBtn: document.getElementById('extSleepCancelBtn'),
    extSleepBtnsRow: document.getElementById('extSleepBtnsRow')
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
    const eqCalc = EqCalc || resolveEqCalc();
    if (!eqCalc || !Array.isArray(eqCalc.ISO_BANDS_HZ)) {
      console.error('[OpenSpeaker EQ][popup] EqCalc.ISO_BANDS_HZ no está disponible.');
      return;
    }
    dom.popupEqGrid.replaceChildren();
    bandSliders.length = 0;
    bandLabels.length = 0;

    eqCalc.ISO_BANDS_HZ.forEach((hz, idx) => {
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
        const calc = EqCalc || resolveEqCalc();
        if (!calc) {
          console.error('[OpenSpeaker EQ][popup] EqCalc.calculateDspProfile no disponible al ajustar banda.');
          return;
        }
        const desired = Number(input.value);
        const curDsp = state.currentDsp;
        const basePlusPreset = curDsp
          ? ((curDsp.baseGains[idx] || 0) + (curDsp.presetOffsets[idx] || 0))
          : calc.calculateDspProfile(getActiveSpeaker(), {
              deviceClass: typeof calc.inferDeviceClass === 'function' ? calc.inferDeviceClass(getActiveSpeaker()) : 'speaker',
              presetId: state.settings.presetId,
              userOffsetsDb: new Array(10).fill(0)
            }).finalGains[idx];
        state.settings.userOffsetsDb[idx] = calc.roundToHalfDb(desired - basePlusPreset);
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

  function formatPowerSpec(specs, isHp) {
    const p = Number(specs && specs.power_rms_watts) || 0;
    const z = Number(specs && specs.impedance_ohms) || (isHp ? 32 : 4);
    if (isHp || p < 1) {
      const powerText = p < 1 ? `${Math.round(p * 1000)} mW` : `${p} W RMS`;
      return `${powerText} · ${z} Ω`;
    }
    return `${p} W RMS`;
  }

  function renderDeviceClassUi() {
    const isHp = state.deviceClassView === 'headphone';
    if (dom.speakerSectionLabel) {
      dom.speakerSectionLabel.textContent = isHp ? 'Tu audífono' : 'Tu bocina';
    }
    if (dom.extDeviceClassSwitcher) {
      dom.extDeviceClassSwitcher.querySelectorAll('button[data-device-class]').forEach((btn) => {
        const match = btn.getAttribute('data-device-class') === state.deviceClassView;
        btn.classList.toggle('is-selected', match);
        btn.setAttribute('aria-pressed', String(match));
      });
    }
    if (dom.extHpCategoryRow) {
      dom.extHpCategoryRow.hidden = !isHp;
      dom.extHpCategoryRow.querySelectorAll('button[data-hp-cat]').forEach((btn) => {
        const match = btn.getAttribute('data-hp-cat') === state.hpCategoryFilter;
        btn.classList.toggle('is-selected', match);
        btn.setAttribute('aria-pressed', String(match));
      });
    }
    if (dom.speakerSearch) {
      dom.speakerSearch.placeholder = isHp
        ? 'Buscar audífono (IEM, Chi-Fi, TWS, Over-Ear, Open-Ear...)'
        : 'Buscar modelo o alias (Echo Show 5, HM 805, barra, 360...)';
    }
  }

  function renderPresetCards(isHp) {
    if (!dom.presetRow) return;
    const list = isHp ? SCENE_CARD_META.headphone : SCENE_CARD_META.speaker;
    const desiredType = isHp ? 'headphone' : 'speaker';
    if (dom.presetRow.dataset.renderedClass !== desiredType) {
      dom.presetRow.dataset.renderedClass = desiredType;
      dom.presetRow.replaceChildren();
      list.forEach((item) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'scene-card';
        btn.setAttribute('data-preset', item.id);

        const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        svg.setAttribute('class', 'scene-icon');
        svg.setAttribute('viewBox', '0 0 24 24');
        svg.setAttribute('fill', 'none');
        svg.setAttribute('stroke', 'currentColor');
        svg.setAttribute('stroke-width', '2');
        svg.setAttribute('aria-hidden', 'true');

        const iconHtml = item.icon || '';
        const regex = /<([a-z]+)\s+([^>]+)(?:\/\s*>|<\/\1\s*>)/gi;
        let match;
        while ((match = regex.exec(iconHtml)) !== null) {
          const tag = match[1];
          const attrsStr = match[2];
          const child = document.createElementNS('http://www.w3.org/2000/svg', tag);
          const attrRegex = /([a-z\-]+)=["\']([^"\']*)["\']/gi;
          let attrMatch;
          while ((attrMatch = attrRegex.exec(attrsStr)) !== null) {
            child.setAttribute(attrMatch[1], attrMatch[2]);
          }
          svg.appendChild(child);
        }

        const titleSpan = document.createElement('span');
        titleSpan.className = 'scene-title';
        titleSpan.textContent = item.title;

        const subSpan = document.createElement('span');
        subSpan.className = 'scene-sub';
        subSpan.textContent = item.sub;

        btn.appendChild(svg);
        btn.appendChild(titleSpan);
        btn.appendChild(subSpan);
        dom.presetRow.appendChild(btn);
      });
    }

    dom.presetRow.querySelectorAll('button[data-preset]').forEach((btn) => {
      btn.classList.toggle('is-selected', btn.getAttribute('data-preset') === state.settings.presetId);
    });
    if (dom.flatResetPresetBtn) {
      const neutralPreset = isHp ? 'harman_smooth' : 'flat_target';
      dom.flatResetPresetBtn.setAttribute('data-preset', neutralPreset);
      dom.flatResetPresetBtn.textContent = isHp ? 'Perfil Harman' : 'Perfil neutro';
      dom.flatResetPresetBtn.classList.toggle('is-selected', state.settings.presetId === neutralPreset);
    }
  }

  function renderSpeakersSelect() {
    const eqCalc = EqCalc || resolveEqCalc();
    const all = [...(state.settings.customSpeakers || []), ...state.speakers];
    const isHp = state.deviceClassView === 'headphone';
    state.filteredSpeakers = eqCalc && typeof eqCalc.searchSpeakers === 'function'
      ? eqCalc.searchSpeakers(all, dom.speakerSearch.value, {
          deviceClass: state.deviceClassView,
          category: isHp ? state.hpCategoryFilter : 'all'
        })
      : all.slice();
    dom.speakerSelect.replaceChildren();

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

  function applyDeviceSelection(speakerId) {
    const eqCalc = EqCalc || resolveEqCalc();
    const all = [...(state.settings.customSpeakers || []), ...state.speakers];
    const target = all.find((s) => s.id === speakerId) || all[0];
    if (!target) return;

    const prevSpk = getActiveSpeaker();
    const prevIsHp = eqCalc && typeof eqCalc.inferDeviceClass === 'function'
      ? eqCalc.inferDeviceClass(prevSpk) === 'headphone'
      : false;
    const nextIsHp = eqCalc && typeof eqCalc.inferDeviceClass === 'function'
      ? eqCalc.inferDeviceClass(target) === 'headphone'
      : target.deviceClass === 'headphone';

    state.settings.speakerId = target.id;
    state.settings.userOffsetsDb = new Array(10).fill(0);
    state.settings.notchFilters = [];
    state.deviceClassView = nextIsHp ? 'headphone' : 'speaker';

    const hpPresets = (eqCalc && eqCalc.HEADPHONE_PRESETS) || {};
    if (nextIsHp !== prevIsHp) {
      if (nextIsHp && !hpPresets[state.settings.presetId]) {
        state.settings.presetId = 'harman_smooth';
      } else if (!nextIsHp && hpPresets[state.settings.presetId]) {
        state.settings.presetId = 'flat_target';
      }
    }

    state.settings.placementMode = target.recommendedPlacement || 'free';
    state.settings.fitMode = target.recommendedFit || 'sealed';
    state.settings.crossfeedEnabled = null;
    state.settings.sibilanceGuardEnabled = null;
    state.settings.sibilanceGuardHz = null;
    state.settings.sibilanceCutDb = -3.5;

    renderDeviceClassUi();
    renderSpeakersSelect();
  }

  function renderStatusBanner(spk) {
    dom.statusBanner.classList.remove('is-active', 'is-idle', 'is-bypassed');

    if (!state.tabEnabled) {
      dom.statusBanner.classList.add('is-idle');
      dom.tabStatusLine.textContent = 'Ecualizador apagado — pulsa APAGADO para activar en esta pestaña';
    } else if (state.settings.bypassed) {
      dom.statusBanner.classList.add('is-bypassed');
      dom.tabStatusLine.textContent = state.settings.loudnessMatch !== false
        ? 'Comparación A/B igualada en volumen — audio original'
        : 'Comparación A/B activa — escuchando sonido original sin EQ';
    } else if (hasExtensionRuntime && !state.tabAudible) {
      dom.statusBanner.classList.add('is-idle');
      dom.tabStatusLine.textContent = 'Pestaña en silencio — reproduce audio para activar';
    } else {
      dom.statusBanner.classList.add('is-active');
      dom.tabStatusLine.textContent = `Ecualizando esta pestaña (${spk.model_name})`;
    }

    dom.corsNotice.hidden = !state.corsBlocked;
  }

  function renderNotchSection(spk, dsp) {
    const hintsRaw = spk.notchHintsHz || spk.notch_hints_hz || [];
    const hints = Array.isArray(hintsRaw) ? hintsRaw : [];
    const notches = Array.isArray(state.settings.notchFilters) ? state.settings.notchFilters : [];

    if (dom.extNotchHintsRow) {
      dom.extNotchHintsRow.replaceChildren();
      hints.forEach((hz) => {
        const cleanHz = Math.round(Number(hz) || 0);
        if (cleanHz < 40) return;
        const already = notches.some((n) => Math.abs((n.fc ?? n.freqHz ?? 0) - cleanHz) <= 12);
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = `chip-btn${already ? ' is-selected' : ''}`;
        btn.style.padding = '4px 8px';
        btn.textContent = already ? `✓ ${cleanHz} Hz` : `+ ${cleanHz} Hz`;
        btn.disabled = already;
        btn.addEventListener('click', () => addNotchFilter(cleanHz));
        dom.extNotchHintsRow.appendChild(btn);
      });
    }

    if (dom.extNotchList) {
      dom.extNotchList.replaceChildren();
      const activeList = (dsp && Array.isArray(dsp.notchFilters)) ? dsp.notchFilters : notches;
      activeList.forEach((n, idx) => {
        const fc = Math.round(Number(n.fc ?? n.freqHz ?? 250));
        const gainDb = Number(n.gainDb ?? n.gain_db ?? -4.0);
        const row = document.createElement('div');
        row.className = 'notch-active-row tabular';

        const text = document.createElement('span');
        text.textContent = `Notch #${idx + 1} · ${fc} Hz (${gainDb.toFixed(1)} dB, Q=${Number(n.q || 6).toFixed(1)})`;

        const delBtn = document.createElement('button');
        delBtn.type = 'button';
        delBtn.className = 'btn-reset';
        delBtn.textContent = 'Quitar';
        delBtn.setAttribute('aria-label', `Quitar Notch ${fc} Hz`);
        delBtn.addEventListener('click', () => {
          state.settings.notchFilters.splice(idx, 1);
          refreshUiAndSync();
        });

        row.appendChild(text);
        row.appendChild(delBtn);
        dom.extNotchList.appendChild(row);
      });
    }
  }

  function addNotchFilter(rawHz) {
    const fc = Math.max(40, Math.min(4000, Math.round(Number(rawHz) || 250)));
    const list = state.settings.notchFilters || [];
    if (list.some((n) => Math.abs((n.fc ?? n.freqHz ?? 0) - fc) <= 12)) {
      showError(`Ya existe un filtro Notch cercano a ${fc} Hz.`);
      setTimeout(() => showError(''), 2400);
      return;
    }
    if (list.length >= 4) {
      showError('Máximo 4 filtros Notch activos.');
      setTimeout(() => showError(''), 2400);
      return;
    }
    state.settings.notchFilters = [...list, { fc, gainDb: -4.0, q: 6.0 }];
    refreshUiAndSync();
  }

  function renderAllControls() {
    const eqCalc = EqCalc || resolveEqCalc();
    if (!eqCalc) {
      console.error('[OpenSpeaker EQ][popup] EqCalc.calculateDspProfile no está disponible.');
      showError('Error cargando el motor DSP local (EqCalc). Recarga la extensión.');
      return;
    }
    const spk = getActiveSpeaker() ||
      (Array.isArray(eqCalc.EMBEDDED_SPEAKERS) && eqCalc.EMBEDDED_SPEAKERS[0]) ||
      { id: 'cat-compact-passive-radiator', model_name: 'Genérica', specs: { freq_min_hz: 100, freq_max_hz: 14000, power_rms_watts: 6 } };
    const deviceClass = typeof eqCalc.inferDeviceClass === 'function'
      ? eqCalc.inferDeviceClass(spk)
      : (spk.deviceClass === 'headphone' ? 'headphone' : 'speaker');
    const isHp = deviceClass === 'headphone';

    const dsp = eqCalc.calculateDspProfile(spk, {
      deviceClass,
      presetId: state.settings.presetId,
      userOffsetsDb: state.settings.userOffsetsDb,
      bassBoostPct: state.settings.bassBoostPct,
      vocalClarityPct: state.settings.vocalClarityPct,
      safeLoudnessPct: state.settings.safeLoudnessPct,
      placementMode: state.settings.placementMode,
      fitMode: state.settings.fitMode,
      crossfeedEnabled: state.settings.crossfeedEnabled,
      sibilanceGuardEnabled: state.settings.sibilanceGuardEnabled,
      sibilanceGuardHz: state.settings.sibilanceGuardHz,
      sibilanceCutDb: state.settings.sibilanceCutDb,
      notchFilters: state.settings.notchFilters,
      monoMode: state.settings.monoMode,
      balanceLr: (Number(state.settings.balanceLr) || 0) / 100,
      swapLr: state.settings.swapLr,
      invertPolarity: state.settings.invertPolarity
    });
    state.currentDsp = dsp;

    renderDeviceClassUi();
    dom.engineBadge.textContent = `${state.engineLabel} · v2.1`;

    if (dom.loudnessMatchBtn) {
      const lm = state.settings.loudnessMatch !== false;
      dom.loudnessMatchBtn.classList.toggle('is-active', lm);
      dom.loudnessMatchBtn.setAttribute('aria-pressed', String(lm));
    }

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

    const catText = CATEGORY_LABELS[spk.category] || (isHp ? 'Audífono' : 'Altavoz');
    const isMono = Boolean(spk.monoRecommended || spk.channel_mode === 'mono');
    const monoTag = isMono ? ' · MONO' : '';
    dom.speakerBadgeLabel.textContent = `${catText}${monoTag} · HPF ${dsp.hpfHz} Hz`;
    dom.speakerConfidence.textContent = spk.confidence_level || 'estimado';
    dom.speakerSpecsLine.textContent = `${formatPowerSpec(spk.specs, isHp)} · ${spk.specs.freq_min_hz}–${spk.specs.freq_max_hz} Hz · HPF ${dsp.hpfHz} Hz`;

    if (dom.placementBlock) dom.placementBlock.hidden = isHp;
    if (dom.headphoneFitBlock) dom.headphoneFitBlock.hidden = !isHp;

    if (dom.placementChipRow) {
      dom.placementChipRow.querySelectorAll('button[data-placement]').forEach((btn) => {
        btn.classList.toggle('is-selected', btn.getAttribute('data-placement') === state.settings.placementMode);
      });
    }
    if (dom.placementReadout && dsp.placement) {
      dom.placementReadout.textContent = dsp.placement.label;
    }

    if (dom.fitChipRow) {
      dom.fitChipRow.querySelectorAll('button[data-fit]').forEach((btn) => {
        btn.classList.toggle('is-selected', btn.getAttribute('data-fit') === state.settings.fitMode);
      });
    }
    if (dom.fitReadout && dsp.fit) {
      dom.fitReadout.textContent = dsp.fit.shortLabel || dsp.fit.label;
    }

    const cfState = dsp.crossfeed || {};
    if (dom.extCrossfeedToggle) {
      dom.extCrossfeedToggle.checked = Boolean(cfState.enabled);
      dom.extCrossfeedToggle.disabled = Boolean(state.settings.monoMode);
    }

    const sibState = dsp.sibilanceGuard || {};
    if (dom.extSibilanceToggle) {
      dom.extSibilanceToggle.checked = Boolean(sibState.enabled);
    }
    if (dom.extHeadphoneComfortBlock) {
      dom.extHeadphoneComfortBlock.hidden = !isHp;
    }
    if (dom.extSibilanceFreqSlider && dom.extSibilanceFreqVal && dom.extSibilanceCutSlider && dom.extSibilanceCutVal) {
      const sibHz = Math.round(Number(sibState.freqHz) || 6800);
      const sibCut = Number(state.settings.sibilanceCutDb ?? -3.5);
      dom.extSibilanceFreqSlider.value = String(sibHz);
      dom.extSibilanceFreqVal.textContent = `${(sibHz / 1000).toFixed(1)} kHz`;
      dom.extSibilanceCutSlider.value = String(sibCut);
      dom.extSibilanceCutVal.textContent = `${sibCut.toFixed(1)} dB`;
      if (dom.extSibilanceReadout) {
        dom.extSibilanceReadout.textContent = sibState.enabled
          ? `Activo · ${sibHz} Hz (${sibCut.toFixed(1)} dB, Q=2.6)`
          : `Apagado (${sibHz} Hz listo)`;
      }
    }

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

    renderPresetCards(isHp);

    const fx = dsp.effects;
    dom.fxBassBoost.value = String(state.settings.bassBoostPct);
    dom.fxBassVal.textContent = `${state.settings.bassBoostPct}%`;
    dom.fxBassSub.textContent = isHp
      ? `Centrado en ${fx.safeBassHz} Hz · +${fx.safeBassGainDb.toFixed(1)} dB (bajo limpio)`
      : `Centrado en ${fx.safeBassHz} Hz · +${fx.safeBassGainDb.toFixed(1)} dB`;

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
    dom.fxStereoSub.textContent = isMono
      ? 'Dispositivo MONO: mantén en 100% (neutro)'
      : 'Con compensación RMS';

    if (dom.extMonoToggle) dom.extMonoToggle.checked = Boolean(state.settings.monoMode);
    if (dom.extMonoHint) {
      dom.extMonoHint.textContent = isMono
        ? 'Recomendado para este dispositivo mono: (L + R) × 0.7071'
        : 'Suma segura (L + R) × 0.7071 sin saturación';
    }
    const bal = Number(state.settings.balanceLr) || 0;
    if (dom.extBalanceSlider) dom.extBalanceSlider.value = String(bal);
    if (dom.extBalanceVal) {
      if (bal === 0) dom.extBalanceVal.textContent = 'Centro';
      else if (bal < 0) dom.extBalanceVal.textContent = `Izq ${Math.abs(bal)}%`;
      else dom.extBalanceVal.textContent = `Der ${bal}%`;
    }
    if (dom.extSwapLrToggle) dom.extSwapLrToggle.checked = Boolean(state.settings.swapLr);
    if (dom.extPolarityToggle) dom.extPolarityToggle.checked = Boolean(state.settings.invertPolarity);

    dom.fxHpfToggle.checked = state.settings.hpfEnabled !== false;
    dom.fxLimiterToggle.checked = state.settings.limiterEnabled !== false;

    renderNotchSection(spk, dsp);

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

    if (dsp.sibilanceGuard && dsp.sibilanceGuard.enabled && dsp.sibilanceGuard.gainDb < -0.05) {
      const xSib = freqToX(dsp.sibilanceGuard.freqHz || 6800);
      ctx.save();
      ctx.setLineDash([3, 3]);
      ctx.strokeStyle = 'rgba(245, 158, 11, 0.85)';
      ctx.beginPath();
      ctx.moveTo(xSib, padTop);
      ctx.lineTo(xSib, padTop + plotH);
      ctx.stroke();
      ctx.restore();
    }

    const numPoints = 96;
    const freqs = new Array(numPoints);
    for (let i = 0; i < numPoints; i += 1) {
      freqs[i] = minHz * Math.pow(maxHz / minHz, i / (numPoints - 1));
    }

    const eqCalc = EqCalc || resolveEqCalc();
    const hasCombinedEval = Boolean(eqCalc && typeof eqCalc.evaluateCombinedResponseDb === 'function');
    const curveDb = hasCombinedEval
      ? eqCalc.evaluateCombinedResponseDb(freqs, dsp, { hpfEnabled: state.settings.hpfEnabled })
      : dsp.bandsHz.map((_, i) => dsp.combinedGains[i] || 0);

    ctx.beginPath();
    if (hasCombinedEval) {
      for (let i = 0; i < numPoints; i += 1) {
        const x = freqToX(freqs[i]);
        const y = dbToY(curveDb[i]);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
    } else {
      dsp.bandsHz.forEach((f, idx) => {
        const x = freqToX(f);
        const y = dbToY(dsp.combinedGains[idx]);
        if (idx === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
    }
    ctx.strokeStyle = state.settings.bypassed ? '#64748B' : '#38BDF8';
    ctx.lineWidth = 2;
    ctx.stroke();

    dsp.bandsHz.forEach((f, idx) => {
      const x = freqToX(f);
      const y = dbToY(dsp.finalGains[idx]);
      ctx.beginPath();
      ctx.arc(x, y, 2.3, 0, Math.PI * 2);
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

  function updateSleepTimerUi() {
    if (!dom.extSleepStatus || !dom.extSleepCancelBtn) return;
    if (!state.sleepTimerEndsAt || state.sleepTimerEndsAt <= Date.now()) {
      state.sleepTimerEndsAt = 0;
      dom.extSleepCancelBtn.hidden = true;
      dom.extSleepStatus.textContent = 'Desactivado (fade-out suave de 5 s)';
      if (state.sleepCountdownInterval) {
        clearInterval(state.sleepCountdownInterval);
        state.sleepCountdownInterval = null;
      }
      return;
    }
    dom.extSleepCancelBtn.hidden = false;
    const remSec = Math.ceil((state.sleepTimerEndsAt - Date.now()) / 1000);
    const m = Math.floor(remSec / 60);
    const s = remSec % 60;
    dom.extSleepStatus.textContent = `Activo · ${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  }

  function ensureSleepCountdownTicker() {
    if (state.sleepCountdownInterval) {
      clearInterval(state.sleepCountdownInterval);
      state.sleepCountdownInterval = null;
    }
    updateSleepTimerUi();
    if (state.sleepTimerEndsAt > Date.now()) {
      state.sleepCountdownInterval = setInterval(updateSleepTimerUi, 500);
    }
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
          logoImg.src = '../icons/icon-48.png';
        }
      });
    }

    if (dom.loudnessMatchBtn) {
      dom.loudnessMatchBtn.addEventListener('click', () => {
        state.settings.loudnessMatch = state.settings.loudnessMatch === false;
        refreshUiAndSync();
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

    if (dom.extDeviceClassSwitcher) {
      dom.extDeviceClassSwitcher.addEventListener('click', (e) => {
        const btn = e.target.closest('button[data-device-class]');
        if (!btn) return;
        const nextClass = btn.getAttribute('data-device-class') === 'headphone' ? 'headphone' : 'speaker';
        if (nextClass === state.deviceClassView) return;
        state.deviceClassView = nextClass;
        if (nextClass === 'speaker') state.hpCategoryFilter = 'all';
        renderDeviceClassUi();
        renderSpeakersSelect();
        if (state.filteredSpeakers.length > 0 && !state.filteredSpeakers.some((s) => s.id === state.settings.speakerId)) {
          applyDeviceSelection(state.filteredSpeakers[0].id);
        }
        refreshUiAndSync();
      });
    }

    if (dom.extHpCategoryRow) {
      dom.extHpCategoryRow.addEventListener('click', (e) => {
        const btn = e.target.closest('button[data-hp-cat]');
        if (!btn) return;
        state.hpCategoryFilter = btn.getAttribute('data-hp-cat') || 'all';
        renderDeviceClassUi();
        renderSpeakersSelect();
        if (state.filteredSpeakers.length > 0 && !state.filteredSpeakers.some((s) => s.id === state.settings.speakerId)) {
          applyDeviceSelection(state.filteredSpeakers[0].id);
        }
        refreshUiAndSync();
      });
    }

    dom.speakerSearch.addEventListener('input', () => {
      renderSpeakersSelect();
      if (state.filteredSpeakers.length > 0 && !state.filteredSpeakers.some((s) => s.id === state.settings.speakerId)) {
        applyDeviceSelection(state.filteredSpeakers[0].id);
        refreshUiAndSync();
      }
    });

    dom.speakerSelect.addEventListener('change', () => {
      if (!dom.speakerSelect.value) return;
      applyDeviceSelection(dom.speakerSelect.value);
      refreshUiAndSync();
    });

    if (dom.placementChipRow) {
      dom.placementChipRow.addEventListener('click', (e) => {
        const btn = e.target.closest('button[data-placement]');
        if (!btn) return;
        state.settings.placementMode = btn.getAttribute('data-placement') || 'free';
        refreshUiAndSync();
      });
    }

    if (dom.fitChipRow) {
      dom.fitChipRow.addEventListener('click', (e) => {
        const btn = e.target.closest('button[data-fit]');
        if (!btn) return;
        state.settings.fitMode = btn.getAttribute('data-fit') || 'sealed';
        refreshUiAndSync();
      });
    }

    if (dom.extCrossfeedToggle) {
      dom.extCrossfeedToggle.addEventListener('change', () => {
        state.settings.crossfeedEnabled = dom.extCrossfeedToggle.checked;
        refreshUiAndSync();
      });
    }

    if (dom.extSibilanceToggle) {
      dom.extSibilanceToggle.addEventListener('change', () => {
        state.settings.sibilanceGuardEnabled = dom.extSibilanceToggle.checked;
        refreshUiAndSync();
      });
    }

    if (dom.extSibilanceFreqSlider) {
      dom.extSibilanceFreqSlider.addEventListener('input', () => {
        state.settings.sibilanceGuardHz = Number(dom.extSibilanceFreqSlider.value) || 6800;
        if (state.settings.sibilanceGuardEnabled === false) {
          state.settings.sibilanceGuardEnabled = true;
        }
        refreshUiAndSync();
      });
    }

    if (dom.extSibilanceCutSlider) {
      dom.extSibilanceCutSlider.addEventListener('input', () => {
        state.settings.sibilanceCutDb = Number(dom.extSibilanceCutSlider.value);
        if (state.settings.sibilanceGuardEnabled === false) {
          state.settings.sibilanceGuardEnabled = true;
        }
        refreshUiAndSync();
      });
    }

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
        state.settings.presetId = dom.flatResetPresetBtn.getAttribute('data-preset') || 'flat_target';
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

      const eqCalc = EqCalc || resolveEqCalc();
      const spk = getActiveSpeaker();
      const isHp = eqCalc && typeof eqCalc.inferDeviceClass === 'function'
        ? eqCalc.inferDeviceClass(spk) === 'headphone'
        : false;

      state.settings.presetId = isHp ? 'harman_smooth' : 'flat_target';
      state.settings.userOffsetsDb = new Array(10).fill(0);
      state.settings.bassBoostPct = 0;
      state.settings.vocalClarityPct = 0;
      state.settings.safeLoudnessPct = 0;
      state.settings.stereoWidthPct = 100;
      state.settings.tabVolumePct = 100;
      state.settings.hpfEnabled = true;
      state.settings.limiterEnabled = true;
      state.settings.placementMode = (spk && spk.recommendedPlacement) || 'free';
      state.settings.fitMode = (spk && spk.recommendedFit) || 'sealed';
      state.settings.crossfeedEnabled = null;
      state.settings.sibilanceGuardEnabled = null;
      state.settings.sibilanceGuardHz = null;
      state.settings.sibilanceCutDb = -3.5;
      state.settings.notchFilters = [];
      state.settings.monoMode = false;
      state.settings.balanceLr = 0;
      state.settings.swapLr = false;
      state.settings.invertPolarity = false;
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

    if (dom.extAddNotchBtn && dom.extNotchFreqInput) {
      dom.extAddNotchBtn.addEventListener('click', () => {
        addNotchFilter(dom.extNotchFreqInput.value);
      });
    }

    if (dom.extMonoToggle) {
      dom.extMonoToggle.addEventListener('change', () => {
        state.settings.monoMode = dom.extMonoToggle.checked;
        refreshUiAndSync();
      });
    }

    if (dom.extBalanceSlider) {
      dom.extBalanceSlider.addEventListener('input', () => {
        state.settings.balanceLr = Number(dom.extBalanceSlider.value) || 0;
        refreshUiAndSync();
      });
    }

    if (dom.extSwapLrToggle) {
      dom.extSwapLrToggle.addEventListener('change', () => {
        state.settings.swapLr = dom.extSwapLrToggle.checked;
        refreshUiAndSync();
      });
    }

    if (dom.extPolarityToggle) {
      dom.extPolarityToggle.addEventListener('change', () => {
        state.settings.invertPolarity = dom.extPolarityToggle.checked;
        refreshUiAndSync();
      });
    }

    dom.fxHpfToggle.addEventListener('change', () => {
      state.settings.hpfEnabled = dom.fxHpfToggle.checked;
      refreshUiAndSync();
    });

    dom.fxLimiterToggle.addEventListener('change', () => {
      state.settings.limiterEnabled = dom.fxLimiterToggle.checked;
      refreshUiAndSync();
    });

    if (dom.extSleepBtnsRow) {
      dom.extSleepBtnsRow.addEventListener('click', async (e) => {
        const btn = e.target.closest('button[data-sleep-min]');
        if (!btn) return;
        const mins = Number(btn.getAttribute('data-sleep-min')) || 15;
        if (!hasExtensionRuntime) {
          state.sleepTimerEndsAt = Date.now() + mins * 60 * 1000;
          ensureSleepCountdownTicker();
          return;
        }
        const res = await Api.runtimeSendMessage({ type: 'SET_SLEEP_TIMER', minutes: mins }).catch(() => null);
        if (res && res.ok) {
          state.sleepTimerEndsAt = res.sleepTimerEndsAt || 0;
          ensureSleepCountdownTicker();
        }
      });
    }

    if (dom.extSleepCancelBtn) {
      dom.extSleepCancelBtn.addEventListener('click', async () => {
        if (!hasExtensionRuntime) {
          state.sleepTimerEndsAt = 0;
          ensureSleepCountdownTicker();
          return;
        }
        await Api.runtimeSendMessage({ type: 'CANCEL_SLEEP_TIMER' }).catch(() => null);
        state.sleepTimerEndsAt = 0;
        ensureSleepCountdownTicker();
      });
    }
  }

  async function init() {
    const eqCalc = EqCalc || resolveEqCalc();
    if (!eqCalc) {
      console.error('[OpenSpeaker EQ][popup] No se cargó shared/eqCalculator.js antes de popup.js.');
      showError('No se pudo inicializar EqCalc. Verifica la carga de shared/eqCalculator.js.');
      return;
    }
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
          state.sleepTimerEndsAt = Number(res.sleepTimerEndsAt) || 0;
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

    const activeSpk = getActiveSpeaker();
    if (eqCalc && typeof eqCalc.inferDeviceClass === 'function' && activeSpk) {
      state.deviceClassView = eqCalc.inferDeviceClass(activeSpk);
    }

    renderDeviceClassUi();
    renderSpeakersSelect();
    renderAllControls();
    ensureSleepCountdownTicker();
  }

  document.addEventListener('DOMContentLoaded', init);
})();
