/**
 * audioEngine.js
 * Motor de audio en tiempo real v2.0 basado en Web Audio API para Open Speaker EQ.
 *
 * Cadena exacta de procesamiento:
 *   Entrada -> Pre-Ganancia Segura -> HPF 24 dB/oct
 *   -> EQ 10 Bandas ISO + 4 Filtros Notch + Compensación Posición/Ajuste (Fit)
 *   -> Guardia Anti-Sibilancia + Safe Bass Boost + Claridad Vocal + Shelves
 *   -> Graves Psicoacústicos (AudioWorklet) -> Nivelador Seguro -> Crossfeed (<700 Hz)
 *   -> Matriz Estéreo Mid-Side + Enrutamiento L/R (Mono -3 dB / Balance / Swap / Polaridad 180°)
 *   -> Limitador Protector -> Trim Loudness-Match / Sleep Fade -> Analizador RTA/VU
 */

(function (globalScope) {
  'use strict';

  const MAX_NOTCH_SLOTS = 4;
  const RTA_BIN_COUNT = 32;
  const MONO_SUM_GAIN = 0.7071067811865476;

  class SpeakerAudioEngine {
    constructor() {
      this.ctx = null;
      this.isInitialized = false;

      // Estado actual de parámetros
      this.bypassed = false;
      this.hpfEnabled = true;
      this.limiterEnabled = true;
      this.bassDb = 0;
      this.trebleDb = 0;
      this.stereoWidthPct = 100;
      this.bassBoostPct = 0;
      this.psychoBassPct = 0;
      this.psychoBassFMinHz = 100;
      this.vocalClarityPct = 0;
      this.safeLoudnessPct = 0;
      this.wetTrimLinear = 1.0;
      this.dryTrimLinear = 1.0;
      this.currentDsp = null;

      this.routing = {
        monoMode: false,
        balanceLr: 0.0,
        swapLr: false,
        leftGain: 1.0,
        rightGain: 1.0,
        polarityLeft: 1.0,
        polarityRight: 1.0
      };

      // Nodos Web Audio
      this.inputBus = null;
      this.dryGain = null;
      this.wetGain = null;
      this.masterSleepGain = null;
      this.preGainNode = null;
      this.hpf1 = null;
      this.hpf2 = null;
      this.eqFilters = [];
      this.notchFilters = [];
      this.placementFilter = null;
      this.fitLowFilter = null;
      this.fitMidHighFilter = null;
      this.sibilanceFilter = null;
      this.safeBassFilter = null;
      this.vocalCutFilter = null;
      this.vocalBoostFilter = null;
      this.bassShelf = null;
      this.trebleShelf = null;

      // Graves psicoacústicos (AudioWorklet con fallback transparente en file://)
      this.psychoStageIn = null;
      this.psychoStageOut = null;
      this.psychoBypassGain = null;
      this.psychoWorkletNode = null;
      this.psychoWorkletStatus = 'idle'; // 'idle' | 'loading' | 'active' | 'fallback-file' | 'unsupported'
      this.workletStatusListeners = [];

      // Nivelador Seguro (Safe Loudness)
      this.loudnessCompressor = null;
      this.loudnessMakeupGain = null;

      // Crossfeed natural para audífonos (< 700 Hz)
      this.cfSplitter = null;
      this.cfMerger = null;
      this.cfDirectL = null;
      this.cfDirectR = null;
      this.cfLowL = null;
      this.cfLowR = null;
      this.cfCrossLtoR = null;
      this.cfCrossRtoL = null;

      // Matriz Mid-Side con compensación de energía
      this.msSplitter = null;
      this.msMerger = null;
      this.midSumGain = null;
      this.sideGain = null;
      this.sideInvertGain = null;
      this.stereoCompGain = null;

      // Matriz de Enrutamiento L/R (Mono -3 dB / Swap / Balance / Polaridad)
      this.routeSplitter = null;
      this.routeMerger = null;
      this.routeLtoL = null;
      this.routeRtoL = null;
      this.routeLtoR = null;
      this.routeRtoR = null;
      this.routeLeftOut = null;
      this.routeRightOut = null;

      // Limitador y analizador maestro (VU + RTA preasignados sin GC)
      this.limiter = null;
      this.outputAnalyser = null;
      this.meterTimeBuffer = null;
      this.rtaFreqBuffer = null;
      this.rtaSmoothed = new Float32Array(RTA_BIN_COUNT);
      this.rtaPeaks = new Float32Array(RTA_BIN_COUNT);
      this.rtaBinRanges = null;

      // Fuentes de audio
      this.audioElement = null;
      this.mediaElementSource = null;
      this.currentObjectUrl = null;
      this.pinkNoiseSource = null;
      this.pinkNoiseGain = null;
      this.sweepOsc = null;
      this.sweepGain = null;
      this.sweepRafId = null;
      this.sweepStartTime = 0;
      this.sweepDurationSec = 12;
      this.resonanceOsc = null;
      this.resonanceGain = null;
      this.resonanceFreqHz = 250;

      this.activeGenerator = 'none'; // 'none' | 'pink' | 'sweep' | 'tone'
    }

    init() {
      if (this.isInitialized && this.ctx) {
        if (this.ctx.state === 'suspended') {
          this.ctx.resume();
        }
        return this.ctx;
      }

      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      this.ctx = new AudioCtx();

      // Bus de entrada común
      this.inputBus = this.ctx.createGain();
      this.inputBus.gain.value = 1.0;

      // Rutas paralelas A/B/C (Dry vs Wet con compensación loudness-match)
      this.dryGain = this.ctx.createGain();
      this.wetGain = this.ctx.createGain();
      this.dryGain.gain.value = this.bypassed ? this.dryTrimLinear : 0.0;
      this.wetGain.gain.value = this.bypassed ? 0.0 : this.wetTrimLinear;

      // Ganancia maestra (usada por Sleep Timer fade-out)
      this.masterSleepGain = this.ctx.createGain();
      this.masterSleepGain.gain.value = 1.0;

      // 1. Pre-Ganancia segura
      this.preGainNode = this.ctx.createGain();
      this.preGainNode.gain.value = 1.0;

      // 2. HPF 24 dB/octava = 2 filtros Butterworth (Q = 0.707) en cascada
      this.hpf1 = this.ctx.createBiquadFilter();
      this.hpf1.type = 'highpass';
      this.hpf1.frequency.value = 100;
      this.hpf1.Q.value = 0.707;

      this.hpf2 = this.ctx.createBiquadFilter();
      this.hpf2.type = 'highpass';
      this.hpf2.frequency.value = 100;
      this.hpf2.Q.value = 0.707;

      // 3. EQ paramétrico de 10 bandas ISO (Q = 1.414)
      const bands = globalScope.OpenSpeakerEqCalculator
        ? globalScope.OpenSpeakerEqCalculator.ISO_BANDS_HZ
        : [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];

      this.eqFilters = bands.map((freq) => {
        const filter = this.ctx.createBiquadFilter();
        filter.type = 'peaking';
        filter.frequency.value = freq;
        filter.Q.value = 1.414;
        filter.gain.value = 0;
        return filter;
      });

      // 3b. 4 slots fijos de Filtros Notch de resonancias
      this.notchFilters = [];
      for (let i = 0; i < MAX_NOTCH_SLOTS; i += 1) {
        const nf = this.ctx.createBiquadFilter();
        nf.type = 'peaking';
        nf.frequency.value = 250 + i * 500;
        nf.Q.value = 6.0;
        nf.gain.value = 0;
        this.notchFilters.push(nf);
      }

      // 3c. Compensación de posición acústica (Boundary Gain) y Ajuste/Sello (Audífonos)
      this.placementFilter = this.ctx.createBiquadFilter();
      this.placementFilter.type = 'lowshelf';
      this.placementFilter.frequency.value = 180;
      this.placementFilter.Q.value = 0.707;
      this.placementFilter.gain.value = 0;

      this.fitLowFilter = this.ctx.createBiquadFilter();
      this.fitLowFilter.type = 'lowshelf';
      this.fitLowFilter.frequency.value = 110;
      this.fitLowFilter.Q.value = 0.707;
      this.fitLowFilter.gain.value = 0;

      this.fitMidHighFilter = this.ctx.createBiquadFilter();
      this.fitMidHighFilter.type = 'peaking';
      this.fitMidHighFilter.frequency.value = 6000;
      this.fitMidHighFilter.Q.value = 1.2;
      this.fitMidHighFilter.gain.value = 0;

      // 3d. Guardia Anti-Sibilancia (4.5 - 10 kHz, Q=2.6)
      this.sibilanceFilter = this.ctx.createBiquadFilter();
      this.sibilanceFilter.type = 'peaking';
      this.sibilanceFilter.frequency.value = 6800;
      this.sibilanceFilter.Q.value = 2.6;
      this.sibilanceFilter.gain.value = 0;

      // 4. Efectos DSP seguros (Safe Bass Boost + Claridad Vocal + Shelves finos)
      this.safeBassFilter = this.ctx.createBiquadFilter();
      this.safeBassFilter.type = 'peaking';
      this.safeBassFilter.frequency.value = 135;
      this.safeBassFilter.Q.value = 1.05;
      this.safeBassFilter.gain.value = 0;

      this.vocalCutFilter = this.ctx.createBiquadFilter();
      this.vocalCutFilter.type = 'peaking';
      this.vocalCutFilter.frequency.value = 250;
      this.vocalCutFilter.Q.value = 1.4;
      this.vocalCutFilter.gain.value = 0;

      this.vocalBoostFilter = this.ctx.createBiquadFilter();
      this.vocalBoostFilter.type = 'peaking';
      this.vocalBoostFilter.frequency.value = 1750;
      this.vocalBoostFilter.Q.value = 0.85;
      this.vocalBoostFilter.gain.value = 0;

      this.bassShelf = this.ctx.createBiquadFilter();
      this.bassShelf.type = 'lowshelf';
      this.bassShelf.frequency.value = 140;
      this.bassShelf.gain.value = this.bassDb;

      this.trebleShelf = this.ctx.createBiquadFilter();
      this.trebleShelf.type = 'highshelf';
      this.trebleShelf.frequency.value = 6000;
      this.trebleShelf.gain.value = this.trebleDb;

      // 4b. Etapa de Graves Psicoacústicos
      this.psychoStageIn = this.ctx.createGain();
      this.psychoStageIn.gain.value = 1.0;
      this.psychoStageOut = this.ctx.createGain();
      this.psychoStageOut.gain.value = 1.0;
      this.psychoBypassGain = this.ctx.createGain();
      this.psychoBypassGain.gain.value = 1.0;

      // 5. Volumen Inteligente / Nivelador
      this.loudnessCompressor = this.ctx.createDynamicsCompressor();
      this.loudnessCompressor.threshold.value = -22;
      this.loudnessCompressor.knee.value = 18;
      this.loudnessCompressor.ratio.value = 1.0;
      this.loudnessCompressor.attack.value = 0.015;
      this.loudnessCompressor.release.value = 0.22;

      this.loudnessMakeupGain = this.ctx.createGain();
      this.loudnessMakeupGain.gain.value = 1.0;

      // 5b. Etapa Crossfeed natural (< 700 Hz) para audífonos
      this.cfSplitter = this.ctx.createChannelSplitter(2);
      this.cfMerger = this.ctx.createChannelMerger(2);
      this.cfDirectL = this.ctx.createGain();
      this.cfDirectR = this.ctx.createGain();
      this.cfDirectL.gain.value = 1.0;
      this.cfDirectR.gain.value = 1.0;
      this.cfLowL = this.ctx.createBiquadFilter();
      this.cfLowL.type = 'lowpass';
      this.cfLowL.frequency.value = 700;
      this.cfLowL.Q.value = 0.707;
      this.cfLowR = this.ctx.createBiquadFilter();
      this.cfLowR.type = 'lowpass';
      this.cfLowR.frequency.value = 700;
      this.cfLowR.Q.value = 0.707;
      this.cfCrossLtoR = this.ctx.createGain();
      this.cfCrossRtoL = this.ctx.createGain();
      this.cfCrossLtoR.gain.value = 0.0;
      this.cfCrossRtoL.gain.value = 0.0;

      // 6. Matriz Estéreo Mid-Side con compensación de volumen
      this.msSplitter = this.ctx.createChannelSplitter(2);
      this.msMerger = this.ctx.createChannelMerger(2);

      const lToMid = this.ctx.createGain();
      const rToMid = this.ctx.createGain();
      lToMid.gain.value = 0.5;
      rToMid.gain.value = 0.5;
      this.midSumGain = this.ctx.createGain();
      this.midSumGain.gain.value = 1.0;

      const lToSide = this.ctx.createGain();
      const rToSideInvert = this.ctx.createGain();
      lToSide.gain.value = 0.5;
      rToSideInvert.gain.value = -0.5;

      this.sideGain = this.ctx.createGain();
      this.sideGain.gain.value = this.stereoWidthPct / 100;

      this.sideInvertGain = this.ctx.createGain();
      this.sideInvertGain.gain.value = -1.0;

      this.stereoCompGain = this.ctx.createGain();
      this.stereoCompGain.gain.value = computeStereoCompensationGain(this.stereoWidthPct);

      // 6b. Matriz de Enrutamiento L/R (Mono -3 dB / Balance / Swap L-R / Polaridad 180°)
      this.routeSplitter = this.ctx.createChannelSplitter(2);
      this.routeMerger = this.ctx.createChannelMerger(2);
      this.routeLtoL = this.ctx.createGain();
      this.routeRtoL = this.ctx.createGain();
      this.routeLtoR = this.ctx.createGain();
      this.routeRtoR = this.ctx.createGain();
      this.routeLeftOut = this.ctx.createGain();
      this.routeRightOut = this.ctx.createGain();

      this.routeLtoL.gain.value = 1.0;
      this.routeRtoL.gain.value = 0.0;
      this.routeLtoR.gain.value = 0.0;
      this.routeRtoR.gain.value = 1.0;
      this.routeLeftOut.gain.value = 1.0;
      this.routeRightOut.gain.value = 1.0;

      // 7. Limitador protector final
      this.limiter = this.ctx.createDynamicsCompressor();
      this.limiter.threshold.value = -3.0;
      this.limiter.knee.value = 0;
      this.limiter.ratio.value = 20;
      this.limiter.attack.value = 0.003;
      this.limiter.release.value = 0.15;

      // Analizador de salida (VU + RTA preasignados)
      this.outputAnalyser = this.ctx.createAnalyser();
      this.outputAnalyser.fftSize = 2048;
      this.outputAnalyser.smoothingTimeConstant = 0.72;
      this.meterTimeBuffer = new Float32Array(this.outputAnalyser.fftSize);
      this.rtaFreqBuffer = new Float32Array(this.outputAnalyser.frequencyBinCount);
      this.buildRtaBinMap();

      // Ruta directa (Bypass A/B)
      this.inputBus.connect(this.dryGain);
      this.dryGain.connect(this.masterSleepGain);

      // Ruta procesada (Wet)
      this.inputBus.connect(this.preGainNode);
      this.preGainNode.connect(this.hpf1);
      this.hpf1.connect(this.hpf2);

      let prevNode = this.hpf2;
      for (const bandFilter of this.eqFilters) {
        prevNode.connect(bandFilter);
        prevNode = bandFilter;
      }
      for (const nf of this.notchFilters) {
        prevNode.connect(nf);
        prevNode = nf;
      }
      prevNode.connect(this.placementFilter);
      this.placementFilter.connect(this.fitLowFilter);
      this.fitLowFilter.connect(this.fitMidHighFilter);
      this.fitMidHighFilter.connect(this.sibilanceFilter);
      this.sibilanceFilter.connect(this.safeBassFilter);
      this.safeBassFilter.connect(this.vocalCutFilter);
      this.vocalCutFilter.connect(this.vocalBoostFilter);
      this.vocalBoostFilter.connect(this.bassShelf);
      this.bassShelf.connect(this.trebleShelf);

      // Graves Psicoacústicos -> Nivelador -> Crossfeed -> Mid-Side -> Enrutamiento L/R -> Limitador
      this.trebleShelf.connect(this.psychoStageIn);
      this.psychoStageIn.connect(this.psychoBypassGain);
      this.psychoBypassGain.connect(this.psychoStageOut);
      this.psychoStageOut.connect(this.loudnessCompressor);
      this.loudnessCompressor.connect(this.loudnessMakeupGain);
      this.loudnessMakeupGain.connect(this.cfSplitter);

      this.cfSplitter.connect(this.cfDirectL, 0);
      this.cfDirectL.connect(this.cfMerger, 0, 0);
      this.cfSplitter.connect(this.cfDirectR, 1);
      this.cfDirectR.connect(this.cfMerger, 0, 1);
      this.cfSplitter.connect(this.cfLowL, 0);
      this.cfLowL.connect(this.cfCrossLtoR);
      this.cfCrossLtoR.connect(this.cfMerger, 0, 1);
      this.cfSplitter.connect(this.cfLowR, 1);
      this.cfLowR.connect(this.cfCrossRtoL);
      this.cfCrossRtoL.connect(this.cfMerger, 0, 0);

      this.cfMerger.connect(this.msSplitter);

      this.msSplitter.connect(lToMid, 0);
      this.msSplitter.connect(rToMid, 1);
      lToMid.connect(this.midSumGain);
      rToMid.connect(this.midSumGain);
      this.midSumGain.connect(this.msMerger, 0, 0);
      this.midSumGain.connect(this.msMerger, 0, 1);

      this.msSplitter.connect(lToSide, 0);
      this.msSplitter.connect(rToSideInvert, 1);
      lToSide.connect(this.sideGain);
      rToSideInvert.connect(this.sideGain);
      this.sideGain.connect(this.msMerger, 0, 0);
      this.sideGain.connect(this.sideInvertGain);
      this.sideInvertGain.connect(this.msMerger, 0, 1);

      this.msMerger.connect(this.stereoCompGain);
      this.stereoCompGain.connect(this.routeSplitter);

      this.routeSplitter.connect(this.routeLtoL, 0);
      this.routeSplitter.connect(this.routeLtoR, 0);
      this.routeSplitter.connect(this.routeRtoL, 1);
      this.routeSplitter.connect(this.routeRtoR, 1);

      this.routeLtoL.connect(this.routeLeftOut);
      this.routeRtoL.connect(this.routeLeftOut);
      this.routeLtoR.connect(this.routeRightOut);
      this.routeRtoR.connect(this.routeRightOut);

      this.routeLeftOut.connect(this.routeMerger, 0, 0);
      this.routeRightOut.connect(this.routeMerger, 0, 1);

      this.routeMerger.connect(this.limiter);
      this.limiter.connect(this.wetGain);
      this.wetGain.connect(this.masterSleepGain);
      this.masterSleepGain.connect(this.outputAnalyser);
      this.outputAnalyser.connect(this.ctx.destination);

      this.isInitialized = true;
      this.initPsychoBassWorklet();

      if (this.currentDsp) {
        this.applyDspProfile(this.currentDsp);
      }

      return this.ctx;
    }

    buildRtaBinMap() {
      if (!this.ctx || !this.outputAnalyser) return;
      const fs = this.ctx.sampleRate || 48000;
      const fftSize = this.outputAnalyser.fftSize;
      const binCount = this.outputAnalyser.frequencyBinCount;
      const hzPerBin = fs / fftSize;
      const minHz = 24;
      const maxHz = Math.min(19000, fs * 0.48);

      const ranges = [];
      for (let i = 0; i < RTA_BIN_COUNT; i += 1) {
        const fLo = minHz * Math.pow(maxHz / minHz, i / RTA_BIN_COUNT);
        const fHi = minHz * Math.pow(maxHz / minHz, (i + 1) / RTA_BIN_COUNT);
        const bLo = Math.max(1, Math.min(binCount - 1, Math.floor(fLo / hzPerBin)));
        const bHi = Math.max(bLo + 1, Math.min(binCount, Math.ceil(fHi / hzPerBin)));
        ranges.push([bLo, bHi]);
      }
      this.rtaBinRanges = ranges;
    }

    onWorkletStatusChange(listener) {
      if (typeof listener === 'function') {
        this.workletStatusListeners.push(listener);
      }
    }

    notifyWorkletStatus(status) {
      this.psychoWorkletStatus = status;
      for (const fn of this.workletStatusListeners) {
        try {
          fn(status);
        } catch (_) {
          // Ignorar errores en listeners de UI
        }
      }
    }

    async initPsychoBassWorklet() {
      if (!this.ctx) return;

      if (typeof window !== 'undefined' && window.location && window.location.protocol === 'file:') {
        this.notifyWorkletStatus('fallback-file');
        return;
      }

      if (!this.ctx.audioWorklet || typeof AudioWorkletNode === 'undefined') {
        this.notifyWorkletStatus('unsupported');
        return;
      }

      this.notifyWorkletStatus('loading');
      try {
        const moduleUrl = resolveWorkletModuleUrl();
        await this.ctx.audioWorklet.addModule(moduleUrl);

        if (!this.ctx || !this.psychoStageIn || !this.psychoStageOut) {
          return;
        }

        const node = new AudioWorkletNode(this.ctx, 'psycho-bass-processor', {
          numberOfInputs: 1,
          numberOfOutputs: 1,
          outputChannelCount: [2]
        });

        this.psychoStageIn.connect(node);
        node.connect(this.psychoStageOut);

        const now = this.ctx.currentTime;
        this.psychoBypassGain.gain.setTargetAtTime(0.0, now, 0.015);
        this.psychoWorkletNode = node;
        this.updatePsychoWorkletParams();
        this.notifyWorkletStatus('active');
      } catch (_) {
        if (this.psychoBypassGain && this.ctx) {
          this.psychoBypassGain.gain.setTargetAtTime(1.0, this.ctx.currentTime, 0.01);
        }
        this.notifyWorkletStatus('unsupported');
      }
    }

    updatePsychoWorkletParams() {
      if (!this.psychoWorkletNode || !this.ctx) return;
      const now = this.ctx.currentTime;
      const intensityParam = this.psychoWorkletNode.parameters.get('intensity');
      const fMinParam = this.psychoWorkletNode.parameters.get('fMin');

      if (intensityParam) {
        intensityParam.setTargetAtTime(Math.max(0, Math.min(1, this.psychoBassPct / 100)), now, 0.02);
      }
      if (fMinParam) {
        fMinParam.setTargetAtTime(Math.max(30, Math.min(300, this.psychoBassFMinHz || 100)), now, 0.02);
      }
    }

    async ensureRunning() {
      const ctx = this.init();
      if (ctx && ctx.state === 'suspended') {
        try {
          await ctx.resume();
        } catch (_) {
          // Algunos navegadores restringen resume sin gesto previo
        }
      }
      return ctx;
    }

    attachAudioElement(audioEl) {
      this.audioElement = audioEl;
      if (!this.isInitialized) {
        this.init();
      }
      if (!this.mediaElementSource && this.audioElement) {
        this.mediaElementSource = this.ctx.createMediaElementSource(this.audioElement);
        this.mediaElementSource.connect(this.inputBus);
      }
    }

    loadLocalFile(file, audioEl) {
      this.init();
      if (!this.mediaElementSource) {
        this.attachAudioElement(audioEl);
      }
      if (this.currentObjectUrl) {
        URL.revokeObjectURL(this.currentObjectUrl);
      }
      this.currentObjectUrl = URL.createObjectURL(file);
      audioEl.src = this.currentObjectUrl;
      audioEl.load();
      return this.currentObjectUrl;
    }

    loadTrackObjectUrl(objectUrl, audioEl) {
      this.init();
      if (!this.mediaElementSource) {
        this.attachAudioElement(audioEl);
      }
      audioEl.src = objectUrl;
      audioEl.load();
      return objectUrl;
    }

    applyDspProfile(dsp) {
      this.currentDsp = dsp;
      if (!this.isInitialized || !this.ctx) {
        return;
      }

      const now = this.ctx.currentTime;
      const tau = 0.02;

      // Pre-ganancia lineal
      this.preGainNode.gain.setTargetAtTime(dsp.preGainLinear, now, tau);

      // HPF 24 dB/octava
      const hpfFreq = this.hpfEnabled ? dsp.hpfHz : 5;
      this.hpf1.frequency.setTargetAtTime(hpfFreq, now, tau);
      this.hpf2.frequency.setTargetAtTime(hpfFreq, now, tau);

      // 10 bandas ISO
      for (let i = 0; i < this.eqFilters.length; i += 1) {
        const gainDb = dsp.finalGains[i] || 0;
        this.eqFilters[i].gain.setTargetAtTime(gainDb, now, tau);
      }

      // 4 slots de Filtros Notch
      const notches = Array.isArray(dsp.notchFilters) ? dsp.notchFilters : [];
      for (let i = 0; i < this.notchFilters.length; i += 1) {
        const nfNode = this.notchFilters[i];
        if (i < notches.length) {
          nfNode.frequency.setTargetAtTime(notches[i].fc, now, tau);
          nfNode.Q.setTargetAtTime(notches[i].q, now, tau);
          nfNode.gain.setTargetAtTime(notches[i].gainDb, now, tau);
        } else {
          nfNode.gain.setTargetAtTime(0, now, tau);
        }
      }

      // Compensación de posición acústica (Boundary Gain)
      const placement = dsp.placement || { kind: 'none', freqHz: 180, gainDb: 0 };
      if (placement.kind === 'low_shelf' && Math.abs(placement.gainDb) >= 0.01) {
        this.placementFilter.type = 'lowshelf';
        this.placementFilter.frequency.setTargetAtTime(placement.freqHz || 180, now, tau);
        this.placementFilter.Q.setTargetAtTime(0.707, now, tau);
        this.placementFilter.gain.setTargetAtTime(placement.gainDb, now, tau);
      } else if (placement.kind === 'safe_boost' && Math.abs(placement.gainDb) >= 0.01) {
        const safeOutFc = Math.max(Number(placement.freqHz) || 180, 85, this.hpfEnabled ? dsp.hpfHz : 0);
        this.placementFilter.type = 'peaking';
        this.placementFilter.frequency.setTargetAtTime(safeOutFc, now, tau);
        this.placementFilter.Q.setTargetAtTime(1.05, now, tau);
        this.placementFilter.gain.setTargetAtTime(placement.gainDb, now, tau);
      } else {
        this.placementFilter.gain.setTargetAtTime(0, now, tau);
      }

      // Ajuste / Sello (audífonos) y Guardia Anti-Sibilancia
      const isHeadphone = dsp.deviceClass === 'headphone';
      const fit = dsp.fit || { freqHz: 110, gainDb: 0, secondaryFreqHz: 6000, secondaryGainDb: 0 };
      this.fitLowFilter.frequency.setTargetAtTime(Number(fit.freqHz) || 110, now, tau);
      this.fitLowFilter.gain.setTargetAtTime(isHeadphone ? (Number(fit.gainDb) || 0) : 0, now, tau);
      this.fitMidHighFilter.frequency.setTargetAtTime(Number(fit.secondaryFreqHz) || 6000, now, tau);
      this.fitMidHighFilter.gain.setTargetAtTime(isHeadphone ? (Number(fit.secondaryGainDb) || 0) : 0, now, tau);

      const sib = dsp.sibilanceGuard || { enabled: false, freqHz: 6800, gainDb: 0, q: 2.6 };
      this.sibilanceFilter.frequency.setTargetAtTime(Number(sib.freqHz) || 6800, now, tau);
      this.sibilanceFilter.Q.setTargetAtTime(Number(sib.q) || 2.6, now, tau);
      this.sibilanceFilter.gain.setTargetAtTime(sib.enabled ? (Number(sib.gainDb) || 0) : 0, now, tau);

      // Efectos seguros calculados
      const fx = dsp.effects || {
        safeBassHz: 135,
        safeBassGainDb: 0,
        vocalClarityBoostDb: 0,
        vocalClarityCutDb: 0,
        safeLoudnessPct: 0,
        safeLoudnessGainDb: 0
      };

      const minSafeBassFloor = isHeadphone ? 45 : 85;
      const effectiveSafeBassFc = Math.max(Number(fx.safeBassHz) || 135, minSafeBassFloor, this.hpfEnabled ? dsp.hpfHz : 0);
      this.safeBassFilter.frequency.setTargetAtTime(effectiveSafeBassFc, now, tau);
      this.safeBassFilter.gain.setTargetAtTime(fx.safeBassGainDb || 0, now, tau);

      this.vocalCutFilter.gain.setTargetAtTime(fx.vocalClarityCutDb || 0, now, tau);
      this.vocalBoostFilter.gain.setTargetAtTime(fx.vocalClarityBoostDb || 0, now, tau);

      // Nivelador Seguro / Modo Noche
      const comp = dsp.compressor || null;
      const loudFrac = Math.max(0, Math.min(1, (fx.safeLoudnessPct || 0) / 100));
      const loudRatio = comp ? Number(comp.ratio || 1.0) : (1.0 + loudFrac * 1.8);
      const compThreshold = comp ? Number(comp.thresholdDb ?? -22) : -22;
      const makeupLinear = Math.pow(10, (fx.safeLoudnessGainDb || 0) / 20);
      this.loudnessCompressor.threshold.setTargetAtTime(compThreshold, now, tau);
      this.loudnessCompressor.ratio.setTargetAtTime(loudRatio, now, tau);
      this.loudnessMakeupGain.gain.setTargetAtTime(makeupLinear, now, tau);

      // Enrutamiento L/R (Mono -3 dB / Balance / Swap / Polaridad) y Crossfeed (< 700 Hz)
      if (dsp.routing) {
        this.routing = { ...dsp.routing };
      }
      this.applyCrossfeedNodes(dsp.crossfeed, now, tau);
      this.applyRoutingNodes(now, tau);

      // Limitador final
      const limThreshold = this.limiterEnabled ? dsp.limiter.thresholdDb : 0;
      const limRatio = this.limiterEnabled ? dsp.limiter.ratio : 1;
      this.limiter.threshold.setTargetAtTime(limThreshold, now, tau);
      this.limiter.ratio.setTargetAtTime(limRatio, now, tau);
      this.limiter.attack.setTargetAtTime(dsp.limiter.attackSec, now, tau);
      this.limiter.release.setTargetAtTime(dsp.limiter.releaseSec, now, tau);
      this.limiter.knee.setTargetAtTime(dsp.limiter.kneeDb, now, tau);

      // Graves Psicoacústicos (AudioWorklet)
      if (dsp.psychoBass) {
        this.psychoBassPct = Number(dsp.psychoBass.pct) || 0;
        this.psychoBassFMinHz = Number(dsp.psychoBass.fMinHz) || 100;
        this.updatePsychoWorkletParams();
      }
    }

    applyCrossfeedNodes(crossfeed, now, tau) {
      if (!this.ctx || !this.cfDirectL) return;
      const cf = crossfeed || { enabled: false, cutoffHz: 700, directGain: 1.0, crossGain: 0.0 };
      const active = Boolean(cf.enabled) && !this.routing.monoMode;
      const cutoff = Math.max(250, Math.min(1200, Number(cf.cutoffHz) || 700));
      const direct = active ? Math.max(0.5, Math.min(1.0, Number(cf.directGain) ?? 1.0)) : 1.0;
      const cross = active ? Math.max(0.0, Math.min(0.45, Number(cf.crossGain) ?? 0.0)) : 0.0;

      this.cfLowL.frequency.setTargetAtTime(cutoff, now, tau);
      this.cfLowR.frequency.setTargetAtTime(cutoff, now, tau);
      this.cfDirectL.gain.setTargetAtTime(direct, now, tau);
      this.cfDirectR.gain.setTargetAtTime(direct, now, tau);
      this.cfCrossLtoR.gain.setTargetAtTime(cross, now, tau);
      this.cfCrossRtoL.gain.setTargetAtTime(cross, now, tau);
    }

    applyRoutingNodes(now, tau) {
      if (!this.ctx || !this.routeLtoL) return;
      const r = this.routing;
      if (r.monoMode) {
        this.routeLtoL.gain.setTargetAtTime(MONO_SUM_GAIN, now, tau);
        this.routeRtoL.gain.setTargetAtTime(MONO_SUM_GAIN, now, tau);
        this.routeLtoR.gain.setTargetAtTime(MONO_SUM_GAIN, now, tau);
        this.routeRtoR.gain.setTargetAtTime(MONO_SUM_GAIN, now, tau);
        this.sideGain.gain.setTargetAtTime(0.0, now, tau);
        this.stereoCompGain.gain.setTargetAtTime(1.0, now, tau);
      } else if (r.swapLr) {
        this.routeLtoL.gain.setTargetAtTime(0.0, now, tau);
        this.routeRtoL.gain.setTargetAtTime(1.0, now, tau);
        this.routeLtoR.gain.setTargetAtTime(1.0, now, tau);
        this.routeRtoR.gain.setTargetAtTime(0.0, now, tau);
        this.sideGain.gain.setTargetAtTime(this.stereoWidthPct / 100, now, tau);
        this.stereoCompGain.gain.setTargetAtTime(computeStereoCompensationGain(this.stereoWidthPct), now, tau);
      } else {
        this.routeLtoL.gain.setTargetAtTime(1.0, now, tau);
        this.routeRtoL.gain.setTargetAtTime(0.0, now, tau);
        this.routeLtoR.gain.setTargetAtTime(0.0, now, tau);
        this.routeRtoR.gain.setTargetAtTime(1.0, now, tau);
        this.sideGain.gain.setTargetAtTime(this.stereoWidthPct / 100, now, tau);
        this.stereoCompGain.gain.setTargetAtTime(computeStereoCompensationGain(this.stereoWidthPct), now, tau);
      }

      const outL = (r.leftGain ?? 1.0) * (r.polarityLeft ?? 1.0);
      const outR = (r.rightGain ?? 1.0) * (r.polarityRight ?? 1.0);
      this.routeLeftOut.gain.setTargetAtTime(outL, now, tau);
      this.routeRightOut.gain.setTargetAtTime(outR, now, tau);
    }

    setBypass(bypassed) {
      this.bypassed = Boolean(bypassed);
      this.updateBypassGains();
    }

    setLoudnessTrim(wetLinear, dryLinear) {
      this.wetTrimLinear = Math.max(0.05, Math.min(1.0, Number(wetLinear) || 1.0));
      this.dryTrimLinear = Math.max(0.05, Math.min(1.0, Number(dryLinear) || 1.0));
      this.updateBypassGains();
    }

    updateBypassGains() {
      if (!this.isInitialized || !this.ctx) {
        return;
      }
      const now = this.ctx.currentTime;
      this.dryGain.gain.setTargetAtTime(this.bypassed ? this.dryTrimLinear : 0.0, now, 0.015);
      this.wetGain.gain.setTargetAtTime(this.bypassed ? 0.0 : this.wetTrimLinear, now, 0.015);
    }

    setMasterSleepGain(gainLinear, rampSec) {
      if (!this.isInitialized || !this.ctx || !this.masterSleepGain) return;
      const now = this.ctx.currentTime;
      const target = Math.max(0.0001, Math.min(1.0, Number(gainLinear) ?? 1.0));
      this.masterSleepGain.gain.cancelScheduledValues(now);
      this.masterSleepGain.gain.setValueAtTime(this.masterSleepGain.gain.value, now);
      this.masterSleepGain.gain.linearRampToValueAtTime(target, now + Math.max(0.02, rampSec || 0.05));
    }

    restoreMasterSleepGain() {
      if (!this.isInitialized || !this.ctx || !this.masterSleepGain) return;
      const now = this.ctx.currentTime;
      this.masterSleepGain.gain.cancelScheduledValues(now);
      this.masterSleepGain.gain.setTargetAtTime(1.0, now, 0.03);
    }

    setHpfEnabled(enabled) {
      this.hpfEnabled = Boolean(enabled);
      if (this.currentDsp) {
        this.applyDspProfile(this.currentDsp);
      }
    }

    setLimiterEnabled(enabled) {
      this.limiterEnabled = Boolean(enabled);
      if (this.currentDsp) {
        this.applyDspProfile(this.currentDsp);
      }
    }

    setToneShelves(bassDb, trebleDb) {
      this.bassDb = Number(bassDb) || 0;
      this.trebleDb = Number(trebleDb) || 0;
      if (!this.isInitialized || !this.ctx) {
        return;
      }
      const now = this.ctx.currentTime;
      this.bassShelf.gain.setTargetAtTime(this.bassDb, now, 0.02);
      this.trebleShelf.gain.setTargetAtTime(this.trebleDb, now, 0.02);
    }

    setStereoWidth(widthPct) {
      this.stereoWidthPct = Math.max(50, Math.min(150, Number(widthPct) || 100));
      if (!this.isInitialized || !this.ctx) {
        return;
      }
      this.applyRoutingNodes(this.ctx.currentTime, 0.02);
    }

    setPsychoBass(pct, fMinHz) {
      this.psychoBassPct = Math.max(0, Math.min(100, Number(pct) || 0));
      if (Number.isFinite(Number(fMinHz))) {
        this.psychoBassFMinHz = Math.max(30, Math.min(300, Number(fMinHz)));
      }
      this.updatePsychoWorkletParams();
    }

    getContextPerformanceStats() {
      const workletStatus = (typeof window !== 'undefined' && window.location && window.location.protocol === 'file:')
        ? 'fallback-file'
        : this.psychoWorkletStatus;

      if (!this.ctx) {
        return {
          initialized: false,
          state: 'uninitialized',
          sampleRate: 0,
          baseLatencyMs: null,
          outputLatencyMs: null,
          psychoWorkletStatus: workletStatus
        };
      }

      return {
        initialized: true,
        state: this.ctx.state || 'running',
        sampleRate: this.ctx.sampleRate || 0,
        baseLatencyMs: Number.isFinite(this.ctx.baseLatency) ? this.ctx.baseLatency * 1000 : null,
        outputLatencyMs: Number.isFinite(this.ctx.outputLatency) ? this.ctx.outputLatency * 1000 : null,
        psychoWorkletStatus: workletStatus
      };
    }

    /**
     * Lee el nivel RMS de salida en dBFS (0..1 normalizado) y la reducción activa del limitador.
     */
    getOutputMeterStats() {
      if (!this.isInitialized || !this.outputAnalyser || !this.meterTimeBuffer) {
        return {
          rmsDb: -60,
          levelNorm: 0,
          limiterReductionDb: 0,
          limiterEngaged: false
        };
      }

      this.outputAnalyser.getFloatTimeDomainData(this.meterTimeBuffer);
      let sumSq = 0;
      for (let i = 0; i < this.meterTimeBuffer.length; i += 1) {
        const s = this.meterTimeBuffer[i];
        sumSq += s * s;
      }
      const rms = Math.sqrt(sumSq / this.meterTimeBuffer.length);
      const rmsDb = rms > 1e-5 ? 20 * Math.log10(rms) : -60;
      const levelNorm = Math.max(0, Math.min(1, (rmsDb + 54) / 54));
      const reductionDb = (!this.bypassed && this.limiterEnabled && this.limiter)
        ? (Number(this.limiter.reduction) || 0)
        : 0;

      return {
        rmsDb,
        levelNorm,
        limiterReductionDb: reductionDb,
        limiterEngaged: reductionDb < -0.35
      };
    }

    /**
     * Espectro FFT RTA en 32 bandas logarítmicas (0..1) con retención de picos sin asignaciones.
     * Solo lee el AnalyserNode cuando RTA está habilitado en la UI (0 % CPU en reposo).
     */
    getRtaSpectrumStats() {
      if (!this.isInitialized || !this.outputAnalyser || !this.rtaFreqBuffer || !this.rtaBinRanges) {
        return { levels: this.rtaSmoothed, peaks: this.rtaPeaks };
      }

      this.outputAnalyser.getFloatFrequencyData(this.rtaFreqBuffer);
      for (let i = 0; i < RTA_BIN_COUNT; i += 1) {
        const [bLo, bHi] = this.rtaBinRanges[i];
        let peakDb = -90;
        for (let b = bLo; b < bHi; b += 1) {
          const v = this.rtaFreqBuffer[b];
          if (Number.isFinite(v) && v > peakDb) {
            peakDb = v;
          }
        }
        const norm = Math.max(0, Math.min(1, (peakDb + 78) / 72));
        const prev = this.rtaSmoothed[i];
        const smoothed = norm >= prev ? prev * 0.45 + norm * 0.55 : prev * 0.84 + norm * 0.16;
        this.rtaSmoothed[i] = smoothed;
        if (smoothed >= this.rtaPeaks[i]) {
          this.rtaPeaks[i] = smoothed;
        } else {
          this.rtaPeaks[i] = Math.max(0, this.rtaPeaks[i] - 0.008);
        }
      }

      return {
        levels: this.rtaSmoothed,
        peaks: this.rtaPeaks
      };
    }

    createPinkNoiseBuffer(durationSec) {
      const sampleRate = this.ctx.sampleRate;
      const length = Math.floor(sampleRate * durationSec);
      const buffer = this.ctx.createBuffer(2, length, sampleRate);

      for (let ch = 0; ch < 2; ch += 1) {
        const output = buffer.getChannelData(ch);
        let b0 = 0, b1 = 0, b2 = 0, b3 = 0, b4 = 0, b5 = 0, b6 = 0;
        for (let i = 0; i < length; i += 1) {
          const white = Math.random() * 2 - 1;
          b0 = 0.99886 * b0 + white * 0.0555179;
          b1 = 0.99332 * b1 + white * 0.0750759;
          b2 = 0.96900 * b2 + white * 0.1538520;
          b3 = 0.86650 * b3 + white * 0.3104856;
          b4 = 0.55000 * b4 + white * 0.5329522;
          b5 = -0.7616 * b5 - white * 0.0168980;
          output[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362) * 0.055;
          b6 = white * 0.115926;
        }
      }
      return buffer;
    }

    startPinkNoise(volumeLinear) {
      this.stopGenerators();
      this.init();

      const buffer = this.createPinkNoiseBuffer(4.0);
      this.pinkNoiseSource = this.ctx.createBufferSource();
      this.pinkNoiseSource.buffer = buffer;
      this.pinkNoiseSource.loop = true;

      this.pinkNoiseGain = this.ctx.createGain();
      this.pinkNoiseGain.gain.value = volumeLinear ?? 0.45;

      this.pinkNoiseSource.connect(this.pinkNoiseGain);
      this.pinkNoiseGain.connect(this.inputBus);
      this.pinkNoiseSource.start();
      this.activeGenerator = 'pink';
    }

    stopPinkNoise() {
      if (this.pinkNoiseSource) {
        try {
          this.pinkNoiseSource.stop();
          this.pinkNoiseSource.disconnect();
        } catch (_) {
          // Ya detenido
        }
        this.pinkNoiseSource = null;
      }
      if (this.pinkNoiseGain) {
        this.pinkNoiseGain.disconnect();
        this.pinkNoiseGain = null;
      }
      if (this.activeGenerator === 'pink') {
        this.activeGenerator = 'none';
      }
    }

    startResonanceTone(freqHz) {
      this.stopGenerators();
      this.init();
      const targetHz = Math.max(40, Math.min(4000, Number(freqHz) || 250));
      this.resonanceFreqHz = targetHz;
      const now = this.ctx.currentTime;

      this.resonanceOsc = this.ctx.createOscillator();
      this.resonanceOsc.type = 'sine';
      this.resonanceOsc.frequency.setValueAtTime(targetHz, now);

      this.resonanceGain = this.ctx.createGain();
      this.resonanceGain.gain.setValueAtTime(0.001, now);
      this.resonanceGain.gain.exponentialRampToValueAtTime(0.20, now + 0.04);

      this.resonanceOsc.connect(this.resonanceGain);
      this.resonanceGain.connect(this.inputBus);
      this.resonanceOsc.start(now);
      this.activeGenerator = 'tone';
    }

    setResonanceToneFreq(freqHz) {
      const targetHz = Math.max(40, Math.min(4000, Number(freqHz) || 250));
      this.resonanceFreqHz = targetHz;
      if (this.resonanceOsc && this.ctx) {
        this.resonanceOsc.frequency.setTargetAtTime(targetHz, this.ctx.currentTime, 0.015);
      }
    }

    stopResonanceTone() {
      if (this.resonanceOsc) {
        try {
          this.resonanceOsc.stop();
          this.resonanceOsc.disconnect();
        } catch (_) {
          // Ya detenido
        }
        this.resonanceOsc = null;
      }
      if (this.resonanceGain) {
        this.resonanceGain.disconnect();
        this.resonanceGain = null;
      }
      if (this.activeGenerator === 'tone') {
        this.activeGenerator = 'none';
      }
    }

    startSineSweep(onFreqUpdate, onComplete) {
      this.stopGenerators();
      this.init();

      const startHz = 40;
      const endHz = 16000;
      const duration = this.sweepDurationSec;
      const now = this.ctx.currentTime;

      this.sweepOsc = this.ctx.createOscillator();
      this.sweepOsc.type = 'sine';
      this.sweepOsc.frequency.setValueAtTime(startHz, now);
      this.sweepOsc.frequency.exponentialRampToValueAtTime(endHz, now + duration);

      this.sweepGain = this.ctx.createGain();
      this.sweepGain.gain.setValueAtTime(0.001, now);
      this.sweepGain.gain.exponentialRampToValueAtTime(0.25, now + 0.08);
      this.sweepGain.gain.setValueAtTime(0.25, now + duration - 0.12);
      this.sweepGain.gain.exponentialRampToValueAtTime(0.0001, now + duration);

      this.sweepOsc.connect(this.sweepGain);
      this.sweepGain.connect(this.inputBus);

      this.sweepStartTime = now;
      this.activeGenerator = 'sweep';

      const tick = () => {
        if (this.activeGenerator !== 'sweep' || !this.ctx) {
          return;
        }
        const elapsed = this.ctx.currentTime - this.sweepStartTime;
        if (elapsed >= duration) {
          if (onFreqUpdate) onFreqUpdate(endHz, 1);
          this.stopSineSweep();
          if (onComplete) onComplete();
          return;
        }
        const ratio = Math.max(0, Math.min(1, elapsed / duration));
        const currentHz = startHz * Math.pow(endHz / startHz, ratio);
        if (onFreqUpdate) {
          onFreqUpdate(Math.round(currentHz), ratio);
        }
        this.sweepRafId = requestAnimationFrame(tick);
      };

      this.sweepOsc.start(now);
      this.sweepOsc.stop(now + duration + 0.02);
      this.sweepRafId = requestAnimationFrame(tick);
    }

    stopSineSweep() {
      if (this.sweepRafId) {
        cancelAnimationFrame(this.sweepRafId);
        this.sweepRafId = null;
      }
      if (this.sweepOsc) {
        try {
          this.sweepOsc.stop();
          this.sweepOsc.disconnect();
        } catch (_) {
          // Ya detenido
        }
        this.sweepOsc = null;
      }
      if (this.sweepGain) {
        this.sweepGain.disconnect();
        this.sweepGain = null;
      }
      if (this.activeGenerator === 'sweep') {
        this.activeGenerator = 'none';
      }
    }

    stopGenerators() {
      this.stopPinkNoise();
      this.stopSineSweep();
      this.stopResonanceTone();
    }

    /**
     * Calcula la magnitud combinada (en dB) de toda la cadena de filtros para dibujarla en el <canvas>.
     */
    computeCombinedResponseDb(freqArrayHz, dsp, options) {
      const opts = options || {};
      const length = freqArrayHz.length;
      const totalDb = new Float32Array(length);
      const hpfOn = typeof opts.hpfEnabled === 'boolean' ? opts.hpfEnabled : this.hpfEnabled;

      if (!opts.forceAnalytical && this.isInitialized && this.ctx && this.eqFilters.length === 10) {
        const mag = new Float32Array(length);
        const phase = new Float32Array(length);

        const accumulateFilter = (filterNode) => {
          filterNode.getFrequencyResponse(freqArrayHz, mag, phase);
          for (let i = 0; i < length; i += 1) {
            const safeMag = Math.max(1e-6, mag[i]);
            totalDb[i] += 20 * Math.log10(safeMag);
          }
        };

        if (hpfOn) {
          accumulateFilter(this.hpf1);
          accumulateFilter(this.hpf2);
        }
        for (const f of this.eqFilters) {
          accumulateFilter(f);
        }
        for (const nf of this.notchFilters) {
          accumulateFilter(nf);
        }
        accumulateFilter(this.placementFilter);
        accumulateFilter(this.fitLowFilter);
        accumulateFilter(this.fitMidHighFilter);
        accumulateFilter(this.sibilanceFilter);
        accumulateFilter(this.safeBassFilter);
        accumulateFilter(this.vocalCutFilter);
        accumulateFilter(this.vocalBoostFilter);
        accumulateFilter(this.bassShelf);
        accumulateFilter(this.trebleShelf);
        return totalDb;
      }

      if (globalScope.OpenSpeakerEqCalculator && globalScope.OpenSpeakerEqCalculator.evaluateCombinedResponseDb) {
        const arr = globalScope.OpenSpeakerEqCalculator.evaluateCombinedResponseDb(freqArrayHz, dsp, {
          hpfEnabled: hpfOn,
          bassDb: opts.forceAnalytical ? (Number(opts.bassDb) || 0) : this.bassDb,
          trebleDb: opts.forceAnalytical ? (Number(opts.trebleDb) || 0) : this.trebleDb,
          fs: 48000
        });
        for (let i = 0; i < length; i += 1) {
          totalDb[i] = arr[i];
        }
        return totalDb;
      }

      return totalDb;
    }
  }

  function resolveWorkletModuleUrl() {
    if (typeof document !== 'undefined') {
      const scripts = document.querySelectorAll('script[src]');
      for (const script of scripts) {
        const src = script.getAttribute('src') || '';
        if (src.includes('audioEngine.js')) {
          return src.replace(/audioEngine\.js(?:\?.*)?$/, 'psychoBassWorklet.js');
        }
      }
    }
    return './js/psychoBassWorklet.js';
  }

  function computeStereoCompensationGain(widthPct) {
    const w = Math.max(0.5, Math.min(1.5, widthPct / 100));
    const gain = 1 / Math.sqrt(0.55 + 0.45 * w * w);
    return Math.max(0.75, Math.min(1.12, gain));
  }

  globalScope.SpeakerAudioEngine = SpeakerAudioEngine;
})(typeof window !== 'undefined' ? window : globalThis);
