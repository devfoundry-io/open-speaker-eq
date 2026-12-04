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

  const EqCalc = window.OpenSpeakerEqCalculator;
  const audioEngine = new window.SpeakerAudioEngine();
  const micCalibrator = new window.MicCalibrator(audioEngine);

  const state = {
    activeTab: 'inicio',
    speakers: EqCalc.EMBEDDED_SPEAKERS.slice(),
    filteredSpeakers: EqCalc.EMBEDDED_SPEAKERS.slice(),
    activeSpeaker: EqCalc.EMBEDDED_SPEAKERS[0],
    presetId: 'flat_target',
    userBandOffsets: new Array(10).fill(0),
    micBandOffsets: new Array(10).fill(0),
    bassBoostPct: 0,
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
    meterRafId: null
  };

  const dom = {
    topStatusPill: document.getElementById('topStatusPill'),
    topStatusText: document.getElementById('topStatusText'),
    installPwaBtn: document.getElementById('installPwaBtn'),
    abToggleBtn: document.getElementById('abToggleBtn'),

    tabButtons: document.querySelectorAll('.tab-btn[data-tab]'),
    tabPanels: {
      inicio: document.getElementById('tab-inicio'),
      ecualizador: document.getElementById('tab-ecualizador'),
      efectos: document.getElementById('tab-efectos'),
      ajustes: document.getElementById('tab-ajustes')
    },

    speakerSearchInput: document.getElementById('speakerSearchInput'),
    speakerCount: document.getElementById('speakerCount'),
    speakerSelect: document.getElementById('speakerSelect'),
    toggleManualBtn: document.getElementById('toggleManualBtn'),
    manualSpeakerPanel: document.getElementById('manualSpeakerPanel'),
    manualErrors: document.getElementById('manualErrors'),
    infoModelName: document.getElementById('infoModelName'),
    infoConfidenceBadge: document.getElementById('infoConfidenceBadge'),
    infoMetaLine: document.getElementById('infoMetaLine'),
    infoDataSource: document.getElementById('infoDataSource'),
    infoPmpo: document.getElementById('infoPmpo'),
    infoNotes: document.getElementById('infoNotes'),

    audioFileInput: document.getElementById('audioFileInput'),
    localAudioElement: document.getElementById('localAudioElement'),
    playPauseBtn: document.getElementById('playPauseBtn'),
    trackTitle: document.getElementById('trackTitle'),
    trackTime: document.getElementById('trackTime'),
    trackSeekSlider: document.getElementById('trackSeekSlider'),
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

    hpfToggle: document.getElementById('hpfToggle'),
    limiterToggle: document.getElementById('limiterToggle'),
    hpfProtectionDesc: document.getElementById('hpfProtectionDesc'),
    limiterProtectionDesc: document.getElementById('limiterProtectionDesc'),
    exportJsonBtn: document.getElementById('exportJsonBtn'),

    presetButtonsRow: document.getElementById('presetButtonsRow'),
    resetBandsBtn: document.getElementById('resetBandsBtn'),
    cloudSyncSection: document.getElementById('cloudSyncSection'),
    accountUserLabel: document.getElementById('accountUserLabel'),
    accountStatusMsg: document.getElementById('accountStatusMsg'),
    googleSignInBtn: document.getElementById('googleSignInBtn'),
    googleSignOutBtn: document.getElementById('googleSignOutBtn'),
    customProfileName: document.getElementById('customProfileName'),
    saveProfileBtn: document.getElementById('saveProfileBtn'),
    savedProfilesContainer: document.getElementById('savedProfilesContainer'),

    eqSlidersGrid: document.getElementById('eqSlidersGrid'),
    safeBassBoostSlider: document.getElementById('safeBassBoostSlider'),
    safeBassBoostValue: document.getElementById('safeBassBoostValue'),
    safeBassMeta: document.getElementById('safeBassMeta'),
    vocalClaritySlider: document.getElementById('vocalClaritySlider'),
    vocalClarityValue: document.getElementById('vocalClarityValue'),
    vocalClarityMeta: document.getElementById('vocalClarityMeta'),
    safeLoudnessSlider: document.getElementById('safeLoudnessSlider'),
    safeLoudnessValue: document.getElementById('safeLoudnessValue'),
    safeLoudnessMeta: document.getElementById('safeLoudnessMeta'),
    stereoWidthSlider: document.getElementById('stereoWidthSlider'),
    stereoWidthValue: document.getElementById('stereoWidthValue'),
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

    exportJsonModal: document.getElementById('exportJsonModal'),
    closeExportModalBtn: document.getElementById('closeExportModalBtn'),
    exportJsonTextarea: document.getElementById('exportJsonTextarea'),
    copyExportJsonBtn: document.getElementById('copyExportJsonBtn'),
    downloadExportJsonBtn: document.getElementById('downloadExportJsonBtn'),
    exportCopyStatus: document.getElementById('exportCopyStatus'),

    iosInstallModal: document.getElementById('iosInstallModal'),
    closeIosModalBtn: document.getElementById('closeIosModalBtn')
  };

  const bandSliderRefs = [];
  const bandValueRefs = [];

  async function bootstrap() {
    buildEqBandSliders();
    bindEvents();
    setupPwaInstallAndServiceWorker();
    await loadSpeakersDatabase();
    renderSpeakerOptions();
    renderSpeakerInfo();
    renderSavedProfiles();
    recalculateAndApplyDsp();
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
      btn.setAttribute('aria-selected', String(isMatch));
    });

    Object.entries(dom.tabPanels).forEach(([key, panel]) => {
      const active = key === tabName;
      panel.hidden = !active;
      panel.classList.toggle('is-active', active);
    });

    if (tabName === 'ecualizador' && state.currentDsp) {
      requestAnimationFrame(() => drawEqCurve(state.currentDsp));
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

      slider.addEventListener('input', () => {
        const desiredFinal = Number(slider.value);
        const basePlusPreset = EqCalc.calculateDspProfile(state.activeSpeaker, {
          presetId: state.presetId,
          userOffsetsDb: new Array(10).fill(0),
          micOffsetsDb: state.micBandOffsets
        }).finalGains[idx];

        state.userBandOffsets[idx] = EqCalc.roundToHalfDb(desiredFinal - basePlusPreset);
        recalculateAndApplyDsp();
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

  function renderSpeakerOptions() {
    const query = dom.speakerSearchInput.value;
    state.filteredSpeakers = EqCalc.searchSpeakers(state.speakers, query);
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

  function renderSpeakerInfo() {
    const spk = state.activeSpeaker;
    if (!spk) return;

    const specs = spk.specs;
    const confLabels = {
      estimado: 'estimado',
      medido_comunidad: 'medido comunidad',
      medido_verificado: 'verificado',
      oficial: 'oficial'
    };
    const driverLabels = {
      full_range: 'Rango completo',
      '2_way_woofer_tweeter': '2 vías (Woofer + Tweeter)'
    };

    dom.infoModelName.textContent = spk.model_name;
    dom.infoConfidenceBadge.textContent = confLabels[spk.confidence_level] || spk.confidence_level;
    dom.infoMetaLine.textContent = [
      `${specs.power_rms_watts} W RMS`,
      `${specs.freq_min_hz}–${specs.freq_max_hz} Hz`,
      driverLabels[specs.driver_type] || specs.driver_type
    ].join(' · ');

    dom.infoDataSource.textContent = `Fuente: ${spk.data_source}`;
    dom.infoPmpo.textContent = spk.claimed_pmpo_label
      ? `Etiqueta de caja: ${spk.claimed_pmpo_label}`
      : 'Sin cifra PMPO registrada (el DSP solo usa vatios RMS reales/estimados).';
    dom.infoNotes.textContent = spk.notes || '';
  }

  /* ------------------------------------------------------------------------
     Cálculo DSP, actualización de UI y dibujo en Canvas
     ------------------------------------------------------------------------ */
  function recalculateAndApplyDsp() {
    const dsp = EqCalc.calculateDspProfile(state.activeSpeaker, {
      presetId: state.presetId,
      userOffsetsDb: state.userBandOffsets,
      micOffsetsDb: state.micBandOffsets,
      bassBoostPct: state.bassBoostPct,
      vocalClarityPct: state.vocalClarityPct,
      safeLoudnessPct: state.safeLoudnessPct,
      bassDb: state.bassDb,
      trebleDb: state.trebleDb
    });
    state.currentDsp = dsp;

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
        ? `Corte actual: ${dsp.hpfHz} Hz · Protege el cono de subgraves`
        : 'HPF desactivado · Precaución con subgraves en volumen alto';
    }
    if (dom.limiterProtectionDesc) {
      dom.limiterProtectionDesc.textContent = state.limiterEnabled
        ? `Umbral: ${dsp.limiter.thresholdDb.toFixed(1)} dBFS · Ratio ${dsp.limiter.ratio}:1`
        : 'Limitador desactivado · Picos digitales sin recorte';
    }

    // Textos de efectos seguros
    const fx = dsp.effects;
    dom.safeBassBoostValue.textContent = `${state.bassBoostPct}%`;
    dom.safeBassMeta.textContent = `Centrado en ${fx.safeBassHz} Hz · +${fx.safeBassGainDb.toFixed(1)} dB (protege 20–40 Hz)`;
    dom.vocalClarityValue.textContent = `${state.vocalClarityPct}%`;
    dom.vocalClarityMeta.textContent = `Presencia 1–3 kHz: +${fx.vocalClarityBoostDb.toFixed(1)} dB · Limpieza 250 Hz: ${fx.vocalClarityCutDb.toFixed(1)} dB`;
    dom.safeLoudnessValue.textContent = `${state.safeLoudnessPct}%`;
    dom.safeLoudnessMeta.textContent = `Compresión suave + ganancia: +${fx.safeLoudnessGainDb.toFixed(1)} dB (máx. +5.0 dB)`;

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

    // Barra superior A/B y píldora de estado
    dom.abToggleBtn.setAttribute('aria-pressed', String(!state.bypassed));
    if (state.bypassed) {
      dom.abToggleBtn.textContent = 'EQ: BYPASS';
      dom.abToggleBtn.classList.remove('is-active');
      dom.abToggleBtn.classList.add('is-bypassed');
      dom.topStatusPill.classList.remove('is-active');
      dom.topStatusPill.classList.add('is-bypassed');
      dom.topStatusText.textContent = 'Bypass directo';
    } else {
      dom.abToggleBtn.textContent = 'EQ: ON';
      dom.abToggleBtn.classList.remove('is-bypassed');
      dom.abToggleBtn.classList.add('is-active');
      dom.topStatusPill.classList.remove('is-bypassed');
      dom.topStatusPill.classList.add('is-active');
      dom.topStatusText.textContent = state.hpfEnabled
        ? `Activo · HPF ${dsp.hpfHz} Hz · Pre ${dsp.preGainDb.toFixed(1)} dB`
        : `Activo · Pre ${dsp.preGainDb.toFixed(1)} dB`;
    }

    // Enviar al motor Web Audio
    audioEngine.setHpfEnabled(state.hpfEnabled);
    audioEngine.setLimiterEnabled(state.limiterEnabled);
    audioEngine.setToneShelves(state.bassDb, state.trebleDb);
    audioEngine.setStereoWidth(state.stereoWidthPct);
    audioEngine.setBypass(state.bypassed);
    audioEngine.applyDspProfile(dsp);

    drawEqCurve(dsp);
  }

  function startMeterLoop() {
    if (state.meterRafId) {
      cancelAnimationFrame(state.meterRafId);
    }
    const tick = () => {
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

    if (state.hpfEnabled) {
      const xHpf = freqToX(dsp.hpfHz);
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = 'rgba(244, 63, 94, 0.78)';
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(xHpf, padTop);
      ctx.lineTo(xHpf, padTop + plotH);
      ctx.stroke();
      ctx.restore();

      ctx.fillStyle = '#FDA4AF';
      ctx.textAlign = 'left';
      ctx.fillText(`HPF ${dsp.hpfHz}Hz`, Math.min(width - 78, xHpf + 5), padTop + 4);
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
    ctx.fillStyle = state.bypassed ? 'rgba(148, 163, 184, 0.08)' : 'rgba(56, 189, 248, 0.16)';
    ctx.fill();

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
  }

  /* ------------------------------------------------------------------------
     Eventos de usuario
     ------------------------------------------------------------------------ */
  function bindEvents() {
    dom.tabButtons.forEach((btn) => {
      btn.addEventListener('click', () => {
        switchTab(btn.getAttribute('data-tab'));
      });
    });

    dom.abToggleBtn.addEventListener('click', () => {
      audioEngine.init();
      state.bypassed = !state.bypassed;
      recalculateAndApplyDsp();
    });

    dom.speakerSearchInput.addEventListener('input', () => {
      renderSpeakerOptions();
      if (state.filteredSpeakers.length > 0 && !state.filteredSpeakers.some((s) => s.id === state.activeSpeaker.id)) {
        state.activeSpeaker = state.filteredSpeakers[0];
        renderSpeakerInfo();
        recalculateAndApplyDsp();
      }
    });

    dom.speakerSelect.addEventListener('change', () => {
      const found = state.speakers.find((s) => s.id === dom.speakerSelect.value);
      if (found) {
        state.activeSpeaker = found;
        state.userBandOffsets = new Array(10).fill(0);
        renderSpeakerInfo();
        recalculateAndApplyDsp();
      }
    });

    dom.toggleManualBtn.addEventListener('click', () => {
      const isOpen = !dom.manualSpeakerPanel.hidden;
      dom.manualSpeakerPanel.hidden = isOpen;
      dom.toggleManualBtn.setAttribute('aria-expanded', String(!isOpen));
    });

    dom.manualSpeakerPanel.addEventListener('submit', (e) => {
      e.preventDefault();
      const rawInput = {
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
        return;
      }

      dom.manualErrors.hidden = true;
      dom.manualErrors.textContent = '';

      const enclosure = document.getElementById('manualEnclosureType').value;
      const driver = document.getElementById('manualDriverType').value;
      const pmpoText = document.getElementById('manualPmpoLabel').value.trim();

      const customSpeaker = {
        id: EqCalc.toSlug(rawInput.model_name),
        model_name: rawInput.model_name.trim(),
        brand: rawInput.brand.trim(),
        category: enclosure === 'bass_reflex_plastic_large'
          ? 'party_trolley'
          : (enclosure === 'bass_reflex_plastic' ? 'tower_subwoofer' : 'compact_portable'),
        is_generic_category_profile: false,
        confidence_level: 'estimado',
        data_source: 'Ingreso manual del usuario en Open Speaker EQ PWA',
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
        connections: ['bluetooth'],
        notes: 'Perfil ingresado manualmente; los cálculos DSP ignoran cifras PMPO y protegen la excursión del parlante.'
      };

      const existingIdx = state.speakers.findIndex((s) => s.id === customSpeaker.id);
      if (existingIdx >= 0) {
        state.speakers[existingIdx] = customSpeaker;
      } else {
        state.speakers.unshift(customSpeaker);
      }

      state.activeSpeaker = customSpeaker;
      state.userBandOffsets = new Array(10).fill(0);
      dom.speakerSearchInput.value = '';
      renderSpeakerOptions();
      dom.speakerSelect.value = customSpeaker.id;
      renderSpeakerInfo();
      recalculateAndApplyDsp();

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
          setAccountStatus('No se pudo sincronizar la bocina personalizada con tu cuenta. Sigue activa localmente.');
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
    });

    dom.resetBandsBtn.addEventListener('click', () => {
      state.userBandOffsets = new Array(10).fill(0);
      state.micBandOffsets = new Array(10).fill(0);
      state.bassBoostPct = 0;
      state.vocalClarityPct = 0;
      state.safeLoudnessPct = 0;
      state.bassDb = 0;
      state.trebleDb = 0;
      state.stereoWidthPct = 100;

      dom.safeBassBoostSlider.value = '0';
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
      recalculateAndApplyDsp();
    });

    // Nuevos Efectos DSP Seguros
    dom.safeBassBoostSlider.addEventListener('input', () => {
      state.bassBoostPct = Number(dom.safeBassBoostSlider.value);
      recalculateAndApplyDsp();
    });

    dom.vocalClaritySlider.addEventListener('input', () => {
      state.vocalClarityPct = Number(dom.vocalClaritySlider.value);
      recalculateAndApplyDsp();
    });

    dom.safeLoudnessSlider.addEventListener('input', () => {
      state.safeLoudnessPct = Number(dom.safeLoudnessSlider.value);
      recalculateAndApplyDsp();
    });

    dom.stereoWidthSlider.addEventListener('input', () => {
      state.stereoWidthPct = Number(dom.stereoWidthSlider.value);
      dom.stereoWidthValue.textContent = `${state.stereoWidthPct}%`;
      recalculateAndApplyDsp();
    });

    dom.bassShelfSlider.addEventListener('input', () => {
      state.bassDb = Number(dom.bassShelfSlider.value);
      const sign = state.bassDb > 0 ? '+' : '';
      dom.bassShelfValue.textContent = `${sign}${state.bassDb.toFixed(1)} dB`;
      recalculateAndApplyDsp();
    });

    dom.trebleShelfSlider.addEventListener('input', () => {
      state.trebleDb = Number(dom.trebleShelfSlider.value);
      const sign = state.trebleDb > 0 ? '+' : '';
      dom.trebleShelfValue.textContent = `${sign}${state.trebleDb.toFixed(1)} dB`;
      recalculateAndApplyDsp();
    });

    // Perfiles personalizados
    dom.saveProfileBtn.addEventListener('click', async () => {
      const name = dom.customProfileName.value.trim();
      if (!name) {
        dom.customProfileName.focus();
        return;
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
        vocalClarityPct: state.vocalClarityPct,
        safeLoudnessPct: state.safeLoudnessPct,
        bassDb: state.bassDb,
        trebleDb: state.trebleDb,
        stereoWidthPct: state.stereoWidthPct,
        hpfEnabled: state.hpfEnabled,
        limiterEnabled: state.limiterEnabled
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

    // Reproductor local
    dom.audioFileInput.addEventListener('change', () => {
      const file = dom.audioFileInput.files && dom.audioFileInput.files[0];
      if (!file) return;
      stopAllGeneratorsUi();
      audioEngine.loadLocalFile(file, dom.localAudioElement);
      dom.trackTitle.textContent = file.name;
      dom.playPauseBtn.disabled = false;
      dom.trackSeekSlider.disabled = false;
      dom.playPauseBtn.textContent = 'Reproducir';
    });

    dom.playPauseBtn.addEventListener('click', async () => {
      audioEngine.init();
      audioEngine.attachAudioElement(dom.localAudioElement);
      stopAllGeneratorsUi();
      if (dom.localAudioElement.paused) {
        await dom.localAudioElement.play();
        dom.playPauseBtn.textContent = 'Pausar';
      } else {
        dom.localAudioElement.pause();
        dom.playPauseBtn.textContent = 'Reproducir';
      }
    });

    dom.localAudioElement.addEventListener('timeupdate', () => {
      const cur = dom.localAudioElement.currentTime || 0;
      const dur = dom.localAudioElement.duration || 0;
      dom.trackTime.textContent = `${formatTime(cur)} / ${formatTime(dur)}`;
      if (dur > 0) {
        dom.trackSeekSlider.value = String((cur / dur) * 100);
      }
    });

    dom.localAudioElement.addEventListener('ended', () => {
      dom.playPauseBtn.textContent = 'Reproducir';
    });

    dom.trackSeekSlider.addEventListener('input', () => {
      const dur = dom.localAudioElement.duration || 0;
      if (dur > 0) {
        dom.localAudioElement.currentTime = (Number(dom.trackSeekSlider.value) / 100) * dur;
      }
    });

    // Generadores
    dom.pinkNoiseBtn.addEventListener('click', () => {
      if (audioEngine.activeGenerator === 'pink') {
        audioEngine.stopPinkNoise();
        stopPinkUiOnly();
        return;
      }

      pauseLocalPlayer();
      stopSweepUiOnly();
      audioEngine.startPinkNoise(0.45);
      recalculateAndApplyDsp();
      dom.pinkNoiseBtn.classList.add('is-playing');
      dom.pinkNoiseBtn.setAttribute('aria-pressed', 'true');
      dom.pinkNoiseBtn.textContent = 'Detener Ruido Rosa';
    });

    dom.sineSweepBtn.addEventListener('click', () => {
      if (audioEngine.activeGenerator === 'sweep') {
        audioEngine.stopSineSweep();
        stopSweepUiOnly();
        return;
      }

      pauseLocalPlayer();
      stopPinkUiOnly();
      dom.sineSweepBtn.classList.add('is-playing');
      dom.sineSweepBtn.setAttribute('aria-pressed', 'true');
      dom.sineSweepBtn.textContent = 'Detener Barrido';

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
      if (typeof dom.exportJsonModal.showModal === 'function') {
        dom.exportJsonModal.showModal();
      } else {
        dom.exportJsonModal.setAttribute('open', 'open');
      }
    });

    dom.closeExportModalBtn.addEventListener('click', () => {
      if (typeof dom.exportJsonModal.close === 'function') {
        dom.exportJsonModal.close();
      } else {
        dom.exportJsonModal.removeAttribute('open');
      }
    });

    dom.copyExportJsonBtn.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(dom.exportJsonTextarea.value);
        dom.exportCopyStatus.textContent = 'JSON copiado al portapapeles.';
      } catch (_) {
        dom.exportJsonTextarea.select();
        dom.exportCopyStatus.textContent = 'Texto seleccionado: presiona Ctrl+C para copiar.';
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
      URL.revokeObjectURL(url);
    });

    dom.closeIosModalBtn.addEventListener('click', () => {
      if (typeof dom.iosInstallModal.close === 'function') {
        dom.iosInstallModal.close();
      } else {
        dom.iosInstallModal.removeAttribute('open');
      }
    });

    window.addEventListener('resize', () => {
      if (state.currentDsp && state.activeTab === 'ecualizador') {
        drawEqCurve(state.currentDsp);
      }
    });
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
      vocalClarityPct: Number(payload.vocalClarityPct) || 0,
      safeLoudnessPct: Number(payload.safeLoudnessPct) || 0,
      bassDb: payload.bassDb,
      trebleDb: payload.trebleDb,
      stereoWidthPct: payload.stereoWidthPct,
      hpfEnabled: payload.hpfEnabled,
      limiterEnabled: payload.limiterEnabled
    };
    saved.unshift(newEntry);
    localStorage.setItem(STORAGE_KEY_PROFILES, JSON.stringify(saved.slice(0, 20)));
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
          dom.speakerSelect.value = matchedSpeaker.id;
          renderSpeakerInfo();
        }
        state.presetId = prof.presetId || 'flat_target';
        state.userBandOffsets = Array.isArray(prof.userBandOffsets) ? prof.userBandOffsets.slice() : new Array(10).fill(0);
        state.micBandOffsets = Array.isArray(prof.micBandOffsets) ? prof.micBandOffsets.slice() : new Array(10).fill(0);
        state.bassBoostPct = Number(prof.bassBoostPct) || 0;
        state.vocalClarityPct = Number(prof.vocalClarityPct) || 0;
        state.safeLoudnessPct = Number(prof.safeLoudnessPct) || 0;
        state.bassDb = Number(prof.bassDb) || 0;
        state.trebleDb = Number(prof.trebleDb) || 0;
        state.stereoWidthPct = Number(prof.stereoWidthPct) || 100;
        state.hpfEnabled = prof.hpfEnabled !== false;
        state.limiterEnabled = prof.limiterEnabled !== false;

        dom.safeBassBoostSlider.value = String(state.bassBoostPct);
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
        updatePresetButtonSelection();
        recalculateAndApplyDsp();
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
        localStorage.setItem(STORAGE_KEY_PROFILES, JSON.stringify(remaining));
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
     PWA Install & Service Worker
     ------------------------------------------------------------------------ */
  function setupPwaInstallAndServiceWorker() {
    if ('serviceWorker' in navigator && (window.location.protocol === 'https:' || window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1')) {
      navigator.serviceWorker.register('./sw.js').catch(() => {});
    }

    const isStandalone = window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true;
    const isIos = /iphone|ipad|ipod/i.test(window.navigator.userAgent);

    if (!isStandalone && isIos) {
      dom.installPwaBtn.hidden = false;
      dom.installPwaBtn.textContent = 'Instalar';
    }

    window.addEventListener('beforeinstallprompt', (e) => {
      e.preventDefault();
      state.deferredInstallPrompt = e;
      if (!isStandalone) {
        dom.installPwaBtn.hidden = false;
        dom.installPwaBtn.textContent = 'Instalar';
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
        if (typeof dom.iosInstallModal.showModal === 'function') {
          dom.iosInstallModal.showModal();
        } else {
          dom.iosInstallModal.setAttribute('open', 'open');
        }
      }
    });
  }

  function updatePresetButtonSelection() {
    const buttons = dom.presetButtonsRow.querySelectorAll('button[data-preset]');
    buttons.forEach((btn) => {
      btn.classList.toggle('is-selected', btn.getAttribute('data-preset') === state.presetId);
    });
  }

  function pauseLocalPlayer() {
    if (dom.localAudioElement && !dom.localAudioElement.paused) {
      dom.localAudioElement.pause();
      dom.playPauseBtn.textContent = 'Reproducir';
    }
  }

  function stopPinkUiOnly() {
    dom.pinkNoiseBtn.classList.remove('is-playing');
    dom.pinkNoiseBtn.setAttribute('aria-pressed', 'false');
    dom.pinkNoiseBtn.textContent = 'Ruido Rosa';
  }

  function stopSweepUiOnly() {
    dom.sineSweepBtn.classList.remove('is-playing');
    dom.sineSweepBtn.setAttribute('aria-pressed', 'false');
    dom.sineSweepBtn.textContent = 'Barrido (40 Hz–16 kHz)';
    dom.sweepFreqValue.textContent = 'Detenido';
  }

  function stopAllGeneratorsUi() {
    audioEngine.stopGenerators();
    stopPinkUiOnly();
    stopSweepUiOnly();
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

  document.addEventListener('DOMContentLoaded', bootstrap);
})();
