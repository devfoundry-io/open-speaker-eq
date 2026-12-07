/**
 * eqCalculator.js
 * Motor matemático DSP puro (sin dependencias) para Open Speaker EQ.
 * Idéntico al algoritmo implementado en Kotlin (EqCalculator.kt).
 *
 * Incluye los 3 perfiles genéricos embebidos para que la PWA funcione
 * también al abrir index.html directamente desde disco (protocolo file://).
 */

(function (globalScope) {
  'use strict';

  /** 10 bandas ISO estándar en Hz */
  const ISO_BANDS_HZ = Object.freeze([31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]);

  /** Factor de calidad Q fijo para filtros peaking */
  const EQ_FILTER_Q = 1.414;

  /** Constantes de corte HPF según tipo de gabinete */
  const ENCLOSURE_HPF_FACTOR = Object.freeze({
    passive_radiator_compact: 1.00,
    bass_reflex_plastic: 0.95,
    bass_reflex_plastic_large: 0.90
  });

  /** Presets de uso (desplazamientos en dB sumados a la curva base) */
  const USE_PRESETS = Object.freeze({
    flat_target: {
      id: 'flat_target',
      label: 'Corrección Base',
      offsets: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
    },
    music: {
      id: 'music',
      label: 'Música Balanceada',
      offsets: [0, 1.0, 1.5, -0.5, 0, 0, 0.5, 1.0, 1.5, 1.0]
    },
    voice: {
      id: 'voice',
      label: 'Voz / Podcast',
      offsets: [-3.0, -3.0, -2.0, -1.0, 1.5, 2.5, 3.0, 1.5, -1.0, -2.0]
    },
    cinema: {
      id: 'cinema',
      label: 'Cine / Diálogos',
      offsets: [-1.0, 1.0, 1.5, -1.5, 1.0, 2.0, 2.5, 1.5, 0.5, 0]
    },
    bass_safe: {
      id: 'bass_safe',
      label: 'Graves Seguros',
      offsets: [0, 1.5, 3.0, 1.0, -0.5, 0, 0, 0.5, 1.0, 0.5]
    },
    'night-dialogue': {
      id: 'night-dialogue',
      label: 'Modo Noche / Diálogos',
      offsets: [0, -4.0, -2.5, -2.0, 0, 0, 3.0, 2.0, 0, 0]
    }
  });

  /** Perfiles genéricos embebidos (respaldo automático si fetch() falla en file://) */
  const EMBEDDED_SPEAKERS = Object.freeze([
    {
      id: 'cat-compact-passive-radiator',
      model_name: 'Bocina portátil compacta con radiadores pasivos (ej. tipo Charge 3 genérica)',
      brand: 'Genérica (Categoría Base)',
      category: 'compact_portable',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación acústica comunitaria para gabinetes portátiles compactos de plástico con radiadores pasivos laterales (sin ficha oficial verificada).',
      claimed_pmpo_label: 'Etiquetas comerciales comunes: 20W–50W (a menudo copian fichas ajenas)',
      model_aliases: [
        'Bocina tipo Charge 3 (genérica)',
        'Clon tipo Charge 3+',
        'Clon tipo Charge 3 Mini',
        'Bocina cilíndrica Bluetooth con radiadores laterales'
      ],
      specs: {
        freq_min_hz: 100,
        freq_max_hz: 14000,
        impedance_ohms: 4,
        power_rms_watts: 6,
        power_peak_watts: 10,
        sensitivity_db: null,
        driver_type: 'full_range',
        enclosure_type: 'passive_radiator_compact'
      },
      connections: ['bluetooth', 'aux', 'usb', 'microsd'],
      notes: 'Las cajas falsas o réplicas suelen copiar especificaciones originales (65 Hz–20 kHz, 2x50 mm, 20 W RMS) sin cumplirlas físicamente. Este perfil protege los conos pequeños cortando subgraves bajo 100 Hz y suavizando resonancias plásticas en 250 Hz y estridencia en 2–4 kHz.'
    },
    {
      id: 'cat-tower-subwoofer',
      model_name: 'Torre de sonido económica con subwoofer (genérica)',
      brand: 'Genérica (Categoría Base)',
      category: 'tower_subwoofer',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación acústica comunitaria para torres multimedia económicas de gabinete plástico Bass-Reflex vendidas en El Salvador y Latinoamérica.',
      claimed_pmpo_label: 'Etiquetas comerciales comunes: 1500W–5000W PMPO (marketing, ignorado en DSP)',
      model_aliases: [
        'Torre Bluetooth con luces LED y radio FM',
        'Torre estilo Kimiso KMS (sin ficha verificada)',
        'Torre estilo GTS con subwoofer (sin ficha verificada)',
        'Torre Single Electronics / Multimedia Speaker System'
      ],
      specs: {
        freq_min_hz: 65,
        freq_max_hz: 16000,
        impedance_ohms: 4,
        power_rms_watts: 20,
        power_peak_watts: 35,
        sensitivity_db: null,
        driver_type: '2_way_woofer_tweeter',
        enclosure_type: 'bass_reflex_plastic'
      },
      connections: ['bluetooth', 'aux', 'usb', 'microsd', 'fm', 'mic_in'],
      notes: 'Las cifras PMPO impresas en cajas locales son publicidad y no representan potencia real. Se estima un amplificador Clase D de ~20 W RMS totales con tendencia a resonar en 250 Hz y presentar agudos duros alrededor de 4 kHz.'
    },
    {
      id: 'cat-party-trolley',
      model_name: 'Bocina portátil grande tipo trolley de fiesta (genérica)',
      brand: 'Genérica (Categoría Base)',
      category: 'party_trolley',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación acústica comunitaria para cabinas portátiles grandes con ruedas y batería interna de 8 a 12 pulgadas (sin ficha técnica verificada).',
      claimed_pmpo_label: 'Etiquetas comerciales comunes: 3000W–10000W PMPO (marketing, ignorado en DSP)',
      model_aliases: [
        'Bocina tipo trolley con ruedas y asa',
        'Bocina grande estilo Hopestar fiesta (sin ficha verificada)',
        'Karaoke Speaker / Wireless Party Speaker'
      ],
      specs: {
        freq_min_hz: 55,
        freq_max_hz: 16500,
        impedance_ohms: 4,
        power_rms_watts: 35,
        power_peak_watts: 60,
        sensitivity_db: null,
        driver_type: '2_way_woofer_tweeter',
        enclosure_type: 'bass_reflex_plastic_large'
      },
      connections: ['bluetooth', 'aux', 'usb', 'mic_in'],
      notes: 'Diseñada para alto volumen en exteriores, pero con gabinete plástico grande que suele presentar pico medio-grave en 250 Hz y tweeter piezoeléctrico o de compresión agresivo en 4 kHz.'
    },
    {
      id: 'amazon-echo-show-5-2021',
      model_name: 'Amazon Echo Show 5 (2.ª gen, 2021)',
      brand: 'Amazon',
      category: 'compact_portable',
      is_generic_category_profile: false,
      confidence_level: 'estimado',
      data_source: 'Estimación física acústica para transductor único de 1.65 pulgadas (42 mm) orientado hacia atrás/abajo en gabinete compacto de escritorio (sin cámara anecoica).',
      claimed_pmpo_label: null,
      model_aliases: [
        'Alexa',
        'Echo Show 5',
        'Echo Show 5 2021',
        'Echo Show 2da gen',
        'Amazon Alexa 5'
      ],
      specs: {
        freq_min_hz: 100,
        freq_max_hz: 15000,
        impedance_ohms: 4,
        power_rms_watts: 4,
        power_peak_watts: 8,
        sensitivity_db: null,
        driver_type: 'full_range',
        enclosure_type: 'passive_radiator_compact'
      },
      connections: ['bluetooth'],
      channel_mode: 'mono',
      bluetooth_keywords: ['Echo Show', 'Echo Show 5'],
      base_eq_gains: [-5.0, -3.5, 1.5, -2.5, -1.0, -0.5, 0.0, 1.0, 2.0, 2.5],
      notes: 'Curva base calculada por física acústica del driver de 42 mm y orientación trasera/inferior (sin cámara anecoica), lista para ajuste fino. Dispositivo MONO: mantén el Expansor Estéreo en neutro (100%) para evitar cancelación de fase. El HPF estricto en 100 Hz protege el cono y evita vibración del chasis.'
    },
    {
      id: 'generic-hm-805',
      model_name: 'Bocina portátil HM 805 (genérica)',
      brand: 'Genérica / OEM',
      category: 'compact_portable',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación física acústica para bocina compacta OEM sin curva anecoica publicada y con posibles variaciones de driver entre lotes.',
      claimed_pmpo_label: 'Cifras PMPO de caja ignoradas en DSP (solo estimación física conservadora)',
      model_aliases: [
        'HM 805',
        'HM-805',
        'HM805',
        'Bocina HM 805',
        'Parlante HM805'
      ],
      specs: {
        freq_min_hz: 90,
        freq_max_hz: 15000,
        impedance_ohms: 4,
        power_rms_watts: 5,
        power_peak_watts: 8,
        sensitivity_db: null,
        driver_type: 'full_range',
        enclosure_type: 'passive_radiator_compact'
      },
      connections: ['bluetooth', 'aux', 'usb', 'microsd'],
      channel_mode: 'stereo',
      bluetooth_keywords: ['HM 805', 'HM-805', 'HM805'],
      base_eq_gains: [-3.0, -1.5, 1.5, -2.0, 0.0, 0.0, -1.5, -1.0, 1.5, 2.0],
      notes: 'Curva base estimada por tamaño de gabinete plástico portátil (sin potencia RMS certificada ni medición anecoica). Al existir variaciones de fabricación en el modelo HM 805, se recomienda afinar las bandas de 125 Hz y 2 kHz usando el botón A/B o el calibrador de micrófono.'
    }
  ]);

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  function roundToHalfDb(value) {
    const rounded = Math.round(value * 2) / 2;
    return rounded === 0 ? 0 : rounded;
  }

  function findBandIndex(freqHz) {
    return ISO_BANDS_HZ.indexOf(freqHz);
  }

  function bellWeight(freqHz, centerHz, sigmaOctaves) {
    const octDist = Math.log2(Math.max(1, freqHz) / Math.max(1, centerHz));
    return Math.exp(-0.5 * Math.pow(octDist / sigmaOctaves, 2));
  }

  /**
   * Calcula la curva DSP completa a partir de las especificaciones físicas de la bocina,
   * el preset activo, ajustes manuales, calibración y efectos seguros (Bajos, Claridad Vocal, Nivelador).
   */
  function calculateDspProfile(speaker, options) {
    const opts = options || {};
    const specs = (speaker && speaker.specs) ? speaker.specs : EMBEDDED_SPEAKERS[0].specs;

    const fMin = clamp(Number(specs.freq_min_hz) || 100, 30, 300);
    const fMax = clamp(Number(specs.freq_max_hz) || 14000, 8000, 24000);
    const pRms = clamp(Number(specs.power_rms_watts) || 6, 1, 500);
    const driverType = specs.driver_type || 'full_range';
    const enclosureType = specs.enclosure_type || 'passive_radiator_compact';

    const preset = USE_PRESETS[opts.presetId] || USE_PRESETS.flat_target;
    const isNightDialogue = preset.id === 'night-dialogue';

    // 1. Corte pasa-altos (HPF 24 dB/oct = 2 filtros Butterworth Q=0.707 en serie)
    const kEnclosure = ENCLOSURE_HPF_FACTOR[enclosureType] ?? 1.00;
    const baseHpfHz = Math.round(fMin * kEnclosure);
    const hpfHz = isNightDialogue
      ? Math.max(110, Math.round(fMin * 1.25))
      : baseHpfHz;

    const rawBase = new Array(ISO_BANDS_HZ.length).fill(0);

    // 2. Atenuación progresiva por debajo de fMin para proteger la excursión del cono
    for (let i = 0; i < ISO_BANDS_HZ.length; i += 1) {
      const freq = ISO_BANDS_HZ[i];
      if (freq < fMin) {
        const octavesBelow = Math.log2(fMin / freq);
        rawBase[i] += clamp(-6 * octavesBelow, -12, 0);
      }
    }

    // 3. Compensación de punch en la banda >= fMin más cercana a 1.25 * fMin
    const targetPunchHz = 1.25 * fMin;
    let punchBandIndex = -1;
    let smallestDist = Infinity;
    for (let i = 0; i < ISO_BANDS_HZ.length; i += 1) {
      const freq = ISO_BANDS_HZ[i];
      if (freq >= fMin) {
        const dist = Math.abs(freq - targetPunchHz);
        if (dist < smallestDist) {
          smallestDist = dist;
          punchBandIndex = i;
        }
      }
    }
    if (punchBandIndex !== -1) {
      let punchDb = clamp(1.5 + 0.08 * pRms, 0, 3.0);
      if (pRms < 10) {
        punchDb = Math.min(punchDb, 2.0);
      }
      rawBase[punchBandIndex] += punchDb;
    }

    // 4. Atenuación de resonancia de caja plástica
    const idx250 = findBandIndex(250);
    const idx500 = findBandIndex(500);
    if (enclosureType === 'passive_radiator_compact' || enclosureType === 'bass_reflex_plastic') {
      rawBase[idx250] -= 2.0;
      rawBase[idx500] -= 1.0;
    } else if (enclosureType === 'bass_reflex_plastic_large') {
      rawBase[idx250] -= 1.5;
    }

    // 5. Control de estridencia en medios-altos
    const idx2k = findBandIndex(2000);
    const idx4k = findBandIndex(4000);
    if (driverType === 'full_range') {
      rawBase[idx2k] -= 1.5;
      rawBase[idx4k] -= 2.0;
    } else if (driverType === '2_way_woofer_tweeter') {
      rawBase[idx2k] -= 1.0;
      rawBase[idx4k] -= 2.5;
    }

    // 6. Compensación de agudos según extensión superior (fMax)
    const idx8k = findBandIndex(8000);
    const idx16k = findBandIndex(16000);
    rawBase[idx8k] += (fMax <= 15000) ? 2.0 : 1.0;
    rawBase[idx16k] += (fMax >= 16000) ? 1.0 : 0.0;

    // 7a. Curva base redondeada a 0.5 dB (usa base_eq_gains validada si el perfil la declara)
    const hasCustomBaseEq = speaker && Array.isArray(speaker.base_eq_gains) && speaker.base_eq_gains.length === ISO_BANDS_HZ.length;
    const baseGains = hasCustomBaseEq
      ? speaker.base_eq_gains.map((g) => clamp(roundToHalfDb(Number(g) || 0), -5.0, 4.5))
      : rawBase.map((g) => clamp(roundToHalfDb(g), -12, 12));

    const userOffsets = Array.isArray(opts.userOffsetsDb) && opts.userOffsetsDb.length === 10
      ? opts.userOffsetsDb
      : new Array(10).fill(0);
    const micOffsets = Array.isArray(opts.micOffsetsDb) && opts.micOffsetsDb.length === 10
      ? opts.micOffsetsDb
      : new Array(10).fill(0);

    // 7b. Curva de las 10 bandas ISO (Base + Preset + Manual + Mic)
    const finalGains = baseGains.map((baseVal, i) => {
      const combined = baseVal + (preset.offsets[i] || 0) + (Number(userOffsets[i]) || 0) + (Number(micOffsets[i]) || 0);
      return clamp(roundToHalfDb(combined), -12, 12);
    });

    // 8. Efectos DSP seguros
    // 8a. Refuerzo de Bajos Seguro: centrado en ~1.35 * fMin entre [80, 160] Hz, 0 a +6.0 dB
    const bassBoostPct = clamp(Number(opts.bassBoostPct) || 0, 0, 100);
    const safeBassHz = Math.round(clamp(1.35 * fMin, 80, 160));
    const safeBassGainDb = roundToHalfDb((bassBoostPct / 100) * 6.0);

    // 8b. Claridad Vocal: refuerzo entre 1 kHz y 3 kHz (0 a +4.5 dB) + limpieza en 250 Hz (-1.5 dB)
    const vocalClarityPct = clamp(Number(opts.vocalClarityPct) || 0, 0, 100);
    const vocalClarityBoostDb = roundToHalfDb((vocalClarityPct / 100) * 4.5);
    const vocalClarityCutDb = roundToHalfDb(-(vocalClarityPct / 100) * 1.5);

    // 8c. Volumen Inteligente / Nivelador: makeup controlado 0 a +5.0 dB (antes del limitador)
    const safeLoudnessPct = clamp(Number(opts.safeLoudnessPct) || 0, 0, 100);
    const safeLoudnessGainDb = roundToHalfDb((safeLoudnessPct / 100) * 5.0);

    // 8d. Graves Psicoacústicos (síntesis de 2.º y 3.er armónico en 110–280 Hz fuera del hilo principal)
    const psychoBassPct = clamp(Number(opts.psychoBassPct) || 0, 0, 100);
    const psychoBassMix = Number(((psychoBassPct / 100) * 0.52).toFixed(3));
    const psychoBassLowHz = Math.max(50, Math.min(68, Math.round(fMin * 0.56)));
    const psychoBassHighHz = Math.max(110, Math.min(130, Math.round(fMin * 1.15)));
    const psychoBassHeadroomDb = psychoBassPct > 0
      ? roundToHalfDb((psychoBassPct / 100) * 3.0)
      : 0;

    // Tono fino opcional (shelves legacy para compatibilidad con perfiles guardados)
    const bassShelfDb = clamp(Number(opts.bassDb) || 0, -6, 6);
    const trebleShelfDb = clamp(Number(opts.trebleDb) || 0, -6, 6);

    // Contribución combinada por banda (usada para cálculo preciso de headroom y exportadores de PC)
    const effectBandOffsets = ISO_BANDS_HZ.map((freq) => {
      let delta = 0;
      if (safeBassGainDb > 0 && freq >= Math.max(60, hpfHz * 0.8)) {
        delta += safeBassGainDb * bellWeight(freq, safeBassHz, 0.55);
      }
      if (vocalClarityPct > 0) {
        delta += vocalClarityCutDb * bellWeight(freq, 250, 0.45);
        delta += vocalClarityBoostDb * bellWeight(freq, 1750, 0.72);
      }
      return roundToHalfDb(delta);
    });

    const combinedGains = finalGains.map((g, i) => clamp(roundToHalfDb(g + effectBandOffsets[i]), -12, 12));

    // 9. Pre-Ganancia segura anti-clipping (incluye Safe Bass Boost, Graves Psicoacústicos, Claridad Vocal y shelves)
    let maxBandBoost = Math.max(0, ...finalGains);
    if (
      safeBassGainDb > 0 ||
      vocalClarityBoostDb > 0 ||
      psychoBassHeadroomDb > 0 ||
      bassShelfDb > 0 ||
      trebleShelfDb > 0
    ) {
      let peakAtSafeBass = safeBassGainDb;
      let nearestIdx = 0;
      let minBassDist = Infinity;
      ISO_BANDS_HZ.forEach((f, idx) => {
        const d = Math.abs(f - safeBassHz);
        if (d < minBassDist) {
          minBassDist = d;
          nearestIdx = idx;
        }
      });
      peakAtSafeBass += Math.max(0, finalGains[nearestIdx] || 0) + Math.max(0, bassShelfDb);

      const peakAtPsychoBass = psychoBassHeadroomDb > 0
        ? psychoBassHeadroomDb + Math.max(0, combinedGains[2] || 0, combinedGains[3] || 0)
        : 0;
      const peakAtVocal = vocalClarityBoostDb + Math.max(0, finalGains[5] || 0, finalGains[6] || 0);
      const peakAtShelfLow = Math.max(0, bassShelfDb) + Math.max(0, finalGains[1] || 0, finalGains[2] || 0);
      const peakAtShelfHigh = Math.max(0, trebleShelfDb) + Math.max(0, finalGains[8] || 0, finalGains[9] || 0);

      maxBandBoost = Math.max(
        maxBandBoost,
        ...combinedGains,
        peakAtSafeBass,
        peakAtPsychoBass,
        peakAtVocal,
        peakAtShelfLow,
        peakAtShelfHigh
      );
    }

    const preGainDb = -roundToHalfDb(maxBandBoost + 1.0);
    const preGainLinear = Math.pow(10, preGainDb / 20);

    // 10. Parámetros del limitador protector y compresor suave
    let limiterThresholdDb = -1.0;
    if (pRms <= 10) {
      limiterThresholdDb = -3.0;
    } else if (pRms <= 40) {
      limiterThresholdDb = -2.0;
    }
    if (isNightDialogue) {
      limiterThresholdDb = Math.min(limiterThresholdDb, -3.0);
    }

    const baseCompRatio = Number((1.0 + (safeLoudnessPct / 100) * 1.8).toFixed(2));
    const compressor = {
      enabled: isNightDialogue || safeLoudnessPct > 0,
      thresholdDb: isNightDialogue ? -24.0 : -22.0,
      ratio: isNightDialogue ? Math.max(1.8, baseCompRatio) : baseCompRatio,
      makeupDb: safeLoudnessGainDb
    };

    const limiter = {
      thresholdDb: limiterThresholdDb,
      ratio: 20,
      attackSec: 0.003,
      releaseSec: 0.15,
      kneeDb: 0
    };

    return {
      bandsHz: ISO_BANDS_HZ,
      qFactor: EQ_FILTER_Q,
      hpfHz,
      hpfQ: 0.707,
      baseGains,
      presetId: preset.id,
      presetOffsets: preset.offsets,
      nightMode: isNightDialogue,
      finalGains,
      combinedGains,
      effectBandOffsets,
      effects: {
        bassBoostPct,
        safeBassHz,
        safeBassGainDb,
        vocalClarityPct,
        vocalClarityBoostDb,
        vocalClarityCutDb,
        safeLoudnessPct,
        safeLoudnessGainDb
      },
      psychoBass: {
        pct: psychoBassPct,
        mix: psychoBassMix,
        lowHz: psychoBassLowHz,
        highHz: psychoBassHighHz,
        fMinHz: fMin,
        headroomDb: psychoBassHeadroomDb
      },
      compressor,
      preGainDb,
      preGainLinear,
      limiter
    };
  }

  /**
   * Compara el perfil DSP activo (A) frente a un segundo perfil de bocina (B)
   * devolviendo diferencias exactas en HPF (Hz), Pre-Ganancia (dB) y diferencia tonal dominante.
   */
  function compareDspProfiles(activeSpeaker, activeDsp, compareSpeaker, options) {
    if (!activeSpeaker || !activeDsp || !compareSpeaker) {
      return null;
    }
    const opts = options || {};
    const compareDsp = calculateDspProfile(compareSpeaker, {
      presetId: opts.presetId || activeDsp.presetId || 'flat_target'
    });

    const hpfDiffHz = Math.round(activeDsp.hpfHz - compareDsp.hpfHz);
    const preGainDiffDb = Number((activeDsp.preGainDb - compareDsp.preGainDb).toFixed(1));

    let dominantIdx = 0;
    let maxAbsDelta = -1;
    let dominantDeltaDb = 0;
    for (let i = 0; i < ISO_BANDS_HZ.length; i += 1) {
      const aGain = Number((activeDsp.finalGains && activeDsp.finalGains[i]) || 0);
      const bGain = Number((compareDsp.finalGains && compareDsp.finalGains[i]) || 0);
      const delta = Number((aGain - bGain).toFixed(1));
      const absDelta = Math.abs(delta);
      if (absDelta > maxAbsDelta) {
        maxAbsDelta = absDelta;
        dominantIdx = i;
        dominantDeltaDb = delta;
      }
    }

    const dominantFreqHz = ISO_BANDS_HZ[dominantIdx];
    const freqLabel = dominantFreqHz >= 1000 ? `${dominantFreqHz / 1000} kHz` : `${dominantFreqHz} Hz`;

    let hpfText = `0 Hz (idéntico: ${activeDsp.hpfHz} Hz)`;
    if (hpfDiffHz > 0) {
      hpfText = `+${hpfDiffHz} Hz (A corta ${hpfDiffHz} Hz más arriba)`;
    } else if (hpfDiffHz < 0) {
      hpfText = `${hpfDiffHz} Hz (B corta ${Math.abs(hpfDiffHz)} Hz más arriba)`;
    }

    let preGainText = `0.0 dB (idéntica: ${activeDsp.preGainDb.toFixed(1)} dB)`;
    if (preGainDiffDb < 0) {
      preGainText = `${preGainDiffDb.toFixed(1)} dB (A exige ${Math.abs(preGainDiffDb).toFixed(1)} dB más margen)`;
    } else if (preGainDiffDb > 0) {
      preGainText = `+${preGainDiffDb.toFixed(1)} dB (B exige ${preGainDiffDb.toFixed(1)} dB más margen)`;
    }

    let tonalSummary = '';
    if (Math.abs(dominantDeltaDb) < 0.1 && hpfDiffHz === 0) {
      tonalSummary = `Curvas equivalentes con corte común en ${activeDsp.hpfHz} Hz.`;
    } else {
      const bandPhrase = dominantDeltaDb < 0
        ? `El perfil A atenúa ${dominantDeltaDb.toFixed(1)} dB más en ${freqLabel}`
        : (dominantDeltaDb > 0
          ? `El perfil A refuerza +${dominantDeltaDb.toFixed(1)} dB más en ${freqLabel}`
          : `Misma respuesta por banda entre A y B`);
      const hpfPhrase = hpfDiffHz > 0
        ? `y protege ${hpfDiffHz} Hz más arriba en graves.`
        : (hpfDiffHz < 0
          ? `y corta ${Math.abs(hpfDiffHz)} Hz más abajo en graves.`
          : `con el mismo corte HPF (${activeDsp.hpfHz} Hz).`);
      tonalSummary = `${bandPhrase} ${hpfPhrase}`;
    }

    return {
      compareSpeaker,
      compareDsp,
      hpfDiffHz,
      preGainDiffDb,
      dominantFreqHz,
      dominantDeltaDb,
      hpfText,
      preGainText,
      tonalSummary
    };
  }

  /**
   * Busca bocinas por modelo, marca o alias locales.
   */
  function searchSpeakers(speakers, query) {
    const cleanQuery = (query || '').trim().toLowerCase();
    if (!cleanQuery) {
      return speakers.slice();
    }
    return speakers.filter((spk) => {
      const haystack = [
        spk.model_name || '',
        spk.brand || '',
        spk.category || '',
        spk.claimed_pmpo_label || '',
        ...(Array.isArray(spk.model_aliases) ? spk.model_aliases : []),
        ...(Array.isArray(spk.bluetooth_keywords) ? spk.bluetooth_keywords : [])
      ].join(' ').toLowerCase();
      return haystack.includes(cleanQuery);
    });
  }

  /**
   * Valida los datos ingresados manualmente antes de construir un perfil.
   */
  function validateManualSpeakerInput(input) {
    const errors = [];
    const modelName = (input.model_name || '').trim();
    const brand = (input.brand || '').trim();
    const fMin = Number(input.freq_min_hz);
    const fMax = Number(input.freq_max_hz);
    const pRms = Number(input.power_rms_watts);
    const impedance = Number(input.impedance_ohms);

    if (modelName.length < 3) {
      errors.push('El nombre descriptivo de la bocina debe tener al menos 3 caracteres.');
    }
    if (brand.length < 2) {
      errors.push('La marca o etiqueta (ej. "Genérica") debe tener al menos 2 caracteres.');
    }
    if (!Number.isFinite(fMin) || fMin < 30 || fMin > 300) {
      errors.push('La frecuencia mínima debe estar entre 30 Hz y 300 Hz.');
    }
    if (!Number.isFinite(fMax) || fMax < 8000 || fMax > 24000) {
      errors.push('La frecuencia máxima debe estar entre 8000 Hz y 24000 Hz.');
    }
    if (Number.isFinite(fMin) && Number.isFinite(fMax) && fMin >= fMax) {
      errors.push('La frecuencia mínima debe ser menor que la máxima.');
    }
    if (!Number.isFinite(pRms) || pRms < 1 || pRms > 500) {
      errors.push('La potencia RMS estimada/real debe estar entre 1 W y 500 W (nunca uses PMPO).');
    }
    if (!Number.isFinite(impedance) || impedance < 2 || impedance > 16) {
      errors.push('La impedancia debe estar entre 2 y 16 ohmios.');
    }

    return {
      valid: errors.length === 0,
      errors
    };
  }

  function toSlug(text) {
    return (text || 'bocina-personalizada')
      .toLowerCase()
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 60) || 'bocina-personalizada';
  }

  function buildSpeakerExportJson(speaker, dspMeta) {
    const id = speaker.id && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(speaker.id)
      ? speaker.id
      : toSlug(speaker.model_name);

    const payload = {
      id,
      model_name: speaker.model_name,
      brand: speaker.brand || 'Genérica',
      category: speaker.category || 'compact_portable',
      is_generic_category_profile: Boolean(speaker.is_generic_category_profile),
      confidence_level: speaker.confidence_level || 'estimado',
      data_source: speaker.data_source || 'Reporte comunitario desde Open Speaker EQ PWA',
      claimed_pmpo_label: speaker.claimed_pmpo_label || null,
      model_aliases: Array.isArray(speaker.model_aliases) ? speaker.model_aliases : [],
      specs: {
        freq_min_hz: Number(speaker.specs.freq_min_hz),
        freq_max_hz: Number(speaker.specs.freq_max_hz),
        impedance_ohms: Number(speaker.specs.impedance_ohms || 4),
        power_rms_watts: Number(speaker.specs.power_rms_watts),
        power_peak_watts: speaker.specs.power_peak_watts ? Number(speaker.specs.power_peak_watts) : null,
        sensitivity_db: speaker.specs.sensitivity_db ? Number(speaker.specs.sensitivity_db) : null,
        driver_type: speaker.specs.driver_type || 'full_range',
        enclosure_type: speaker.specs.enclosure_type || 'passive_radiator_compact'
      },
      connections: Array.isArray(speaker.connections) && speaker.connections.length > 0
        ? speaker.connections
        : ['bluetooth'],
      notes: speaker.notes || ''
    };

    if (dspMeta) {
      payload.notes = [
        payload.notes,
        `Preset sugerido: ${dspMeta.presetId} | HPF: ${dspMeta.hpfHz} Hz | Pre-Ganancia: ${dspMeta.preGainDb} dB | Bandas finales (dB): [${dspMeta.finalGains.join(', ')}]`
      ].filter(Boolean).join(' ').slice(0, 600);
    }

    return payload;
  }

  const api = {
    ISO_BANDS_HZ,
    EQ_FILTER_Q,
    ENCLOSURE_HPF_FACTOR,
    USE_PRESETS,
    EMBEDDED_SPEAKERS,
    clamp,
    roundToHalfDb,
    calculateDspProfile,
    compareDspProfiles,
    searchSpeakers,
    validateManualSpeakerInput,
    toSlug,
    buildSpeakerExportJson
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  if (typeof globalScope !== 'undefined') {
    globalScope.OpenSpeakerEqCalculator = api;
  }
})(typeof window !== 'undefined' ? window : globalThis);
