/**
 * micCalibrator.js
 * Calibración acústica orientativa mediante micrófono del dispositivo.
 *
 * Reglas estrictas de honestidad y seguridad:
 *  - Desactiva echoCancellation, noiseSuppression y autoGainControl al solicitar el micrófono.
 *  - Emite Ruido Rosa durante exactamente 4 segundos.
 *  - Usa la zona media (500 Hz - 2 kHz) como referencia 0 dB.
 *  - IGNORA bandas por debajo de 125 Hz (31 Hz y 62 Hz siempre quedan en 0.0 dB),
 *    porque los micrófonos integrados de laptop o cámara atenúan artificialmente los graves profundos.
 *  - Aplica corrección inversa suavizada al 50% con tope estricto de +-4.5 dB.
 *  - Detiene el micrófono y el ruido rosa inmediatamente al terminar o cancelar.
 */

(function (globalScope) {
  'use strict';

  const ISO_BANDS = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];
  const DURATION_MS = 4000;
  const MAX_CORRECTION_DB = 4.5;

  class MicCalibrator {
    constructor(audioEngine) {
      this.audioEngine = audioEngine;
      this.isRunning = false;
      this.stream = null;
      this.micSource = null;
      this.analyser = null;
      this.abortFlag = false;
    }

    /**
     * Ejecuta la medición de 4 segundos y devuelve un arreglo de 10 correcciones en dB.
     */
    async runCalibration(onProgress) {
      if (this.isRunning) {
        throw new Error('Ya hay una calibración en curso.');
      }

      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        throw new Error('Tu navegador o contexto actual no permite acceder al micrófono (usa HTTPS o localhost).');
      }

      this.isRunning = true;
      this.abortFlag = false;

      try {
        const ctx = this.audioEngine.init();

        // Solicitamos micrófono sin filtros automáticos de voz
        this.stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: false,
            noiseSuppression: false,
            autoGainControl: false
          }
        });

        this.micSource = ctx.createMediaStreamSource(this.stream);
        this.analyser = ctx.createAnalyser();
        this.analyser.fftSize = 4096;
        this.analyser.smoothingTimeConstant = 0.55;

        // Conectamos solo al AnalyserNode (NUNCA al destination para evitar acople/retroalimentación)
        this.micSource.connect(this.analyser);

        // Emitimos ruido rosa moderado por la bocina
        this.audioEngine.startPinkNoise(0.40);

        const binCount = this.analyser.frequencyBinCount;
        const freqData = new Float32Array(binCount);
        const sampleRate = ctx.sampleRate;
        const bandAccumDb = new Array(ISO_BANDS.length).fill(0);
        let frameSamples = 0;

        // Esperamos 350 ms para estabilizar el ruido antes de promediar
        await this.sleep(350);

        const measureStart = performance.now();
        const measureWindowMs = DURATION_MS - 350;

        while (!this.abortFlag) {
          const elapsed = performance.now() - measureStart;
          const progress = Math.min(1, elapsed / measureWindowMs);

          this.analyser.getFloatFrequencyData(freqData);
          const bandEnergies = this.measureIsoBandsDb(freqData, sampleRate, this.analyser.fftSize);

          for (let b = 0; b < ISO_BANDS.length; b += 1) {
            bandAccumDb[b] += bandEnergies[b];
          }
          frameSamples += 1;

          if (onProgress) {
            const secondsLeft = Math.max(0, ((measureWindowMs - elapsed) / 1000)).toFixed(1);
            onProgress(progress, secondsLeft);
          }

          if (elapsed >= measureWindowMs) {
            break;
          }
          await this.sleep(80);
        }

        if (this.abortFlag) {
          throw new Error('Calibración cancelada por el usuario.');
        }

        if (frameSamples === 0) {
          throw new Error('No se pudieron capturar muestras de audio del micrófono.');
        }

        const avgBandsDb = bandAccumDb.map((sum) => sum / frameSamples);
        const corrections = this.computeSafeCorrections(avgBandsDb);

        return {
          measuredBandsDb: avgBandsDb.map((v) => Number(v.toFixed(1))),
          correctionsDb: corrections
        };
      } finally {
        this.cleanup();
      }
    }

    cancel() {
      this.abortFlag = true;
      this.cleanup();
    }

    cleanup() {
      this.audioEngine.stopPinkNoise();

      if (this.micSource) {
        try {
          this.micSource.disconnect();
        } catch (_) {
          // Ignorado
        }
        this.micSource = null;
      }

      if (this.analyser) {
        try {
          this.analyser.disconnect();
        } catch (_) {
          // Ignorado
        }
        this.analyser = null;
      }

      if (this.stream) {
        this.stream.getTracks().forEach((track) => track.stop());
        this.stream = null;
      }

      this.isRunning = false;
    }

    /**
     * Calcula la energía promedio (en dB) de cada banda ISO usando ventanas de 1/3 de octava.
     */
    measureIsoBandsDb(freqDataDb, sampleRate, fftSize) {
      const binWidth = sampleRate / fftSize;
      const results = new Array(ISO_BANDS.length).fill(-90);

      for (let b = 0; b < ISO_BANDS.length; b += 1) {
        const fc = ISO_BANDS[b];
        const lowHz = fc * 0.78;
        const highHz = fc * 1.26;
        const startBin = Math.max(1, Math.floor(lowHz / binWidth));
        const endBin = Math.min(freqDataDb.length - 1, Math.ceil(highHz / binWidth));

        let linearSum = 0;
        let count = 0;
        for (let bin = startBin; bin <= endBin; bin += 1) {
          const dbVal = Number.isFinite(freqDataDb[bin]) ? freqDataDb[bin] : -100;
          linearSum += Math.pow(10, dbVal / 10);
          count += 1;
        }
        const avgLinear = count > 0 ? linearSum / count : 1e-10;
        results[b] = 10 * Math.log10(Math.max(1e-10, avgLinear));
      }

      return results;
    }

    /**
     * Calcula la corrección inversa al 50% usando 500 Hz - 2 kHz como referencia 0 dB.
     * Ignora estrictamente cualquier banda < 125 Hz (índices 0 y 1).
     */
    computeSafeCorrections(avgBandsDb) {
      // Índices de 500 Hz (4), 1000 Hz (5), 2000 Hz (6)
      const refDb = (avgBandsDb[4] + avgBandsDb[5] + avgBandsDb[6]) / 3;

      return ISO_BANDS.map((freq, idx) => {
        if (freq < 125) {
          return 0.0;
        }
        const deltaDb = avgBandsDb[idx] - refDb;
        const rawCorrection = -0.5 * deltaDb;
        const clamped = Math.max(-MAX_CORRECTION_DB, Math.min(MAX_CORRECTION_DB, rawCorrection));
        return Math.round(clamped * 2) / 2;
      });
    }

    sleep(ms) {
      return new Promise((resolve) => setTimeout(resolve, ms));
    }
  }

  globalScope.MicCalibrator = MicCalibrator;
})(typeof window !== 'undefined' ? window : globalThis);
