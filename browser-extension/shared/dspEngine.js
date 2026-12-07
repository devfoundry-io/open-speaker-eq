/**
 * shared/dspEngine.js
 * Cadena Web Audio API compartida entre Motor A (Chromium offscreen tabCapture)
 * y Motor B (Hook universal sobre <audio>/<video> en Firefox/Safari).
 *
 * Cadena exacta:
 *   Entrada -> Pre-Ganancia Segura -> HPF 24 dB/oct -> EQ 10 Bandas ->
 *   Refuerzo de Bajos Seguro -> Claridad Vocal -> Volumen Inteligente ->
 *   Expansor Estéreo Mid-Side -> Volumen Inteligente de Pestaña (0-150%) ->
 *   Limitador Anti-Distorsión
 */
(function (globalScope) {
  'use strict';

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
      this.currentDsp = null;

      this.inputBus = this.ctx.createGain();
      this.inputBus.gain.value = 1.0;

      // Rutas paralelas A/B (Dry vs Wet)
      this.dryGain = this.ctx.createGain();
      this.wetGain = this.ctx.createGain();
      this.dryGain.gain.value = 0.0;
      this.wetGain.gain.value = 1.0;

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
      this.dryGain.connect(this.ctx.destination);

      // Conectar ruta Wet
      this.inputBus.connect(this.preGainNode);
      this.preGainNode.connect(this.hpf1);
      this.hpf1.connect(this.hpf2);

      let prev = this.hpf2;
      for (const band of this.eqFilters) {
        prev.connect(band);
        prev = band;
      }

      prev.connect(this.safeBassFilter);
      this.safeBassFilter.connect(this.vocalCutFilter);
      this.vocalCutFilter.connect(this.vocalBoostFilter);
      this.vocalBoostFilter.connect(this.loudnessCompressor);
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
      this.stereoCompGain.connect(this.tabVolumeGain);
      this.tabVolumeGain.connect(this.limiter);
      this.limiter.connect(this.wetGain);
      this.wetGain.connect(this.ctx.destination);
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

      const now = this.ctx.currentTime;
      const tau = 0.02;

      this.dryGain.gain.setTargetAtTime(this.bypassed ? 1.0 : 0.0, now, 0.015);
      this.wetGain.gain.setTargetAtTime(this.bypassed ? 0.0 : 1.0, now, 0.015);

      this.preGainNode.gain.setTargetAtTime(dsp.preGainLinear || 1.0, now, tau);

      const hpfFreq = this.hpfEnabled ? dsp.hpfHz : 5;
      this.hpf1.frequency.setTargetAtTime(hpfFreq, now, tau);
      this.hpf2.frequency.setTargetAtTime(hpfFreq, now, tau);

      for (let i = 0; i < this.eqFilters.length; i += 1) {
        this.eqFilters[i].gain.setTargetAtTime(dsp.finalGains[i] || 0, now, tau);
      }

      const fx = dsp.effects || {};
      this.safeBassFilter.frequency.setTargetAtTime(fx.safeBassHz || 135, now, tau);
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

      this.sideGain.gain.setTargetAtTime(this.stereoWidthPct / 100, now, tau);
      this.stereoCompGain.gain.setTargetAtTime(
        computeStereoCompensationGain(this.stereoWidthPct),
        now,
        tau
      );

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

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = { ExtensionDspEngine, computeStereoCompensationGain };
  }
  globalScope.OpenSpeakerExtDspEngine = ExtensionDspEngine;
})(typeof globalThis !== 'undefined' ? globalThis : self);
