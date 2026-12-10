/**
 * shared/dspEngine.js
 * Cadena Web Audio API v2.0 compartida entre Motor A (Chromium offscreen tabCapture)
 * y Motor B (Hook universal sobre <audio>/<video> en Firefox/Safari).
 *
 * Cadena exacta:
 *   Entrada -> Pre-Ganancia Segura -> HPF 24 dB/oct
 *   -> EQ 10 Bandas + 4 Filtros Notch + Compensación Posición/Ajuste (Fit) + Anti-Sibilancia
 *   -> Refuerzo de Bajos Seguro -> Claridad Vocal -> Volumen Inteligente -> Crossfeed (<700 Hz)
 *   -> Expansor Estéreo Mid-Side -> Enrutamiento L/R (Mono -3 dB / Balance / Swap / Polaridad)
 *   -> Volumen de Pestaña (0-150%) -> Limitador Anti-Distorsión -> Trim A/B / Sleep Gain
 */
(function (globalScope) {
  'use strict';

  const MAX_NOTCH_SLOTS = 4;
  const MONO_SUM_GAIN = 0.7071067811865476;

  function computeStereoCompensationGain(widthPct) {
    const w = Math.max(0.5, Math.min(1.5, widthPct / 100));
    const gain = 1 / Math.sqrt(0.55 + 0.45 * w * w);
    return Math.max(0.75, Math.min(1.12, gain));
  }

  class ExtensionDspEngine {
    constructor(audioContext) {
      this.ctx = audioContext || new (globalScope.AudioContext || globalScope.webkitAudioContext)();
      this.bypassed = false;
      this.hpfEnabled = true;
      this.limiterEnabled = true;
      this.stereoWidthPct = 100;
      this.tabVolumePct = 100;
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

      this.inputBus = this.ctx.createGain();
      this.inputBus.gain.value = 1.0;

      // Rutas paralelas A/B con compensación loudness-match
      this.dryGain = this.ctx.createGain();
      this.wetGain = this.ctx.createGain();
      this.dryGain.gain.value = 0.0;
      this.wetGain.gain.value = 1.0;

      // Ganancia maestra de Sleep Timer (fade-out 5 s)
      this.masterSleepGain = this.ctx.createGain();
      this.masterSleepGain.gain.value = 1.0;

      // 1. Pre-Ganancia segura
      this.preGainNode = this.ctx.createGain();
      this.preGainNode.gain.value = 1.0;

      // 2. HPF 24 dB/octava (doble Butterworth Q=0.707)
      this.hpf1 = this.ctx.createBiquadFilter();
      this.hpf1.type = 'highpass';
      this.hpf1.frequency.value = 100;
      this.hpf1.Q.value = 0.707;

      this.hpf2 = this.ctx.createBiquadFilter();
      this.hpf2.type = 'highpass';
      this.hpf2.frequency.value = 100;
      this.hpf2.Q.value = 0.707;

      // 3. EQ 10 bandas ISO
      const eqCalc =
        (typeof globalThis !== 'undefined' && (globalThis.EqCalc || globalThis.OpenSpeakerEqCalculator)) ||
        (typeof window !== 'undefined' && (window.EqCalc || window.OpenSpeakerEqCalculator)) ||
        (typeof self !== 'undefined' && (self.EqCalc || self.OpenSpeakerEqCalculator)) ||
        globalScope.EqCalc ||
        globalScope.OpenSpeakerEqCalculator;
      const bands = eqCalc && Array.isArray(eqCalc.ISO_BANDS_HZ)
        ? eqCalc.ISO_BANDS_HZ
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

      // 4. Refuerzo de Bajos Seguro + Claridad Vocal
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

      // 5. Volumen Inteligente (compresor suave + makeup gain)
      this.loudnessCompressor = this.ctx.createDynamicsCompressor();
      this.loudnessCompressor.threshold.value = -22;
      this.loudnessCompressor.knee.value = 18;
      this.loudnessCompressor.ratio.value = 1.0;
      this.loudnessCompressor.attack.value = 0.015;
      this.loudnessCompressor.release.value = 0.22;

      this.loudnessMakeupGain = this.ctx.createGain();
      this.loudnessMakeupGain.gain.value = 1.0;

      // 5b. Crossfeed natural para audífonos (< 700 Hz)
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

      // 6. Expansor Estéreo Mid-Side con compensación RMS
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
      this.sideGain.gain.value = 1.0;

      this.sideInvertGain = this.ctx.createGain();
      this.sideInvertGain.gain.value = -1.0;

      this.stereoCompGain = this.ctx.createGain();
      this.stereoCompGain.gain.value = 1.0;

      // 6b. Matriz L/R (Mono -3 dB / Balance / Swap / Polaridad)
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

      // 7. Volumen de pestaña (0% - 150%) previo al limitador anti-distorsión
      this.tabVolumeGain = this.ctx.createGain();
      this.tabVolumeGain.gain.value = 1.0;

      // 8. Limitador protector final
      this.limiter = this.ctx.createDynamicsCompressor();
      this.limiter.threshold.value = -3.0;
      this.limiter.knee.value = 0;
      this.limiter.ratio.value = 20;
      this.limiter.attack.value = 0.003;
      this.limiter.release.value = 0.15;

      // Conectar ruta Dry
      this.inputBus.connect(this.dryGain);
      this.dryGain.connect(this.masterSleepGain);

      // Conectar ruta Wet
      this.inputBus.connect(this.preGainNode);
      this.preGainNode.connect(this.hpf1);
      this.hpf1.connect(this.hpf2);

      let prev = this.hpf2;
      for (const band of this.eqFilters) {
        prev.connect(band);
        prev = band;
      }
      for (const nf of this.notchFilters) {
        prev.connect(nf);
        prev = nf;
      }

      prev.connect(this.placementFilter);
      this.placementFilter.connect(this.fitLowFilter);
      this.fitLowFilter.connect(this.fitMidHighFilter);
      this.fitMidHighFilter.connect(this.sibilanceFilter);
      this.sibilanceFilter.connect(this.safeBassFilter);
      this.safeBassFilter.connect(this.vocalCutFilter);
      this.vocalCutFilter.connect(this.vocalBoostFilter);
      this.vocalBoostFilter.connect(this.loudnessCompressor);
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

      this.routeMerger.connect(this.tabVolumeGain);
      this.tabVolumeGain.connect(this.limiter);
      this.limiter.connect(this.wetGain);
      this.wetGain.connect(this.masterSleepGain);
      this.masterSleepGain.connect(this.ctx.destination);
    }

    async ensureRunning() {
      if (this.ctx && this.ctx.state === 'suspended') {
        try {
          await this.ctx.resume();
        } catch (_) {
          // Navegador requiere gesto del usuario en la página
        }
      }
    }

    applyRoutingNodes(now, tau) {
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

    applyState(payload) {
      if (!payload || !payload.dsp) return;
      const dsp = payload.dsp;
      this.currentDsp = dsp;
      this.hpfEnabled = payload.hpfEnabled !== false;
      this.limiterEnabled = payload.limiterEnabled !== false;
      this.stereoWidthPct = Math.max(50, Math.min(150, Number(payload.stereoWidthPct) || 100));
      const rawTabVol = payload.tabVolumePct === undefined || payload.tabVolumePct === null
        ? 100
        : Number(payload.tabVolumePct);
      this.tabVolumePct = Math.max(0, Math.min(150, Number.isFinite(rawTabVol) ? rawTabVol : 100));
      this.bypassed = Boolean(payload.bypassed) || payload.enabled === false;
      this.wetTrimLinear = Math.max(0.05, Math.min(1.0, Number(payload.wetTrimLinear) || 1.0));
      this.dryTrimLinear = Math.max(0.05, Math.min(1.0, Number(payload.dryTrimLinear) || 1.0));

      const now = this.ctx.currentTime;
      const tau = 0.02;

      this.dryGain.gain.setTargetAtTime(this.bypassed ? this.dryTrimLinear : 0.0, now, 0.015);
      this.wetGain.gain.setTargetAtTime(this.bypassed ? 0.0 : this.wetTrimLinear, now, 0.015);

      if (payload.sleepFadeSec && Number(payload.sleepFadeSec) > 0) {
        const targetSleep = Math.max(0.0001, Math.min(1.0, Number(payload.sleepGain ?? 0.0001)));
        this.masterSleepGain.gain.cancelScheduledValues(now);
        this.masterSleepGain.gain.setValueAtTime(this.masterSleepGain.gain.value, now);
        this.masterSleepGain.gain.linearRampToValueAtTime(targetSleep, now + Number(payload.sleepFadeSec));
      } else {
        this.masterSleepGain.gain.cancelScheduledValues(now);
        this.masterSleepGain.gain.setTargetAtTime(1.0, now, 0.03);
      }

      this.preGainNode.gain.setTargetAtTime(dsp.preGainLinear || 1.0, now, tau);

      const hpfFreq = this.hpfEnabled ? dsp.hpfHz : 5;
      this.hpf1.frequency.setTargetAtTime(hpfFreq, now, tau);
      this.hpf2.frequency.setTargetAtTime(hpfFreq, now, tau);

      for (let i = 0; i < this.eqFilters.length; i += 1) {
        this.eqFilters[i].gain.setTargetAtTime(dsp.finalGains[i] || 0, now, tau);
      }

      // 4 slots de Filtros Notch
      const notches = Array.isArray(dsp.notchFilters) ? dsp.notchFilters : [];
      for (let i = 0; i < this.notchFilters.length; i += 1) {
        const nfNode = this.notchFilters[i];
        if (i < notches.length) {
          nfNode.frequency.setTargetAtTime(Number(notches[i].fc ?? notches[i].freqHz ?? 250), now, tau);
          nfNode.Q.setTargetAtTime(Number(notches[i].q) || 6.0, now, tau);
          nfNode.gain.setTargetAtTime(Number(notches[i].gainDb) || -4.0, now, tau);
        } else {
          nfNode.gain.setTargetAtTime(0, now, tau);
        }
      }

      // Compensación de posición acústica
      const placement = dsp.placement || { kind: 'none', freqHz: 180, gainDb: 0 };
      if (placement.kind === 'low_shelf' && Math.abs(Number(placement.gainDb) || 0) >= 0.01) {
        this.placementFilter.type = 'lowshelf';
        this.placementFilter.frequency.setTargetAtTime(placement.freqHz || 180, now, tau);
        this.placementFilter.Q.setTargetAtTime(0.707, now, tau);
        this.placementFilter.gain.setTargetAtTime(placement.gainDb, now, tau);
      } else if (placement.kind === 'safe_boost' && Math.abs(Number(placement.gainDb) || 0) >= 0.01) {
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

      const fx = dsp.effects || {};
      const minSafeBassFloor = isHeadphone ? 45 : 85;
      const safeBassFc = Math.max(Number(fx.safeBassHz) || 135, minSafeBassFloor, this.hpfEnabled ? dsp.hpfHz : 0);
      this.safeBassFilter.frequency.setTargetAtTime(safeBassFc, now, tau);
      this.safeBassFilter.gain.setTargetAtTime(fx.safeBassGainDb || 0, now, tau);
      this.vocalCutFilter.gain.setTargetAtTime(fx.vocalClarityCutDb || 0, now, tau);
      this.vocalBoostFilter.gain.setTargetAtTime(fx.vocalClarityBoostDb || 0, now, tau);

      const comp = dsp.compressor || {};
      const loudFrac = Math.max(0, Math.min(1, (fx.safeLoudnessPct || 0) / 100));
      const compRatio = comp.enabled ? Math.max(comp.ratio || 1.8, 1.0 + loudFrac * 1.8) : 1.0 + loudFrac * 1.8;
      this.loudnessCompressor.threshold.setTargetAtTime(comp.thresholdDb || -22, now, tau);
      this.loudnessCompressor.ratio.setTargetAtTime(compRatio, now, tau);
      this.loudnessMakeupGain.gain.setTargetAtTime(
        Math.pow(10, (fx.safeLoudnessGainDb || 0) / 20),
        now,
        tau
      );

      if (dsp.routing) {
        this.routing = { ...dsp.routing };
      } else {
        this.routing = {
          monoMode: false,
          balanceLr: 0,
          swapLr: false,
          leftGain: 1,
          rightGain: 1,
          polarityLeft: 1,
          polarityRight: 1
        };
      }

      const cf = dsp.crossfeed || { enabled: false, cutoffHz: 700, directGain: 1.0, crossGain: 0.0 };
      const cfActive = Boolean(cf.enabled) && !this.routing.monoMode;
      const cfCutoff = Math.max(250, Math.min(1200, Number(cf.cutoffHz) || 700));
      const cfDirect = cfActive ? Math.max(0.5, Math.min(1.0, Number(cf.directGain) ?? 1.0)) : 1.0;
      const cfCross = cfActive ? Math.max(0.0, Math.min(0.45, Number(cf.crossGain) ?? 0.0)) : 0.0;
      this.cfLowL.frequency.setTargetAtTime(cfCutoff, now, tau);
      this.cfLowR.frequency.setTargetAtTime(cfCutoff, now, tau);
      this.cfDirectL.gain.setTargetAtTime(cfDirect, now, tau);
      this.cfDirectR.gain.setTargetAtTime(cfDirect, now, tau);
      this.cfCrossLtoR.gain.setTargetAtTime(cfCross, now, tau);
      this.cfCrossRtoL.gain.setTargetAtTime(cfCross, now, tau);

      this.applyRoutingNodes(now, tau);

      this.tabVolumeGain.gain.setTargetAtTime(this.tabVolumePct / 100, now, tau);

      const limThreshold = this.limiterEnabled ? dsp.limiter.thresholdDb : 0;
      const limRatio = this.limiterEnabled ? dsp.limiter.ratio : 1;
      this.limiter.threshold.setTargetAtTime(limThreshold, now, tau);
      this.limiter.ratio.setTargetAtTime(limRatio, now, tau);
      this.limiter.attack.setTargetAtTime(dsp.limiter.attackSec || 0.003, now, tau);
      this.limiter.release.setTargetAtTime(dsp.limiter.releaseSec || 0.15, now, tau);
      this.limiter.knee.setTargetAtTime(dsp.limiter.kneeDb || 0, now, tau);
    }

    async close() {
      try {
        await this.ctx.close();
      } catch (_) {
        // Ya cerrado
      }
    }
  }

  if (typeof globalThis !== 'undefined') {
    globalThis.OpenSpeakerExtDspEngine = ExtensionDspEngine;
  }
  if (typeof window !== 'undefined') {
    window.OpenSpeakerExtDspEngine = ExtensionDspEngine;
  }
  if (typeof self !== 'undefined') {
    self.OpenSpeakerExtDspEngine = ExtensionDspEngine;
  }
  if (typeof globalScope !== 'undefined') {
    globalScope.OpenSpeakerExtDspEngine = ExtensionDspEngine;
  }
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = { ExtensionDspEngine, computeStereoCompensationGain };
  }
})(typeof globalThis !== 'undefined' ? globalThis : (typeof self !== 'undefined' ? self : window));
