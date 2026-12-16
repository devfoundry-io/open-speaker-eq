/**
 * app.js
 * Controlador principal de la PWA Open Speaker EQ (4 pestañas).
 * Conecta el DOM, carga resiliente de speakers.json (HTTP o file://),
 * calculadora DSP (eqCalculator.js), motor Web Audio (audioEngine.js),
 * calibración por micrófono (micCalibrator.js), medidor VU en tiempo real y exportación JSON.
 */

(function () {
  'use strict';

  const STORAGE_KEY_PROFILES = 'open_speaker_eq_custom_profiles_v1';
  const STORAGE_KEY_LIGHT_MODE = 'open_speaker_eq_light_mode_v1';
  const STORAGE_KEY_OUTPUT_BINDINGS = 'open_speaker_eq_output_bindings_v1';

  const EqCalc = window.OpenSpeakerEqCalculator;
  const AutoEqParser = window.OpenSpeakerAutoEqParser;
  const DesktopBridge = window.OpenSpeakerDesktopBridge;
  const audioEngine = new window.SpeakerAudioEngine();
  const micCalibrator = new window.MicCalibrator(audioEngine);
  const liveDesktopBridge = DesktopBridge ? new DesktopBridge.DesktopLiveBridge() : null;

  const state = {
    activeTab: 'inicio',
    speakers: EqCalc.EMBEDDED_SPEAKERS.slice(),
    filteredSpeakers: EqCalc.EMBEDDED_SPEAKERS.slice(),
    activeSpeaker: EqCalc.EMBEDDED_SPEAKERS[0],
    deviceClassView: 'speaker',
    hpCategoryFilter: 'all',
    presetId: 'flat_target',
    userBandOffsets: new Array(10).fill(0),
    micBandOffsets: new Array(10).fill(0),
    bassBoostPct: 0,
    psychoBassPct: 0,
    vocalClarityPct: 0,
    safeLoudnessPct: 0,
    bassDb: 0,
    trebleDb: 0,
    stereoWidthPct: 100,
    hpfEnabled: true,
    limiterEnabled: true,
    bypassed: false,
    currentDsp: null,
    deferredInstallPrompt: null,
    cloudUser: null,
    cloudProfiles: [],
    cloudBridgeInitialized: false,
    meterRafId: null,
    lightMode: false,
    jankAlertShown: false,
    jankSlowFrames: 0,
    lastFrameTs: 0,
    lastPerfUiTs: 0,
    pendingResetConfirmAt: 0,
    shortcutBannerTimer: null,
    playlist: [],
    currentTrackIndex: -1,
    repeatMode: false,
    shuffleMode: false,
    outputDevices: [],
    selectedOutputId: 'default',
    outputBindings: {},
    compareSpeakerId: '',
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
    abSlot: 'A',
    slotSnapshots: { A: null, B: null },
    loudnessMatch: true,
    rtaEnabled: false,
    resonanceFreqHz: 250,
    undoStack: [],
    redoStack: [],
    lastSnapshot: null,
    _restoringHistory: false,
    sleepTimerIntervalId: null,
    sleepTimerEndsAt: 0,
    sleepTimerFadeStarted: false,
    lastRtaDrawTs: 0
  };

  const dom = {
    topStatusText: document.getElementById('topStatusText'),
    installPwaBtn: document.getElementById('installPwaBtn'),
    abToggleBtn: document.getElementById('abToggleBtn'),
    offlineBanner: document.getElementById('offlineBanner'),
    shortcutFeedbackBanner: document.getElementById('shortcutFeedbackBanner'),

    tabButtons: document.querySelectorAll('.tab-btn[data-tab]'),
    tabPanels: {
      inicio: document.getElementById('tab-inicio'),
      ecualizador: document.getElementById('tab-ecualizador'),
      efectos: document.getElementById('tab-efectos'),
      ajustes: document.getElementById('tab-ajustes')
    },

    deviceClassSwitcher: document.getElementById('deviceClassSwitcher'),
    hpCategoryRow: document.getElementById('hpCategoryRow'),
    speakerSearchLabel: document.getElementById('speakerSearchLabel'),
    speakerSearchInput: document.getElementById('speakerSearchInput'),
    speakerCount: document.getElementById('speakerCount'),
    speakerSelect: document.getElementById('speakerSelect'),
    toggleManualBtn: document.getElementById('toggleManualBtn'),
    manualSpeakerPanel: document.getElementById('manualSpeakerPanel'),
    manualDeviceClass: document.getElementById('manualDeviceClass'),
    manualFreqMinLabel: document.getElementById('manualFreqMinLabel'),
    manualFreqMaxLabel: document.getElementById('manualFreqMaxLabel'),
    manualPowerRmsLabel: document.getElementById('manualPowerRmsLabel'),
    manualImpedanceLabel: document.getElementById('manualImpedanceLabel'),
    manualDriverLabel: document.getElementById('manualDriverLabel'),
    manualEnclosureLabel: document.getElementById('manualEnclosureLabel'),
    manualPmpoGroup: document.getElementById('manualPmpoGroup'),
    manualSubmitBtn: document.getElementById('manualSubmitBtn'),
    manualErrors: document.getElementById('manualErrors'),
    manualSuccess: document.getElementById('manualSuccess'),
    infoModelName: document.getElementById('infoModelName'),
    infoConfidenceBadge: document.getElementById('infoConfidenceBadge'),
    infoMetaLine: document.getElementById('infoMetaLine'),
    infoDataSource: document.getElementById('infoDataSource'),
    infoPmpo: document.getElementById('infoPmpo'),
    infoNotes: document.getElementById('infoNotes'),

    playlistDropZone: document.getElementById('playlistDropZone'),
    audioFileInput: document.getElementById('audioFileInput'),
    audioFolderInput: document.getElementById('audioFolderInput'),
    audioFileNameLabel: document.getElementById('audioFileNameLabel'),
    playerErrorBox: document.getElementById('playerErrorBox'),
    localAudioElement: document.getElementById('localAudioElement'),
    playPauseBtn: document.getElementById('playPauseBtn'),
    playPauseText: document.getElementById('playPauseText'),
    trackTitle: document.getElementById('trackTitle'),
    trackTime: document.getElementById('trackTime'),
    trackSeekSlider: document.getElementById('trackSeekSlider'),
    prevTrackBtn: document.getElementById('prevTrackBtn'),
    nextTrackBtn: document.getElementById('nextTrackBtn'),
    repeatPlaylistBtn: document.getElementById('repeatPlaylistBtn'),
    shufflePlaylistBtn: document.getElementById('shufflePlaylistBtn'),
    clearPlaylistBtn: document.getElementById('clearPlaylistBtn'),
    playlistQueueSection: document.getElementById('playlistQueueSection'),
    playlistCountLabel: document.getElementById('playlistCountLabel'),
    playlistQueueList: document.getElementById('playlistQueueList'),
    pinkNoiseBtn: document.getElementById('pinkNoiseBtn'),
    sineSweepBtn: document.getElementById('sineSweepBtn'),
    sweepFreqValue: document.getElementById('sweepFreqValue'),

    preGainReadout: document.getElementById('preGainReadout'),
    hpfReadout: document.getElementById('hpfReadout'),
    limiterReadout: document.getElementById('limiterReadout'),
    vuMeterFill: document.getElementById('vuMeterFill'),
    vuMeterDb: document.getElementById('vuMeterDb'),
    limiterActiveBadge: document.getElementById('limiterActiveBadge'),
    eqCurveCanvas: document.getElementById('eqCurveCanvas'),
    compareSpeakerSelect: document.getElementById('compareSpeakerSelect'),
    compareSummaryCard: document.getElementById('compareSummaryCard'),
    compareActiveName: document.getElementById('compareActiveName'),
    compareTargetName: document.getElementById('compareTargetName'),
    compareHpfDiff: document.getElementById('compareHpfDiff'),
    comparePreGainDiff: document.getElementById('comparePreGainDiff'),
    compareTonalDiff: document.getElementById('compareTonalDiff'),

    hpfToggle: document.getElementById('hpfToggle'),
    limiterToggle: document.getElementById('limiterToggle'),
    hpfProtectionDesc: document.getElementById('hpfProtectionDesc'),
    limiterProtectionDesc: document.getElementById('limiterProtectionDesc'),
    exportJsonBtn: document.getElementById('exportJsonBtn'),
    autoEqFileInput: document.getElementById('autoEqFileInput'),
    autoEqImportBtn: document.getElementById('autoEqImportBtn'),
    autoEqFeedback: document.getElementById('autoEqFeedback'),

    presetSectionHelp: document.getElementById('presetSectionHelp'),
    presetButtonsRow: document.getElementById('presetButtonsRow'),
    resetBandsBtn: document.getElementById('resetBandsBtn'),
    cloudSyncSection: document.getElementById('cloudSyncSection'),
    accountUserLabel: document.getElementById('accountUserLabel'),
    accountStatusMsg: document.getElementById('accountStatusMsg'),
    googleSignInBtn: document.getElementById('googleSignInBtn'),
    googleSignOutBtn: document.getElementById('googleSignOutBtn'),
    customProfileName: document.getElementById('customProfileName'),
    saveProfileBtn: document.getElementById('saveProfileBtn'),
    saveProfileFeedback: document.getElementById('saveProfileFeedback'),
    savedProfilesContainer: document.getElementById('savedProfilesContainer'),

    eqSlidersGrid: document.getElementById('eqSlidersGrid'),
    safeBassBoostSlider: document.getElementById('safeBassBoostSlider'),
    safeBassBoostValue: document.getElementById('safeBassBoostValue'),
    safeBassMeta: document.getElementById('safeBassMeta'),
    psychoBassSlider: document.getElementById('psychoBassSlider'),
    psychoBassValue: document.getElementById('psychoBassValue'),
    psychoBassMeta: document.getElementById('psychoBassMeta'),
    vocalClaritySlider: document.getElementById('vocalClaritySlider'),
    vocalClarityValue: document.getElementById('vocalClarityValue'),
    vocalClarityMeta: document.getElementById('vocalClarityMeta'),
    safeLoudnessSlider: document.getElementById('safeLoudnessSlider'),
    safeLoudnessValue: document.getElementById('safeLoudnessValue'),
    safeLoudnessMeta: document.getElementById('safeLoudnessMeta'),
    stereoWidthSlider: document.getElementById('stereoWidthSlider'),
    stereoWidthValue: document.getElementById('stereoWidthValue'),
    stereoWidthMeta: document.getElementById('stereoWidthMeta'),
    bassShelfSlider: document.getElementById('bassShelfSlider'),
    bassShelfValue: document.getElementById('bassShelfValue'),
    trebleShelfSlider: document.getElementById('trebleShelfSlider'),
    trebleShelfValue: document.getElementById('trebleShelfValue'),

    startMicCalBtn: document.getElementById('startMicCalBtn'),
    cancelMicCalBtn: document.getElementById('cancelMicCalBtn'),
    clearMicOffsetsBtn: document.getElementById('clearMicOffsetsBtn'),
    micProgressWrapper: document.getElementById('micProgressWrapper'),
    micProgressFill: document.getElementById('micProgressFill'),
    micStatusText: document.getElementById('micStatusText'),
    micResultBox: document.getElementById('micResultBox'),

    perfContextState: document.getElementById('perfContextState'),
    perfSampleRate: document.getElementById('perfSampleRate'),
    perfBaseLatency: document.getElementById('perfBaseLatency'),
    perfWorkletState: document.getElementById('perfWorkletState'),
    lightModeToggle: document.getElementById('lightModeToggle'),
    perfJankAlert: document.getElementById('perfJankAlert'),
    enableLightModeNowBtn: document.getElementById('enableLightModeNowBtn'),

    detectedOutputLabel: document.getElementById('detectedOutputLabel'),
    audioOutputSelect: document.getElementById('audioOutputSelect'),
    refreshAudioDevicesBtn: document.getElementById('refreshAudioDevicesBtn'),
    bindOutputSpeakerBtn: document.getElementById('bindOutputSpeakerBtn'),
    outputBindFeedback: document.getElementById('outputBindFeedback'),
    outputBindingsList: document.getElementById('outputBindingsList'),

    exportJsonModal: document.getElementById('exportJsonModal'),
    closeExportModalBtn: document.getElementById('closeExportModalBtn'),
    exportJsonTextarea: document.getElementById('exportJsonTextarea'),
    copyExportJsonBtn: document.getElementById('copyExportJsonBtn'),
    downloadExportJsonBtn: document.getElementById('downloadExportJsonBtn'),
    exportCopyStatus: document.getElementById('exportCopyStatus'),

    connectLiveApoBtn: document.getElementById('connectLiveApoBtn'),
    disconnectLiveApoBtn: document.getElementById('disconnectLiveApoBtn'),
    liveApoStatus: document.getElementById('liveApoStatus'),
    exportApoBtn: document.getElementById('exportApoBtn'),
    exportEasyEffectsBtn: document.getElementById('exportEasyEffectsBtn'),
    exportCamillaBtn: document.getElementById('exportCamillaBtn'),

    iosInstallModal: document.getElementById('iosInstallModal'),
    closeIosModalBtn: document.getElementById('closeIosModalBtn'),

    speakerPlacementSection: document.getElementById('speakerPlacementSection'),
    placementButtonsRow: document.getElementById('placementButtonsRow'),
    placementMetaLabel: document.getElementById('placementMetaLabel'),
    headphoneFitSection: document.getElementById('headphoneFitSection'),
    fitButtonsRow: document.getElementById('fitButtonsRow'),
    fitMetaLabel: document.getElementById('fitMetaLabel'),
    crossfeedToggle: document.getElementById('crossfeedToggle'),
    crossfeedMetaLabel: document.getElementById('crossfeedMetaLabel'),
    sibilanceGuardToggle: document.getElementById('sibilanceGuardToggle'),
    sibilanceMetaLabel: document.getElementById('sibilanceMetaLabel'),
    protectionSectionEyebrow: document.getElementById('protectionSectionEyebrow'),
    headphoneComfortCard: document.getElementById('headphoneComfortCard'),
    effectsCrossfeedToggle: document.getElementById('effectsCrossfeedToggle'),
    effectsCrossfeedDesc: document.getElementById('effectsCrossfeedDesc'),
    effectsSibilanceToggle: document.getElementById('effectsSibilanceToggle'),
    effectsSibilanceDesc: document.getElementById('effectsSibilanceDesc'),
    sibilanceFreqSlider: document.getElementById('sibilanceFreqSlider'),
    sibilanceFreqValue: document.getElementById('sibilanceFreqValue'),
    sibilanceCutSlider: document.getElementById('sibilanceCutSlider'),
    sibilanceCutValue: document.getElementById('sibilanceCutValue'),
    resonanceFreqSlider: document.getElementById('resonanceFreqSlider'),
    resonanceFreqValue: document.getElementById('resonanceFreqValue'),
    resonanceToneBtn: document.getElementById('resonanceToneBtn'),
    markResonanceNotchBtn: document.getElementById('markResonanceNotchBtn'),
    slotABtn: document.getElementById('slotABtn'),
    slotBBtn: document.getElementById('slotBBtn'),
    slotBypassBtn: document.getElementById('slotBypassBtn'),
    loudnessMatchBtn: document.getElementById('loudnessMatchBtn'),
    rtaToggleBtn: document.getElementById('rtaToggleBtn'),
    undoEqBtn: document.getElementById('undoEqBtn'),
    redoEqBtn: document.getElementById('redoEqBtn'),
    notchHintsContainer: document.getElementById('notchHintsContainer'),
    activeNotchesList: document.getElementById('activeNotchesList'),
    monoModeToggle: document.getElementById('monoModeToggle'),
    monoRecommendHint: document.getElementById('monoRecommendHint'),
    balanceLrSlider: document.getElementById('balanceLrSlider'),
    balanceLrValue: document.getElementById('balanceLrValue'),
    swapLrToggle: document.getElementById('swapLrToggle'),
    polarityInvertToggle: document.getElementById('polarityInvertToggle'),
    sleepTimerStatus: document.getElementById('sleepTimerStatus'),
    cancelSleepTimerBtn: document.getElementById('cancelSleepTimerBtn'),
    sleepTimerButtonsRow: document.getElementById('sleepTimerButtonsRow')
  };

  const bandSliderRefs = [];
  const bandValueRefs = [];

  async function bootstrap() {
    loadPreferencesFromStorage();
    setupConnectivityIndicator();
    buildEqBandSliders();
    initDesktopBridgeUi();
    bindEvents();
    setupMediaSessionHandlers();
    setupPwaInstallAndServiceWorker();

    audioEngine.onWorkletStatusChange(() => {
      updatePsychoBassReadout();
      updatePerformanceMonitorUi();
    });

    await loadSpeakersDatabase();
    state.deviceClassView = EqCalc.inferDeviceClass(state.activeSpeaker);
    renderDeviceClassUi();
    renderSpeakerOptions();
    renderPresetButtons();
    updateManualFormBounds();
    renderCompareOptions();
    renderSpeakerInfo();
    renderSavedProfiles();
    renderOutputBindingsList();
    setupAudioOutputDetection();
    recalculateAndApplyDsp();
    state.slotSnapshots.A = captureEditableSnapshot();
    state.slotSnapshots.B = captureEditableSnapshot();
    state.lastSnapshot = captureEditableSnapshot();
    updateUndoRedoButtons();
    updatePerformanceMonitorUi();
    startMeterLoop();
    setupCloudBridge();
  }

  async function loadSpeakersDatabase() {
    const candidatePaths = ['./data/speakers.json', '../data/speakers.json'];
    for (const url of candidatePaths) {
      try {
        const res = await fetch(url, { cache: 'no-store' });
        if (!res.ok) continue;
        const json = await res.json();
        if (json && Array.isArray(json.speakers) && json.speakers.length > 0) {
          state.speakers = json.speakers;
          state.filteredSpeakers = json.speakers.slice();
          state.activeSpeaker = json.speakers[0];
          return;
        }
      } catch (_) {
        // Silencioso bajo protocolo file://
      }
    }
  }

  /* ------------------------------------------------------------------------
     Navegación de 4 pestañas
     ------------------------------------------------------------------------ */
  function switchTab(tabName) {
    if (!dom.tabPanels[tabName]) return;
    state.activeTab = tabName;

    dom.tabButtons.forEach((btn) => {
      const isMatch = btn.getAttribute('data-tab') === tabName;
      btn.classList.toggle('is-active', isMatch);
      btn.setAttribute('aria-selected', isMatch ? 'true' : 'false');
      btn.setAttribute('tabindex', isMatch ? '0' : '-1');
    });

    Object.entries(dom.tabPanels).forEach(([key, panel]) => {
      if (!panel) return;
      const active = key === tabName;
      panel.hidden = !active;
      panel.classList.toggle('is-active', active);
    });

    if (tabName === 'ecualizador' && state.currentDsp) {
      requestAnimationFrame(() => drawEqCurve(state.currentDsp));
    }
    if (tabName === 'ajustes') {
      updatePerformanceMonitorUi();
    }
  }

  /* ------------------------------------------------------------------------
     Construcción de controles EQ y renderizado de bocinas
     ------------------------------------------------------------------------ */
  function buildEqBandSliders() {
    dom.eqSlidersGrid.innerHTML = '';
    bandSliderRefs.length = 0;
    bandValueRefs.length = 0;

    EqCalc.ISO_BANDS_HZ.forEach((freq, idx) => {
      const col = document.createElement('div');
      col.className = 'fader-column';

      const valSpan = document.createElement('span');
      valSpan.className = 'fader-db tabular';
      valSpan.textContent = '0.0';

      const wrap = document.createElement('div');
      wrap.className = 'fader-track-wrap';

      const slider = document.createElement('input');
      slider.type = 'range';
      slider.className = 'vertical-fader';
      slider.min = '-12';
      slider.max = '12';
      slider.step = '0.5';
      slider.value = '0';
      slider.setAttribute('aria-label', `Banda ${formatFreqShort(freq)} Hz`);

      const applySliderValue = () => {
        const desiredFinal = Number(slider.value);
        const curDsp = state.currentDsp;
        const basePlusPresetAndMic = curDsp
          ? ((curDsp.baseGains[idx] || 0) + (curDsp.presetOffsets[idx] || 0) + (Number(state.micBandOffsets[idx]) || 0))
          : EqCalc.calculateDspProfile(state.activeSpeaker, {
              presetId: state.presetId,
              userOffsetsDb: new Array(10).fill(0),
              micOffsetsDb: state.micBandOffsets
            }).finalGains[idx];

        state.userBandOffsets[idx] = EqCalc.roundToHalfDb(desiredFinal - basePlusPresetAndMic);
        recalculateAndApplyDsp();
      };

      slider.addEventListener('input', applySliderValue);
      slider.addEventListener('change', () => commitHistoryChange());
      attachWheelFineTune(slider, () => {
        applySliderValue();
        commitHistoryChange();
      });

      const resetSingleBand = () => {
        state.userBandOffsets[idx] = 0;
        recalculateAndApplyDsp();
        commitHistoryChange();
      };

      slider.addEventListener('dblclick', resetSingleBand);

      let lastTapTs = 0;
      slider.addEventListener('touchend', () => {
        const nowTs = Date.now();
        if (nowTs - lastTapTs < 320) {
          resetSingleBand();
          lastTapTs = 0;
        } else {
          lastTapTs = nowTs;
        }
      });

      const freqLabel = document.createElement('span');
      freqLabel.className = 'fader-freq tabular';
      freqLabel.textContent = formatFreqShort(freq);

      wrap.appendChild(slider);
      col.appendChild(valSpan);
      col.appendChild(wrap);
      col.appendChild(freqLabel);
      dom.eqSlidersGrid.appendChild(col);

      bandSliderRefs.push(slider);
      bandValueRefs.push(valSpan);
    });
  }

  function renderDeviceClassUi() {
    const isHp = state.deviceClassView === 'headphone';
    if (dom.deviceClassSwitcher) {
      dom.deviceClassSwitcher.querySelectorAll('button[data-device-class]').forEach((btn) => {
        const match = btn.getAttribute('data-device-class') === state.deviceClassView;
        btn.classList.toggle('is-selected', match);
        btn.setAttribute('aria-pressed', String(match));
      });
    }
    if (dom.hpCategoryRow) {
      dom.hpCategoryRow.hidden = !isHp;
      dom.hpCategoryRow.querySelectorAll('button[data-hp-cat]').forEach((btn) => {
        const match = btn.getAttribute('data-hp-cat') === state.hpCategoryFilter;
        btn.classList.toggle('is-selected', match);
        btn.setAttribute('aria-pressed', String(match));
      });
    }
    if (dom.speakerSearchLabel) {
      dom.speakerSearchLabel.textContent = isHp
        ? 'Buscar audífono o tipo (IEM, Chi-Fi, TWS, Over-Ear, Gaming, Open-Ear...)'
        : 'Buscar modelo o alias (Charge 3, Kimiso, GTS, trolley...)';
    }
    if (dom.speakerSearchInput) {
      dom.speakerSearchInput.placeholder = isHp ? 'Buscar audífono...' : 'Buscar bocina...';
    }
  }

  function renderPresetButtons() {
    if (!dom.presetButtonsRow) return;
    const isHp = EqCalc.inferDeviceClass(state.activeSpeaker, state.deviceClassView) === 'headphone';
    const order = isHp
      ? (EqCalc.HEADPHONE_PRESET_ORDER || ['harman_smooth', 'anti_fatigue', 'clean_deep_bass', 'hp_voice', 'gaming_stage', 'spatial_cinema'])
      : ['flat_target', 'music', 'voice', 'cinema', 'bass_safe', 'night-dialogue'];
    const labels = isHp
      ? {
          harman_smooth: 'Harman Suave',
          anti_fatigue: 'Anti-Fatiga',
          clean_deep_bass: 'Sub-Grave Limpio',
          hp_voice: 'Voces / Podcast',
          gaming_stage: 'Gaming / Pasos',
          spatial_cinema: 'Cine Espacial'
        }
      : {
          flat_target: 'Corrección Base',
          music: 'Música Balanceada',
          voice: 'Voz / Podcast',
          cinema: 'Cine / Diálogos',
          bass_safe: 'Graves Seguros',
          'night-dialogue': 'Modo Noche / Diálogos'
        };

    dom.presetButtonsRow.innerHTML = '';
    order.forEach((id) => {
      const def = EqCalc.getPresetDefinition ? EqCalc.getPresetDefinition(id) : null;
      const isSelected = state.presetId === id;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = `preset-btn${isSelected ? ' is-selected' : ''}`;
      btn.setAttribute('data-preset', id);
      btn.setAttribute('aria-pressed', isSelected ? 'true' : 'false');
      btn.textContent = labels[id] || (def && (def.shortLabel || def.label)) || id;
      dom.presetButtonsRow.appendChild(btn);
    });

    if (dom.presetSectionHelp) {
      dom.presetSectionHelp.textContent = isHp
        ? 'Curvas seguras para audífonos Chi-Fi, TWS, Diademas y Open-Ear.'
        : 'Ajusta el carácter acústico manteniendo la protección de cono.';
    }
  }

  function updateManualFormBounds() {
    if (!dom.manualDeviceClass) return;
    const isHp = dom.manualDeviceClass.value === 'headphone';
    const fMinEl = document.getElementById('manualFreqMin');
    const fMaxEl = document.getElementById('manualFreqMax');
    const pRmsEl = document.getElementById('manualPowerRms');
    const impEl = document.getElementById('manualImpedance');
    const driverEl = document.getElementById('manualDriverType');
    const encEl = document.getElementById('manualEnclosureType');
    const nameEl = document.getElementById('manualModelName');

    if (dom.manualFreqMinLabel) dom.manualFreqMinLabel.textContent = isHp ? 'Frec. mínima (Hz, 18–300)' : 'Frec. mínima (Hz, 30–300)';
    if (dom.manualFreqMaxLabel) dom.manualFreqMaxLabel.textContent = isHp ? 'Frec. máxima (Hz, 8k–40k)' : 'Frec. máxima (Hz, 8k–24k)';
    if (dom.manualPowerRmsLabel) dom.manualPowerRmsLabel.textContent = isHp ? 'Potencia RMS entrada (W, 0.01–500)' : 'Potencia RMS real (W, 1–500)';
    if (dom.manualImpedanceLabel) dom.manualImpedanceLabel.textContent = isHp ? 'Impedancia (Ohmios, 2–600)' : 'Impedancia (Ohmios, 2–16)';
    if (dom.manualPmpoGroup) dom.manualPmpoGroup.hidden = isHp;
    if (dom.manualSubmitBtn) dom.manualSubmitBtn.textContent = isHp ? 'Aplicar audífono manual' : 'Aplicar bocina manual';

    if (fMinEl) {
      fMinEl.min = isHp ? '18' : '30';
      if (isHp && Number(fMinEl.value) === 90) fMinEl.value = '20';
      if (!isHp && Number(fMinEl.value) < 30) fMinEl.value = '90';
    }
    if (fMaxEl) {
      fMaxEl.max = isHp ? '40000' : '24000';
      if (isHp && Number(fMaxEl.value) === 15000) fMaxEl.value = '20000';
    }
    if (pRmsEl) {
      pRmsEl.min = isHp ? '0.01' : '1';
      pRmsEl.step = isHp ? '0.01' : '1';
      if (isHp && Number(pRmsEl.value) >= 10) pRmsEl.value = '0.05';
      if (!isHp && Number(pRmsEl.value) < 1) pRmsEl.value = '10';
    }
    if (impEl) {
      impEl.max = isHp ? '600' : '16';
      if (isHp && Number(impEl.value) === 4) impEl.value = '32';
      if (!isHp && Number(impEl.value) > 16) impEl.value = '4';
    }
    if (nameEl) {
      nameEl.placeholder = isHp ? 'Ej. IEM Chi-Fi 32 ohmios' : 'Ej. Bocina portátil 10W';
    }
    if (driverEl) {
      driverEl.innerHTML = isHp
        ? [
            '<option value="dynamic_headphone">Dinámico de diadema</option>',
            '<option value="iem_dynamic">IEM dinámico (1DD)</option>',
            '<option value="hybrid_dd_ba">Chi-Fi Híbrido (DD + Armadura Balanceada)</option>',
            '<option value="bone_conduction">Conducción ósea / Open-Ear</option>'
          ].join('')
        : [
            '<option value="full_range">Rango completo (1 vía)</option>',
            '<option value="2_way_woofer_tweeter">2 vías (Woofer + Tweeter)</option>'
          ].join('');
    }
    if (encEl) {
      encEl.innerHTML = isHp
        ? [
            '<option value="closed_back_plastic">Cerrado Over-Ear / Gaming</option>',
            '<option value="iem_sealed">Intra-aural sellado (IEM / TWS)</option>',
            '<option value="semi_in_ear">Semi-In-Ear / Earbud abierto</option>',
            '<option value="on_ear_open_foam">On-Ear con espuma / Retro</option>',
            '<option value="open_ear_transducer">Open-Ear / Conducción ósea</option>'
          ].join('')
        : [
            '<option value="passive_radiator_compact">Compacto con radiador pasivo</option>',
            '<option value="bass_reflex_plastic">Torre Bass-Reflex plástica</option>',
            '<option value="bass_reflex_plastic_large">Cabina Trolley grande</option>'
          ].join('');
    }
  }

  function renderSpeakerOptions() {
    const query = dom.speakerSearchInput ? dom.speakerSearchInput.value : '';
    const isHp = state.deviceClassView === 'headphone';
    state.filteredSpeakers = EqCalc.searchSpeakers(state.speakers, query, {
      deviceClass: state.deviceClassView,
      category: isHp ? state.hpCategoryFilter : 'all'
    });
    dom.speakerCount.textContent = String(state.filteredSpeakers.length);

    dom.speakerSelect.innerHTML = '';
    if (state.filteredSpeakers.length === 0) {
      const emptyOpt = document.createElement('option');
      emptyOpt.value = '';
      emptyOpt.textContent = 'Sin coincidencias — usa Ingreso manual';
      dom.speakerSelect.appendChild(emptyOpt);
      return;
    }

    state.filteredSpeakers.forEach((spk) => {
      const opt = document.createElement('option');
      opt.value = spk.id;
      opt.textContent = spk.model_name;
      if (state.activeSpeaker && spk.id === state.activeSpeaker.id) {
        opt.selected = true;
      }
      dom.speakerSelect.appendChild(opt);
    });
  }

  function renderCompareOptions() {
    if (!dom.compareSpeakerSelect) return;
    const prevValue = state.compareSpeakerId || '';
    dom.compareSpeakerSelect.innerHTML = '';

    const defaultOpt = document.createElement('option');
    defaultOpt.value = '';
    defaultOpt.textContent = 'Sin comparación';
    dom.compareSpeakerSelect.appendChild(defaultOpt);

    state.speakers.forEach((spk) => {
      const opt = document.createElement('option');
      opt.value = spk.id;
      opt.textContent = spk.model_name;
      if (spk.id === prevValue) {
        opt.selected = true;
      }
      dom.compareSpeakerSelect.appendChild(opt);
    });

    if (prevValue && !state.speakers.some((s) => s.id === prevValue)) {
      state.compareSpeakerId = '';
      dom.compareSpeakerSelect.value = '';
    }
  }

  function getActiveComparison(dsp) {
    if (!state.compareSpeakerId || !dsp || !EqCalc.compareDspProfiles) return null;
    const targetSpeaker = state.speakers.find((s) => s.id === state.compareSpeakerId);
    if (!targetSpeaker) return null;
    return EqCalc.compareDspProfiles(state.activeSpeaker, dsp, targetSpeaker, {
      presetId: state.presetId,
      placementMode: state.placementMode,
      fitMode: state.fitMode,
      crossfeedEnabled: state.crossfeedEnabled,
      sibilanceGuardEnabled: state.sibilanceGuardEnabled,
      sibilanceGuardHz: state.sibilanceGuardHz,
      sibilanceCutDb: state.sibilanceCutDb
    });
  }

  function truncateLabel(text, maxLen) {
    const clean = String(text || '').trim();
    if (clean.length <= maxLen) return clean;
    return `${clean.slice(0, Math.max(4, maxLen - 1))}…`;
  }

  function updateComparisonUi(dsp) {
    if (!dom.compareSummaryCard) return null;
    const comparison = getActiveComparison(dsp);
    if (!comparison) {
      dom.compareSummaryCard.hidden = true;
      return null;
    }

    dom.compareSummaryCard.hidden = false;
    if (dom.compareActiveName) {
      dom.compareActiveName.textContent = state.activeSpeaker ? state.activeSpeaker.model_name : 'Perfil activo';
    }
    if (dom.compareTargetName) {
      dom.compareTargetName.textContent = comparison.compareSpeaker.model_name;
    }
    if (dom.compareHpfDiff) {
      dom.compareHpfDiff.textContent = comparison.hpfText;
    }
    if (dom.comparePreGainDiff) {
      dom.comparePreGainDiff.textContent = comparison.preGainText;
    }
    if (dom.compareTonalDiff) {
      dom.compareTonalDiff.textContent = comparison.tonalSummary;
    }
    return comparison;
  }

  function formatPowerSpec(specs, isHeadphone) {
    const p = Number(specs.power_rms_watts) || 0;
    const z = Number(specs.impedance_ohms) || (isHeadphone ? 32 : 4);
    if (isHeadphone || p < 1) {
      const powerText = p < 1 ? `${Math.round(p * 1000)} mW` : `${p} W RMS`;
      return `${powerText} · ${z} Ω`;
    }
    return `${p} W RMS`;
  }

  function renderSpeakerInfo() {
    const spk = state.activeSpeaker;
    if (!spk) return;

    const specs = spk.specs;
    const isHp = EqCalc.inferDeviceClass(spk) === 'headphone';
    const confLabels = {
      estimado: 'estimado',
      medido_comunidad: 'medido comunidad',
      medido_verificado: 'verificado',
      oficial: 'oficial'
    };
    const driverLabels = {
      full_range: 'Rango completo',
      '2_way_woofer_tweeter': '2 vías (Woofer + Tweeter)',
      dynamic_headphone: 'Dinámico',
      iem_dynamic: 'IEM 1DD',
      hybrid_dd_ba: 'Híbrido DD+BA',
      bone_conduction: 'Conducción ósea'
    };

    dom.infoModelName.textContent = spk.model_name;
    dom.infoConfidenceBadge.textContent = confLabels[spk.confidence_level] || spk.confidence_level;
    dom.infoMetaLine.textContent = [
      isHp ? 'Audífono' : 'Bocina',
      formatPowerSpec(specs, isHp),
      `${specs.freq_min_hz}–${specs.freq_max_hz} Hz`,
      driverLabels[specs.driver_type] || specs.driver_type
    ].join(' · ');

    dom.infoDataSource.textContent = `Fuente: ${spk.data_source}`;
    if (isHp) {
      dom.infoPmpo.textContent = 'Protección auditiva activa: techo HPF y anti-sibilancia calibrados en mW/RMS reales.';
    } else {
      dom.infoPmpo.textContent = spk.claimed_pmpo_label
        ? `Etiqueta de caja: ${spk.claimed_pmpo_label}`
        : 'Sin cifra PMPO registrada (el DSP solo usa vatios RMS reales/estimados).';
    }
    dom.infoNotes.textContent = spk.notes || '';
  }

  /* ------------------------------------------------------------------------
     Cálculo DSP, actualización de UI y dibujo en Canvas
     ------------------------------------------------------------------------ */
  function recalculateAndApplyDsp() {
    const deviceClass = EqCalc.inferDeviceClass(state.activeSpeaker);
    const dsp = EqCalc.calculateDspProfile(state.activeSpeaker, {
      deviceClass,
      presetId: state.presetId,
      userOffsetsDb: state.userBandOffsets,
      micOffsetsDb: state.micBandOffsets,
      bassBoostPct: state.bassBoostPct,
      psychoBassPct: state.psychoBassPct,
      vocalClarityPct: state.vocalClarityPct,
      safeLoudnessPct: state.safeLoudnessPct,
      bassDb: state.bassDb,
      trebleDb: state.trebleDb,
      placementMode: state.placementMode,
      fitMode: state.fitMode,
      crossfeedEnabled: state.crossfeedEnabled,
      sibilanceGuardEnabled: state.sibilanceGuardEnabled,
      sibilanceGuardHz: state.sibilanceGuardHz,
      sibilanceCutDb: state.sibilanceCutDb,
      notchFilters: state.notchFilters,
      monoMode: state.monoMode,
      balanceLr: state.balanceLr / 100,
      swapLr: state.swapLr,
      invertPolarity: state.invertPolarity
    });
    state.currentDsp = dsp;
    const isHp = dsp.deviceClass === 'headphone';

    const signPre = dsp.preGainDb > 0 ? '+' : '';
    dom.preGainReadout.textContent = `${signPre}${dsp.preGainDb.toFixed(1)} dB · ${dsp.preGainLinear.toFixed(3)}x`;
    dom.hpfReadout.textContent = state.hpfEnabled
      ? `${dsp.hpfHz} Hz · 24 dB/oct`
      : 'Desactivado (5 Hz)';
    dom.limiterReadout.textContent = state.limiterEnabled
      ? `${dsp.limiter.thresholdDb.toFixed(1)} dBFS · ${dsp.limiter.ratio}:1`
      : 'Desactivado';

    if (dom.hpfProtectionDesc) {
      dom.hpfProtectionDesc.textContent = state.hpfEnabled
        ? (isHp
          ? `Corte subsónico: ${dsp.hpfHz} Hz · Limpia retumbo sin fatiga`
          : `Corte actual: ${dsp.hpfHz} Hz · Protege el cono de subgraves`)
        : 'HPF desactivado · Precaución con subgraves en volumen alto';
    }
    if (dom.limiterProtectionDesc) {
      const nightLabel = dsp.nightMode ? ' · Modo Noche' : (dsp.presetId === 'anti_fatigue' ? ' · Anti-Fatiga' : '');
      dom.limiterProtectionDesc.textContent = state.limiterEnabled
        ? `Umbral: ${dsp.limiter.thresholdDb.toFixed(1)} dBFS · Ratio ${dsp.limiter.ratio}:1${nightLabel}`
        : 'Limitador desactivado · Picos digitales sin recorte';
    }

    // Textos de efectos seguros
    const fx = dsp.effects;
    dom.safeBassBoostValue.textContent = `${state.bassBoostPct}%`;
    dom.safeBassMeta.textContent = isHp
      ? `Centrado en ${fx.safeBassHz} Hz · +${fx.safeBassGainDb.toFixed(1)} dB (bajo limpio)`
      : `Centrado en ${fx.safeBassHz} Hz · +${fx.safeBassGainDb.toFixed(1)} dB (protege 20–40 Hz)`;
    updatePsychoBassReadout();
    dom.vocalClarityValue.textContent = `${state.vocalClarityPct}%`;
    dom.vocalClarityMeta.textContent = `Presencia 1–3 kHz: +${fx.vocalClarityBoostDb.toFixed(1)} dB · Limpieza 250 Hz: ${fx.vocalClarityCutDb.toFixed(1)} dB`;
    dom.safeLoudnessValue.textContent = `${state.safeLoudnessPct}%`;
    dom.safeLoudnessMeta.textContent = dsp.nightMode
      ? `Modo Noche activo (${dsp.compressor.ratio}:1 desde ${dsp.compressor.thresholdDb} dB) + ganancia: +${fx.safeLoudnessGainDb.toFixed(1)} dB`
      : `Compresión suave + ganancia: +${fx.safeLoudnessGainDb.toFixed(1)} dB (máx. +5.0 dB)`;
    if (dom.stereoWidthMeta) {
      dom.stereoWidthMeta.textContent = state.activeSpeaker && state.activeSpeaker.channel_mode === 'mono'
        ? 'Dispositivo MONO: mantén en 100% (neutro) para evitar cancelación de fase'
        : 'Con compensación automática de volumen RMS';
    }

    // 10 bandas
    dsp.finalGains.forEach((gain, idx) => {
      if (bandSliderRefs[idx]) {
        bandSliderRefs[idx].value = String(gain);
      }
      if (bandValueRefs[idx]) {
        const prefix = gain > 0 ? '+' : '';
        bandValueRefs[idx].textContent = `${prefix}${gain.toFixed(1)}`;
      }
    });

    // Barra superior A/B y lectura de estado
    dom.abToggleBtn.setAttribute('aria-pressed', String(!state.bypassed));
    if (state.bypassed) {
      dom.abToggleBtn.textContent = 'EQ: BYPASS';
      dom.abToggleBtn.classList.remove('is-active');
      dom.abToggleBtn.classList.add('is-bypassed');
      if (dom.topStatusText) {
        dom.topStatusText.classList.remove('is-active');
        dom.topStatusText.classList.add('is-bypassed');
        dom.topStatusText.textContent = 'Bypass directo';
      }
    } else {
      dom.abToggleBtn.textContent = 'EQ: ON';
      dom.abToggleBtn.classList.remove('is-bypassed');
      dom.abToggleBtn.classList.add('is-active');
      if (dom.topStatusText) {
        dom.topStatusText.classList.remove('is-bypassed');
        dom.topStatusText.classList.add('is-active');
        dom.topStatusText.textContent = state.hpfEnabled
          ? `Activo · HPF ${dsp.hpfHz} Hz · Pre ${dsp.preGainDb.toFixed(1)} dB`
          : `Activo · Pre ${dsp.preGainDb.toFixed(1)} dB`;
      }
    }

    // Enviar al motor Web Audio (incluye Fit, Anti-Sibilancia, Crossfeed, enrutamiento L/R, notch y posición acústica)
    audioEngine.setHpfEnabled(state.hpfEnabled);
    audioEngine.setLimiterEnabled(state.limiterEnabled);
    audioEngine.setToneShelves(state.bassDb, state.trebleDb);
    audioEngine.setStereoWidth(state.stereoWidthPct);
    audioEngine.setPsychoBass(state.psychoBassPct, dsp.psychoBass ? dsp.psychoBass.fMinHz : 100);
    if (typeof audioEngine.setLoudnessTrim === 'function' && EqCalc.computeLoudnessMatchedLinear) {
      if (state.loudnessMatch) {
        const slots = {
          bypass: { bypassed: true }
        };
        const buildSlotEntry = (slotKey) => {
          if (state.abSlot === slotKey || (!state.bypassed && state.abSlot === 'bypass' && slotKey === 'A')) {
            return {
              dsp,
              hpfEnabled: state.hpfEnabled,
              bassDb: state.bassDb,
              trebleDb: state.trebleDb
            };
          }
          const snap = state.slotSnapshots[slotKey];
          if (!snap) return null;
          const snapDsp = EqCalc.calculateDspProfile(state.activeSpeaker, {
            deviceClass: EqCalc.inferDeviceClass(state.activeSpeaker),
            presetId: snap.presetId,
            userOffsetsDb: snap.userBandOffsets,
            micOffsetsDb: snap.micBandOffsets,
            bassBoostPct: snap.bassBoostPct,
            psychoBassPct: snap.psychoBassPct,
            vocalClarityPct: snap.vocalClarityPct,
            safeLoudnessPct: snap.safeLoudnessPct,
            bassDb: snap.bassDb,
            trebleDb: snap.trebleDb,
            placementMode: snap.placementMode,
            fitMode: snap.fitMode,
            crossfeedEnabled: snap.crossfeedEnabled,
            sibilanceGuardEnabled: snap.sibilanceGuardEnabled,
            sibilanceGuardHz: snap.sibilanceGuardHz,
            sibilanceCutDb: snap.sibilanceCutDb,
            notchFilters: snap.notchFilters
          });
          return {
            dsp: snapDsp,
            hpfEnabled: snap.hpfEnabled !== false,
            bassDb: Number(snap.bassDb) || 0,
            trebleDb: Number(snap.trebleDb) || 0
          };
        };
        const entryA = buildSlotEntry('A');
        const entryB = buildSlotEntry('B');
        if (entryA) slots.A = entryA;
        if (entryB) slots.B = entryB;
        const trims = EqCalc.computeLoudnessMatchedLinear(slots);
        const activeKey = state.abSlot === 'B' ? 'B' : 'A';
        audioEngine.setLoudnessTrim(trims[activeKey] || 1.0, trims.bypass || 1.0);
      } else {
        audioEngine.setLoudnessTrim(1.0, 1.0);
      }
    }
    audioEngine.setBypass(state.bypassed);
    audioEngine.applyDspProfile(dsp);

    if (!state._restoringHistory && state.abSlot !== 'bypass') {
      state.slotSnapshots[state.abSlot] = captureEditableSnapshot();
    }
    syncV2ControlReadouts(dsp);

    // Sincronizar en vivo con Equalizer APO (Windows) si hay archivo vinculado (debounce 80 ms)
    if (liveDesktopBridge && liveDesktopBridge.isConnected()) {
      liveDesktopBridge.scheduleSync(
        state.activeSpeaker,
        dsp,
        state,
        (fileName) => {
          setLiveApoStatus(`Sincronizando en vivo: ${fileName}`, 'connected');
        },
        () => {
          setLiveApoStatus('Error al escribir en disco. Vuelve a vincular el archivo.', 'error');
        }
      );
    }

    updateMediaSessionMetadata();
    updateComparisonUi(dsp);
    drawEqCurve(dsp);
  }

  function updatePsychoBassReadout() {
    if (!dom.psychoBassValue || !dom.psychoBassMeta) return;
    dom.psychoBassValue.textContent = `${state.psychoBassPct}%`;

    const pb = state.currentDsp && state.currentDsp.psychoBass
      ? state.currentDsp.psychoBass
      : { lowHz: 56, highHz: 115 };
    const statusMap = {
      idle: 'Listo (AudioWorklet al reproducir)',
      loading: 'Cargando AudioWorklet...',
      active: 'AudioWorklet activo (fuera del hilo principal)',
      'fallback-file': 'Bypass transparente (modo archivo local)',
      unsupported: 'Bypass transparente (AudioWorklet no disponible)'
    };
    const statusText = statusMap[audioEngine.psychoWorkletStatus] || statusMap.idle;
    dom.psychoBassMeta.textContent = `Armónicos 110–280 Hz (sub ${pb.lowHz}–${pb.highHz} Hz) · ${statusText}`;
  }

  function startMeterLoop() {
    if (state.meterRafId) {
      cancelAnimationFrame(state.meterRafId);
      state.meterRafId = null;
    }
    if (state.lightMode) {
      if (dom.vuMeterFill) dom.vuMeterFill.style.width = '0%';
      if (dom.vuMeterDb) dom.vuMeterDb.textContent = 'Modo Ligero';
      if (dom.limiterActiveBadge) {
        dom.limiterActiveBadge.textContent = 'Animación pausada';
        dom.limiterActiveBadge.classList.remove('is-limiting');
      }
      return;
    }

    state.lastFrameTs = performance.now();
    const tick = (nowTs) => {
      if (state.lightMode) {
        state.meterRafId = null;
        return;
      }

      // Detector ligero de retrasos sostenidos en el hilo principal (> 50 ms)
      if (document.visibilityState === 'visible' && state.lastFrameTs > 0) {
        const dt = nowTs - state.lastFrameTs;
        if (dt > 55 && dt < 1000) {
          state.jankSlowFrames += 1;
          if (state.jankSlowFrames >= 10 && !state.jankAlertShown) {
            state.jankAlertShown = true;
            if (dom.perfJankAlert) dom.perfJankAlert.hidden = false;
          }
        } else if (dt <= 35 && state.jankSlowFrames > 0) {
          state.jankSlowFrames = Math.max(0, state.jankSlowFrames - 1);
        }
      }
      state.lastFrameTs = nowTs;

      if (state.activeTab === 'ecualizador') {
        const stats = audioEngine.getOutputMeterStats();
        const pct = Math.round(stats.levelNorm * 100);
        if (dom.vuMeterFill) {
          dom.vuMeterFill.style.width = `${pct}%`;
          const track = dom.vuMeterFill.parentElement;
          if (track) track.setAttribute('aria-valuenow', String(pct));
        }
        if (dom.vuMeterDb) {
          dom.vuMeterDb.textContent = `${stats.rmsDb.toFixed(1)} dBFS`;
        }
        if (dom.limiterActiveBadge) {
          if (state.bypassed || !state.limiterEnabled) {
            dom.limiterActiveBadge.textContent = state.bypassed ? 'Bypass' : 'Limitador apagado';
            dom.limiterActiveBadge.classList.remove('is-limiting');
          } else if (stats.limiterEngaged) {
            dom.limiterActiveBadge.textContent = `Protegiendo (${stats.limiterReductionDb.toFixed(1)} dB)`;
            dom.limiterActiveBadge.classList.add('is-limiting');
          } else {
            dom.limiterActiveBadge.textContent = 'Limitador listo';
            dom.limiterActiveBadge.classList.remove('is-limiting');
          }
        }

        if (
          state.rtaEnabled &&
          state.currentDsp &&
          document.visibilityState === 'visible' &&
          audioEngine.ctx &&
          audioEngine.ctx.state === 'running' &&
          nowTs - state.lastRtaDrawTs >= 32
        ) {
          state.lastRtaDrawTs = nowTs;
          drawEqCurve(state.currentDsp);
        }
      }

      if (state.activeTab === 'ajustes' && nowTs - state.lastPerfUiTs > 500) {
        state.lastPerfUiTs = nowTs;
        updatePerformanceMonitorUi();
      }

      state.meterRafId = requestAnimationFrame(tick);
    };
    state.meterRafId = requestAnimationFrame(tick);
  }

  function drawEqCurve(dsp) {
    const canvas = dom.eqCurveCanvas;
    if (!canvas) return;

    const rect = canvas.getBoundingClientRect();
    if (rect.width <= 0) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const width = Math.max(300, Math.round(rect.width));
    const height = Math.max(200, Math.round(rect.height || 230));

    if (canvas.width !== width * dpr || canvas.height !== height * dpr) {
      canvas.width = width * dpr;
      canvas.height = height * dpr;
    }

    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const padLeft = 38;
    const padRight = 16;
    const padTop = 18;
    const padBottom = 26;
    const plotW = width - padLeft - padRight;
    const plotH = height - padTop - padBottom;

    ctx.fillStyle = '#070C18';
    ctx.fillRect(0, 0, width, height);

    const minHz = 20;
    const maxHz = 20000;
    const minDb = -15;
    const maxDb = 15;

    const freqToX = (f) => {
      const norm = Math.log10(f / minHz) / Math.log10(maxHz / minHz);
      return padLeft + norm * plotW;
    };

    const dbToY = (db) => {
      const clamped = Math.max(minDb, Math.min(maxDb, db));
      const norm = (maxDb - clamped) / (maxDb - minDb);
      return padTop + norm * plotH;
    };

    const dbLines = [-12, -6, 0, 6, 12];
    ctx.font = '11px ui-monospace, monospace';
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';

    dbLines.forEach((db) => {
      const y = dbToY(db);
      ctx.strokeStyle = db === 0 ? '#334155' : '#162032';
      ctx.lineWidth = db === 0 ? 1.25 : 1;
      ctx.beginPath();
      ctx.moveTo(padLeft, y);
      ctx.lineTo(width - padRight, y);
      ctx.stroke();

      ctx.fillStyle = db === 0 ? '#CBD5E1' : '#64748B';
      ctx.fillText(`${db > 0 ? '+' : ''}${db}`, padLeft - 6, y);
    });

    const freqMarkers = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';

    freqMarkers.forEach((f) => {
      const x = freqToX(f);
      ctx.strokeStyle = '#162032';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x, padTop);
      ctx.lineTo(x, padTop + plotH);
      ctx.stroke();

      ctx.fillStyle = '#94A3B8';
      ctx.fillText(formatFreqShort(f), x, padTop + plotH + 7);
    });

    // Analizador RTA FFT en tiempo real (solo si RTA está activo y Modo Ligero apagado)
    if (state.rtaEnabled && !state.lightMode && audioEngine.isInitialized && typeof audioEngine.getRtaSpectrumStats === 'function') {
      const rta = audioEngine.getRtaSpectrumStats();
      if (rta && rta.levels && rta.levels.length > 0) {
        const count = rta.levels.length;
        ctx.save();
        for (let i = 0; i < count; i += 1) {
          const fLow = minHz * Math.pow(maxHz / minHz, i / count);
          const fHigh = minHz * Math.pow(maxHz / minHz, (i + 1) / count);
          const x0 = freqToX(fLow) + 1;
          const x1 = freqToX(fHigh) - 1;
          const barW = Math.max(2, x1 - x0);
          const mag = rta.levels[i] || 0;
          const barH = Math.max(0, mag * plotH);
          if (barH > 1) {
            ctx.fillStyle = 'rgba(56, 189, 248, 0.22)';
            ctx.fillRect(x0, padTop + plotH - barH, barW, barH);
          }
          const peakH = Math.max(0, (rta.peaks ? rta.peaks[i] : 0) * plotH);
          if (peakH > 2) {
            ctx.fillStyle = 'rgba(125, 211, 252, 0.72)';
            ctx.fillRect(x0, padTop + plotH - peakH - 2, barW, 2);
          }
        }
        ctx.restore();
      }
    }

    const comparison = getActiveComparison(dsp);

    // Calcular geometría de leyenda superior derecha primero para evitar solapamientos con etiquetas HPF
    let legendRect = null;
    let labelA = '';
    let labelB = '';
    const isNarrowCanvas = width < 500;
    if (comparison) {
      const maxChars = isNarrowCanvas ? 11 : 22;
      labelA = `A: ${truncateLabel(state.activeSpeaker && state.activeSpeaker.model_name, maxChars)}`;
      labelB = `B: ${truncateLabel(comparison.compareSpeaker.model_name, maxChars)}`;
      ctx.save();
      ctx.font = isNarrowCanvas ? '10px ui-monospace, monospace' : '11px ui-monospace, monospace';
      const maxTextW = Math.max(ctx.measureText(labelA).width, ctx.measureText(labelB).width);
      const boxW = Math.min(plotW * 0.46, maxTextW + 32);
      const boxH = isNarrowCanvas ? 36 : 42;
      const boxX = width - padRight - boxW - 6;
      const boxY = padTop + 4;
      legendRect = { boxX, boxY, boxW, boxH };
      ctx.restore();
    }

    let xHpfA = -1;
    let xHpfB = -1;
    if (state.hpfEnabled) {
      xHpfA = freqToX(dsp.hpfHz);
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = 'rgba(244, 63, 94, 0.78)';
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(xHpfA, padTop);
      ctx.lineTo(xHpfA, padTop + plotH);
      ctx.stroke();
      ctx.restore();
    }

    if (comparison && state.hpfEnabled) {
      xHpfB = freqToX(comparison.compareDsp.hpfHz);
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = 'rgba(245, 158, 11, 0.78)';
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(xHpfB, padTop);
      ctx.lineTo(xHpfB, padTop + plotH);
      ctx.stroke();
      ctx.restore();
    }

    if (state.hpfEnabled) {
      ctx.save();
      ctx.font = isNarrowCanvas ? '10px ui-monospace, monospace' : '11px ui-monospace, monospace';
      ctx.textBaseline = 'top';
      const rightLimit = legendRect ? legendRect.boxX - 6 : width - padRight - 4;
      const hpfAText = comparison
        ? (isNarrowCanvas ? `A: ${dsp.hpfHz}Hz` : `HPF A: ${dsp.hpfHz}Hz`)
        : `HPF ${dsp.hpfHz}Hz`;

      if (comparison && xHpfB >= 0) {
        const hpfBText = isNarrowCanvas
          ? `B: ${comparison.compareDsp.hpfHz}Hz`
          : `HPF B: ${comparison.compareDsp.hpfHz}Hz`;
        const wA = ctx.measureText(hpfAText).width;
        const wB = ctx.measureText(hpfBText).width;
        const closePair = Math.abs(xHpfA - xHpfB) < Math.max(wA, wB) + 12;

        if (closePair) {
          // Colocar etiqueta izquierda hacia la izquierda y etiqueta derecha hacia la derecha (sin cruzar líneas)
          const leftIsA = xHpfA <= xHpfB;
          const xLeft = leftIsA ? xHpfA : xHpfB;
          const xRight = leftIsA ? xHpfB : xHpfA;
          const leftText = leftIsA ? hpfAText : hpfBText;
          const rightText = leftIsA ? hpfBText : hpfAText;
          const leftColor = leftIsA ? '#FDA4AF' : '#FCD34D';
          const rightColor = leftIsA ? '#FCD34D' : '#FDA4AF';
          const leftW = leftIsA ? wA : wB;
          const rightW = leftIsA ? wB : wA;

          if (xLeft - 5 - leftW >= padLeft + 2) {
            ctx.fillStyle = leftColor;
            ctx.textAlign = 'right';
            ctx.fillText(leftText, xLeft - 5, padTop + 4);
          } else {
            ctx.fillStyle = leftColor;
            ctx.textAlign = 'left';
            ctx.fillText(leftText, Math.min(rightLimit - leftW, xRight + 5), padTop + 4);
          }

          const rightY = (xLeft - 5 - leftW >= padLeft + 2) ? padTop + 4 : padTop + 18;
          ctx.fillStyle = rightColor;
          ctx.textAlign = 'left';
          ctx.fillText(rightText, Math.min(rightLimit - rightW, xRight + 5), rightY);
        } else {
          ctx.fillStyle = '#FDA4AF';
          ctx.textAlign = 'left';
          ctx.fillText(hpfAText, Math.min(rightLimit - wA, xHpfA + 5), padTop + 4);

          ctx.fillStyle = '#FCD34D';
          ctx.textAlign = 'left';
          ctx.fillText(hpfBText, Math.min(rightLimit - wB, xHpfB + 5), padTop + 4);
        }
      } else {
        const wA = ctx.measureText(hpfAText).width;
        ctx.fillStyle = '#FDA4AF';
        ctx.textAlign = 'left';
        ctx.fillText(hpfAText, Math.min(width - padRight - wA - 4, xHpfA + 5), padTop + 4);
      }
      ctx.restore();
    }

    const yPre = dbToY(dsp.preGainDb);
    ctx.save();
    ctx.setLineDash([3, 4]);
    ctx.strokeStyle = 'rgba(34, 197, 94, 0.65)';
    ctx.lineWidth = 1.25;
    ctx.beginPath();
    ctx.moveTo(padLeft, yPre);
    ctx.lineTo(width - padRight, yPre);
    ctx.stroke();
    ctx.restore();

    if (dsp.sibilanceGuard && dsp.sibilanceGuard.enabled && Math.abs(dsp.sibilanceGuard.gainDb) >= 0.1) {
      const xSib = freqToX(dsp.sibilanceGuard.freqHz || 6800);
      ctx.save();
      ctx.setLineDash([3, 4]);
      ctx.strokeStyle = 'rgba(192, 132, 252, 0.72)';
      ctx.lineWidth = 1.3;
      ctx.beginPath();
      ctx.moveTo(xSib, padTop);
      ctx.lineTo(xSib, padTop + plotH);
      ctx.stroke();
      if (!comparison) {
        ctx.font = isNarrowCanvas ? '10px ui-monospace, monospace' : '11px ui-monospace, monospace';
        ctx.fillStyle = '#D8B4FE';
        ctx.textAlign = 'right';
        ctx.textBaseline = 'top';
        ctx.fillText(`De-Ess ${(dsp.sibilanceGuard.freqHz / 1000).toFixed(1)}k`, Math.min(width - padRight - 4, xSib - 5), padTop + 4);
      }
      ctx.restore();
    }

    const numPoints = 180;
    const freqs = new Float32Array(numPoints);
    for (let i = 0; i < numPoints; i += 1) {
      const t = i / (numPoints - 1);
      freqs[i] = minHz * Math.pow(maxHz / minHz, t);
    }
    const responseDb = audioEngine.computeCombinedResponseDb(freqs, dsp);

    const zeroY = dbToY(0);
    ctx.beginPath();
    for (let i = 0; i < numPoints; i += 1) {
      const x = freqToX(freqs[i]);
      const y = dbToY(responseDb[i]);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.lineTo(freqToX(freqs[numPoints - 1]), zeroY);
    ctx.lineTo(freqToX(freqs[0]), zeroY);
    ctx.closePath();

    if (state.bypassed) {
      ctx.fillStyle = 'rgba(148, 163, 184, 0.08)';
    } else {
      const grad = ctx.createLinearGradient(0, padTop, 0, padTop + plotH);
      grad.addColorStop(0, 'rgba(56, 189, 248, 0.28)');
      grad.addColorStop(0.55, 'rgba(56, 189, 248, 0.12)');
      grad.addColorStop(1, 'rgba(56, 189, 248, 0.02)');
      ctx.fillStyle = grad;
    }
    ctx.fill();

    // Curva del perfil comparado (B) en línea discontinua ámbar (#F59E0B)
    if (comparison) {
      const compareResponseDb = audioEngine.computeCombinedResponseDb(freqs, comparison.compareDsp, {
        forceAnalytical: true,
        hpfEnabled: state.hpfEnabled
      });
      ctx.save();
      ctx.setLineDash([6, 4]);
      ctx.beginPath();
      for (let i = 0; i < numPoints; i += 1) {
        const x = freqToX(freqs[i]);
        const y = dbToY(compareResponseDb[i]);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = '#F59E0B';
      ctx.lineWidth = 2.2;
      ctx.stroke();
      ctx.restore();
    }

    // Curva del perfil activo (A) en línea sólida azul cian (#38BDF8)
    ctx.beginPath();
    for (let i = 0; i < numPoints; i += 1) {
      const x = freqToX(freqs[i]);
      const y = dbToY(responseDb[i]);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.strokeStyle = state.bypassed ? '#64748B' : '#38BDF8';
    ctx.lineWidth = 2.5;
    ctx.stroke();

    dsp.bandsHz.forEach((f, idx) => {
      const x = freqToX(f);
      const y = dbToY(dsp.finalGains[idx]);
      ctx.beginPath();
      ctx.arc(x, y, 3.6, 0, Math.PI * 2);
      ctx.fillStyle = state.bypassed ? '#94A3B8' : '#7DD3FC';
      ctx.fill();
    });

    // Leyenda en esquina superior derecha cuando hay comparación activa
    if (comparison && legendRect) {
      const { boxX, boxY, boxW, boxH } = legendRect;
      const row1Y = boxY + (isNarrowCanvas ? 11 : 13);
      const row2Y = boxY + (isNarrowCanvas ? 25 : 29);

      ctx.save();
      ctx.font = isNarrowCanvas ? '10px ui-monospace, monospace' : '11px ui-monospace, monospace';
      ctx.fillStyle = 'rgba(11, 17, 32, 0.88)';
      ctx.strokeStyle = '#26354D';
      ctx.lineWidth = 1;
      ctx.fillRect(boxX, boxY, boxW, boxH);
      ctx.strokeRect(boxX, boxY, boxW, boxH);

      // Swatch A (cian sólido)
      ctx.strokeStyle = state.bypassed ? '#64748B' : '#38BDF8';
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.moveTo(boxX + 7, row1Y);
      ctx.lineTo(boxX + 21, row1Y);
      ctx.stroke();

      ctx.fillStyle = '#E2E8F0';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(labelA, boxX + 26, row1Y, Math.max(20, boxW - 32));

      // Swatch B (ámbar discontinuo)
      ctx.setLineDash([4, 3]);
      ctx.strokeStyle = '#F59E0B';
      ctx.lineWidth = 2.0;
      ctx.beginPath();
      ctx.moveTo(boxX + 7, row2Y);
      ctx.lineTo(boxX + 21, row2Y);
      ctx.stroke();
      ctx.setLineDash([]);

      ctx.fillStyle = '#FDE68A';
      ctx.fillText(labelB, boxX + 26, row2Y, Math.max(20, boxW - 32));
      ctx.restore();
    }
  }

  /* ------------------------------------------------------------------------
     Eventos de usuario
     ------------------------------------------------------------------------ */
  function bindEvents() {
    const tabListEl = document.querySelector('[role="tablist"]');
    const tabListBtns = Array.from(dom.tabButtons);
    tabListBtns.forEach((btn) => {
      btn.addEventListener('click', () => {
        switchTab(btn.getAttribute('data-tab'));
      });
    });

    if (tabListEl && tabListBtns.length > 0) {
      tabListEl.addEventListener('keydown', (e) => {
        const currentTab = e.target && e.target.closest ? e.target.closest('[role="tab"]') : null;
        if (!currentTab) return;
        const currentIdx = tabListBtns.indexOf(currentTab);
        if (currentIdx === -1) return;

        let nextIdx = -1;
        if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {
          nextIdx = (currentIdx + 1) % tabListBtns.length;
        } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
          nextIdx = (currentIdx - 1 + tabListBtns.length) % tabListBtns.length;
        } else if (e.key === 'Home') {
          nextIdx = 0;
        } else if (e.key === 'End') {
          nextIdx = tabListBtns.length - 1;
        } else {
          return;
        }

        e.preventDefault();
        e.stopPropagation();
        const targetTab = tabListBtns[nextIdx];
        if (targetTab) {
          switchTab(targetTab.getAttribute('data-tab'));
          targetTab.focus();
        }
      });
    }

    dom.abToggleBtn.addEventListener('click', () => {
      audioEngine.init();
      state.bypassed = !state.bypassed;
      state.abSlot = state.bypassed ? 'bypass' : (state.abSlot === 'bypass' ? 'A' : state.abSlot);
      recalculateAndApplyDsp();
    });

    function selectActiveDevice(found, opts) {
      if (!found) return;
      const prevClass = EqCalc.inferDeviceClass(state.activeSpeaker);
      const nextClass = EqCalc.inferDeviceClass(found);
      const classChanged = prevClass !== nextClass;

      state.activeSpeaker = found;
      state.deviceClassView = nextClass;
      state.userBandOffsets = new Array(10).fill(0);
      state.notchFilters = [];
      state.placementMode = found.recommendedPlacement || 'free';
      state.fitMode = found.recommendedFit || 'sealed';
      state.crossfeedEnabled = null;
      state.sibilanceGuardEnabled = null;
      state.sibilanceGuardHz = null;
      state.sibilanceCutDb = -3.5;

      if (classChanged || (opts && opts.resetPresetToClassDefault)) {
        state.presetId = nextClass === 'headphone' ? 'harman_smooth' : 'flat_target';
      }
      if (dom.manualSuccess && !(opts && opts.keepManualNotice)) {
        dom.manualSuccess.hidden = true;
      }
      renderDeviceClassUi();
      renderPresetButtons();
      renderSpeakerInfo();
      recalculateAndApplyDsp();
      commitHistoryChange();
    }

    if (dom.deviceClassSwitcher) {
      dom.deviceClassSwitcher.addEventListener('click', (e) => {
        const btn = e.target.closest('button[data-device-class]');
        if (!btn) return;
        const nextClass = btn.getAttribute('data-device-class') || 'speaker';
        if (nextClass === state.deviceClassView) return;
        state.deviceClassView = nextClass;
        state.hpCategoryFilter = 'all';
        renderDeviceClassUi();
        renderSpeakerOptions();
        if (state.filteredSpeakers.length > 0 && !state.filteredSpeakers.some((s) => s.id === state.activeSpeaker.id)) {
          selectActiveDevice(state.filteredSpeakers[0], { resetPresetToClassDefault: true });
        } else {
          renderPresetButtons();
          recalculateAndApplyDsp();
        }
      });
    }

    if (dom.hpCategoryRow) {
      dom.hpCategoryRow.addEventListener('click', (e) => {
        const btn = e.target.closest('button[data-hp-cat]');
        if (!btn) return;
        state.hpCategoryFilter = btn.getAttribute('data-hp-cat') || 'all';
        renderDeviceClassUi();
        renderSpeakerOptions();
        if (state.filteredSpeakers.length > 0 && !state.filteredSpeakers.some((s) => s.id === state.activeSpeaker.id)) {
          selectActiveDevice(state.filteredSpeakers[0]);
        }
      });
    }

    dom.speakerSearchInput.addEventListener('input', () => {
      renderSpeakerOptions();
      if (state.filteredSpeakers.length > 0 && !state.filteredSpeakers.some((s) => s.id === state.activeSpeaker.id)) {
        selectActiveDevice(state.filteredSpeakers[0]);
      }
    });

    dom.speakerSelect.addEventListener('change', () => {
      const found = state.speakers.find((s) => s.id === dom.speakerSelect.value);
      if (found) {
        selectActiveDevice(found);
      }
    });

    if (dom.compareSpeakerSelect) {
      dom.compareSpeakerSelect.addEventListener('change', () => {
        state.compareSpeakerId = dom.compareSpeakerSelect.value || '';
        if (state.currentDsp) {
          updateComparisonUi(state.currentDsp);
          drawEqCurve(state.currentDsp);
        }
      });
    }

    if (dom.manualDeviceClass) {
      dom.manualDeviceClass.addEventListener('change', () => {
        updateManualFormBounds();
      });
    }

    dom.toggleManualBtn.addEventListener('click', () => {
      const isOpen = !dom.manualSpeakerPanel.hidden;
      dom.manualSpeakerPanel.hidden = isOpen;
      dom.toggleManualBtn.setAttribute('aria-expanded', String(!isOpen));
      if (!isOpen && dom.manualDeviceClass) {
        dom.manualDeviceClass.value = state.deviceClassView;
        updateManualFormBounds();
      }
      if (!isOpen && dom.manualSuccess) {
        dom.manualSuccess.hidden = true;
      }
    });

    dom.manualSpeakerPanel.addEventListener('submit', (e) => {
      e.preventDefault();
      const manualClass = dom.manualDeviceClass ? dom.manualDeviceClass.value : 'speaker';
      const isHp = manualClass === 'headphone';
      const rawInput = {
        deviceClass: manualClass,
        model_name: document.getElementById('manualModelName').value,
        brand: document.getElementById('manualBrand').value,
        freq_min_hz: document.getElementById('manualFreqMin').value,
        freq_max_hz: document.getElementById('manualFreqMax').value,
        power_rms_watts: document.getElementById('manualPowerRms').value,
        impedance_ohms: document.getElementById('manualImpedance').value
      };

      const check = EqCalc.validateManualSpeakerInput(rawInput);
      if (!check.valid) {
        dom.manualErrors.hidden = false;
        dom.manualErrors.innerHTML = check.errors.map((err) => `<div>• ${escapeHtml(err)}</div>`).join('');
        if (dom.manualSuccess) dom.manualSuccess.hidden = true;
        return;
      }

      dom.manualErrors.hidden = true;
      dom.manualErrors.textContent = '';

      const enclosure = document.getElementById('manualEnclosureType').value;
      const driver = document.getElementById('manualDriverType').value;
      const pmpoText = isHp ? '' : document.getElementById('manualPmpoLabel').value.trim();

      let category = 'compact_portable';
      if (isHp) {
        if (enclosure === 'iem_sealed') category = 'iem_wired';
        else if (enclosure === 'semi_in_ear') category = 'tws_in_ear';
        else if (enclosure === 'on_ear_open_foam') category = 'on_ear_portable';
        else if (enclosure === 'open_ear_transducer') category = 'open_ear_bone';
        else category = 'over_ear_closed';
      } else {
        category = enclosure === 'bass_reflex_plastic_large'
          ? 'party_trolley'
          : (enclosure === 'bass_reflex_plastic' ? 'tower_subwoofer' : 'compact_portable');
      }

      const customSpeaker = {
        id: EqCalc.toSlug(rawInput.model_name),
        deviceClass: manualClass,
        model_name: rawInput.model_name.trim(),
        brand: rawInput.brand.trim(),
        category,
        is_generic_category_profile: false,
        confidence_level: 'estimado',
        data_source: 'Ingreso manual del usuario en OpenSpeaker EQ PWA',
        claimed_pmpo_label: pmpoText || null,
        model_aliases: [],
        specs: {
          freq_min_hz: Number(rawInput.freq_min_hz),
          freq_max_hz: Number(rawInput.freq_max_hz),
          impedance_ohms: Number(rawInput.impedance_ohms),
          power_rms_watts: Number(rawInput.power_rms_watts),
          power_peak_watts: null,
          sensitivity_db: null,
          driver_type: driver,
          enclosure_type: enclosure
        },
        connections: [isHp ? 'aux' : 'bluetooth'],
        recommendedFit: isHp ? (enclosure === 'semi_in_ear' ? 'loose' : (enclosure === 'open_ear_transducer' ? 'fabric-open' : 'sealed')) : undefined,
        crossfeedDefault: isHp ? true : undefined,
        sibilanceGuardDefault: isHp && driver === 'hybrid_dd_ba',
        notes: isHp
          ? 'Audífono ingresado manualmente; protección auditiva por HPF subsónico y limitador activo.'
          : 'Perfil ingresado manualmente; los cálculos DSP ignoran cifras PMPO y protegen la excursión del parlante.'
      };

      const existingIdx = state.speakers.findIndex((s) => s.id === customSpeaker.id);
      if (existingIdx >= 0) {
        state.speakers[existingIdx] = customSpeaker;
      } else {
        state.speakers.unshift(customSpeaker);
      }

      state.deviceClassView = manualClass;
      state.hpCategoryFilter = 'all';
      dom.speakerSearchInput.value = '';
      renderDeviceClassUi();
      selectActiveDevice(customSpeaker, { keepManualNotice: true });
      renderSpeakerOptions();
      renderCompareOptions();
      dom.speakerSelect.value = customSpeaker.id;

      dom.manualSpeakerPanel.hidden = true;
      dom.toggleManualBtn.setAttribute('aria-expanded', 'false');
      if (dom.manualSuccess) {
        dom.manualSuccess.textContent = `Perfil manual "${customSpeaker.model_name}" aplicado correctamente.`;
        dom.manualSuccess.hidden = false;
      }

      if (state.cloudUser && window.OpenSpeakerCloudBridge) {
        window.OpenSpeakerCloudBridge.saveCustomSpeaker({
          modelName: customSpeaker.model_name,
          brand: customSpeaker.brand,
          claimedPmpoLabel: customSpeaker.claimed_pmpo_label,
          freqMinHz: customSpeaker.specs.freq_min_hz,
          freqMaxHz: customSpeaker.specs.freq_max_hz,
          impedanceOhms: customSpeaker.specs.impedance_ohms,
          powerRmsWatts: customSpeaker.specs.power_rms_watts,
          driverType: customSpeaker.specs.driver_type,
          enclosureType: customSpeaker.specs.enclosure_type
        }).then(() => {
          setAccountStatus('');
        }).catch(() => {
          setAccountStatus('No se pudo sincronizar el dispositivo personalizado con tu cuenta. Sigue activo localmente.');
        });
      }
    });

    dom.hpfToggle.addEventListener('change', () => {
      state.hpfEnabled = dom.hpfToggle.checked;
      recalculateAndApplyDsp();
    });

    dom.limiterToggle.addEventListener('change', () => {
      state.limiterEnabled = dom.limiterToggle.checked;
      recalculateAndApplyDsp();
    });

    dom.presetButtonsRow.addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-preset]');
      if (!btn) return;
      state.presetId = btn.getAttribute('data-preset');
      updatePresetButtonSelection();
      recalculateAndApplyDsp();
      commitHistoryChange();
    });

    if (dom.placementButtonsRow) {
      dom.placementButtonsRow.addEventListener('click', (e) => {
        const btn = e.target.closest('button[data-placement]');
        if (!btn) return;
        state.placementMode = btn.getAttribute('data-placement') || 'free';
        recalculateAndApplyDsp();
        commitHistoryChange();
      });
    }

    if (dom.fitButtonsRow) {
      dom.fitButtonsRow.addEventListener('click', (e) => {
        const btn = e.target.closest('button[data-fit]');
        if (!btn) return;
        state.fitMode = btn.getAttribute('data-fit') || 'sealed';
        recalculateAndApplyDsp();
        commitHistoryChange();
      });
    }

    const handleCrossfeedToggle = (checked) => {
      state.crossfeedEnabled = Boolean(checked);
      recalculateAndApplyDsp();
      commitHistoryChange();
    };
    if (dom.crossfeedToggle) {
      dom.crossfeedToggle.addEventListener('change', () => handleCrossfeedToggle(dom.crossfeedToggle.checked));
    }
    if (dom.effectsCrossfeedToggle) {
      dom.effectsCrossfeedToggle.addEventListener('change', () => handleCrossfeedToggle(dom.effectsCrossfeedToggle.checked));
    }

    const handleSibilanceToggle = (checked) => {
      state.sibilanceGuardEnabled = Boolean(checked);
      recalculateAndApplyDsp();
      commitHistoryChange();
    };
    if (dom.sibilanceGuardToggle) {
      dom.sibilanceGuardToggle.addEventListener('change', () => handleSibilanceToggle(dom.sibilanceGuardToggle.checked));
    }
    if (dom.effectsSibilanceToggle) {
      dom.effectsSibilanceToggle.addEventListener('change', () => handleSibilanceToggle(dom.effectsSibilanceToggle.checked));
    }

    if (dom.sibilanceFreqSlider) {
      const updateSibFreq = () => {
        state.sibilanceGuardHz = Math.max(4500, Math.min(10000, Number(dom.sibilanceFreqSlider.value) || 6800));
        recalculateAndApplyDsp();
      };
      dom.sibilanceFreqSlider.addEventListener('input', updateSibFreq);
      dom.sibilanceFreqSlider.addEventListener('change', () => commitHistoryChange());
      attachWheelFineTune(dom.sibilanceFreqSlider, () => { updateSibFreq(); commitHistoryChange(); });
    }

    if (dom.sibilanceCutSlider) {
      const updateSibCut = () => {
        state.sibilanceCutDb = Math.max(-8, Math.min(0, Number(dom.sibilanceCutSlider.value)));
        recalculateAndApplyDsp();
      };
      dom.sibilanceCutSlider.addEventListener('input', updateSibCut);
      dom.sibilanceCutSlider.addEventListener('change', () => commitHistoryChange());
      attachWheelFineTune(dom.sibilanceCutSlider, () => { updateSibCut(); commitHistoryChange(); });
    }

    if (dom.slotABtn && dom.slotBBtn && dom.slotBypassBtn) {
      [dom.slotABtn, dom.slotBBtn, dom.slotBypassBtn].forEach((btn) => {
        btn.addEventListener('click', () => {
          const slot = btn.getAttribute('data-ab-slot');
          switchAbSlot(slot);
        });
      });
    }

    if (dom.loudnessMatchBtn) {
      dom.loudnessMatchBtn.addEventListener('click', () => {
        state.loudnessMatch = !state.loudnessMatch;
        dom.loudnessMatchBtn.setAttribute('aria-pressed', String(state.loudnessMatch));
        dom.loudnessMatchBtn.classList.toggle('is-active', state.loudnessMatch);
        recalculateAndApplyDsp();
      });
    }

    if (dom.rtaToggleBtn) {
      dom.rtaToggleBtn.addEventListener('click', () => {
        state.rtaEnabled = !state.rtaEnabled;
        if (state.rtaEnabled && state.lightMode) {
          setLightMode(false);
        }
        dom.rtaToggleBtn.setAttribute('aria-pressed', String(state.rtaEnabled));
        dom.rtaToggleBtn.classList.toggle('is-active', state.rtaEnabled);
        dom.rtaToggleBtn.textContent = state.rtaEnabled ? 'RTA FFT: ON' : 'RTA FFT: OFF';
        if (state.currentDsp) drawEqCurve(state.currentDsp);
      });
    }

    if (dom.undoEqBtn) {
      dom.undoEqBtn.addEventListener('click', () => undoHistory());
    }
    if (dom.redoEqBtn) {
      dom.redoEqBtn.addEventListener('click', () => redoHistory());
    }

    dom.resetBandsBtn.addEventListener('click', () => {
      resetAllEqAndEffects();
      commitHistoryChange();
    });

    // Detector de Resonancias y Filtros Notch
    if (dom.resonanceFreqSlider) {
      const updateResFreq = () => {
        state.resonanceFreqHz = Math.max(40, Math.min(4000, Number(dom.resonanceFreqSlider.value) || 250));
        if (dom.resonanceFreqValue) {
          dom.resonanceFreqValue.textContent = `${state.resonanceFreqHz} Hz`;
        }
        if (audioEngine.activeGenerator === 'tone' && typeof audioEngine.setResonanceToneFreq === 'function') {
          audioEngine.setResonanceToneFreq(state.resonanceFreqHz);
        }
      };
      dom.resonanceFreqSlider.addEventListener('input', updateResFreq);
      attachWheelFineTune(dom.resonanceFreqSlider, updateResFreq);
    }

    if (dom.resonanceToneBtn) {
      dom.resonanceToneBtn.addEventListener('click', async () => {
        if (audioEngine.activeGenerator === 'tone') {
          audioEngine.stopResonanceTone();
          stopToneUiOnly();
          return;
        }
        pauseLocalPlayer();
        stopPinkUiOnly();
        stopSweepUiOnly();
        await audioEngine.ensureRunning();
        audioEngine.startResonanceTone(state.resonanceFreqHz, 0.25);
        recalculateAndApplyDsp();
        dom.resonanceToneBtn.classList.add('is-playing');
        dom.resonanceToneBtn.setAttribute('aria-pressed', 'true');
        dom.resonanceToneBtn.textContent = `Detener (${state.resonanceFreqHz} Hz)`;
      });
    }

    if (dom.markResonanceNotchBtn) {
      dom.markResonanceNotchBtn.addEventListener('click', () => {
        addNotchFilter(state.resonanceFreqHz, -4.0, 6.0);
      });
    }

    // Matriz L / R y Mono -3 dB
    if (dom.monoModeToggle) {
      dom.monoModeToggle.addEventListener('change', () => {
        state.monoMode = dom.monoModeToggle.checked;
        recalculateAndApplyDsp();
        commitHistoryChange();
      });
    }
    if (dom.balanceLrSlider) {
      const updateBalance = () => {
        state.balanceLr = Math.max(-100, Math.min(100, Number(dom.balanceLrSlider.value) || 0));
        recalculateAndApplyDsp();
      };
      dom.balanceLrSlider.addEventListener('input', updateBalance);
      dom.balanceLrSlider.addEventListener('change', () => commitHistoryChange());
      attachWheelFineTune(dom.balanceLrSlider, () => {
        updateBalance();
        commitHistoryChange();
      });
    }
    if (dom.swapLrToggle) {
      dom.swapLrToggle.addEventListener('change', () => {
        state.swapLr = dom.swapLrToggle.checked;
        recalculateAndApplyDsp();
        commitHistoryChange();
      });
    }
    if (dom.polarityInvertToggle) {
      dom.polarityInvertToggle.addEventListener('change', () => {
        state.invertPolarity = dom.polarityInvertToggle.checked;
        recalculateAndApplyDsp();
        commitHistoryChange();
      });
    }

    // Temporizador de Sueño (Sleep Timer)
    if (dom.sleepTimerButtonsRow) {
      dom.sleepTimerButtonsRow.addEventListener('click', (e) => {
        const btn = e.target.closest('button[data-sleep-min]');
        if (!btn) return;
        const mins = Number(btn.getAttribute('data-sleep-min')) || 15;
        startSleepTimer(mins);
      });
    }
    if (dom.cancelSleepTimerBtn) {
      dom.cancelSleepTimerBtn.addEventListener('click', () => {
        cancelSleepTimer(true);
      });
    }

    // Efectos DSP Seguros + ajuste fino con rueda del ratón
    const updateSafeBass = () => {
      state.bassBoostPct = Number(dom.safeBassBoostSlider.value);
      recalculateAndApplyDsp();
    };
    dom.safeBassBoostSlider.addEventListener('input', updateSafeBass);
    dom.safeBassBoostSlider.addEventListener('change', () => commitHistoryChange());
    attachWheelFineTune(dom.safeBassBoostSlider, () => { updateSafeBass(); commitHistoryChange(); });

    if (dom.psychoBassSlider) {
      const updatePsychoBass = () => {
        state.psychoBassPct = Number(dom.psychoBassSlider.value);
        recalculateAndApplyDsp();
      };
      dom.psychoBassSlider.addEventListener('input', updatePsychoBass);
      dom.psychoBassSlider.addEventListener('change', () => commitHistoryChange());
      attachWheelFineTune(dom.psychoBassSlider, () => { updatePsychoBass(); commitHistoryChange(); });
    }

    const updateVocalClarity = () => {
      state.vocalClarityPct = Number(dom.vocalClaritySlider.value);
      recalculateAndApplyDsp();
    };
    dom.vocalClaritySlider.addEventListener('input', updateVocalClarity);
    dom.vocalClaritySlider.addEventListener('change', () => commitHistoryChange());
    attachWheelFineTune(dom.vocalClaritySlider, () => { updateVocalClarity(); commitHistoryChange(); });

    const updateSafeLoudness = () => {
      state.safeLoudnessPct = Number(dom.safeLoudnessSlider.value);
      recalculateAndApplyDsp();
    };
    dom.safeLoudnessSlider.addEventListener('input', updateSafeLoudness);
    dom.safeLoudnessSlider.addEventListener('change', () => commitHistoryChange());
    attachWheelFineTune(dom.safeLoudnessSlider, () => { updateSafeLoudness(); commitHistoryChange(); });

    const updateStereoWidth = () => {
      state.stereoWidthPct = Number(dom.stereoWidthSlider.value);
      dom.stereoWidthValue.textContent = `${state.stereoWidthPct}%`;
      recalculateAndApplyDsp();
    };
    dom.stereoWidthSlider.addEventListener('input', updateStereoWidth);
    dom.stereoWidthSlider.addEventListener('change', () => commitHistoryChange());
    attachWheelFineTune(dom.stereoWidthSlider, () => { updateStereoWidth(); commitHistoryChange(); });

    const updateBassShelf = () => {
      state.bassDb = Number(dom.bassShelfSlider.value);
      const sign = state.bassDb > 0 ? '+' : '';
      dom.bassShelfValue.textContent = `${sign}${state.bassDb.toFixed(1)} dB`;
      recalculateAndApplyDsp();
    };
    dom.bassShelfSlider.addEventListener('input', updateBassShelf);
    dom.bassShelfSlider.addEventListener('change', () => commitHistoryChange());
    attachWheelFineTune(dom.bassShelfSlider, () => { updateBassShelf(); commitHistoryChange(); });

    const updateTrebleShelf = () => {
      state.trebleDb = Number(dom.trebleShelfSlider.value);
      const sign = state.trebleDb > 0 ? '+' : '';
      dom.trebleShelfValue.textContent = `${sign}${state.trebleDb.toFixed(1)} dB`;
      recalculateAndApplyDsp();
    };
    dom.trebleShelfSlider.addEventListener('input', updateTrebleShelf);
    dom.trebleShelfSlider.addEventListener('change', () => commitHistoryChange());
    attachWheelFineTune(dom.trebleShelfSlider, () => { updateTrebleShelf(); commitHistoryChange(); });

    // Importador AutoEQ / REW (.txt)
    if (dom.autoEqImportBtn && dom.autoEqFileInput) {
      dom.autoEqImportBtn.addEventListener('click', () => {
        dom.autoEqFileInput.value = '';
        dom.autoEqFileInput.click();
      });

      dom.autoEqFileInput.addEventListener('change', async () => {
        const file = dom.autoEqFileInput.files && dom.autoEqFileInput.files[0];
        if (!file) return;
        await handleAutoEqImportFile(file);
      });
    }

    // Monitor de rendimiento DSP y Modo Ligero
    if (dom.lightModeToggle) {
      dom.lightModeToggle.addEventListener('change', () => {
        setLightMode(dom.lightModeToggle.checked);
      });
    }
    if (dom.enableLightModeNowBtn) {
      dom.enableLightModeNowBtn.addEventListener('click', () => {
        setLightMode(true);
      });
    }

    // Detección y vinculación de salida de audio
    if (dom.refreshAudioDevicesBtn) {
      dom.refreshAudioDevicesBtn.addEventListener('click', () => {
        detectAudioOutputDevices(true);
      });
    }
    if (dom.audioOutputSelect) {
      dom.audioOutputSelect.addEventListener('change', async () => {
        state.selectedOutputId = dom.audioOutputSelect.value || 'default';
        await applyAudioOutputSink(state.selectedOutputId);
        applyBoundSpeakerForOutput(state.selectedOutputId, false);
      });
    }
    if (dom.bindOutputSpeakerBtn) {
      dom.bindOutputSpeakerBtn.addEventListener('click', () => {
        bindCurrentOutputToActiveSpeaker();
      });
    }

    // Perfiles personalizados
    dom.customProfileName.addEventListener('input', () => {
      if (dom.saveProfileFeedback) {
        dom.saveProfileFeedback.hidden = true;
      }
    });

    dom.saveProfileBtn.addEventListener('click', async () => {
      const name = dom.customProfileName.value.trim();
      if (!name) {
        if (dom.saveProfileFeedback) {
          dom.saveProfileFeedback.textContent = 'Escribe un nombre antes de guardar el perfil.';
          dom.saveProfileFeedback.hidden = false;
        }
        dom.customProfileName.focus();
        return;
      }
      if (dom.saveProfileFeedback) {
        dom.saveProfileFeedback.hidden = true;
      }

      const payload = {
        clientProfileId: `${Date.now()}`,
        name,
        speakerId: state.activeSpeaker.id,
        speakerName: state.activeSpeaker.model_name,
        presetId: state.presetId,
        userBandOffsets: state.userBandOffsets.slice(),
        micBandOffsets: state.micBandOffsets.slice(),
        bassBoostPct: state.bassBoostPct,
        psychoBassPct: state.psychoBassPct,
        vocalClarityPct: state.vocalClarityPct,
        safeLoudnessPct: state.safeLoudnessPct,
        bassDb: state.bassDb,
        trebleDb: state.trebleDb,
        stereoWidthPct: state.stereoWidthPct,
        hpfEnabled: state.hpfEnabled,
        limiterEnabled: state.limiterEnabled,
        placementMode: state.placementMode,
        fitMode: state.fitMode,
        crossfeedEnabled: state.crossfeedEnabled,
        sibilanceGuardEnabled: state.sibilanceGuardEnabled,
        sibilanceGuardHz: state.sibilanceGuardHz,
        sibilanceCutDb: state.sibilanceCutDb,
        notchFilters: state.notchFilters.map((n) => ({ ...n })),
        monoMode: state.monoMode,
        balanceLr: state.balanceLr,
        swapLr: state.swapLr,
        invertPolarity: state.invertPolarity
      };

      if (state.cloudUser && window.OpenSpeakerCloudBridge) {
        dom.saveProfileBtn.disabled = true;
        try {
          await window.OpenSpeakerCloudBridge.saveProfile(payload);
          setAccountStatus('');
          dom.customProfileName.value = '';
          await syncCloudData();
        } catch (_) {
          setAccountStatus('No se pudo guardar en tu cuenta. Guardado en este dispositivo.');
          saveProfileLocally(payload);
          dom.customProfileName.value = '';
          renderSavedProfiles();
        } finally {
          dom.saveProfileBtn.disabled = false;
        }
        return;
      }

      saveProfileLocally(payload);
      dom.customProfileName.value = '';
      renderSavedProfiles();
    });

    // Reproductor local, múltiples archivos, carpeta y Drag & Drop
    document.querySelectorAll('.file-picker-btn').forEach((labelEl) => {
      labelEl.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          const targetId = labelEl.getAttribute('for');
          const targetInput = targetId ? document.getElementById(targetId) : null;
          if (targetInput) targetInput.click();
        }
      });
    });

    dom.audioFileInput.addEventListener('change', () => {
      if (dom.audioFileInput.files && dom.audioFileInput.files.length > 0) {
        enqueueAudioFiles(dom.audioFileInput.files, { autoPlayFirst: false });
      }
    });

    if (dom.audioFolderInput) {
      dom.audioFolderInput.addEventListener('change', () => {
        if (dom.audioFolderInput.files && dom.audioFolderInput.files.length > 0) {
          enqueueAudioFiles(dom.audioFolderInput.files, { sortFolder: true, autoPlayFirst: false });
        }
      });
    }

    if (dom.playlistDropZone) {
      const setDragState = (active) => {
        dom.playlistDropZone.classList.toggle('is-dragover', active);
      };
      dom.playlistDropZone.addEventListener('dragenter', (e) => {
        e.preventDefault();
        setDragState(true);
      });
      dom.playlistDropZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        setDragState(true);
      });
      dom.playlistDropZone.addEventListener('dragleave', (e) => {
        if (e.target === dom.playlistDropZone) {
          setDragState(false);
        }
      });
      dom.playlistDropZone.addEventListener('drop', (e) => {
        e.preventDefault();
        setDragState(false);
        if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
          enqueueAudioFiles(e.dataTransfer.files, { autoPlayFirst: false });
        }
      });
    }

    dom.playPauseBtn.addEventListener('click', () => {
      togglePlayPause();
    });

    if (dom.prevTrackBtn) {
      dom.prevTrackBtn.addEventListener('click', () => {
        playPreviousTrack(true);
      });
    }
    if (dom.nextTrackBtn) {
      dom.nextTrackBtn.addEventListener('click', () => {
        playNextTrack(true);
      });
    }
    if (dom.repeatPlaylistBtn) {
      dom.repeatPlaylistBtn.addEventListener('click', () => {
        state.repeatMode = !state.repeatMode;
        dom.repeatPlaylistBtn.setAttribute('aria-pressed', String(state.repeatMode));
        dom.repeatPlaylistBtn.classList.toggle('is-active', state.repeatMode);
      });
    }
    if (dom.shufflePlaylistBtn) {
      dom.shufflePlaylistBtn.addEventListener('click', () => {
        state.shuffleMode = !state.shuffleMode;
        dom.shufflePlaylistBtn.setAttribute('aria-pressed', String(state.shuffleMode));
        dom.shufflePlaylistBtn.classList.toggle('is-active', state.shuffleMode);
      });
    }
    if (dom.clearPlaylistBtn) {
      dom.clearPlaylistBtn.addEventListener('click', () => {
        clearPlaylist();
      });
    }

    dom.localAudioElement.addEventListener('error', () => {
      if (state.playlist.length === 0 || !dom.localAudioElement.getAttribute('src')) {
        return;
      }
      if (dom.playerErrorBox) {
        dom.playerErrorBox.textContent = 'El archivo de audio está dañado o su códec no es compatible.';
        dom.playerErrorBox.hidden = false;
      }
      setPlayButtonLabel('Reproducir');
      updateMediaSessionPlaybackState('paused');
    });

    dom.localAudioElement.addEventListener('timeupdate', () => {
      const cur = dom.localAudioElement.currentTime || 0;
      const dur = dom.localAudioElement.duration || 0;
      dom.trackTime.textContent = `${formatTime(cur)} / ${formatTime(dur)}`;
      if (dur > 0) {
        dom.trackSeekSlider.value = String((cur / dur) * 100);
        updateMediaSessionPositionState();
      }
    });

    dom.localAudioElement.addEventListener('play', () => {
      setPlayButtonLabel('Pausar');
      updateMediaSessionPlaybackState('playing');
    });

    dom.localAudioElement.addEventListener('pause', () => {
      setPlayButtonLabel('Reproducir');
      updateMediaSessionPlaybackState('paused');
    });

    dom.localAudioElement.addEventListener('ended', () => {
      const advanced = playNextTrack(true, { autoAdvance: true });
      if (!advanced) {
        setPlayButtonLabel('Reproducir');
        updateMediaSessionPlaybackState('paused');
      }
    });

    dom.trackSeekSlider.addEventListener('input', () => {
      const dur = dom.localAudioElement.duration || 0;
      if (dur > 0) {
        dom.localAudioElement.currentTime = (Number(dom.trackSeekSlider.value) / 100) * dur;
        updateMediaSessionPositionState();
      }
    });

    // Generadores
    dom.pinkNoiseBtn.addEventListener('click', async () => {
      if (audioEngine.activeGenerator === 'pink') {
        audioEngine.stopPinkNoise();
        stopPinkUiOnly();
        return;
      }

      pauseLocalPlayer();
      stopSweepUiOnly();
      stopToneUiOnly();
      await audioEngine.ensureRunning();
      audioEngine.startPinkNoise(0.45);
      recalculateAndApplyDsp();
      dom.pinkNoiseBtn.classList.add('is-playing');
      dom.pinkNoiseBtn.setAttribute('aria-pressed', 'true');
      setButtonSpanText(dom.pinkNoiseBtn, 'Detener Ruido Rosa');
    });

    dom.sineSweepBtn.addEventListener('click', async () => {
      if (audioEngine.activeGenerator === 'sweep') {
        audioEngine.stopSineSweep();
        stopSweepUiOnly();
        return;
      }

      pauseLocalPlayer();
      stopPinkUiOnly();
      stopToneUiOnly();
      await audioEngine.ensureRunning();
      dom.sineSweepBtn.classList.add('is-playing');
      dom.sineSweepBtn.setAttribute('aria-pressed', 'true');
      setButtonSpanText(dom.sineSweepBtn, 'Detener Barrido');

      audioEngine.startSineSweep(
        (hz) => {
          dom.sweepFreqValue.textContent = `${hz} Hz`;
        },
        () => {
          stopSweepUiOnly();
        }
      );
      recalculateAndApplyDsp();
    });

    // Calibración con micrófono
    dom.startMicCalBtn.addEventListener('click', startMicCalibrationFlow);
    dom.cancelMicCalBtn.addEventListener('click', () => {
      micCalibrator.cancel();
      dom.startMicCalBtn.disabled = false;
      dom.cancelMicCalBtn.hidden = true;
      dom.micProgressWrapper.hidden = true;
    });

    dom.clearMicOffsetsBtn.addEventListener('click', () => {
      state.micBandOffsets = new Array(10).fill(0);
      dom.clearMicOffsetsBtn.hidden = true;
      dom.micResultBox.hidden = true;
      recalculateAndApplyDsp();
    });

    // Exportar JSON
    dom.exportJsonBtn.addEventListener('click', () => {
      const payload = EqCalc.buildSpeakerExportJson(state.activeSpeaker, state.currentDsp);
      dom.exportJsonTextarea.value = JSON.stringify(payload, null, 2);
      dom.exportCopyStatus.textContent = '';
      openModalDialog(dom.exportJsonModal);
    });

    dom.closeExportModalBtn.addEventListener('click', () => {
      closeModalDialog(dom.exportJsonModal);
    });

    dom.exportJsonModal.addEventListener('click', (e) => {
      if (e.target === dom.exportJsonModal) {
        closeModalDialog(dom.exportJsonModal);
      }
    });

    dom.copyExportJsonBtn.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(dom.exportJsonTextarea.value);
        dom.exportCopyStatus.textContent = 'JSON copiado al portapapeles.';
      } catch (_) {
        dom.exportJsonTextarea.select();
        try {
          document.execCommand('copy');
          dom.exportCopyStatus.textContent = 'JSON copiado al portapapeles.';
        } catch (__) {
          dom.exportCopyStatus.textContent = 'Texto seleccionado: presiona Ctrl+C para copiar.';
        }
      }
    });

    dom.downloadExportJsonBtn.addEventListener('click', () => {
      const blob = new Blob([dom.exportJsonTextarea.value], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${EqCalc.toSlug(state.activeSpeaker.id || state.activeSpeaker.model_name)}.json`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });

    dom.closeIosModalBtn.addEventListener('click', () => {
      closeModalDialog(dom.iosInstallModal);
    });

    dom.iosInstallModal.addEventListener('click', (e) => {
      if (e.target === dom.iosInstallModal) {
        closeModalDialog(dom.iosInstallModal);
      }
    });

    window.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        if (dom.exportJsonModal && dom.exportJsonModal.hasAttribute('open')) {
          closeModalDialog(dom.exportJsonModal);
        }
        if (dom.iosInstallModal && dom.iosInstallModal.hasAttribute('open')) {
          closeModalDialog(dom.iosInstallModal);
        }
        return;
      }

      if ((e.ctrlKey || e.metaKey) && !e.altKey) {
        if (isModalOpen() || isEditableTarget(e.target)) return;
        const ctrlKey = (e.key || '').toLowerCase();
        if (ctrlKey === 'z' && !e.shiftKey) {
          e.preventDefault();
          undoHistory();
          return;
        }
        if (ctrlKey === 'y' || (ctrlKey === 'z' && e.shiftKey)) {
          e.preventDefault();
          redoHistory();
          return;
        }
        return;
      }
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (isModalOpen() || isEditableTarget(e.target)) return;

      if (e.code === 'Space') {
        if (e.target && e.target.tagName === 'BUTTON') return;
        e.preventDefault();
        if (state.playlist.length > 0 && state.currentTrackIndex >= 0) {
          togglePlayPause();
        } else if (dom.pinkNoiseBtn) {
          dom.pinkNoiseBtn.click();
        }
        return;
      }

      const lowerKey = (e.key || '').toLowerCase();
      if (lowerKey === 'b') {
        e.preventDefault();
        audioEngine.init();
        state.bypassed = !state.bypassed;
        state.abSlot = state.bypassed ? 'bypass' : (state.abSlot === 'bypass' ? 'A' : state.abSlot);
        recalculateAndApplyDsp();
        showShortcutBanner(state.bypassed ? 'Bypass A/B activado (audio directo)' : 'Ecualizador DSP activo (EQ: ON)');
        return;
      }

      if (lowerKey === 'm') {
        e.preventDefault();
        state.monoMode = !state.monoMode;
        if (dom.monoModeToggle) dom.monoModeToggle.checked = state.monoMode;
        recalculateAndApplyDsp();
        commitHistoryChange();
        showShortcutBanner(state.monoMode ? 'Downmix Mono (-3 dB) activado' : 'Modo Estéreo restaurado');
        return;
      }

      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        if (e.target && e.target.closest && e.target.closest('[role="tablist"]')) {
          return;
        }
        if (e.target && e.target.tagName === 'INPUT' && e.target.type === 'range') {
          return;
        }
        if (dom.localAudioElement && Number.isFinite(dom.localAudioElement.duration) && dom.localAudioElement.duration > 0) {
          e.preventDefault();
          const deltaSec = e.key === 'ArrowRight' ? 5 : -5;
          const nextPos = Math.max(0, Math.min(dom.localAudioElement.duration, (dom.localAudioElement.currentTime || 0) + deltaSec));
          dom.localAudioElement.currentTime = nextPos;
          updateMediaSessionPositionState();
          showShortcutBanner(`Posición: ${formatTime(nextPos)} / ${formatTime(dom.localAudioElement.duration)}`);
        }
        return;
      }

      if (lowerKey === 'r') {
        e.preventDefault();
        const now = Date.now();
        if (now - state.pendingResetConfirmAt < 3500) {
          state.pendingResetConfirmAt = 0;
          state.userBandOffsets = new Array(10).fill(0);
          if (dom.autoEqFeedback) dom.autoEqFeedback.hidden = true;
          recalculateAndApplyDsp();
          commitHistoryChange();
          showShortcutBanner('Bandas EQ restablecidas al perfil base de la bocina.');
        } else {
          state.pendingResetConfirmAt = now;
          showShortcutBanner('Presiona R otra vez en 3 s para restablecer las 10 bandas EQ al perfil base.', { warn: true, durationMs: 3500 });
        }
      }
    });

    window.addEventListener('resize', () => {
      if (state.currentDsp && state.activeTab === 'ecualizador') {
        drawEqCurve(state.currentDsp);
      }
    });

    // Puente global de PC (Equalizer APO en vivo + exportadores Windows/Linux/macOS)
    if (dom.connectLiveApoBtn && liveDesktopBridge) {
      dom.connectLiveApoBtn.addEventListener('click', async () => {
        if (!state.currentDsp) return;
        try {
          const initialTxt = DesktopBridge.generateEqualizerApoConfig(state.activeSpeaker, state.currentDsp, state);
          const { fileName } = await liveDesktopBridge.connectAndWriteInitial(initialTxt);
          if (dom.disconnectLiveApoBtn) dom.disconnectLiveApoBtn.hidden = false;
          setLiveApoStatus(`Sincronizando en vivo: ${fileName}`, 'connected');
        } catch (err) {
          if (err && err.name === 'AbortError') return;
          setLiveApoStatus('No se pudo vincular el archivo. Usa Chrome, Edge, Brave u Opera.', 'error');
        }
      });
    }

    if (dom.disconnectLiveApoBtn && liveDesktopBridge) {
      dom.disconnectLiveApoBtn.addEventListener('click', () => {
        liveDesktopBridge.disconnect();
        dom.disconnectLiveApoBtn.hidden = true;
        setLiveApoStatus('Equalizer APO: sin archivo vinculado', 'idle');
      });
    }

    if (dom.exportApoBtn && DesktopBridge) {
      dom.exportApoBtn.addEventListener('click', () => {
        if (!state.currentDsp) return;
        const txt = DesktopBridge.generateEqualizerApoConfig(state.activeSpeaker, state.currentDsp, state);
        DesktopBridge.downloadConfigFile('openspeaker_eq.txt', txt, 'text/plain;charset=utf-8');
        if (!liveDesktopBridge || !liveDesktopBridge.isConnected()) {
          setLiveApoStatus('Descargado openspeaker_eq.txt para Equalizer APO', 'connected');
        }
      });
    }

    if (dom.exportEasyEffectsBtn && DesktopBridge) {
      dom.exportEasyEffectsBtn.addEventListener('click', () => {
        if (!state.currentDsp) return;
        const jsonObj = DesktopBridge.generateEasyEffectsConfig(state.activeSpeaker, state.currentDsp, state);
        const slug = EqCalc.toSlug(state.activeSpeaker.id || state.activeSpeaker.model_name);
        DesktopBridge.downloadConfigFile(`openspeaker-${slug}-easyeffects.json`, JSON.stringify(jsonObj, null, 2), 'application/json');
      });
    }

    if (dom.exportCamillaBtn && DesktopBridge) {
      dom.exportCamillaBtn.addEventListener('click', () => {
        if (!state.currentDsp) return;
        const yml = DesktopBridge.generateCamillaDspConfig(state.activeSpeaker, state.currentDsp, state);
        const slug = EqCalc.toSlug(state.activeSpeaker.id || state.activeSpeaker.model_name);
        DesktopBridge.downloadConfigFile(`openspeaker-${slug}-camilladsp.yml`, yml, 'text/yaml;charset=utf-8');
      });
    }
  }

  function initDesktopBridgeUi() {
    if (!dom.connectLiveApoBtn || !liveDesktopBridge) return;
    if (!liveDesktopBridge.supportsFileSystemAccess()) {
      dom.connectLiveApoBtn.hidden = true;
      if (dom.disconnectLiveApoBtn) dom.disconnectLiveApoBtn.hidden = true;
      setLiveApoStatus('En este navegador usa la descarga directa de openspeaker_eq.txt (sincronización directa disponible en Chrome, Edge, Brave u Opera).', 'idle');
    } else {
      setLiveApoStatus('Equalizer APO: sin archivo vinculado', 'idle');
    }
  }

  function setLiveApoStatus(msg, mode) {
    if (!dom.liveApoStatus) return;
    dom.liveApoStatus.textContent = msg;
    dom.liveApoStatus.classList.remove('is-connected', 'is-error');
    if (mode === 'connected') dom.liveApoStatus.classList.add('is-connected');
    if (mode === 'error') dom.liveApoStatus.classList.add('is-error');
  }

  /* ------------------------------------------------------------------------
     Calibración con Micrófono
     ------------------------------------------------------------------------ */
  async function startMicCalibrationFlow() {
    pauseLocalPlayer();
    stopAllGeneratorsUi();

    dom.startMicCalBtn.disabled = true;
    dom.cancelMicCalBtn.hidden = false;
    dom.micProgressWrapper.hidden = false;
    dom.micProgressFill.style.width = '0%';
    dom.micStatusText.textContent = 'Iniciando micrófono y Ruido Rosa...';
    dom.micResultBox.hidden = true;

    try {
      const result = await micCalibrator.runCalibration((progress, secondsLeft) => {
        dom.micProgressFill.style.width = `${Math.round(progress * 100)}%`;
        dom.micStatusText.textContent = `Midiendo respuesta en la habitación... ${secondsLeft} s restantes`;
      });

      state.micBandOffsets = result.correctionsDb;
      dom.clearMicOffsetsBtn.hidden = false;
      recalculateAndApplyDsp();

      const summary = EqCalc.ISO_BANDS_HZ
        .map((hz, i) => `${formatFreqShort(hz)}: ${result.correctionsDb[i] >= 0 ? '+' : ''}${result.correctionsDb[i].toFixed(1)} dB`)
        .join(' · ');

      dom.micResultBox.hidden = false;
      dom.micResultBox.innerHTML = `
        <strong>Calibración orientativa aplicada (tope ±4.5 dB, 31 y 62 Hz ignorados):</strong>
        <div class="meta-line tabular" style="margin-top:6px;">${escapeHtml(summary)}</div>
        <div class="help-text">El micrófono y el ruido rosa se apagaron automáticamente.</div>
      `;
    } catch (err) {
      dom.micResultBox.hidden = false;
      dom.micResultBox.innerHTML = `<strong>No se completó la calibración:</strong> ${escapeHtml(err.message || 'Error desconocido')}`;
    } finally {
      dom.startMicCalBtn.disabled = false;
      dom.cancelMicCalBtn.hidden = true;
      dom.micProgressWrapper.hidden = true;
    }
  }

  /* ------------------------------------------------------------------------
     Perfiles locales y sincronización opcional en nube
     ------------------------------------------------------------------------ */
  function saveProfileLocally(payload) {
    const saved = getSavedProfiles();
    const newEntry = {
      profileId: payload.clientProfileId || `${Date.now()}`,
      name: payload.name,
      speakerId: payload.speakerId,
      speakerName: payload.speakerName,
      presetId: payload.presetId,
      userBandOffsets: payload.userBandOffsets.slice(),
      micBandOffsets: payload.micBandOffsets.slice(),
      bassBoostPct: Number(payload.bassBoostPct) || 0,
      psychoBassPct: Number(payload.psychoBassPct) || 0,
      vocalClarityPct: Number(payload.vocalClarityPct) || 0,
      safeLoudnessPct: Number(payload.safeLoudnessPct) || 0,
      bassDb: payload.bassDb,
      trebleDb: payload.trebleDb,
      stereoWidthPct: payload.stereoWidthPct,
      hpfEnabled: payload.hpfEnabled,
      limiterEnabled: payload.limiterEnabled,
      placementMode: payload.placementMode || 'free',
      fitMode: payload.fitMode || 'sealed',
      crossfeedEnabled: payload.crossfeedEnabled ?? null,
      sibilanceGuardEnabled: payload.sibilanceGuardEnabled ?? null,
      sibilanceGuardHz: payload.sibilanceGuardHz ?? null,
      sibilanceCutDb: payload.sibilanceCutDb ?? -3.5,
      notchFilters: Array.isArray(payload.notchFilters) ? payload.notchFilters.slice(0, 4) : [],
      monoMode: Boolean(payload.monoMode),
      balanceLr: Number(payload.balanceLr) || 0,
      swapLr: Boolean(payload.swapLr),
      invertPolarity: Boolean(payload.invertPolarity)
    };
    saved.unshift(newEntry);
    try {
      localStorage.setItem(STORAGE_KEY_PROFILES, JSON.stringify(saved.slice(0, 20)));
    } catch (_) {
      // Ignorar si storage está lleno o bloqueado
    }
  }

  function setAccountStatus(msg) {
    if (!dom.accountStatusMsg) return;
    if (!msg) {
      dom.accountStatusMsg.hidden = true;
      dom.accountStatusMsg.textContent = '';
    } else {
      dom.accountStatusMsg.hidden = false;
      dom.accountStatusMsg.textContent = msg;
    }
  }

  function setupCloudBridge() {
    if (state.cloudBridgeInitialized) return;
    const bridge = window.OpenSpeakerCloudBridge;
    if (!bridge || !dom.cloudSyncSection) return;

    state.cloudBridgeInitialized = true;
    dom.cloudSyncSection.hidden = false;

    dom.googleSignInBtn.addEventListener('click', async () => {
      dom.googleSignInBtn.disabled = true;
      setAccountStatus('');
      try {
        await bridge.signInWithGoogle();
      } catch (err) {
        const code = err && err.code ? String(err.code) : '';
        if (code === 'auth/popup-blocked') {
          setAccountStatus('El navegador bloqueó la ventana de Google. Permite ventanas emergentes e intenta de nuevo.');
        } else if (code === 'auth/popup-closed-by-user') {
          setAccountStatus('Cerraste la ventana de inicio de sesión antes de completar.');
        } else {
          setAccountStatus('No se pudo completar el inicio de sesión con Google.');
        }
      } finally {
        dom.googleSignInBtn.disabled = false;
      }
    });

    dom.googleSignOutBtn.addEventListener('click', async () => {
      dom.googleSignOutBtn.disabled = true;
      setAccountStatus('');
      try {
        await bridge.signOutUser();
      } finally {
        dom.googleSignOutBtn.disabled = false;
      }
    });

    bridge.subscribeAuth(async (user) => {
      state.cloudUser = user;
      if (user) {
        dom.accountUserLabel.textContent = `Cuenta conectada: ${user.email || user.displayName}`;
        dom.googleSignInBtn.hidden = true;
        dom.googleSignOutBtn.hidden = false;
        await syncCloudData();
      } else {
        dom.accountUserLabel.textContent = 'Inicia sesión con Google para sincronizar tus perfiles en la nube.';
        dom.googleSignInBtn.hidden = false;
        dom.googleSignOutBtn.hidden = true;
        state.cloudProfiles = [];
        setAccountStatus('');
        renderSavedProfiles();
      }
    });
  }

  window.addEventListener('open-speaker-cloud-ready', setupCloudBridge);

  async function syncCloudData() {
    const bridge = window.OpenSpeakerCloudBridge;
    if (!bridge || !state.cloudUser) return;

    try {
      const [profiles, customSpeakers] = await Promise.all([
        bridge.fetchProfiles(),
        bridge.fetchCustomSpeakers()
      ]);

      state.cloudProfiles = Array.isArray(profiles) ? profiles : [];

      if (Array.isArray(customSpeakers)) {
        customSpeakers.forEach((cs) => {
          const speakerId = `cloud-${cs.id}-${cs.slug}`;
          if (!state.speakers.some((s) => s.id === speakerId || s.model_name === cs.modelName)) {
            state.speakers.unshift({
              id: speakerId,
              model_name: cs.modelName,
              brand: cs.brand,
              category: cs.category,
              is_generic_category_profile: false,
              confidence_level: cs.confidenceLevel || 'estimado',
              data_source: cs.dataSource || 'Cuenta del usuario en Open Speaker EQ',
              claimed_pmpo_label: cs.claimedPmpoLabel || null,
              model_aliases: [],
              specs: {
                freq_min_hz: Number(cs.freqMinHz),
                freq_max_hz: Number(cs.freqMaxHz),
                impedance_ohms: Number(cs.impedanceOhms),
                power_rms_watts: Number(cs.powerRmsWatts),
                power_peak_watts: null,
                sensitivity_db: null,
                driver_type: cs.driverType,
                enclosure_type: cs.enclosureType
              },
              connections: ['bluetooth'],
              notes: cs.notes || ''
            });
          }
        });
        renderSpeakerOptions();
        renderCompareOptions();
      }

      setAccountStatus('');
      renderSavedProfiles();
    } catch (_) {
      setAccountStatus('No se pudieron sincronizar los datos de tu cuenta en este momento.');
      renderSavedProfiles();
    }
  }

  function getSavedProfiles() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY_PROFILES);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch (_) {
      return [];
    }
  }

  function renderSavedProfiles() {
    const profiles = state.cloudUser
      ? state.cloudProfiles.map((p) => ({
          cloudId: p.id,
          profileId: p.clientProfileId || String(p.id),
          name: p.name,
          speakerId: p.speakerId,
          speakerName: p.speakerName,
          presetId: p.presetId,
          userBandOffsets: p.userBandOffsets,
          micBandOffsets: p.micBandOffsets,
          bassBoostPct: p.bassBoostPct || 0,
          psychoBassPct: p.psychoBassPct || 0,
          vocalClarityPct: p.vocalClarityPct || 0,
          safeLoudnessPct: p.safeLoudnessPct || 0,
          bassDb: p.bassDb,
          trebleDb: p.trebleDb,
          stereoWidthPct: p.stereoWidthPct,
          hpfEnabled: p.hpfEnabled,
          limiterEnabled: p.limiterEnabled
        }))
      : getSavedProfiles();
    dom.savedProfilesContainer.innerHTML = '';

    if (profiles.length === 0) {
      const empty = document.createElement('p');
      empty.className = 'help-text';
      empty.textContent = state.cloudUser
        ? 'Aún no tienes perfiles guardados en tu cuenta.'
        : 'Aún no has guardado perfiles personalizados en este dispositivo.';
      dom.savedProfilesContainer.appendChild(empty);
      return;
    }

    profiles.forEach((prof) => {
      const row = document.createElement('div');
      row.className = 'saved-profile-item';

      const meta = document.createElement('div');
      meta.className = 'saved-profile-meta';

      const nameEl = document.createElement('span');
      nameEl.className = 'saved-profile-name';
      nameEl.textContent = prof.name;

      const subEl = document.createElement('span');
      subEl.className = 'saved-profile-sub';
      subEl.textContent = `${prof.speakerName} · Preset: ${prof.presetId}`;

      meta.appendChild(nameEl);
      meta.appendChild(subEl);

      const actions = document.createElement('div');
      actions.className = 'saved-profile-actions';

      const loadBtn = document.createElement('button');
      loadBtn.type = 'button';
      loadBtn.className = 'btn-secondary btn-compact';
      loadBtn.textContent = 'Cargar';
      loadBtn.setAttribute('aria-label', `Cargar perfil '${prof.name}'`);
      loadBtn.addEventListener('click', () => {
        const matchedSpeaker = state.speakers.find((s) => s.id === prof.speakerId);
        if (matchedSpeaker) {
          state.activeSpeaker = matchedSpeaker;
          state.deviceClassView = EqCalc.inferDeviceClass(matchedSpeaker);
          state.hpCategoryFilter = 'all';
          dom.speakerSearchInput.value = '';
          renderDeviceClassUi();
          renderSpeakerOptions();
          dom.speakerSelect.value = matchedSpeaker.id;
          renderSpeakerInfo();
        }
        const isHp = EqCalc.inferDeviceClass(state.activeSpeaker) === 'headphone';
        state.presetId = prof.presetId || (isHp ? 'harman_smooth' : 'flat_target');
        state.userBandOffsets = Array.isArray(prof.userBandOffsets) ? prof.userBandOffsets.slice() : new Array(10).fill(0);
        state.micBandOffsets = Array.isArray(prof.micBandOffsets) ? prof.micBandOffsets.slice() : new Array(10).fill(0);
        state.bassBoostPct = Number(prof.bassBoostPct) || 0;
        state.psychoBassPct = Number(prof.psychoBassPct) || 0;
        state.vocalClarityPct = Number(prof.vocalClarityPct) || 0;
        state.safeLoudnessPct = Number(prof.safeLoudnessPct) || 0;
        state.bassDb = Number(prof.bassDb) || 0;
        state.trebleDb = Number(prof.trebleDb) || 0;
        state.stereoWidthPct = Number(prof.stereoWidthPct) || 100;
        state.hpfEnabled = prof.hpfEnabled !== false;
        state.limiterEnabled = prof.limiterEnabled !== false;
        state.placementMode = prof.placementMode || 'free';
        state.fitMode = prof.fitMode || (state.activeSpeaker && state.activeSpeaker.recommendedFit) || 'sealed';
        state.crossfeedEnabled = prof.crossfeedEnabled === undefined ? null : prof.crossfeedEnabled;
        state.sibilanceGuardEnabled = prof.sibilanceGuardEnabled === undefined ? null : prof.sibilanceGuardEnabled;
        state.sibilanceGuardHz = prof.sibilanceGuardHz ?? null;
        state.sibilanceCutDb = prof.sibilanceCutDb !== undefined && prof.sibilanceCutDb !== null ? Number(prof.sibilanceCutDb) : -3.5;
        state.notchFilters = EqCalc.normalizeNotchFilters ? EqCalc.normalizeNotchFilters(prof.notchFilters) : [];
        state.monoMode = Boolean(prof.monoMode);
        state.balanceLr = Number(prof.balanceLr) || 0;
        state.swapLr = Boolean(prof.swapLr);
        state.invertPolarity = Boolean(prof.invertPolarity);

        dom.safeBassBoostSlider.value = String(state.bassBoostPct);
        if (dom.psychoBassSlider) dom.psychoBassSlider.value = String(state.psychoBassPct);
        dom.vocalClaritySlider.value = String(state.vocalClarityPct);
        dom.safeLoudnessSlider.value = String(state.safeLoudnessPct);
        dom.bassShelfSlider.value = String(state.bassDb);
        dom.trebleShelfSlider.value = String(state.trebleDb);
        dom.stereoWidthSlider.value = String(state.stereoWidthPct);
        dom.bassShelfValue.textContent = `${state.bassDb > 0 ? '+' : ''}${state.bassDb.toFixed(1)} dB`;
        dom.trebleShelfValue.textContent = `${state.trebleDb > 0 ? '+' : ''}${state.trebleDb.toFixed(1)} dB`;
        dom.stereoWidthValue.textContent = `${state.stereoWidthPct}%`;
        dom.hpfToggle.checked = state.hpfEnabled;
        dom.limiterToggle.checked = state.limiterEnabled;
        dom.clearMicOffsetsBtn.hidden = !state.micBandOffsets.some((v) => Math.abs(Number(v) || 0) > 0.01);
        dom.micResultBox.hidden = true;
        renderPresetButtons();
        recalculateAndApplyDsp();
        commitHistoryChange();
      });

      const delBtn = document.createElement('button');
      delBtn.type = 'button';
      delBtn.className = 'btn-ghost btn-compact';
      delBtn.textContent = 'Eliminar';
      delBtn.setAttribute('aria-label', `Eliminar perfil '${prof.name}'`);
      delBtn.addEventListener('click', async () => {
        if (state.cloudUser && prof.cloudId && window.OpenSpeakerCloudBridge) {
          delBtn.disabled = true;
          try {
            await window.OpenSpeakerCloudBridge.deleteProfile(prof.cloudId);
            await syncCloudData();
          } catch (_) {
            setAccountStatus('No se pudo eliminar el perfil de tu cuenta.');
          } finally {
            delBtn.disabled = false;
          }
          return;
        }
        const remaining = getSavedProfiles().filter((item) => item.profileId !== prof.profileId);
        try {
          localStorage.setItem(STORAGE_KEY_PROFILES, JSON.stringify(remaining));
        } catch (_) {
          // Ignorar si storage está bloqueado
        }
        renderSavedProfiles();
      });

      actions.appendChild(loadBtn);
      actions.appendChild(delBtn);
      row.appendChild(meta);
      row.appendChild(actions);
      dom.savedProfilesContainer.appendChild(row);
    });
  }

  /* ------------------------------------------------------------------------
     PWA Install, Service Worker y Estado de Red
     ------------------------------------------------------------------------ */
  function setupConnectivityIndicator() {
    if (!dom.offlineBanner) return;
    const syncNetworkUi = () => {
      dom.offlineBanner.hidden = navigator.onLine !== false;
    };
    syncNetworkUi();
    window.addEventListener('online', syncNetworkUi);
    window.addEventListener('offline', syncNetworkUi);
  }

  function setupPwaInstallAndServiceWorker() {
    const isRootRepoCheckout = Boolean(
      document.querySelector('link[rel="stylesheet"][href*="web-pwa/"]')
    );
    if (!isRootRepoCheckout && 'serviceWorker' in navigator && (window.location.protocol === 'https:' || window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1')) {
      const hadController = Boolean(navigator.serviceWorker.controller);
      let reloading = false;
      navigator.serviceWorker.addEventListener('controllerchange', () => {
        if (hadController && !reloading) {
          reloading = true;
          window.location.reload();
        }
      });
      navigator.serviceWorker.register('./sw.js').then((reg) => {
        if (reg && typeof reg.update === 'function') {
          reg.update().catch(() => {});
        }
      }).catch(() => {});
    }

    const isStandalone = window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true;
    const isIos = /iphone|ipad|ipod/i.test(window.navigator.userAgent);

    if (!isStandalone && isIos) {
      dom.installPwaBtn.hidden = false;
      setButtonSpanText(dom.installPwaBtn, 'Instalar');
    }

    window.addEventListener('beforeinstallprompt', (e) => {
      e.preventDefault();
      state.deferredInstallPrompt = e;
      if (!isStandalone) {
        dom.installPwaBtn.hidden = false;
        setButtonSpanText(dom.installPwaBtn, 'Instalar');
      }
    });

    window.addEventListener('appinstalled', () => {
      state.deferredInstallPrompt = null;
      dom.installPwaBtn.hidden = true;
    });

    dom.installPwaBtn.addEventListener('click', async () => {
      if (state.deferredInstallPrompt) {
        state.deferredInstallPrompt.prompt();
        await state.deferredInstallPrompt.userChoice;
        state.deferredInstallPrompt = null;
        dom.installPwaBtn.hidden = true;
      } else if (isIos) {
        openModalDialog(dom.iosInstallModal);
      }
    });
  }

  function openModalDialog(dialogEl) {
    if (!dialogEl) return;
    if (typeof dialogEl.showModal === 'function') {
      if (!dialogEl.open) dialogEl.showModal();
    } else {
      dialogEl.setAttribute('open', 'open');
    }
  }

  function closeModalDialog(dialogEl) {
    if (!dialogEl) return;
    if (typeof dialogEl.close === 'function') {
      if (dialogEl.open) dialogEl.close();
    } else {
      dialogEl.removeAttribute('open');
    }
  }

  function setButtonSpanText(btn, label) {
    if (!btn) return;
    const span = btn.querySelector('span');
    if (span) {
      span.textContent = label;
    } else {
      btn.textContent = label;
    }
  }

  function setPlayButtonLabel(label) {
    if (dom.playPauseText) {
      dom.playPauseText.textContent = label;
    } else if (dom.playPauseBtn) {
      setButtonSpanText(dom.playPauseBtn, label);
    }
  }

  function updatePresetButtonSelection() {
    const buttons = dom.presetButtonsRow.querySelectorAll('button[data-preset]');
    buttons.forEach((btn) => {
      const isSelected = btn.getAttribute('data-preset') === state.presetId;
      btn.classList.toggle('is-selected', isSelected);
      btn.setAttribute('aria-pressed', isSelected ? 'true' : 'false');
    });
  }

  function pauseLocalPlayer() {
    if (dom.localAudioElement && !dom.localAudioElement.paused) {
      dom.localAudioElement.pause();
      setPlayButtonLabel('Reproducir');
    }
  }

  function stopPinkUiOnly() {
    dom.pinkNoiseBtn.classList.remove('is-playing');
    dom.pinkNoiseBtn.setAttribute('aria-pressed', 'false');
    setButtonSpanText(dom.pinkNoiseBtn, 'Ruido Rosa');
  }

  function stopSweepUiOnly() {
    dom.sineSweepBtn.classList.remove('is-playing');
    dom.sineSweepBtn.setAttribute('aria-pressed', 'false');
    setButtonSpanText(dom.sineSweepBtn, 'Barrido (40 Hz–16 kHz)');
    dom.sweepFreqValue.textContent = 'Detenido';
  }

  function stopToneUiOnly() {
    if (!dom.resonanceToneBtn) return;
    dom.resonanceToneBtn.classList.remove('is-playing');
    dom.resonanceToneBtn.setAttribute('aria-pressed', 'false');
    dom.resonanceToneBtn.textContent = 'Tono Senoidal';
  }

  function stopAllGeneratorsUi() {
    audioEngine.stopGenerators();
    stopPinkUiOnly();
    stopSweepUiOnly();
    stopToneUiOnly();
  }

  function formatFreqShort(hz) {
    return hz >= 1000 ? `${hz / 1000}k` : String(hz);
  }

  function formatTime(sec) {
    if (!Number.isFinite(sec) || sec <= 0) return '00:00';
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  /* ------------------------------------------------------------------------
     Mejoras Desktop: Rueda, Atajos, Media Session, Playlist, AutoEQ, Monitor, Salidas
     ------------------------------------------------------------------------ */
  function loadPreferencesFromStorage() {
    try {
      state.lightMode = localStorage.getItem(STORAGE_KEY_LIGHT_MODE) === '1';
      if (dom.lightModeToggle) {
        dom.lightModeToggle.checked = state.lightMode;
      }
    } catch (_) {
      state.lightMode = false;
    }

    try {
      const rawBindings = localStorage.getItem(STORAGE_KEY_OUTPUT_BINDINGS);
      const parsed = rawBindings ? JSON.parse(rawBindings) : {};
      state.outputBindings = parsed && typeof parsed === 'object' ? parsed : {};
    } catch (_) {
      state.outputBindings = {};
    }
  }

  function resetAllEqAndEffects() {
    state.userBandOffsets = new Array(10).fill(0);
    state.micBandOffsets = new Array(10).fill(0);
    state.bassBoostPct = 0;
    state.psychoBassPct = 0;
    state.vocalClarityPct = 0;
    state.safeLoudnessPct = 0;
    state.bassDb = 0;
    state.trebleDb = 0;
    state.stereoWidthPct = 100;
    state.placementMode = 'free';
    state.fitMode = (state.activeSpeaker && state.activeSpeaker.recommendedFit) || 'sealed';
    state.crossfeedEnabled = null;
    state.sibilanceGuardEnabled = null;
    state.sibilanceGuardHz = null;
    state.sibilanceCutDb = -3.5;
    state.notchFilters = [];
    state.monoMode = false;
    state.balanceLr = 0;
    state.swapLr = false;
    state.invertPolarity = false;

    dom.safeBassBoostSlider.value = '0';
    if (dom.psychoBassSlider) dom.psychoBassSlider.value = '0';
    dom.vocalClaritySlider.value = '0';
    dom.safeLoudnessSlider.value = '0';
    dom.bassShelfSlider.value = '0';
    dom.trebleShelfSlider.value = '0';
    dom.stereoWidthSlider.value = '100';
    dom.bassShelfValue.textContent = '0.0 dB';
    dom.trebleShelfValue.textContent = '0.0 dB';
    dom.stereoWidthValue.textContent = '100%';
    dom.clearMicOffsetsBtn.hidden = true;
    dom.micResultBox.hidden = true;
    if (dom.autoEqFeedback) dom.autoEqFeedback.hidden = true;
    recalculateAndApplyDsp();
  }

  /* ------------------------------------------------------------------------
     v2.0/v2.1 Helpers: Historial, Posición Acústica, Fit/Sello, A/B/C, Notches y Sleep Timer
     ------------------------------------------------------------------------ */
  function captureEditableSnapshot() {
    return {
      presetId: state.presetId,
      userBandOffsets: state.userBandOffsets.slice(),
      micBandOffsets: state.micBandOffsets.slice(),
      placementMode: state.placementMode,
      fitMode: state.fitMode,
      crossfeedEnabled: state.crossfeedEnabled,
      sibilanceGuardEnabled: state.sibilanceGuardEnabled,
      sibilanceGuardHz: state.sibilanceGuardHz,
      sibilanceCutDb: state.sibilanceCutDb,
      notchFilters: state.notchFilters.map((n) => ({ ...n })),
      bassBoostPct: state.bassBoostPct,
      psychoBassPct: state.psychoBassPct,
      vocalClarityPct: state.vocalClarityPct,
      safeLoudnessPct: state.safeLoudnessPct,
      bassDb: state.bassDb,
      trebleDb: state.trebleDb,
      stereoWidthPct: state.stereoWidthPct,
      monoMode: state.monoMode,
      balanceLr: state.balanceLr,
      swapLr: state.swapLr,
      invertPolarity: state.invertPolarity,
      hpfEnabled: state.hpfEnabled,
      limiterEnabled: state.limiterEnabled
    };
  }

  function applyEditableSnapshot(snap) {
    if (!snap) return;
    state._restoringHistory = true;
    try {
      const isHp = EqCalc.inferDeviceClass(state.activeSpeaker) === 'headphone';
      state.presetId = snap.presetId || (isHp ? 'harman_smooth' : 'flat_target');
      state.userBandOffsets = Array.isArray(snap.userBandOffsets) ? snap.userBandOffsets.slice() : new Array(10).fill(0);
      state.micBandOffsets = Array.isArray(snap.micBandOffsets) ? snap.micBandOffsets.slice() : new Array(10).fill(0);
      state.placementMode = snap.placementMode || 'free';
      state.fitMode = snap.fitMode || 'sealed';
      state.crossfeedEnabled = snap.crossfeedEnabled === undefined ? null : snap.crossfeedEnabled;
      state.sibilanceGuardEnabled = snap.sibilanceGuardEnabled === undefined ? null : snap.sibilanceGuardEnabled;
      state.sibilanceGuardHz = snap.sibilanceGuardHz ?? null;
      state.sibilanceCutDb = snap.sibilanceCutDb !== undefined && snap.sibilanceCutDb !== null ? Number(snap.sibilanceCutDb) : -3.5;
      state.notchFilters = Array.isArray(snap.notchFilters) ? snap.notchFilters.map((n) => ({ ...n })) : [];
      state.bassBoostPct = Number(snap.bassBoostPct) || 0;
      state.psychoBassPct = Number(snap.psychoBassPct) || 0;
      state.vocalClarityPct = Number(snap.vocalClarityPct) || 0;
      state.safeLoudnessPct = Number(snap.safeLoudnessPct) || 0;
      state.bassDb = Number(snap.bassDb) || 0;
      state.trebleDb = Number(snap.trebleDb) || 0;
      state.stereoWidthPct = Number(snap.stereoWidthPct) || 100;
      state.monoMode = Boolean(snap.monoMode);
      state.balanceLr = Number(snap.balanceLr) || 0;
      state.swapLr = Boolean(snap.swapLr);
      state.invertPolarity = Boolean(snap.invertPolarity);
      state.hpfEnabled = snap.hpfEnabled !== false;
      state.limiterEnabled = snap.limiterEnabled !== false;

      if (dom.safeBassBoostSlider) dom.safeBassBoostSlider.value = String(state.bassBoostPct);
      if (dom.psychoBassSlider) dom.psychoBassSlider.value = String(state.psychoBassPct);
      if (dom.vocalClaritySlider) dom.vocalClaritySlider.value = String(state.vocalClarityPct);
      if (dom.safeLoudnessSlider) dom.safeLoudnessSlider.value = String(state.safeLoudnessPct);
      if (dom.bassShelfSlider) dom.bassShelfSlider.value = String(state.bassDb);
      if (dom.trebleShelfSlider) dom.trebleShelfSlider.value = String(state.trebleDb);
      if (dom.stereoWidthSlider) dom.stereoWidthSlider.value = String(state.stereoWidthPct);
      if (dom.bassShelfValue) dom.bassShelfValue.textContent = `${state.bassDb > 0 ? '+' : ''}${state.bassDb.toFixed(1)} dB`;
      if (dom.trebleShelfValue) dom.trebleShelfValue.textContent = `${state.trebleDb > 0 ? '+' : ''}${state.trebleDb.toFixed(1)} dB`;
      if (dom.stereoWidthValue) dom.stereoWidthValue.textContent = `${state.stereoWidthPct}%`;
      if (dom.hpfToggle) dom.hpfToggle.checked = state.hpfEnabled;
      if (dom.limiterToggle) dom.limiterToggle.checked = state.limiterEnabled;
      updatePresetButtonSelection();
      recalculateAndApplyDsp();
    } finally {
      state._restoringHistory = false;
    }
  }

  function commitHistoryChange() {
    if (state._restoringHistory) return;
    const current = captureEditableSnapshot();
    const prev = state.lastSnapshot;
    if (prev && JSON.stringify(prev) === JSON.stringify(current)) {
      return;
    }
    if (prev) {
      state.undoStack.push(prev);
      if (state.undoStack.length > 30) state.undoStack.shift();
      state.redoStack.length = 0;
    }
    state.lastSnapshot = current;
    updateUndoRedoButtons();
  }

  function undoHistory() {
    if (state.undoStack.length === 0) return;
    const target = state.undoStack.pop();
    state.redoStack.push(captureEditableSnapshot());
    applyEditableSnapshot(target);
    state.lastSnapshot = captureEditableSnapshot();
    updateUndoRedoButtons();
    showShortcutBanner('Cambio deshecho.');
  }

  function redoHistory() {
    if (state.redoStack.length === 0) return;
    const target = state.redoStack.pop();
    state.undoStack.push(captureEditableSnapshot());
    applyEditableSnapshot(target);
    state.lastSnapshot = captureEditableSnapshot();
    updateUndoRedoButtons();
    showShortcutBanner('Cambio rehecho.');
  }

  function updateUndoRedoButtons() {
    if (dom.undoEqBtn) dom.undoEqBtn.disabled = state.undoStack.length === 0;
    if (dom.redoEqBtn) dom.redoEqBtn.disabled = state.redoStack.length === 0;
  }

  function switchAbSlot(slot) {
    if (!slot || (slot !== 'A' && slot !== 'B' && slot !== 'bypass')) return;
    audioEngine.init();
    if (slot === 'bypass') {
      state.abSlot = 'bypass';
      state.bypassed = true;
      recalculateAndApplyDsp();
      return;
    }
    if (state.abSlot === 'A' || state.abSlot === 'B') {
      state.slotSnapshots[state.abSlot] = captureEditableSnapshot();
    }
    state.abSlot = slot;
    state.bypassed = false;
    if (state.slotSnapshots[slot]) {
      applyEditableSnapshot(state.slotSnapshots[slot]);
      state.lastSnapshot = captureEditableSnapshot();
    } else {
      recalculateAndApplyDsp();
    }
  }

  function addNotchFilter(freqHz, gainDb, qVal) {
    const cleanFreq = Math.max(40, Math.min(4000, Math.round(Number(freqHz) || 250)));
    const existingIdx = state.notchFilters.findIndex((n) => Math.abs((n.fc ?? n.freqHz ?? 0) - cleanFreq) <= 12);
    if (existingIdx >= 0) {
      const existingFc = Math.round(state.notchFilters[existingIdx].fc ?? state.notchFilters[existingIdx].freqHz ?? cleanFreq);
      showShortcutBanner(`Ya existe un Notch cercano en ${existingFc} Hz.`, { warn: true });
      return;
    }
    if (state.notchFilters.length >= 4) {
      showShortcutBanner('Límite de 4 filtros Notch activos alcanzado. Quita uno primero.', { warn: true });
      return;
    }
    state.notchFilters.push({
      fc: cleanFreq,
      gainDb: Number(gainDb) || -4.0,
      q: Number(qVal) || 6.0
    });
    recalculateAndApplyDsp();
    commitHistoryChange();
    showShortcutBanner(`Notch agregado en ${cleanFreq} Hz (-4.0 dB, Q=6).`);
  }

  function syncV2ControlReadouts(dsp) {
    const isHp = dsp ? dsp.deviceClass === 'headphone' : EqCalc.inferDeviceClass(state.activeSpeaker) === 'headphone';

    if (dom.speakerPlacementSection) dom.speakerPlacementSection.hidden = isHp;
    if (dom.headphoneFitSection) dom.headphoneFitSection.hidden = !isHp;
    if (dom.headphoneComfortCard) dom.headphoneComfortCard.hidden = !isHp;
    if (dom.protectionSectionEyebrow) {
      dom.protectionSectionEyebrow.textContent = isHp ? 'Seguridad Auditiva y Transductor' : 'Seguridad del Parlante';
    }

    if (dom.placementButtonsRow) {
      dom.placementButtonsRow.querySelectorAll('button[data-placement]').forEach((btn) => {
        const isSelected = btn.getAttribute('data-placement') === state.placementMode;
        btn.classList.toggle('is-selected', isSelected);
        btn.setAttribute('aria-pressed', isSelected ? 'true' : 'false');
      });
    }
    if (dom.placementMetaLabel && dsp && dsp.placement) {
      const rec = state.activeSpeaker && (state.activeSpeaker.recommendedPlacement || state.activeSpeaker.recommended_placement);
      const recSuffix = rec && rec !== state.placementMode
        ? ` · Sugerida para bocina: ${EqCalc.PLACEMENT_MODES && EqCalc.PLACEMENT_MODES[rec] ? EqCalc.PLACEMENT_MODES[rec].label : rec}`
        : '';
      const baseDesc = dsp.placement.id === 'free'
        ? 'Libre / Escritorio · Sin filtro de sala'
        : dsp.placement.label;
      dom.placementMetaLabel.textContent = `${baseDesc}${recSuffix}`;
    }

    if (dom.fitButtonsRow) {
      dom.fitButtonsRow.querySelectorAll('button[data-fit]').forEach((btn) => {
        const isSelected = btn.getAttribute('data-fit') === state.fitMode;
        btn.classList.toggle('is-selected', isSelected);
        btn.setAttribute('aria-pressed', isSelected ? 'true' : 'false');
      });
    }
    if (dom.fitMetaLabel && dsp && dsp.fit) {
      const recFit = state.activeSpeaker && (state.activeSpeaker.recommendedFit || state.activeSpeaker.recommended_fit);
      const fitModeObj = EqCalc.FIT_MODES && EqCalc.FIT_MODES[state.fitMode];
      const recSuffix = recFit && recFit !== state.fitMode
        ? ` · Sugerido: ${EqCalc.FIT_MODES && EqCalc.FIT_MODES[recFit] ? EqCalc.FIT_MODES[recFit].shortLabel : recFit}`
        : '';
      dom.fitMetaLabel.textContent = `${(fitModeObj && fitModeObj.label) || dsp.fit.label}${recSuffix}`;
    }

    const cfActive = Boolean(dsp && dsp.crossfeed && dsp.crossfeed.enabled);
    const cfRequested = dsp && dsp.crossfeed ? Boolean(dsp.crossfeed.requested) : Boolean(state.crossfeedEnabled);
    if (dom.crossfeedToggle) dom.crossfeedToggle.checked = cfRequested;
    if (dom.effectsCrossfeedToggle) dom.effectsCrossfeedToggle.checked = cfRequested;
    const cfText = state.monoMode && cfRequested
      ? 'Pausado temporalmente mientras Downmix Mono esté activo'
      : (cfActive
        ? `Activo (< ${dsp.crossfeed.cutoffHz} Hz, mezcla ${Math.round(dsp.crossfeed.strength * 100)}%)`
        : 'Apagado · Escenario estéreo directo L/R');
    if (dom.crossfeedMetaLabel) dom.crossfeedMetaLabel.textContent = cfText;
    if (dom.effectsCrossfeedDesc) dom.effectsCrossfeedDesc.textContent = cfText;

    const sib = (dsp && dsp.sibilanceGuard) || { enabled: false, freqHz: 6800, gainDb: -3.5 };
    const sibOn = Boolean(sib.enabled);
    if (dom.sibilanceGuardToggle) dom.sibilanceGuardToggle.checked = sibOn;
    if (dom.effectsSibilanceToggle) dom.effectsSibilanceToggle.checked = sibOn;
    const sibText = sibOn
      ? `Activo en ${Math.round(sib.freqHz)} Hz (${Number(sib.gainDb).toFixed(1)} dB, Q=2.6)`
      : 'Apagado · Agudos sin atenuación extra';
    if (dom.sibilanceMetaLabel) dom.sibilanceMetaLabel.textContent = sibText;
    if (dom.effectsSibilanceDesc) dom.effectsSibilanceDesc.textContent = sibText;
    if (dom.sibilanceFreqSlider) dom.sibilanceFreqSlider.value = String(Math.round(sib.freqHz || 6800));
    if (dom.sibilanceFreqValue) dom.sibilanceFreqValue.textContent = `${Math.round(sib.freqHz || 6800)} Hz`;
    const cutVal = state.sibilanceCutDb !== null && state.sibilanceCutDb !== undefined ? Number(state.sibilanceCutDb) : -3.5;
    if (dom.sibilanceCutSlider) dom.sibilanceCutSlider.value = String(cutVal);
    if (dom.sibilanceCutValue) dom.sibilanceCutValue.textContent = `${cutVal.toFixed(1)} dB`;

    if (dom.slotABtn && dom.slotBBtn && dom.slotBypassBtn) {
      const effectiveSlot = state.bypassed ? 'bypass' : state.abSlot;
      [
        [dom.slotABtn, 'A'],
        [dom.slotBBtn, 'B'],
        [dom.slotBypassBtn, 'bypass']
      ].forEach(([el, id]) => {
        const active = effectiveSlot === id;
        el.classList.toggle('is-selected', active);
        el.setAttribute('aria-pressed', String(active));
      });
    }

    if (dom.monoModeToggle) dom.monoModeToggle.checked = state.monoMode;
    if (dom.monoRecommendHint) {
      const isMonoSpk = Boolean(
        state.activeSpeaker && (
          state.activeSpeaker.monoRecommended ||
          state.activeSpeaker.mono_recommended ||
          state.activeSpeaker.channel_mode === 'mono'
        )
      );
      dom.monoRecommendHint.textContent = isMonoSpk
        ? 'Recomendado para este dispositivo mono: suma (L + R) × 0.7071 sin saturación'
        : 'Suma segura (L + R) × 0.7071 sin saturación';
    }
    if (dom.balanceLrSlider) dom.balanceLrSlider.value = String(state.balanceLr);
    if (dom.balanceLrValue) {
      if (state.balanceLr === 0) dom.balanceLrValue.textContent = 'Centro';
      else if (state.balanceLr < 0) dom.balanceLrValue.textContent = `Izq ${Math.abs(state.balanceLr)}%`;
      else dom.balanceLrValue.textContent = `Der ${state.balanceLr}%`;
    }
    if (dom.swapLrToggle) dom.swapLrToggle.checked = state.swapLr;
    if (dom.polarityInvertToggle) dom.polarityInvertToggle.checked = state.invertPolarity;

    renderNotchUi(dsp);
  }

  function renderNotchUi(dsp) {
    if (dom.notchHintsContainer) {
      dom.notchHintsContainer.innerHTML = '';
      const rawHints = state.activeSpeaker && (state.activeSpeaker.notchHintsHz || state.activeSpeaker.notch_hints_hz);
      const hints = Array.isArray(rawHints) ? rawHints : [];
      hints.forEach((hz) => {
        const cleanHz = Math.round(Number(hz) || 0);
        if (cleanHz < 40) return;
        const alreadyAdded = state.notchFilters.some((n) => Math.abs((n.fc ?? n.freqHz ?? 0) - cleanHz) <= 12);
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = `btn-secondary btn-compact notch-chip-btn${alreadyAdded ? ' is-added' : ''}`;
        btn.textContent = alreadyAdded ? `✓ ${cleanHz} Hz` : `+ Sugerido ${cleanHz} Hz`;
        btn.disabled = alreadyAdded;
        btn.addEventListener('click', () => addNotchFilter(cleanHz, -4.0, 6.0));
        dom.notchHintsContainer.appendChild(btn);
      });
    }

    if (dom.activeNotchesList) {
      dom.activeNotchesList.innerHTML = '';
      const list = (dsp && Array.isArray(dsp.notchFilters)) ? dsp.notchFilters : state.notchFilters;
      if (list.length === 0) {
        const empty = document.createElement('p');
        empty.className = 'help-text';
        empty.textContent = 'Sin filtros Notch activos. Usa el Detector de Resonancia en Inicio o una frecuencia sugerida.';
        dom.activeNotchesList.appendChild(empty);
        return;
      }
      list.forEach((n, idx) => {
        const notchHz = Math.round(Number(n.fc ?? n.freqHz ?? 250));
        const notchGain = Number(n.gainDb ?? n.gain_db ?? -4.0);
        const row = document.createElement('div');
        row.className = 'saved-profile-item';
        const meta = document.createElement('div');
        meta.className = 'saved-profile-meta';
        const nameEl = document.createElement('span');
        nameEl.className = 'saved-profile-name tabular';
        nameEl.textContent = `Notch #${idx + 1} · ${notchHz} Hz`;
        const subEl = document.createElement('span');
        subEl.className = 'saved-profile-sub tabular';
        subEl.textContent = `${notchGain.toFixed(1)} dB · Q=${Number(n.q || 6).toFixed(1)}`;
        meta.appendChild(nameEl);
        meta.appendChild(subEl);

        const delBtn = document.createElement('button');
        delBtn.type = 'button';
        delBtn.className = 'btn-ghost btn-compact';
        delBtn.textContent = 'Quitar';
        delBtn.setAttribute('aria-label', `Quitar Notch ${notchHz} Hz`);
        delBtn.addEventListener('click', () => {
          state.notchFilters.splice(idx, 1);
          recalculateAndApplyDsp();
          commitHistoryChange();
        });

        row.appendChild(meta);
        row.appendChild(delBtn);
        dom.activeNotchesList.appendChild(row);
      });
    }
  }

  function startSleepTimer(minutes) {
    cancelSleepTimer(false);
    const totalMs = Math.max(1, Number(minutes) || 15) * 60 * 1000;
    state.sleepTimerEndsAt = Date.now() + totalMs;
    state.sleepTimerFadeStarted = false;
    if (typeof audioEngine.restoreMasterSleepGain === 'function') {
      audioEngine.restoreMasterSleepGain();
    }
    if (dom.cancelSleepTimerBtn) dom.cancelSleepTimerBtn.hidden = false;

    const updateCountdown = () => {
      const remainingMs = state.sleepTimerEndsAt - Date.now();
      if (remainingMs <= 5000 && !state.sleepTimerFadeStarted) {
        state.sleepTimerFadeStarted = true;
        if (typeof audioEngine.setMasterSleepGain === 'function') {
          audioEngine.setMasterSleepGain(0.0001, Math.max(0.5, remainingMs / 1000));
        }
      }
      if (remainingMs <= 0) {
        cancelSleepTimer(false);
        pauseLocalPlayer();
        stopAllGeneratorsUi();
        if (typeof audioEngine.restoreMasterSleepGain === 'function') {
          audioEngine.restoreMasterSleepGain();
        }
        if (dom.sleepTimerStatus) {
          dom.sleepTimerStatus.textContent = 'Temporizador finalizado · Audio detenido';
        }
        showShortcutBanner('Sleep Timer completado tras fade-out suave de 5 s.');
        return;
      }
      const totalSec = Math.ceil(remainingMs / 1000);
      const mins = Math.floor(totalSec / 60);
      const secs = totalSec % 60;
      if (dom.sleepTimerStatus) {
        dom.sleepTimerStatus.textContent = `Activo · Restante ${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
      }
    };

    updateCountdown();
    state.sleepTimerIntervalId = setInterval(updateCountdown, 500);
    showShortcutBanner(`Temporizador de sueño activado (${minutes} min).`);
  }

  function cancelSleepTimer(notify) {
    if (state.sleepTimerIntervalId) {
      clearInterval(state.sleepTimerIntervalId);
      state.sleepTimerIntervalId = null;
    }
    state.sleepTimerEndsAt = 0;
    state.sleepTimerFadeStarted = false;
    if (typeof audioEngine.restoreMasterSleepGain === 'function') {
      audioEngine.restoreMasterSleepGain();
    }
    if (dom.cancelSleepTimerBtn) dom.cancelSleepTimerBtn.hidden = true;
    if (dom.sleepTimerStatus) {
      dom.sleepTimerStatus.textContent = 'Desactivado (fade-out suave de 5 s al concluir)';
    }
    if (notify) {
      showShortcutBanner('Temporizador de sueño cancelado.');
    }
  }

  function attachWheelFineTune(sliderEl, onChange) {
    if (!sliderEl) return;
    sliderEl.addEventListener('wheel', (e) => {
      e.preventDefault();
      const step = Number(sliderEl.step) || 1;
      const min = Number(sliderEl.min);
      const max = Number(sliderEl.max);
      const current = Number(sliderEl.value) || 0;
      const direction = e.deltaY < 0 ? 1 : -1;
      const next = Math.max(min, Math.min(max, Math.round((current + direction * step) * 100) / 100));
      if (next !== current) {
        sliderEl.value = String(next);
        if (typeof onChange === 'function') {
          onChange();
        }
      }
    }, { passive: false });
  }

  function isEditableTarget(target) {
    if (!target) return false;
    const tag = (target.tagName || '').toLowerCase();
    if (tag === 'textarea' || tag === 'select') return true;
    if (tag === 'input') {
      const type = (target.type || 'text').toLowerCase();
      return type !== 'range' && type !== 'checkbox' && type !== 'radio' && type !== 'button';
    }
    return Boolean(target.isContentEditable);
  }

  function isModalOpen() {
    return Boolean(
      (dom.exportJsonModal && dom.exportJsonModal.hasAttribute('open')) ||
      (dom.iosInstallModal && dom.iosInstallModal.hasAttribute('open'))
    );
  }

  function showShortcutBanner(message, options) {
    if (!dom.shortcutFeedbackBanner) return;
    const opts = options || {};
    if (state.shortcutBannerTimer) {
      clearTimeout(state.shortcutBannerTimer);
      state.shortcutBannerTimer = null;
    }
    dom.shortcutFeedbackBanner.textContent = message;
    dom.shortcutFeedbackBanner.classList.toggle('is-warn', Boolean(opts.warn));
    dom.shortcutFeedbackBanner.hidden = false;

    const duration = opts.durationMs || 2400;
    state.shortcutBannerTimer = setTimeout(() => {
      if (dom.shortcutFeedbackBanner) {
        dom.shortcutFeedbackBanner.hidden = true;
      }
    }, duration);
  }

  /* Cola de reproducción continua y limpieza de URLs */
  function isAudioFile(file) {
    if (!file) return false;
    return (
      (file.type && file.type.startsWith('audio/')) ||
      /\.(mp3|wav|flac|ogg|m4a|aac|opus|webm)$/i.test(file.name)
    );
  }

  function cleanTrackTitle(filename) {
    return String(filename || 'Pista local').replace(/\.[^.]+$/, '');
  }

  function enqueueAudioFiles(fileList, options) {
    const opts = options || {};
    let files = Array.from(fileList || []).filter(isAudioFile);

    if (opts.sortFolder) {
      files.sort((a, b) => {
        const pathA = a.webkitRelativePath || a.name;
        const pathB = b.webkitRelativePath || b.name;
        return pathA.localeCompare(pathB, undefined, { numeric: true, sensitivity: 'base' });
      });
    }

    if (dom.playerErrorBox) {
      dom.playerErrorBox.hidden = true;
      dom.playerErrorBox.textContent = '';
    }

    if (files.length === 0) {
      if (dom.playerErrorBox) {
        dom.playerErrorBox.textContent = 'No se encontraron archivos de audio compatibles (MP3, WAV, FLAC, OGG).';
        dom.playerErrorBox.hidden = false;
      }
      return;
    }

    const hadTracks = state.playlist.length > 0;
    const firstNewIndex = state.playlist.length;

    files.forEach((file) => {
      state.playlist.push({
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        title: cleanTrackTitle(file.name),
        fileName: file.name,
        objectUrl: URL.createObjectURL(file)
      });
    });

    if (!hadTracks || state.currentTrackIndex < 0) {
      loadPlaylistTrack(firstNewIndex, Boolean(opts.autoPlayFirst));
    } else {
      renderPlaylistQueue();
    }
  }

  function loadPlaylistTrack(index, autoPlay) {
    if (index < 0 || index >= state.playlist.length) return false;
    const track = state.playlist[index];
    state.currentTrackIndex = index;

    stopAllGeneratorsUi();
    audioEngine.loadTrackObjectUrl(track.objectUrl, dom.localAudioElement);
    dom.audioFileNameLabel.textContent = state.playlist.length > 1
      ? `${state.playlist.length} pistas en cola`
      : track.fileName;
    dom.trackTitle.textContent = track.title;
    dom.playPauseBtn.disabled = false;
    dom.trackSeekSlider.disabled = false;
    dom.trackSeekSlider.value = '0';
    dom.trackTime.textContent = '00:00 / 00:00';
    updatePlaylistNavButtons();
    renderPlaylistQueue();
    updateMediaSessionMetadata(track);

    if (autoPlay) {
      audioEngine.ensureRunning().then(() => {
        audioEngine.attachAudioElement(dom.localAudioElement);
        return dom.localAudioElement.play();
      }).catch(() => {
        setPlayButtonLabel('Reproducir');
      });
    } else {
      setPlayButtonLabel('Reproducir');
    }
    return true;
  }

  async function togglePlayPause() {
    if (state.currentTrackIndex < 0 && state.playlist.length > 0) {
      loadPlaylistTrack(0, true);
      return;
    }
    if (state.playlist.length === 0) return;

    if (dom.playerErrorBox) {
      dom.playerErrorBox.hidden = true;
    }
    await audioEngine.ensureRunning();
    audioEngine.attachAudioElement(dom.localAudioElement);
    stopAllGeneratorsUi();
    if (dom.localAudioElement.paused) {
      try {
        await dom.localAudioElement.play();
        setPlayButtonLabel('Pausar');
        updateMediaSessionPlaybackState('playing');
      } catch (_) {
        if (dom.playerErrorBox) {
          dom.playerErrorBox.textContent = 'No se pudo reproducir este archivo de audio en el navegador.';
          dom.playerErrorBox.hidden = false;
        }
        setPlayButtonLabel('Reproducir');
      }
    } else {
      dom.localAudioElement.pause();
      setPlayButtonLabel('Reproducir');
      updateMediaSessionPlaybackState('paused');
    }
  }

  function playNextTrack(autoPlay, options) {
    if (state.playlist.length === 0) return false;
    const opts = options || {};

    if (state.shuffleMode && state.playlist.length > 1) {
      let randomIndex = state.currentTrackIndex;
      while (randomIndex === state.currentTrackIndex) {
        randomIndex = Math.floor(Math.random() * state.playlist.length);
      }
      return loadPlaylistTrack(randomIndex, autoPlay);
    }

    const nextIdx = state.currentTrackIndex + 1;
    if (nextIdx < state.playlist.length) {
      return loadPlaylistTrack(nextIdx, autoPlay);
    }
    if (state.repeatMode) {
      return loadPlaylistTrack(0, autoPlay);
    }
    if (!opts.autoAdvance && state.playlist.length === 1) {
      return loadPlaylistTrack(0, autoPlay);
    }
    return false;
  }

  function playPreviousTrack(autoPlay) {
    if (state.playlist.length === 0) return false;
    if (dom.localAudioElement && dom.localAudioElement.currentTime > 3) {
      dom.localAudioElement.currentTime = 0;
      return true;
    }
    let prevIdx = state.currentTrackIndex - 1;
    if (prevIdx < 0) {
      prevIdx = state.repeatMode ? state.playlist.length - 1 : 0;
    }
    return loadPlaylistTrack(prevIdx, autoPlay);
  }

  function removePlaylistTrack(index) {
    if (index < 0 || index >= state.playlist.length) return;
    const removed = state.playlist.splice(index, 1)[0];
    if (removed && removed.objectUrl) {
      URL.revokeObjectURL(removed.objectUrl);
    }

    if (state.playlist.length === 0) {
      clearPlaylist();
      return;
    }

    if (index === state.currentTrackIndex) {
      const wasPlaying = dom.localAudioElement && !dom.localAudioElement.paused;
      const nextIndex = Math.min(index, state.playlist.length - 1);
      loadPlaylistTrack(nextIndex, wasPlaying);
    } else {
      if (index < state.currentTrackIndex) {
        state.currentTrackIndex -= 1;
      }
      updatePlaylistNavButtons();
      renderPlaylistQueue();
    }
  }

  function clearPlaylist() {
    pauseLocalPlayer();
    for (const item of state.playlist) {
      if (item && item.objectUrl) {
        URL.revokeObjectURL(item.objectUrl);
      }
    }
    state.playlist = [];
    state.currentTrackIndex = -1;
    if (dom.localAudioElement) {
      dom.localAudioElement.removeAttribute('src');
      dom.localAudioElement.load();
    }
    dom.audioFileNameLabel.textContent = 'Ningún archivo seleccionado';
    dom.trackTitle.textContent = 'Ningún archivo cargado';
    dom.trackTime.textContent = '00:00 / 00:00';
    dom.trackSeekSlider.value = '0';
    dom.playPauseBtn.disabled = true;
    dom.trackSeekSlider.disabled = true;
    updatePlaylistNavButtons();
    renderPlaylistQueue();
    updateMediaSessionPlaybackState('none');
  }

  function updatePlaylistNavButtons() {
    const hasTracks = state.playlist.length > 0;
    if (dom.prevTrackBtn) dom.prevTrackBtn.disabled = !hasTracks;
    if (dom.nextTrackBtn) dom.nextTrackBtn.disabled = !hasTracks;
    if (dom.clearPlaylistBtn) dom.clearPlaylistBtn.hidden = !hasTracks;
  }

  function renderPlaylistQueue() {
    if (!dom.playlistQueueSection || !dom.playlistQueueList || !dom.playlistCountLabel) return;
    const count = state.playlist.length;
    dom.playlistCountLabel.textContent = String(count);
    dom.playlistQueueSection.hidden = count === 0;
    dom.playlistQueueList.innerHTML = '';

    state.playlist.forEach((track, idx) => {
      const row = document.createElement('div');
      row.className = `playlist-item${idx === state.currentTrackIndex ? ' is-current' : ''}`;

      const selectBtn = document.createElement('button');
      selectBtn.type = 'button';
      selectBtn.className = 'playlist-select-btn';
      selectBtn.setAttribute('aria-label', `Reproducir pista ${idx + 1}: ${track.title}`);
      const labelSpan = document.createElement('span');
      labelSpan.textContent = `${idx + 1}. ${track.title}`;
      selectBtn.appendChild(labelSpan);
      selectBtn.addEventListener('click', () => {
        loadPlaylistTrack(idx, true);
      });

      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'btn-ghost playlist-remove-btn';
      removeBtn.textContent = '×';
      removeBtn.setAttribute('aria-label', `Quitar pista ${track.title}`);
      removeBtn.addEventListener('click', () => {
        removePlaylistTrack(idx);
      });

      row.appendChild(selectBtn);
      row.appendChild(removeBtn);
      dom.playlistQueueList.appendChild(row);
    });
  }

  /* Media Session API */
  function resolveArtworkUrl() {
    const isRootRepoCheckout = Boolean(
      document.querySelector('link[rel="stylesheet"][href*="web-pwa/"]')
    );
    return isRootRepoCheckout ? './web-pwa/icons/icon-512.png' : './icons/icon-512.png';
  }

  function updateMediaSessionMetadata(trackOverride) {
    if (!('mediaSession' in navigator) || typeof MediaMetadata !== 'function') return;
    const track = trackOverride || (state.currentTrackIndex >= 0 ? state.playlist[state.currentTrackIndex] : null);
    if (!track) return;

    try {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: track.title,
        artist: state.activeSpeaker ? state.activeSpeaker.model_name : 'OpenSpeaker EQ',
        album: 'OpenSpeaker EQ · Procesamiento DSP local',
        artwork: [
          { src: resolveArtworkUrl(), sizes: '512x512', type: 'image/png' }
        ]
      });
    } catch (_) {
      // Algunos navegadores ignoran artwork relativo en ciertos contextos
    }
  }

  function updateMediaSessionPlaybackState(playbackState) {
    if (!('mediaSession' in navigator)) return;
    try {
      navigator.mediaSession.playbackState = playbackState;
    } catch (_) {
      // Ignorado si no es compatible
    }
  }

  function updateMediaSessionPositionState() {
    if (!('mediaSession' in navigator) || typeof navigator.mediaSession.setPositionState !== 'function') return;
    const el = dom.localAudioElement;
    if (!el || !Number.isFinite(el.duration) || el.duration <= 0) return;
    try {
      navigator.mediaSession.setPositionState({
        duration: el.duration,
        playbackRate: el.playbackRate || 1,
        position: Math.min(el.duration, el.currentTime || 0)
      });
    } catch (_) {
      // Ignorado si el estado no es válido todavía
    }
  }

  function setupMediaSessionHandlers() {
    if (!('mediaSession' in navigator)) return;
    const handlers = {
      play: () => { togglePlayPause(); },
      pause: () => {
        if (dom.localAudioElement && !dom.localAudioElement.paused) {
          dom.localAudioElement.pause();
        }
      },
      previoustrack: () => { playPreviousTrack(true); },
      nexttrack: () => { playNextTrack(true); },
      seekto: (details) => {
        if (dom.localAudioElement && details && Number.isFinite(details.seekTime)) {
          dom.localAudioElement.currentTime = details.seekTime;
          updateMediaSessionPositionState();
        }
      }
    };
    Object.entries(handlers).forEach(([action, fn]) => {
      try {
        navigator.mediaSession.setActionHandler(action, fn);
      } catch (_) {
        // Algunos navegadores no soportan todas las acciones (ej. seekto)
      }
    });
  }

  /* Monitor de Rendimiento DSP y Modo Ligero */
  function setLightMode(enabled) {
    state.lightMode = Boolean(enabled);
    if (dom.lightModeToggle) {
      dom.lightModeToggle.checked = state.lightMode;
    }
    if (dom.perfJankAlert && state.lightMode) {
      dom.perfJankAlert.hidden = true;
    }
    try {
      localStorage.setItem(STORAGE_KEY_LIGHT_MODE, state.lightMode ? '1' : '0');
    } catch (_) {
      // Ignorar si storage está deshabilitado
    }
    startMeterLoop();
  }

  function updatePerformanceMonitorUi() {
    const stats = audioEngine.getContextPerformanceStats();
    if (dom.perfContextState) {
      const labelMap = {
        uninitialized: 'En espera',
        running: 'Activo (running)',
        suspended: 'Suspendido',
        interrupted: 'Interrumpido',
        closed: 'Cerrado'
      };
      dom.perfContextState.textContent = labelMap[stats.state] || stats.state;
    }
    if (dom.perfSampleRate) {
      dom.perfSampleRate.textContent = stats.sampleRate > 0 ? `${stats.sampleRate} Hz` : '—';
    }
    if (dom.perfBaseLatency) {
      dom.perfBaseLatency.textContent = stats.baseLatencyMs !== null
        ? `${stats.baseLatencyMs.toFixed(1)} ms`
        : '—';
    }
    if (dom.perfWorkletState) {
      const workletLabels = {
        idle: 'Listo',
        loading: 'Cargando...',
        active: 'AudioWorklet activo',
        'fallback-file': 'Bypass (archivo local)',
        unsupported: 'Bypass (no compatible)'
      };
      dom.perfWorkletState.textContent = workletLabels[stats.psychoWorkletStatus] || stats.psychoWorkletStatus;
    }
  }

  /* Detección y vinculación automática de salida de audio */
  function getDeviceBindingKey(device) {
    if (!device) return 'default';
    if (device.label && device.label.trim()) {
      return `label:${device.label.trim().toLowerCase()}`;
    }
    return `id:${device.deviceId}`;
  }

  async function setupAudioOutputDetection() {
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.enumerateDevices !== 'function') {
      if (dom.detectedOutputLabel) {
        dom.detectedOutputLabel.textContent = 'Detección no compatible en este navegador';
      }
      return;
    }

    await detectAudioOutputDevices(false);
    navigator.mediaDevices.addEventListener('devicechange', async () => {
      await detectAudioOutputDevices(false, true);
    });
  }

  async function detectAudioOutputDevices(userInitiated, isDeviceChangeEvent) {
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.enumerateDevices !== 'function') return;
    try {
      const allDevices = await navigator.mediaDevices.enumerateDevices();
      const outputs = allDevices.filter((d) => d.kind === 'audiooutput');
      state.outputDevices = outputs;

      const hasLabels = outputs.some((d) => d.label && d.label.trim().length > 0);
      if (dom.audioOutputSelect) {
        dom.audioOutputSelect.innerHTML = '';
        if (outputs.length === 0) {
          const opt = document.createElement('option');
          opt.value = 'default';
          opt.textContent = 'Salida predeterminada del sistema';
          dom.audioOutputSelect.appendChild(opt);
        } else {
          outputs.forEach((dev, index) => {
            const opt = document.createElement('option');
            opt.value = dev.deviceId || 'default';
            opt.textContent = dev.label && dev.label.trim()
              ? dev.label
              : `Salida de audio ${index + 1}${dev.deviceId === 'default' ? ' (Predeterminada)' : ''}`;
            if (dev.deviceId === state.selectedOutputId) {
              opt.selected = true;
            }
            dom.audioOutputSelect.appendChild(opt);
          });
        }
      }

      const activeDev = outputs.find((d) => d.deviceId === (dom.audioOutputSelect ? dom.audioOutputSelect.value : 'default'))
        || outputs.find((d) => d.deviceId === 'default')
        || outputs[0];

      if (dom.detectedOutputLabel) {
        if (!outputs.length) {
          dom.detectedOutputLabel.textContent = 'Salida predeterminada del sistema';
        } else if (activeDev && activeDev.label) {
          dom.detectedOutputLabel.textContent = activeDev.label;
        } else {
          dom.detectedOutputLabel.textContent = 'Salida predeterminada (etiqueta oculta por permisos)';
        }
      }

      if (userInitiated && dom.outputBindFeedback) {
        dom.outputBindFeedback.textContent = hasLabels
          ? `Se detectaron ${outputs.length} salida(s) de audio.`
          : 'Salidas detectadas. Algunos navegadores ocultan el nombre exacto hasta conceder permiso de audio.';
      }

      if (isDeviceChangeEvent && activeDev) {
        applyBoundSpeakerForOutput(activeDev.deviceId, true);
      }
    } catch (_) {
      if (dom.outputBindFeedback) {
        dom.outputBindFeedback.textContent = 'No se pudieron consultar los dispositivos de salida en este navegador.';
      }
    }
  }

  async function applyAudioOutputSink(deviceId) {
    if (!dom.localAudioElement || typeof dom.localAudioElement.setSinkId !== 'function') return;
    try {
      await dom.localAudioElement.setSinkId(deviceId || 'default');
    } catch (_) {
      // Ignorar si el navegador restringe setSinkId sin permiso explícito
    }
  }

  function bindCurrentOutputToActiveSpeaker() {
    const selectedId = dom.audioOutputSelect ? dom.audioOutputSelect.value : 'default';
    const matchedDev = state.outputDevices.find((d) => d.deviceId === selectedId) || {
      deviceId: selectedId,
      label: dom.detectedOutputLabel ? dom.detectedOutputLabel.textContent : 'Salida del sistema'
    };
    const key = getDeviceBindingKey(matchedDev);
    state.outputBindings[key] = {
      key,
      deviceId: matchedDev.deviceId || 'default',
      label: matchedDev.label || 'Salida predeterminada',
      speakerId: state.activeSpeaker.id,
      speakerName: state.activeSpeaker.model_name
    };
    saveOutputBindings();
    renderOutputBindingsList();

    if (dom.outputBindFeedback) {
      dom.outputBindFeedback.textContent = `Salida "${state.outputBindings[key].label}" vinculada a "${state.activeSpeaker.model_name}".`;
    }
  }

  function applyBoundSpeakerForOutput(deviceId, notifyBanner) {
    const dev = state.outputDevices.find((d) => d.deviceId === deviceId);
    if (!dev) return false;
    const key = getDeviceBindingKey(dev);
    const binding = state.outputBindings[key] || state.outputBindings[`id:${dev.deviceId}`];
    if (!binding) return false;

    const spk = state.speakers.find((s) => s.id === binding.speakerId);
    if (!spk || spk.id === state.activeSpeaker.id) return false;

    const prevClass = EqCalc.inferDeviceClass(state.activeSpeaker);
    const nextClass = EqCalc.inferDeviceClass(spk);
    state.activeSpeaker = spk;
    state.deviceClassView = nextClass;
    state.hpCategoryFilter = 'all';
    if (prevClass !== nextClass) {
      state.presetId = nextClass === 'headphone' ? 'harman_smooth' : 'flat_target';
    }
    state.userBandOffsets = new Array(10).fill(0);
    state.notchFilters = [];
    state.fitMode = spk.recommendedFit || 'sealed';
    state.placementMode = spk.recommendedPlacement || 'free';
    state.crossfeedEnabled = null;
    state.sibilanceGuardEnabled = null;
    state.sibilanceGuardHz = null;
    state.sibilanceCutDb = -3.5;
    dom.speakerSearchInput.value = '';
    renderDeviceClassUi();
    renderSpeakerOptions();
    renderPresetButtons();
    dom.speakerSelect.value = spk.id;
    renderSpeakerInfo();
    recalculateAndApplyDsp();

    if (notifyBanner) {
      showShortcutBanner(`Salida cambiada a "${binding.label}" → perfil "${spk.model_name}" aplicado.`);
    }
    return true;
  }

  function saveOutputBindings() {
    try {
      localStorage.setItem(STORAGE_KEY_OUTPUT_BINDINGS, JSON.stringify(state.outputBindings));
    } catch (_) {
      // Ignorar si storage está lleno o bloqueado
    }
  }

  function renderOutputBindingsList() {
    if (!dom.outputBindingsList) return;
    const entries = Object.values(state.outputBindings || {});
    dom.outputBindingsList.innerHTML = '';

    entries.forEach((entry) => {
      const row = document.createElement('div');
      row.className = 'saved-profile-item';

      const meta = document.createElement('div');
      meta.className = 'saved-profile-meta';
      const title = document.createElement('span');
      title.className = 'saved-profile-name';
      title.textContent = entry.label;
      const sub = document.createElement('span');
      sub.className = 'saved-profile-sub';
      sub.textContent = `Perfil vinculado: ${entry.speakerName}`;
      meta.appendChild(title);
      meta.appendChild(sub);

      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'btn-ghost btn-compact';
      removeBtn.textContent = 'Quitar';
      removeBtn.setAttribute('aria-label', `Quitar vínculo de ${entry.label}`);
      removeBtn.addEventListener('click', () => {
        delete state.outputBindings[entry.key];
        saveOutputBindings();
        renderOutputBindingsList();
      });

      row.appendChild(meta);
      row.appendChild(removeBtn);
      dom.outputBindingsList.appendChild(row);
    });
  }

  /* Importador AutoEQ / REW (.txt) */
  async function handleAutoEqImportFile(file) {
    if (!AutoEqParser) return;
    try {
      const text = await file.text();
      const result = AutoEqParser.parseAutoEqAndProject(text, EqCalc.ISO_BANDS_HZ);
      if (!result.valid) {
        if (dom.autoEqFeedback) {
          dom.autoEqFeedback.hidden = false;
          dom.autoEqFeedback.textContent = result.error || 'No se pudo leer la curva AutoEQ / REW.';
        }
        return;
      }

      state.userBandOffsets = result.bands10.slice();
      recalculateAndApplyDsp();
      commitHistoryChange();

      if (dom.autoEqFeedback) {
        const preampInfo = Number.isFinite(result.preampDb)
          ? `Preamp del archivo: ${result.preampDb.toFixed(1)} dB · `
          : '';
        dom.autoEqFeedback.hidden = false;
        dom.autoEqFeedback.textContent = `Curva "${file.name}" importada (${result.filterCount} filtros). ${preampInfo}Pre-Ganancia segura recalculada en ${state.currentDsp.preGainDb.toFixed(1)} dB.`;
      }
    } catch (_) {
      if (dom.autoEqFeedback) {
        dom.autoEqFeedback.hidden = false;
        dom.autoEqFeedback.textContent = 'No se pudo leer el archivo .txt seleccionado.';
      }
    }
  }

  document.addEventListener('DOMContentLoaded', bootstrap);
})();
