/**
 * autoEqParser.js
 * Parser ligero en JavaScript puro para curvas paramétricas AutoEQ / REW (.txt).
 * Convierte filtros paramétricos estándar (`Filter N: ON PK Fc ... Gain ... Q ...`)
 * evaluando su respuesta biquad combinada sobre las 10 bandas ISO de OpenSpeaker EQ
 * (31 Hz – 16 kHz) con límites seguros de [-12, 12] dB.
 */

(function (globalScope) {
  'use strict';

  const DEFAULT_ISO_BANDS = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];
  const SAMPLE_RATE_HZ = 48000;

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  function roundToHalfDb(value) {
    const rounded = Math.round(value * 2) / 2;
    return rounded === 0 ? 0 : rounded;
  }

  function parseLocaleNumber(str) {
    if (typeof str !== 'string') return NaN;
    return Number(str.trim().replace(',', '.'));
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

  function evalPeakingDb(freq, fc, q, gainDb, fs) {
    const safeFc = clamp(fc, 10, fs * 0.48);
    const safeQ = clamp(q || 1.414, 0.1, 25);
    const A = Math.pow(10, gainDb / 40);
    const w0 = (2 * Math.PI * safeFc) / fs;
    const alpha = Math.sin(w0) / (2 * safeQ);
    const b0 = 1 + alpha * A;
    const b1 = -2 * Math.cos(w0);
    const b2 = 1 - alpha * A;
    const a0 = 1 + alpha / A;
    const a1 = -2 * Math.cos(w0);
    const a2 = 1 - alpha / A;
    return evalBiquadMagnitudeDb(freq, fs, b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0);
  }

  function evalShelfDb(freq, fc, q, gainDb, type, fs) {
    const safeFc = clamp(fc, 10, fs * 0.48);
    const s = clamp(q || 0.707, 0.2, 2.0);
    const A = Math.pow(10, gainDb / 40);
    const w0 = (2 * Math.PI * safeFc) / fs;
    const cosW0 = Math.cos(w0);
    const sinW0 = Math.sin(w0);
    const sqrtTerm = Math.max(0.01, (A + 1 / A) * (1 / s - 1) + 2);
    const alpha = (sinW0 / 2) * Math.sqrt(sqrtTerm);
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

  /**
   * Parsea un archivo de texto AutoEQ / Equalizer APO / REW.
   * @param {string} rawText
   */
  function parseAutoEqText(rawText) {
    const text = String(rawText || '');
    const lines = text.split(/\r?\n/);

    let preampDb = null;
    const activeFilters = [];
    let skippedDisabled = 0;

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line || line.startsWith('#') || line.startsWith(';')) {
        continue;
      }

      const preampMatch = /^Preamp\s*:\s*([-+]?\d+(?:[.,]\d+)?)\s*(?:dB)?/i.exec(line);
      if (preampMatch) {
        const val = parseLocaleNumber(preampMatch[1]);
        if (Number.isFinite(val)) {
          preampDb = val;
        }
        continue;
      }

      // Soporta formatos de AutoEQ y REW:
      // Filter 1: ON PK Fc 125 Hz Gain -3.5 dB Q 1.41
      // Filter: ON LSC Fc 105 Hz Gain 4.0 dB Q 0.70
      const filterMatch = /^Filter(?:\s+\d+)?\s*:\s*(ON|OFF)\s+([A-Z0-9_]+)\s+Fc\s+(\d+(?:[.,]\d+)?)\s*(?:Hz)?\s+Gain\s+([-+]?\d+(?:[.,]\d+)?)\s*(?:dB)?(?:\s+Q\s+(\d+(?:[.,]\d+)?))?/i.exec(line);
      if (filterMatch) {
        const state = filterMatch[1].toUpperCase();
        const type = filterMatch[2].toUpperCase();
        const fc = parseLocaleNumber(filterMatch[3]);
        const gainDb = parseLocaleNumber(filterMatch[4]);
        const q = filterMatch[5] ? parseLocaleNumber(filterMatch[5]) : (type.startsWith('L') || type.startsWith('H') ? 0.707 : 1.414);

        if (state !== 'ON' || type === 'NO' || type === 'NONE') {
          skippedDisabled += 1;
          continue;
        }

        if (Number.isFinite(fc) && fc > 0 && Number.isFinite(gainDb)) {
          activeFilters.push({
            type,
            fc,
            gainDb,
            q: Number.isFinite(q) && q > 0 ? q : 1.414
          });
        }
      }
    }

    return {
      preampDb,
      filters: activeFilters,
      skippedDisabled
    };
  }

  /**
   * Evalúa los filtros paramétricos sobre las 10 bandas ISO estándar de OpenSpeaker EQ.
   * @param {string} rawText
   * @param {number[]} [bandsHz]
   */
  function parseAutoEqAndProject(rawText, bandsHz) {
    const bands = Array.isArray(bandsHz) && bandsHz.length === 10
      ? bandsHz
      : DEFAULT_ISO_BANDS;

    const parsed = parseAutoEqText(rawText);
    if (parsed.filters.length === 0) {
      return {
        valid: false,
        error: 'No se encontraron filtros válidos (`Filter N: ON PK Fc ... Gain ... Q ...`) en el archivo .txt.',
        bands10: new Array(10).fill(0),
        filterCount: 0,
        preampDb: parsed.preampDb
      };
    }

    const rawBandsDb = bands.map((freq) => {
      let totalDb = 0;
      for (const flt of parsed.filters) {
        if (Math.abs(flt.gainDb) < 0.01) continue;
        if (flt.type === 'LS' || flt.type === 'LSC' || flt.type === 'LSQ' || flt.type === 'LOW_SHELF') {
          totalDb += evalShelfDb(freq, flt.fc, flt.q, flt.gainDb, 'low', SAMPLE_RATE_HZ);
        } else if (flt.type === 'HS' || flt.type === 'HSC' || flt.type === 'HSQ' || flt.type === 'HIGH_SHELF') {
          totalDb += evalShelfDb(freq, flt.fc, flt.q, flt.gainDb, 'high', SAMPLE_RATE_HZ);
        } else {
          totalDb += evalPeakingDb(freq, flt.fc, flt.q, flt.gainDb, SAMPLE_RATE_HZ);
        }
      }
      return clamp(roundToHalfDb(totalDb), -12, 12);
    });

    return {
      valid: true,
      error: null,
      bands10: rawBandsDb,
      filterCount: parsed.filters.length,
      skippedDisabled: parsed.skippedDisabled,
      preampDb: parsed.preampDb
    };
  }

  const api = {
    parseAutoEqText,
    parseAutoEqAndProject
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  if (typeof globalScope !== 'undefined') {
    globalScope.OpenSpeakerAutoEqParser = api;
  }
})(typeof window !== 'undefined' ? window : globalThis);
