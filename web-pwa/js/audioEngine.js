/**
 * audioEngine.js
 * Motor de audio en tiempo real basado en Web Audio API para Open Speaker EQ.
 *
 * Cadena exacta de procesamiento:
 *   Entrada -> Pre-Ganancia Segura -> HPF 24 dB/oct -> EQ 10 Bandas ISO
 *   -> Safe Bass Boost + Claridad Vocal + Shelves
 *   -> Nivelador Seguro (Compresor suave + Makeup controlado)
 *   -> Matriz Estéreo Mid-Side con compensación de volumen
 *   -> Limitador Protector -> Analizador de Salida
 */

(function (globalScope) {
  'use strict';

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
      this.currentDsp = null;

      // Nodos Web Audio
      this.inputBus = null;
      this.dryGain = null;
      this.wetGain = null;
      this.preGainNode = null;
      this.hpf1 = null;
      this.hpf2 = null;
      this.eqFilters = [];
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

      // Matriz Mid-Side con compensación de energía
      this.msSplitter = null;
      this.msMerger = null;
      this.midSumGain = null;
      this.sideGain = null;
      this.sideInvertGain = null;
      this.stereoCompGain = null;

      // Limitador y analizador maestro
      this.limiter = null;
      this.outputAnalyser = null;
      this.meterTimeBuffer = null;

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

      this.activeGenerator = 'none'; // 'none' | 'pink' | 'sweep'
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

      // Rutas paralelas A/B (Dry vs Wet)
      this.dryGain = this.ctx.createGain();
      this.wetGain = this.ctx.createGain();
      this.dryGain.gain.value = this.bypassed ? 1.0 : 0.0;
      this.wetGain.gain.value = this.bypassed ? 0.0 : 1.0;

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

      // 4b. Etapa de Graves Psicoacústicos (bypass transparente por defecto mientras carga o en file://)
      this.psychoStageIn = this.ctx.createGain();
      this.psychoStageIn.gain.value = 1.0;
      this.psychoStageOut = this.ctx.createGain();
      this.psychoStageOut.gain.value = 1.0;
      this.psychoBypassGain = this.ctx.createGain();
      this.psychoBypassGain.gain.value = 1.0;

      // 5. Volumen Inteligente / Nivelador (compresor suave + makeup gain <= +5 dB antes del limitador)
      this.loudnessCompressor = this.ctx.createDynamicsCompressor();
      this.loudnessCompressor.threshold.value = -22;
      this.loudnessCompressor.knee.value = 18;
      this.loudnessCompressor.ratio.value = 1.0;
      this.loudnessCompressor.attack.value = 0.015;
      this.loudnessCompressor.release.value = 0.22;

      this.loudnessMakeupGain = this.ctx.createGain();
      this.loudnessMakeupGain.gain.value = 1.0;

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

      // 7. Limitador protector final
      this.limiter = this.ctx.createDynamicsCompressor();
      this.limiter.threshold.value = -3.0;
      this.limiter.knee.value = 0;
      this.limiter.ratio.value = 20;
      this.limiter.attack.value = 0.003;
      this.limiter.release.value = 0.15;

      // Analizador de salida (para medidor visual en tiempo real)
      this.outputAnalyser = this.ctx.createAnalyser();
      this.outputAnalyser.fftSize = 2048;
      this.meterTimeBuffer = new Float32Array(this.outputAnalyser.fftSize);

      // Ruta directa (Bypass A/B)
      this.inputBus.connect(this.dryGain);
      this.dryGain.connect(this.outputAnalyser);

      // Ruta procesada (Wet)
      this.inputBus.connect(this.preGainNode);
      this.preGainNode.connect(this.hpf1);
      this.hpf1.connect(this.hpf2);

      let prevNode = this.hpf2;
      for (const bandFilter of this.eqFilters) {
        prevNode.connect(bandFilter);
        prevNode = bandFilter;
      }

      prevNode.connect(this.safeBassFilter);
      this.safeBassFilter.connect(this.vocalCutFilter);
      this.vocalCutFilter.connect(this.vocalBoostFilter);
      this.vocalBoostFilter.connect(this.bassShelf);
      this.bassShelf.connect(this.trebleShelf);

      // Graves Psicoacústicos -> Nivelador -> Mid-Side -> Compensación -> Limitador -> Salida
      this.trebleShelf.connect(this.psychoStageIn);
      this.psychoStageIn.connect(this.psychoBypassGain);
      this.psychoBypassGain.connect(this.psychoStageOut);
      this.psychoStageOut.connect(this.loudnessCompressor);
      this.loudnessCompressor.connect(this.loudnessMakeupGain);
      this.loudnessMakeupGain.connect(this.msSplitter);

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
      this.stereoCompGain.connect(this.limiter);
      this.limiter.connect(this.wetGain);
      this.wetGain.connect(this.outputAnalyser);
      this.outputAnalyser.connect(this.ctx.destination);

      this.isInitialized = true;
      this.initPsychoBassWorklet();

      if (this.currentDsp) {
        this.applyDspProfile(this.currentDsp);
      }

      return this.ctx;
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

      // En file:// Chrome/Edge/Firefox bloquean audioWorklet.addModule() por CORS: bypass transparente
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
        // Respaldo transparente si el módulo worklet no puede cargarse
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

      // Efectos seguros calculados
      const fx = dsp.effects || {
        safeBassHz: 135,
        safeBassGainDb: 0,
        vocalClarityBoostDb: 0,
        vocalClarityCutDb: 0,
        safeLoudnessPct: 0,
        safeLoudnessGainDb: 0
      };

      this.safeBassFilter.frequency.setTargetAtTime(fx.safeBassHz || 135, now, tau);
      this.safeBassFilter.gain.setTargetAtTime(fx.safeBassGainDb || 0, now, tau);

      this.vocalCutFilter.gain.setTargetAtTime(fx.vocalClarityCutDb || 0, now, tau);
      this.vocalBoostFilter.gain.setTargetAtTime(fx.vocalClarityBoostDb || 0, now, tau);

      // Nivelador Seguro / Modo Noche (compresión dinámica suave + makeup gain)
      const comp = dsp.compressor || null;
      const loudFrac = Math.max(0, Math.min(1, (fx.safeLoudnessPct || 0) / 100));
      const loudRatio = comp ? Number(comp.ratio || 1.0) : (1.0 + loudFrac * 1.8);
      const compThreshold = comp ? Number(comp.thresholdDb ?? -22) : -22;
      const makeupLinear = Math.pow(10, (fx.safeLoudnessGainDb || 0) / 20);
      this.loudnessCompressor.threshold.setTargetAtTime(compThreshold, now, tau);
      this.loudnessCompressor.ratio.setTargetAtTime(loudRatio, now, tau);
      this.loudnessMakeupGain.gain.setTargetAtTime(makeupLinear, now, tau);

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

    setBypass(bypassed) {
      this.bypassed = Boolean(bypassed);
      if (!this.isInitialized || !this.ctx) {
        return;
      }
      const now = this.ctx.currentTime;
      this.dryGain.gain.setTargetAtTime(this.bypassed ? 1.0 : 0.0, now, 0.015);
      this.wetGain.gain.setTargetAtTime(this.bypassed ? 0.0 : 1.0, now, 0.015);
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
      const now = this.ctx.currentTime;
      this.sideGain.gain.setTargetAtTime(this.stereoWidthPct / 100, now, 0.02);
      this.stereoCompGain.gain.setTargetAtTime(
        computeStereoCompensationGain(this.stereoWidthPct),
        now,
        0.02
      );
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
        accumulateFilter(this.safeBassFilter);
        accumulateFilter(this.vocalCutFilter);
        accumulateFilter(this.vocalBoostFilter);
        accumulateFilter(this.bassShelf);
        accumulateFilter(this.trebleShelf);
        return totalDb;
      }

      const sampleRate = 48000;
      const bands = dsp.bandsHz;
      const fx = dsp.effects || {};
      const bassShelfDb = opts.forceAnalytical ? (Number(opts.bassDb) || 0) : this.bassDb;
      const trebleShelfDb = opts.forceAnalytical ? (Number(opts.trebleDb) || 0) : this.trebleDb;

      for (let i = 0; i < length; i += 1) {
        const f = freqArrayHz[i];
        let db = 0;

        if (hpfOn && dsp.hpfHz > 10) {
          const ratio = dsp.hpfHz / f;
          const magSq = 1 / (1 + Math.pow(ratio, 8));
          db += 10 * Math.log10(Math.max(1e-8, magSq));
        }

        for (let b = 0; b < bands.length; b += 1) {
          const gainDb = dsp.finalGains[b] || 0;
          if (Math.abs(gainDb) > 0.01) {
            db += evalBiquadPeakingDb(f, bands[b], dsp.qFactor, gainDb, sampleRate);
          }
        }

        if (fx.safeBassGainDb && Math.abs(fx.safeBassGainDb) > 0.01) {
          db += evalBiquadPeakingDb(f, fx.safeBassHz || 135, 1.05, fx.safeBassGainDb, sampleRate);
        }
        if (fx.vocalClarityCutDb && Math.abs(fx.vocalClarityCutDb) > 0.01) {
          db += evalBiquadPeakingDb(f, 250, 1.4, fx.vocalClarityCutDb, sampleRate);
        }
        if (fx.vocalClarityBoostDb && Math.abs(fx.vocalClarityBoostDb) > 0.01) {
          db += evalBiquadPeakingDb(f, 1750, 0.85, fx.vocalClarityBoostDb, sampleRate);
        }

        if (Math.abs(bassShelfDb) > 0.01) {
          db += evalBiquadShelfDb(f, 140, 0.707, bassShelfDb, 'low', sampleRate);
        }
        if (Math.abs(trebleShelfDb) > 0.01) {
          db += evalBiquadShelfDb(f, 6000, 0.707, trebleShelfDb, 'high', sampleRate);
        }

        totalDb[i] = db;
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
    // Mantiene energía RMS equilibrada al estrechar o ensanchar la imagen estéreo
    const gain = 1 / Math.sqrt(0.55 + 0.45 * w * w);
    return Math.max(0.75, Math.min(1.12, gain));
  }

  function evalBiquadPeakingDb(freq, fc, q, gainDb, fs) {
    const A = Math.pow(10, gainDb / 40);
    const w0 = (2 * Math.PI * fc) / fs;
    const alpha = Math.sin(w0) / (2 * q);
    const b0 = 1 + alpha * A;
    const b1 = -2 * Math.cos(w0);
    const b2 = 1 - alpha * A;
    const a0 = 1 + alpha / A;
    const a1 = -2 * Math.cos(w0);
    const a2 = 1 - alpha / A;
    return evalBiquadMagnitudeDb(freq, fs, b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0);
  }

  function evalBiquadShelfDb(freq, fc, s, gainDb, type, fs) {
    const A = Math.pow(10, gainDb / 40);
    const w0 = (2 * Math.PI * fc) / fs;
    const cosW0 = Math.cos(w0);
    const sinW0 = Math.sin(w0);
    const alpha = (sinW0 / 2) * Math.sqrt((A + 1 / A) * (1 / s - 1) + 2);
    const twoSqrtAAlpha = 2 * Math.sqrt(A) * alpha;

    let b0, b1, b2, a0, a1, a2;
    if (type === 'low') {
      b0 = A * ((A + 1) - (A - 1) * cosW0 + twoSqrtAAlpha);
      b1 = 2 * A * ((A - 1) - (A + 1) * cosW0);
      b2 = A * ((A + 1) - (A - 1) * cosW0 - twoSqrtAAlpha);
      a0 = (A + 1) + (A - 1) * cosW0 + twoSqrtAAlpha;
      a1 = -2 * ((A - 1) + (A + 1) * cosW0);
      a2 = (A + 1) + (A - 1) * cosW0 - twoSqrtAAlpha;
    } else {
      b0 = A * ((A + 1) + (A - 1) * cosW0 + twoSqrtAAlpha);
      b1 = -2 * A * ((A - 1) + (A + 1) * cosW0);
      b2 = A * ((A + 1) + (A - 1) * cosW0 - twoSqrtAAlpha);
      a0 = (A + 1) - (A - 1) * cosW0 + twoSqrtAAlpha;
      a1 = 2 * ((A - 1) - (A + 1) * cosW0);
      a2 = (A + 1) - (A - 1) * cosW0 - twoSqrtAAlpha;
    }
    return evalBiquadMagnitudeDb(freq, fs, b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0);
  }

  function evalBiquadMagnitudeDb(freq, fs, b0, b1, b2, a1, a2) {
    const w = (2 * Math.PI * freq) / fs;
    const cos1 = Math.cos(w);
    const cos2 = Math.cos(2 * w);
    const sin1 = Math.sin(w);
    const sin2 = Math.sin(2 * w);

    const numRe = b0 + b1 * cos1 + b2 * cos2;
    const numIm = -b1 * sin1 - b2 * sin2;
    const denRe = 1 + a1 * cos1 + a2 * cos2;
    const denIm = -a1 * sin1 - a2 * sin2;

    const magSq = (numRe * numRe + numIm * numIm) / Math.max(1e-12, denRe * denRe + denIm * denIm);
    return 10 * Math.log10(Math.max(1e-8, magSq));
  }

  globalScope.SpeakerAudioEngine = SpeakerAudioEngine;
})(typeof window !== 'undefined' ? window : globalThis);
