/**
 * eqCalculator.js
 * Motor matemático DSP puro v2.1 (sin dependencias) para la extensión Multi-Navegador de Open Speaker EQ.
 * Paridad exacta con desktop-windows/src/core/eq_calculator.py.
 *
 * Incluye los 19 perfiles embebidos (9 bocinas + 10 audífonos) del catálogo v2.1,
 * compensación de Ajuste/Sello (Fit), Crossfeed (<700 Hz) y Guardia Anti-Sibilancia.
 * Exportación universal segura para Firefox MV3, Chromium MV3 y Node.js CommonJS.
 */

(function (globalScope) {
  'use strict';

  /** 10 bandas ISO estándar en Hz */
  const ISO_BANDS_HZ = Object.freeze([31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]);

  /** Factor de calidad Q fijo para filtros peaking */
  const EQ_FILTER_Q = 1.414;

  /** Suma Estéreo a Mono segura (-3.01 dB = 1 / sqrt(2)) sin saturación */
  const MONO_SUM_GAIN = 0.7071067811865476;

  /** Máximo de filtros Notch de resonancia simultáneos */
  const MAX_NOTCH_FILTERS = 4;

  /** Frecuencia de muestreo estándar de cálculo */
  const DEFAULT_SAMPLE_RATE_HZ = 48000;

  /** Frecuencia de corte del filtro pasa-bajos de Crossfeed para audífonos */
  const CROSSFEED_CUTOFF_HZ = 700;

  /** Constantes de corte HPF según tipo de gabinete */
  const ENCLOSURE_HPF_FACTOR = Object.freeze({
    passive_radiator_compact: 1.00,
    bass_reflex_plastic: 0.95,
    bass_reflex_plastic_large: 0.90
  });

  const PLACEMENT_ORDER = Object.freeze(['free', 'wall', 'corner', 'outdoor']);

  /** Modos de compensación por posición acústica (Boundary Gain para bocinas) */
  const PLACEMENT_MODES = Object.freeze({
    free: {
      id: 'free',
      label: 'Libre / Escritorio',
      shortLabel: 'Libre',
      gainDb: 0.0,
      freqHz: 180.0,
      kind: 'none'
    },
    wall: {
      id: 'wall',
      label: 'Contra Pared (-2.5 dB <180 Hz)',
      shortLabel: 'Pared',
      gainDb: -2.5,
      freqHz: 180.0,
      kind: 'low_shelf'
    },
    corner: {
      id: 'corner',
      label: 'En Esquina (-4.5 dB <180 Hz)',
      shortLabel: 'Esquina',
      gainDb: -4.5,
      freqHz: 180.0,
      kind: 'low_shelf'
    },
    outdoor: {
      id: 'outdoor',
      label: 'Exterior (+2.0 dB sobre fMin)',
      shortLabel: 'Exterior',
      gainDb: 2.0,
      freqHz: 180.0,
      kind: 'safe_boost'
    }
  });

  const FIT_ORDER = Object.freeze(['sealed', 'loose', 'fabric-open', 'commute']);

  /** Modos de compensación de Ajuste / Sello físico para audífonos */
  const FIT_MODES = Object.freeze({
    sealed: {
      id: 'sealed',
      label: 'Sellado / Gomita Firme (0 dB)',
      shortLabel: 'Sellado',
      gainDb: 0.0,
      freqHz: 110.0,
      secondaryGainDb: 0.0,
      secondaryFreqHz: 6000.0,
      limiterCeilingDb: null
    },
    loose: {
      id: 'loose',
      label: 'Ajuste Suelto (+2.5 dB <115 Hz)',
      shortLabel: 'Suelto',
      gainDb: 2.5,
      freqHz: 115.0,
      secondaryGainDb: 0.0,
      secondaryFreqHz: 6000.0,
      limiterCeilingDb: null
    },
    'fabric-open': {
      id: 'fabric-open',
      label: 'Tela / Abierto (+1.5 dB graves, -1.0 dB 6 kHz)',
      shortLabel: 'Tela/Abierto',
      gainDb: 1.5,
      freqHz: 105.0,
      secondaryGainDb: -1.0,
      secondaryFreqHz: 6000.0,
      limiterCeilingDb: null
    },
    commute: {
      id: 'commute',
      label: 'Calle / Transporte (Seguridad -2.5 dBFS)',
      shortLabel: 'Transporte',
      gainDb: 2.0,
      freqHz: 110.0,
      secondaryGainDb: 2.0,
      secondaryFreqHz: 2700.0,
      limiterCeilingDb: -2.5
    }
  });

  /** Presets de uso para bocinas (desplazamientos en dB sumados a la curva base) */
  const USE_PRESETS = Object.freeze({
    flat_target: {
      id: 'flat_target',
      label: 'Corrección Base',
      fullLabel: 'Corrección Base',
      offsets: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
    },
    music: {
      id: 'music',
      label: 'Música Balanceada',
      fullLabel: 'Música Balanceada',
      offsets: [0, 1.0, 1.5, -0.5, 0, 0, 0.5, 1.0, 1.5, 1.0]
    },
    voice: {
      id: 'voice',
      label: 'Voz / Podcast',
      fullLabel: 'Voz / Podcast',
      offsets: [-3.0, -3.0, -2.0, -1.0, 1.5, 2.5, 3.0, 1.5, -1.0, -2.0]
    },
    cinema: {
      id: 'cinema',
      label: 'Cine / Diálogos',
      fullLabel: 'Cine / Diálogos',
      offsets: [-1.0, 1.0, 1.5, -1.5, 1.0, 2.0, 2.5, 1.5, 0.5, 0]
    },
    bass_safe: {
      id: 'bass_safe',
      label: 'Graves Seguros',
      fullLabel: 'Graves Seguros',
      offsets: [0, 1.5, 3.0, 1.0, -0.5, 0, 0, 0.5, 1.0, 0.5]
    },
    'night-dialogue': {
      id: 'night-dialogue',
      label: 'Modo Noche / Diálogos',
      fullLabel: 'Modo Noche / Diálogos',
      offsets: [0, -4.0, -2.5, -2.0, 0, 0, 3.0, 2.0, 0, 0]
    }
  });

  const HEADPHONE_PRESET_ORDER = Object.freeze([
    'harman_smooth',
    'anti_fatigue',
    'clean_deep_bass',
    'hp_voice',
    'gaming_stage',
    'spatial_cinema'
  ]);

  /** Presets especializados para audífonos */
  const HEADPHONE_PRESETS = Object.freeze({
    harman_smooth: {
      id: 'harman_smooth',
      label: 'Harman Suave',
      fullLabel: 'Curva Harman Suave (Referencia)',
      offsets: [1.5, 2.0, 1.0, -1.0, 0.0, 0.0, 1.0, 1.5, -1.0, -0.5]
    },
    anti_fatigue: {
      id: 'anti_fatigue',
      label: 'Anti-Fatiga',
      fullLabel: 'Anti-Fatiga / Menos Agudos',
      offsets: [0.5, 1.0, 0.5, -0.5, 0.0, 0.5, -0.5, -2.5, -3.5, -2.0]
    },
    clean_deep_bass: {
      id: 'clean_deep_bass',
      label: 'Graves Limpios',
      fullLabel: 'Graves Limpios y Profundos',
      offsets: [3.5, 3.0, 1.0, -2.0, -0.5, 0.0, 0.5, 0.5, -0.5, 0.0]
    },
    hp_voice: {
      id: 'hp_voice',
      label: 'Voces / Clases',
      fullLabel: 'Voces / Clases / Podcasts',
      offsets: [-2.5, -2.0, -1.5, -1.0, 1.0, 2.5, 2.5, 1.0, -1.5, -2.0]
    },
    gaming_stage: {
      id: 'gaming_stage',
      label: 'Juegos / Pasos',
      fullLabel: 'Juegos / Escenario y Pasos',
      offsets: [-1.5, -1.0, -1.0, -1.5, 0.5, 1.5, 2.5, 2.0, -0.5, 1.0]
    },
    spatial_cinema: {
      id: 'spatial_cinema',
      label: 'Cine Espacial',
      fullLabel: 'Cine Espacial en Audífonos',
      offsets: [2.0, 2.5, 1.0, -1.5, 0.0, 1.5, 2.0, 1.0, 0.0, 1.0]
    }
  });

  const ALL_PRESETS = Object.freeze({
    ...USE_PRESETS,
    ...HEADPHONE_PRESETS
  });

  function getPresetDefinition(presetId) {
    if (presetId && USE_PRESETS[presetId]) return USE_PRESETS[presetId];
    if (presetId && HEADPHONE_PRESETS[presetId]) return HEADPHONE_PRESETS[presetId];
    return USE_PRESETS.flat_target;
  }

  /** Perfiles embebidos v2.1 (19 perfiles sincronizados con el catálogo base) */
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
      recommendedPlacement: 'free',
      monoRecommended: false,
      notchHintsHz: [250, 2600],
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
      recommendedPlacement: 'wall',
      monoRecommended: false,
      notchHintsHz: [250, 3800],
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
      recommendedPlacement: 'outdoor',
      monoRecommended: true,
      notchHintsHz: [240, 4000],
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
      recommendedPlacement: 'wall',
      monoRecommended: true,
      notchHintsHz: [250, 2200],
      notes: 'Curva base calculada por física acústica del driver de 42 mm y orientación trasera/inferior (sin cámara anecoica), lista para ajuste fino. Dispositivo MONO: activa el downmix Mono (-3 dB) para evitar cancelación de fase. El HPF estricto en 100 Hz protege el cono y evita vibración del chasis.'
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
      recommendedPlacement: 'free',
      monoRecommended: false,
      notchHintsHz: [240, 2100],
      notes: 'Curva base estimada por tamaño de gabinete plástico portátil (sin potencia RMS certificada ni medición anecoica). Al existir variaciones de fabricación en el modelo HM 805, se recomienda afinar las bandas de 125 Hz y 2 kHz usando el comparador A/B/C o el asistente auditivo.'
    },
    {
      id: 'compact-tv-soundbar',
      model_name: 'Barra de sonido compacta para TV / escritorio (genérica)',
      brand: 'Genérica (Categoría Base)',
      category: 'soundbar',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación acústica comunitaria para barras de sonido compactas 2.0 de escritorio o televisor con transductores de rango medio (sin medición anecoica).',
      claimed_pmpo_label: 'Etiquetas comerciales comunes: 100W–600W PMPO (marketing, ignorado en DSP)',
      model_aliases: [
        'Soundbar compacta Bluetooth/AUX (genérica)',
        'Barra de sonido para TV o monitor 2.0',
        'Soundbar económica de escritorio USB/AUX'
      ],
      specs: {
        freq_min_hz: 85,
        freq_max_hz: 17000,
        impedance_ohms: 4,
        power_rms_watts: 24,
        power_peak_watts: 40,
        sensitivity_db: null,
        driver_type: '2_way_woofer_tweeter',
        enclosure_type: 'bass_reflex_plastic'
      },
      connections: ['bluetooth', 'aux', 'usb'],
      channel_mode: 'stereo',
      recommendedPlacement: 'wall',
      monoRecommended: false,
      notchHintsHz: [220, 3200],
      notes: 'Las barras compactas colocadas debajo del televisor o junto a la pared tienden a reforzar en exceso los 180–250 Hz y a sonar sibilantes cerca de 3.2 kHz. El HPF protector en 81 Hz mantiene limpios los diálogos sin exigir subgraves imposibles.'
    },
    {
      id: 'desktop-2-0-monitors',
      model_name: 'Monitores de escritorio 2.0 multimedia (genéricos)',
      brand: 'Genérica (Categoría Base)',
      category: 'bookshelf',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación acústica comunitaria para pares de monitores activos 2.0 compactos de escritorio con woofers de 3 a 4 pulgadas (sin cámara anecoica).',
      claimed_pmpo_label: 'Etiquetas comerciales comunes: 50W–300W PMPO (marketing, ignorado en DSP)',
      model_aliases: [
        'Parlantes 2.0 de escritorio USB/AUX/Bluetooth (genéricos)',
        'Monitores multimedia económicos para PC',
        'Bocinas estéreo compactas de escritorio'
      ],
      specs: {
        freq_min_hz: 70,
        freq_max_hz: 19000,
        impedance_ohms: 4,
        power_rms_watts: 20,
        power_peak_watts: 36,
        sensitivity_db: null,
        driver_type: '2_way_woofer_tweeter',
        enclosure_type: 'bass_reflex_plastic'
      },
      connections: ['aux', 'bluetooth', 'usb'],
      channel_mode: 'stereo',
      recommendedPlacement: 'free',
      monoRecommended: false,
      notchHintsHz: [160, 2800],
      notes: 'Pensada para escucha cercana en escritorio. Controla el acople acústico en la mesa alrededor de 160–250 Hz, suaviza el cruce agudo en 2.8–4 kHz para evitar fatiga y conserva la separación estéreo L/R natural.'
    },
    {
      id: 'cylindrical-portable-360',
      model_name: 'Bocina portátil cilíndrica 360° con difusor cónico (genérica)',
      brand: 'Genérica (Categoría Base)',
      category: 'compact_portable',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación física acústica para bocinas portátiles cilíndricas verticales con radiador pasivo inferior y difusor omnidireccional de 360 grados.',
      claimed_pmpo_label: 'Etiquetas comerciales comunes: 15W–40W comerciales (ignorado en DSP)',
      model_aliases: [
        'Bocina cilíndrica vertical 360 grados (genérica)',
        'Parlante portátil omnidireccional tipo botella',
        'Bocina Bluetooth 360 con radiador inferior'
      ],
      specs: {
        freq_min_hz: 95,
        freq_max_hz: 15000,
        impedance_ohms: 4,
        power_rms_watts: 8,
        power_peak_watts: 14,
        sensitivity_db: null,
        driver_type: 'full_range',
        enclosure_type: 'passive_radiator_compact'
      },
      connections: ['bluetooth', 'aux', 'usb', 'microsd'],
      channel_mode: 'mono',
      recommendedPlacement: 'outdoor',
      monoRecommended: true,
      notchHintsHz: [280, 2400],
      notes: 'El diseño vertical 360° utiliza comúnmente un único transductor interno (Downmix Mono -3 dB recomendado) y presenta resonancia del tubo plástico entre 250 y 300 Hz más pérdida de agudos por difracción superior.'
    },
    {
      id: 'kbroad-kts-2466',
      deviceClass: 'speaker',
      model_name: 'Kbroad KTS-2466 (Bocina Portátil Bass-Reflex)',
      brand: 'Kbroad',
      category: 'party_trolley',
      is_generic_category_profile: false,
      confidence_level: 'estimado',
      data_source: 'Modelado físico acústico para gabinete portátil ABS bass-reflex, transductores de rango completo con cono difusor y amplificación Clase-D alimentada por batería interna (sin cámara anecoica).',
      claimed_pmpo_label: null,
      model_aliases: [
        'KTS-2466',
        'KTS 2466',
        'KTS2466',
        'Kbroad KTS-2466',
        'Kbroad 2466'
      ],
      specs: {
        freq_min_hz: 63,
        freq_max_hz: 17000,
        impedance_ohms: 4,
        power_rms_watts: 15,
        power_peak_watts: 25,
        sensitivity_db: null,
        driver_type: 'full_range',
        enclosure_type: 'bass_reflex_plastic'
      },
      connections: ['bluetooth', 'aux', 'usb', 'microsd', 'fm', 'mic_in'],
      channel_mode: 'mono',
      bluetooth_keywords: ['KTS-2466', 'KTS 2466', 'KTS2466', 'Kbroad KTS-2466'],
      base_eq_gains: [-4.5, 1.5, 2.5, -3.0, -1.0, -1.5, 1.5, 2.5, 1.5, 3.5],
      recommendedPlacement: 'wall',
      monoRecommended: true,
      notchHintsHz: [185, 950],
      notes: 'Calibración protectora para KTS-2466 (15 W RMS estimados). Corta subgraves bajo 60 Hz para evitar golpe de cono en puerto bass-reflex ABS, limpia resonancia en 185–250 Hz y realza 2–4 kHz y 16 kHz. Usa Downmix Mono (-3 dB), Pared (15–25 cm) y volumen físico al 80–85 %.'
    },
    {
      id: 'hp-over-ear-closed-generic',
      deviceClass: 'headphone',
      model_name: 'Audífonos Over-Ear Cerrados de Diadema (genéricos)',
      brand: 'Genérica (Categoría Audífonos)',
      category: 'over_ear_closed',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación acústica comunitaria para diademas cerradas circunmaurales genéricas con transductores dinámicos de 40 mm y copas plásticas.',
      claimed_pmpo_label: null,
      model_aliases: [
        'Diadema Over-Ear cerrada Bluetooth o 3.5 mm (genérica)',
        'Audífonos de estudio cerrados económicos',
        'Cascos circumaurales cerrados genéricos'
      ],
      specs: {
        freq_min_hz: 24,
        freq_max_hz: 20000,
        impedance_ohms: 32,
        power_rms_watts: 0.05,
        power_peak_watts: 0.1,
        sensitivity_db: 100,
        driver_type: 'dynamic_headphone',
        enclosure_type: 'closed_back_plastic',
        form_factor: 'over_ear'
      },
      connections: ['aux', 'bluetooth'],
      channel_mode: 'stereo',
      bluetooth_keywords: ['Wireless Headphone', 'Over-Ear', 'BT Headphone'],
      base_eq_gains: [-1.0, -2.0, -2.5, -1.5, 0.5, 0.5, 1.5, 1.0, -1.5, 0.5],
      recommendedFit: 'sealed',
      monoRecommended: false,
      crossfeedDefault: true,
      sibilanceGuardDefault: false,
      sibilanceGuardHz: 6800,
      notchHintsHz: [220, 6800],
      notes: 'Las diademas cerradas económicas suelen acumular resonancia en 125–250 Hz por copas plásticas poco amortiguadas y presentar un pico en 6–7 kHz. El Crossfeed suave (<700 Hz) reduce la fatiga auditiva en escucha prolongada.'
    },
    {
      id: 'hp-on-ear-portable-generic',
      deviceClass: 'headphone',
      model_name: 'Audífonos On-Ear Portátiles Plegables (genéricos)',
      brand: 'Genérica (Categoría Audífonos)',
      category: 'on_ear_portable',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación acústica comunitaria para diademas supraaurales plegables sobre la oreja con drivers de 30–40 mm y almohadillas sintéticas.',
      claimed_pmpo_label: null,
      model_aliases: [
        'Audífonos On-Ear plegables Bluetooth/AUX (genéricos)',
        'Diadema portátil sobre la oreja',
        'Cascos compactos supraaurales'
      ],
      specs: {
        freq_min_hz: 32,
        freq_max_hz: 18500,
        impedance_ohms: 32,
        power_rms_watts: 0.04,
        power_peak_watts: 0.08,
        sensitivity_db: 99,
        driver_type: 'dynamic_headphone',
        enclosure_type: 'closed_back_plastic',
        form_factor: 'on_ear'
      },
      connections: ['bluetooth', 'aux'],
      channel_mode: 'stereo',
      bluetooth_keywords: ['On-Ear', 'BT-Headset', 'Stereo Headphone'],
      base_eq_gains: [1.5, 1.0, -1.5, -2.0, 0.5, 1.0, 1.5, 0.5, -1.0, 1.0],
      recommendedFit: 'loose',
      monoRecommended: false,
      crossfeedDefault: true,
      sibilanceGuardDefault: false,
      sibilanceGuardHz: 7000,
      notchHintsHz: [250, 7000],
      notes: 'Al apoyar sobre el pabellón auditivo sin sellado completo, los On-Ear pierden subgrave bajo 60 Hz y abultan la zona nasal en 250 Hz. Se recomienda usar el modo Ajuste Suelto si se escuchan delgados al aire libre.'
    },
    {
      id: 'hp-iem-wired-generic',
      deviceClass: 'headphone',
      model_name: 'Audífonos In-Ear Alámbricos IEM 3.5 mm (genéricos)',
      brand: 'Genérica (Categoría Audífonos)',
      category: 'iem_wired',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación acústica comunitaria para monitores intrauditivos alámbricos de un driver dinámico de 10 mm con cable de 3.5 mm.',
      claimed_pmpo_label: null,
      model_aliases: [
        'IEM dinámico genérico 3.5 mm',
        'Chícharos con gomita intrauditivos con cable',
        'Monitores In-Ear económicos de un driver'
      ],
      specs: {
        freq_min_hz: 20,
        freq_max_hz: 20000,
        impedance_ohms: 16,
        power_rms_watts: 0.02,
        power_peak_watts: 0.05,
        sensitivity_db: 106,
        driver_type: 'iem_dynamic',
        enclosure_type: 'in_ear_sealed',
        form_factor: 'iem'
      },
      connections: ['aux'],
      channel_mode: 'stereo',
      base_eq_gains: [-1.5, -2.0, -1.5, -1.0, 1.0, 1.0, -0.5, -1.5, -2.0, 0.0],
      recommendedFit: 'sealed',
      monoRecommended: false,
      crossfeedDefault: true,
      sibilanceGuardDefault: true,
      sibilanceGuardHz: 6800,
      notchHintsHz: [4500, 6800],
      notes: 'Los In-Ear genéricos suelen aplicar una curva en V pronunciada (graves inflados en 62–125 Hz y pico sibilante entre 4.5 y 8 kHz dentro del canal auditivo). El protector Anti-Sibilancia y el Crossfeed suavizan la escucha.'
    },
    {
      id: 'hp-chifi-hybrid-iem',
      deviceClass: 'headphone',
      model_name: 'IEM Chi-Fi Híbridos Multi-Driver DD+BA (genéricos)',
      brand: 'Genérica (Categoría Audífonos)',
      category: 'iem_wired',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación acústica comunitaria para monitores intrauditivos híbridos con driver dinámico para graves y armadura balanceada para agudos.',
      claimed_pmpo_label: null,
      model_aliases: [
        'IEM híbrido DD + BA (genérico)',
        'Monitor Chi-Fi multi-driver con cable desmontable',
        'In-Ear de armadura balanceada e imán dinámico'
      ],
      specs: {
        freq_min_hz: 18,
        freq_max_hz: 22000,
        impedance_ohms: 24,
        power_rms_watts: 0.02,
        power_peak_watts: 0.05,
        sensitivity_db: 108,
        driver_type: 'hybrid_dd_ba',
        enclosure_type: 'in_ear_sealed',
        form_factor: 'iem_hybrid'
      },
      connections: ['aux'],
      channel_mode: 'stereo',
      base_eq_gains: [0.5, -0.5, -1.0, -1.0, 0.5, 1.0, -1.5, -2.5, -3.5, -1.0],
      recommendedFit: 'sealed',
      monoRecommended: false,
      crossfeedDefault: true,
      sibilanceGuardDefault: true,
      sibilanceGuardHz: 7500,
      notchHintsHz: [4200, 7500],
      notes: 'Los híbridos DD+BA destacan por gran detalle, pero su transductor de armadura balanceada suele generar picos metálicos en 4–8 kHz. Se doma ese brillo extremo manteniendo subgraves limpios y voces naturales.'
    },
    {
      id: 'hp-tws-silicone-tips',
      deviceClass: 'headphone',
      model_name: 'Auriculares TWS con Gomitas de Silicón (genéricos)',
      brand: 'Genérica (Categoría Audífonos)',
      category: 'tws_in_ear',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación acústica comunitaria para auriculares inalámbricos verdaderos (TWS) con puntas de silicón selladas.',
      claimed_pmpo_label: null,
      model_aliases: [
        'Audífonos TWS Bluetooth con gomitas (genéricos)',
        'Auriculares inalámbricos intrauditivos con estuche',
        'Earbuds TWS con sellado de silicón'
      ],
      specs: {
        freq_min_hz: 22,
        freq_max_hz: 20000,
        impedance_ohms: 16,
        power_rms_watts: 0.015,
        power_peak_watts: 0.03,
        sensitivity_db: 104,
        driver_type: 'iem_dynamic',
        enclosure_type: 'in_ear_sealed',
        form_factor: 'tws_in_ear'
      },
      connections: ['bluetooth'],
      channel_mode: 'stereo',
      bluetooth_keywords: ['TWS', 'TWS Earbuds', 'BT5.3', 'Earbuds'],
      base_eq_gains: [-2.0, -2.5, -2.0, -1.0, 1.0, 1.5, 0.5, -1.0, -1.5, 0.5],
      recommendedFit: 'sealed',
      monoRecommended: false,
      crossfeedDefault: true,
      sibilanceGuardDefault: true,
      sibilanceGuardHz: 6600,
      notchHintsHz: [125, 6600],
      notes: 'Muchos TWS económicos vienen pre-ecualizados de fábrica con exceso en 60–125 Hz y agudos comprimidos por el códec Bluetooth. Este perfil limpia el retumbo y protege contra fatiga auditiva en traslados.'
    },
    {
      id: 'hp-tws-semi-in-ear',
      deviceClass: 'headphone',
      model_name: 'Auriculares TWS Semi-In-Ear Tipo Bastón Sin Gomita (genéricos)',
      brand: 'Genérica (Categoría Audífonos)',
      category: 'tws_in_ear',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación acústica comunitaria para auriculares TWS de carcasa rígida sin puntas de silicón (diseño abierto tipo bastón).',
      claimed_pmpo_label: null,
      model_aliases: [
        'TWS sin gomita tipo bastón (genéricos)',
        'Auriculares Bluetooth semi-abiertos de oído',
        'Earbuds rígidos inalámbricos sin silicón'
      ],
      specs: {
        freq_min_hz: 45,
        freq_max_hz: 18500,
        impedance_ohms: 32,
        power_rms_watts: 0.015,
        power_peak_watts: 0.03,
        sensitivity_db: 100,
        driver_type: 'dynamic_headphone',
        enclosure_type: 'semi_in_ear',
        form_factor: 'tws_semi_in_ear'
      },
      connections: ['bluetooth'],
      channel_mode: 'stereo',
      bluetooth_keywords: ['Semi-In-Ear', 'TWS Pro', 'BT Earphone'],
      base_eq_gains: [1.5, 3.0, 2.0, -1.5, -0.5, 0.5, -1.0, -1.5, -1.0, 0.5],
      recommendedFit: 'loose',
      monoRecommended: false,
      crossfeedDefault: true,
      sibilanceGuardDefault: true,
      sibilanceGuardHz: 6500,
      notchHintsHz: [250, 3500],
      notes: 'Al no usar gomita de silicón existe fuga natural de graves por debajo de 125 Hz y resonancia nasal en 250 Hz / 3.5 kHz. El perfil compensa la pérdida de cuerpo sin forzar distorsión sub-sónica.'
    },
    {
      id: 'hp-gaming-headset-generic',
      deviceClass: 'headphone',
      model_name: 'Diadema Gaming Genérica USB / 3.5 mm con Micrófono',
      brand: 'Genérica (Categoría Audífonos)',
      category: 'gaming_headset',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación acústica comunitaria para auriculares de diadema gamer con drivers de 50 mm, micrófono boom y conexión USB o 3.5 mm.',
      claimed_pmpo_label: null,
      model_aliases: [
        'Diadema gamer económica USB/AUX (genérica)',
        'Headset gaming con micrófono 50 mm',
        'Cascos para videojuegos PC y consola'
      ],
      specs: {
        freq_min_hz: 28,
        freq_max_hz: 19000,
        impedance_ohms: 32,
        power_rms_watts: 0.05,
        power_peak_watts: 0.1,
        sensitivity_db: 102,
        driver_type: 'dynamic_headphone',
        enclosure_type: 'closed_back_plastic',
        form_factor: 'gaming_headset'
      },
      connections: ['usb', 'aux'],
      channel_mode: 'stereo',
      base_eq_gains: [-1.5, -2.5, -3.0, -2.0, 1.0, 1.5, 2.0, 1.5, -1.0, 1.0],
      recommendedFit: 'sealed',
      monoRecommended: false,
      crossfeedDefault: true,
      sibilanceGuardDefault: false,
      sibilanceGuardHz: 7200,
      notchHintsHz: [160, 7200],
      notes: 'Las diademas gaming económicas exageran 100–250 Hz para explosiones, tapando pasos y voces de equipo. Limpiar el medio-grave y realzar 1–4 kHz mejora drásticamente la ubicación espacial.'
    },
    {
      id: 'hp-open-ear-bone-conduction',
      deviceClass: 'headphone',
      model_name: 'Audífonos Open-Ear / Clip Auricular / Conducción Ósea (genéricos)',
      brand: 'Genérica (Categoría Audífonos)',
      category: 'open_ear_bone',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación acústica comunitaria para auriculares deportivos abiertos de clip oreja o transductor de conducción ósea Bluetooth.',
      claimed_pmpo_label: null,
      model_aliases: [
        'Audífonos de conducción ósea deportivos (genéricos)',
        'Auriculares Open-Ear tipo clip OWS',
        'Diadema deportiva abierta sin tapar oído'
      ],
      specs: {
        freq_min_hz: 85,
        freq_max_hz: 16000,
        impedance_ohms: 16,
        power_rms_watts: 0.03,
        power_peak_watts: 0.06,
        sensitivity_db: 88,
        driver_type: 'bone_conduction',
        enclosure_type: 'open_ear_acoustic',
        form_factor: 'open_ear'
      },
      connections: ['bluetooth'],
      channel_mode: 'stereo',
      bluetooth_keywords: ['OpenEar', 'OWS', 'Bone Conduction'],
      base_eq_gains: [-4.0, -2.0, 2.5, -1.0, -0.5, 1.0, 1.5, 0.5, -1.5, 1.0],
      recommendedFit: 'fabric-open',
      monoRecommended: false,
      crossfeedDefault: false,
      sibilanceGuardDefault: true,
      sibilanceGuardHz: 6400,
      notchHintsHz: [280, 6400],
      notes: 'Los transductores abiertos o de conducción ósea vibran molestosamente bajo 80 Hz y pierden calidez vocal. El filtro paso alto protege contra zumbido mecánico y refuerza 125 Hz y 1–2 kHz con claridad segura al aire libre.'
    },
    {
      id: 'hp-retro-mini-headband',
      deviceClass: 'headphone',
      model_name: 'Mini-Diadema Retro Ligera con Almohadillas de Esponja (genérica)',
      brand: 'Genérica (Categoría Audífonos)',
      category: 'on_ear_portable',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación acústica comunitaria para mini-diademas ligeras de aro metálico delgado con espuma abierta y drivers de 30 mm.',
      claimed_pmpo_label: null,
      model_aliases: [
        'Mini-diadema retro con esponja (genérica)',
        'Audífonos clásicos ligeros estilo ochentero',
        'Diadema fina de espuma abierta 3.5 mm / BT'
      ],
      specs: {
        freq_min_hz: 50,
        freq_max_hz: 17500,
        impedance_ohms: 32,
        power_rms_watts: 0.03,
        power_peak_watts: 0.06,
        sensitivity_db: 98,
        driver_type: 'dynamic_headphone',
        enclosure_type: 'open_back_foam',
        form_factor: 'retro_headband'
      },
      connections: ['aux', 'bluetooth'],
      channel_mode: 'stereo',
      base_eq_gains: [1.0, 2.5, 1.5, -1.0, 0.0, 0.5, 0.0, -1.5, -0.5, 1.5],
      recommendedFit: 'fabric-open',
      monoRecommended: false,
      crossfeedDefault: true,
      sibilanceGuardDefault: false,
      sibilanceGuardHz: 6800,
      notchHintsHz: [4000, 6800],
      notes: 'Las esponjas abiertas brindan un sonido aireado y natural, pero pierden cuerpo por debajo de 90 Hz y pueden sonar metálicas cerca de 4 kHz. Ajustar a Tela/Abierto aporta calidez musical sin recargar la presión sonora.'
    },
    {
      id: 'hp-usbc-dac-flat-earbud',
      deviceClass: 'headphone',
      model_name: 'Audífonos USB-C con DAC Integrado / Monitoreo Económico (genéricos)',
      brand: 'Genérica (Categoría Audífonos)',
      category: 'iem_wired',
      is_generic_category_profile: true,
      confidence_level: 'estimado',
      data_source: 'Estimación acústica comunitaria para auriculares intrauditivos con chip DAC digital USB-C integrado sin ecualización de fábrica.',
      claimed_pmpo_label: null,
      model_aliases: [
        'Audífonos USB-C digitales genéricos',
        'In-Ear con conector Tipo-C para PC y móvil',
        'Auriculares de monitoreo plano económico USB-C'
      ],
      specs: {
        freq_min_hz: 24,
        freq_max_hz: 20000,
        impedance_ohms: 32,
        power_rms_watts: 0.02,
        power_peak_watts: 0.04,
        sensitivity_db: 103,
        driver_type: 'iem_dynamic',
        enclosure_type: 'in_ear_sealed',
        form_factor: 'usb_c_iem'
      },
      connections: ['usb'],
      channel_mode: 'stereo',
      base_eq_gains: [1.0, 0.5, -0.5, -1.0, 0.5, 0.5, -0.5, -2.0, -2.5, 0.0],
      recommendedFit: 'sealed',
      monoRecommended: false,
      crossfeedDefault: true,
      sibilanceGuardDefault: true,
      sibilanceGuardHz: 7000,
      notchHintsHz: [4000, 7000],
      notes: 'Los auriculares USB-C económicos suelen traer un chip DAC sin filtro pasobajos suave en 4–8 kHz, generando dureza digital en voces y platillos. Este perfil suaviza esa zona y recupera equilibrio tonal.'
    }
  ]);

  const HEADPHONE_FORM_FACTOR_KEYWORDS = [
    'headphone',
    'over_ear',
    'on_ear',
    'iem',
    'tws',
    'open_ear',
    'headset',
    'retro_headband',
    'earbud'
  ];

  const HEADPHONE_CATEGORIES = new Set([
    'over_ear_closed',
    'on_ear_portable',
    'iem_wired',
    'tws_in_ear',
    'gaming_headset',
    'open_ear_bone'
  ]);

  // Rejilla perceptual precalculada (60 Hz - 14 kHz, 32 puntos log)
  const PERCEPTUAL_FREQS_HZ = [];
  const PERCEPTUAL_WEIGHTS = [];
  let PERCEPTUAL_WEIGHT_SUM = 0;
  for (let i = 0; i < 32; i += 1) {
    const f = 60.0 * Math.pow(14000.0 / 60.0, i / 31.0);
    const w = 0.65 + 0.55 * Math.exp(-0.5 * Math.pow(Math.log2(f / 1400.0) / 1.45, 2));
    PERCEPTUAL_FREQS_HZ.push(f);
    PERCEPTUAL_WEIGHTS.push(w);
    PERCEPTUAL_WEIGHT_SUM += w;
  }

  function clamp(value, min, max) {
    const num = Number(value);
    if (!Number.isFinite(num)) return min;
    return Math.min(max, Math.max(min, num));
  }

  function roundToHalfDb(value) {
    const num = Number(value);
    if (!Number.isFinite(num)) return 0;
    const rounded = Math.round(num * 2) / 2;
    return rounded === 0 ? 0 : rounded;
  }

  function findBandIndex(freqHz) {
    return ISO_BANDS_HZ.indexOf(freqHz);
  }

  function bellWeight(freqHz, centerHz, sigmaOctaves) {
    const octDist = Math.log2(Math.max(1, freqHz) / Math.max(1, centerHz));
    return Math.exp(-0.5 * Math.pow(octDist / sigmaOctaves, 2));
  }

  function inferDeviceClass(speaker, explicitClass) {
    if (explicitClass === 'headphone' || explicitClass === 'speaker') {
      return explicitClass;
    }
    const spk = speaker && typeof speaker === 'object' ? speaker : {};
    const rawCls = String(spk.deviceClass || spk.device_class || '').trim().toLowerCase();
    if (rawCls === 'headphone' || rawCls === 'headphones') {
      return 'headphone';
    }
    const category = String(spk.category || '').trim().toLowerCase();
    if (HEADPHONE_CATEGORIES.has(category)) {
      return 'headphone';
    }
    const specs = spk.specs && typeof spk.specs === 'object' ? spk.specs : {};
    const form = String(specs.form_factor || '').trim().toLowerCase();
    if (form && HEADPHONE_FORM_FACTOR_KEYWORDS.some((k) => form.includes(k))) {
      return 'headphone';
    }
    return 'speaker';
  }

  function evalBiquadMagnitudeDb(freq, fs, b0, b1, b2, a1, a2) {
    const safeFs = Math.max(8000, Number(fs) || DEFAULT_SAMPLE_RATE_HZ);
    const safeF = clamp(freq, 1, safeFs * 0.499);
    const w = (2 * Math.PI * safeF) / safeFs;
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

  function evalPeakingDb(freqHz, fc, q, gainDb, fs) {
    const g = Number(gainDb) || 0;
    if (Math.abs(g) < 0.005) return 0;
    const safeFs = Math.max(8000, Number(fs) || DEFAULT_SAMPLE_RATE_HZ);
    const safeFc = clamp(fc, 10, safeFs * 0.48);
    const safeQ = clamp(q || EQ_FILTER_Q, 0.1, 25);
    const A = Math.pow(10, clamp(g, -30, 30) / 40);
    const w0 = (2 * Math.PI * safeFc) / safeFs;
    const cosW0 = Math.cos(w0);
    const alpha = Math.sin(w0) / (2 * safeQ);
    const b0 = 1 + alpha * A;
    const b1 = -2 * cosW0;
    const b2 = 1 - alpha * A;
    const a0 = Math.max(1e-9, 1 + alpha / A);
    const a1 = -2 * cosW0;
    const a2 = 1 - alpha / A;
    return evalBiquadMagnitudeDb(freqHz, safeFs, b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0);
  }

  function evalShelfDb(freqHz, fc, s, gainDb, shelfType, fs) {
    const g = Number(gainDb) || 0;
    if (Math.abs(g) < 0.005) return 0;
    const safeFs = Math.max(8000, Number(fs) || DEFAULT_SAMPLE_RATE_HZ);
    const safeFc = clamp(fc, 15, safeFs * 0.48);
    const safeS = clamp(s || 0.7071, 0.2, 2.0);
    const A = Math.pow(10, clamp(g, -30, 30) / 40);
    const w0 = (2 * Math.PI * safeFc) / safeFs;
    const cosW0 = Math.cos(w0);
    const sinW0 = Math.sin(w0);
    const sqrtTerm = Math.max(0.01, (A + 1 / A) * (1 / safeS - 1) + 2);
    const alpha = (sinW0 / 2) * Math.sqrt(sqrtTerm);
    const twoSqrtAAlpha = 2 * Math.sqrt(A) * alpha;

    let b0, b1, b2, a0, a1, a2;
    if (shelfType === 'low') {
      b0 = A * ((A + 1) - (A - 1) * cosW0 + twoSqrtAAlpha);
      b1 = 2 * A * ((A - 1) - (A + 1) * cosW0);
      b2 = A * ((A + 1) - (A - 1) * cosW0 - twoSqrtAAlpha);
      a0 = Math.max(1e-9, (A + 1) + (A - 1) * cosW0 + twoSqrtAAlpha);
      a1 = -2 * ((A - 1) + (A + 1) * cosW0);
      a2 = (A + 1) + (A - 1) * cosW0 - twoSqrtAAlpha;
    } else {
      b0 = A * ((A + 1) + (A - 1) * cosW0 + twoSqrtAAlpha);
      b1 = -2 * A * ((A - 1) + (A + 1) * cosW0);
      b2 = A * ((A + 1) + (A - 1) * cosW0 - twoSqrtAAlpha);
      a0 = Math.max(1e-9, (A + 1) - (A - 1) * cosW0 + twoSqrtAAlpha);
      a1 = 2 * ((A - 1) - (A + 1) * cosW0);
      a2 = (A + 1) - (A - 1) * cosW0 - twoSqrtAAlpha;
    }
    return evalBiquadMagnitudeDb(freqHz, safeFs, b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0);
  }

  /**
   * Valida hasta MAX_NOTCH_FILTERS filtros notch (-12 a 0 dB, Q 1..16).
   */
  function normalizeNotchFilters(notchFilters, fMax) {
    if (!Array.isArray(notchFilters)) {
      return [];
    }
    const upperFc = clamp(Number(fMax) || 16000, 400, 16000);
    const cleaned = [];
    for (const item of notchFilters) {
      if (!item || typeof item !== 'object') continue;
      if (item.enabled === false) continue;
      const rawFc = Number(item.fc !== undefined ? item.fc : item.freq_hz);
      const fc = clamp(Number.isFinite(rawFc) ? rawFc : 0, 30, upperFc);
      const rawGain = item.gainDb !== undefined ? item.gainDb : item.gain_db;
      const gainDb = roundToHalfDb(clamp(Number.isFinite(Number(rawGain)) ? Number(rawGain) : -4.0, -12.0, 0.0));
      const qVal = Number(clamp(Number.isFinite(Number(item.q)) ? Number(item.q) : 6.0, 1.0, 16.0).toFixed(2));
      if (Math.abs(gainDb) < 0.05) continue;
      cleaned.push({
        fc: Number(fc.toFixed(1)),
        gainDb,
        gain_db: gainDb,
        q: qVal
      });
      if (cleaned.length >= MAX_NOTCH_FILTERS) break;
    }
    return cleaned;
  }

  /**
   * Downmix estéreo a mono seguro (-3.01 dB / 0.7071).
   */
  function downmixStereoToMonoSample(left, right) {
    return ((Number(left) || 0) + (Number(right) || 0)) * MONO_SUM_GAIN;
  }

  /**
   * Calcula la matriz de enrutamiento L/R segura (ganancia <= 1.0 por canal).
   */
  function computeChannelRouting(input) {
    const opts = input || {};
    let bal = clamp(Number(opts.balanceLr !== undefined ? opts.balanceLr : opts.balance_lr) || 0, -1, 1);
    if (Math.abs(bal) < 0.01) bal = 0;

    const leftTrim = bal <= 0 ? 1.0 : Math.max(0.0, 1.0 - bal);
    const rightTrim = bal >= 0 ? 1.0 : Math.max(0.0, 1.0 + bal);

    const invertPolarity = Boolean(opts.invertPolarity !== undefined ? opts.invertPolarity : opts.invert_polarity);
    const invL = Boolean(opts.invertLeft !== undefined ? opts.invertLeft : opts.invert_left) ^ invertPolarity;
    const invR = Boolean(opts.invertRight !== undefined ? opts.invertRight : opts.invert_right) ^ invertPolarity;

    const monoMode = Boolean(opts.monoMode !== undefined ? opts.monoMode : opts.mono_mode);
    const swapLr = Boolean(opts.swapLr !== undefined ? opts.swapLr : opts.swap_lr);

    return {
      monoMode,
      mono_mode: monoMode,
      monoSumGain: MONO_SUM_GAIN,
      balanceLr: Number(bal.toFixed(3)),
      balance_lr: Number(bal.toFixed(3)),
      swapLr,
      swap_lr: swapLr,
      invertLeft: invL,
      invertRight: invR,
      invertPolarity,
      leftGain: Number(leftTrim.toFixed(6)),
      rightGain: Number(rightTrim.toFixed(6)),
      polarityLeft: invL ? -1.0 : 1.0,
      polarityRight: invR ? -1.0 : 1.0
    };
  }

  /**
   * Calcula la curva DSP completa a partir de las especificaciones físicas de la bocina,
   * el preset activo, ajustes manuales, calibración, posición acústica, filtros notch y efectos seguros.
   */
  function calculateDspProfile(speaker, options) {
    const opts = options || {};
    const spk = speaker && typeof speaker === 'object' ? speaker : EMBEDDED_SPEAKERS[0];
    const specs = (spk && spk.specs && typeof spk.specs === 'object')
      ? spk.specs
      : EMBEDDED_SPEAKERS[0].specs;

    const resolvedDeviceClass = inferDeviceClass(spk, opts.deviceClass);
    const isHeadphone = resolvedDeviceClass === 'headphone';

    const rawFMin = Number(specs.freq_min_hz);
    const rawFMax = Number(specs.freq_max_hz);
    const rawPRms = Number(specs.power_rms_watts);
    const fMin = isHeadphone
      ? clamp(Number.isFinite(rawFMin) && rawFMin > 0 ? rawFMin : 22, 18, 300)
      : clamp(Number.isFinite(rawFMin) && rawFMin > 0 ? rawFMin : 100, 30, 300);
    const fMax = isHeadphone
      ? clamp(Number.isFinite(rawFMax) && rawFMax > 0 ? rawFMax : 20000, 8000, 40000)
      : clamp(Number.isFinite(rawFMax) && rawFMax > 0 ? rawFMax : 14000, 8000, 24000);
    const pRms = isHeadphone
      ? clamp(Number.isFinite(rawPRms) && rawPRms > 0 ? rawPRms : 0.05, 0.01, 500)
      : clamp(Number.isFinite(rawPRms) && rawPRms > 0 ? rawPRms : 6, 1, 500);
    const driverType = specs.driver_type || (isHeadphone ? 'dynamic_headphone' : 'full_range');
    const enclosureType = specs.enclosure_type || (isHeadphone ? 'closed_back_plastic' : 'passive_radiator_compact');

    const preset = getPresetDefinition(opts.presetId);
    const isNightDialogue = preset.id === 'night-dialogue';
    const isAntiFatigue = preset.id === 'anti_fatigue';

    // 1. Corte pasa-altos (HPF 24 dB/oct = 2 filtros Butterworth Q=0.707 en serie)
    const kEnclosure = ENCLOSURE_HPF_FACTOR[enclosureType] ?? 1.00;
    let baseHpfHz = Math.round(fMin * (isHeadphone ? 0.95 : kEnclosure));
    let hpfHz;
    if (isHeadphone) {
      baseHpfHz = Math.max(18, baseHpfHz);
      hpfHz = isNightDialogue ? Math.max(45, Math.round(fMin * 1.15)) : baseHpfHz;
    } else {
      hpfHz = isNightDialogue ? Math.max(110, Math.round(fMin * 1.25)) : baseHpfHz;
    }

    const rawBase = new Array(ISO_BANDS_HZ.length).fill(0);

    // 2. Atenuación progresiva por debajo de fMin
    for (let i = 0; i < ISO_BANDS_HZ.length; i += 1) {
      const freq = ISO_BANDS_HZ[i];
      if (freq < fMin) {
        const octavesBelow = Math.log2(fMin / freq);
        rawBase[i] += clamp(-6 * octavesBelow, -12, 0);
      }
    }

    const idx250 = findBandIndex(250);
    const idx500 = findBandIndex(500);
    const idx2k = findBandIndex(2000);
    const idx4k = findBandIndex(4000);
    const idx8k = findBandIndex(8000);
    const idx16k = findBandIndex(16000);

    if (isHeadphone) {
      if (enclosureType === 'closed_back_plastic' || enclosureType === 'semi_in_ear') {
        rawBase[idx250] -= 1.5;
      }
      if (driverType === 'hybrid_dd_ba' || driverType === 'iem_dynamic') {
        rawBase[idx4k] -= 1.5;
        rawBase[idx8k] -= 2.0;
      } else {
        rawBase[idx4k] -= 0.5;
      }
      if (fMax <= 17000) {
        rawBase[idx8k] += 1.0;
        rawBase[idx16k] += 1.5;
      }
    } else {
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
      if (enclosureType === 'passive_radiator_compact' || enclosureType === 'bass_reflex_plastic') {
        rawBase[idx250] -= 2.0;
        rawBase[idx500] -= 1.0;
      } else if (enclosureType === 'bass_reflex_plastic_large') {
        rawBase[idx250] -= 1.5;
      }

      // 5. Control de estridencia en medios-altos
      if (driverType === 'full_range') {
        rawBase[idx2k] -= 1.5;
        rawBase[idx4k] -= 2.0;
      } else if (driverType === '2_way_woofer_tweeter') {
        rawBase[idx2k] -= 1.0;
        rawBase[idx4k] -= 2.5;
      }

      // 6. Compensación de agudos según extensión superior (fMax)
      rawBase[idx8k] += (fMax <= 15000) ? 2.0 : 1.0;
      rawBase[idx16k] += (fMax >= 16000) ? 1.0 : 0.0;
    }

    // 7a. Curva base redondeada a 0.5 dB (usa base_eq_gains validada si el perfil la declara)
    const hasCustomBaseEq = spk && Array.isArray(spk.base_eq_gains) && spk.base_eq_gains.length === ISO_BANDS_HZ.length;
    const baseGains = hasCustomBaseEq
      ? spk.base_eq_gains.map((g) => clamp(roundToHalfDb(Number(g) || 0), -5.0, 4.5))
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

    // 8. Efectos DSP seguros + Posición/Ajuste + Sibilancia + Notch
    const bassBoostPct = clamp(Number(opts.bassBoostPct) || 0, 0, 100);
    const safeBassHz = isHeadphone
      ? Math.round(clamp(1.45 * fMin, 45, 115))
      : Math.round(clamp(1.35 * fMin, 80, 160));
    const safeBassGainDb = roundToHalfDb((bassBoostPct / 100) * 6.0);

    const vocalClarityPct = clamp(Number(opts.vocalClarityPct) || 0, 0, 100);
    const vocalClarityBoostDb = roundToHalfDb((vocalClarityPct / 100) * 4.5);
    const vocalClarityCutDb = roundToHalfDb(-(vocalClarityPct / 100) * 1.5);

    const safeLoudnessPct = clamp(Number(opts.safeLoudnessPct) || 0, 0, 100);
    const safeLoudnessGainDb = roundToHalfDb((safeLoudnessPct / 100) * 5.0);

    const psychoBassPct = clamp(Number(opts.psychoBassPct) || 0, 0, 100);
    const psychoBassMix = Number(((psychoBassPct / 100) * 0.52).toFixed(3));
    const psychoBassLowHz = Math.max(50, Math.min(68, Math.round(fMin * 0.56)));
    const psychoBassHighHz = Math.max(110, Math.min(130, Math.round(fMin * 1.15)));
    const psychoBassHeadroomDb = psychoBassPct > 0
      ? roundToHalfDb((psychoBassPct / 100) * 3.0)
      : 0;

    const bassShelfDb = clamp(Number(opts.bassDb) || 0, -6, 6);
    const trebleShelfDb = clamp(Number(opts.trebleDb) || 0, -6, 6);

    const placementKey = (!isHeadphone && PLACEMENT_MODES[opts.placementMode]) ? opts.placementMode : 'free';
    const placementCfg = PLACEMENT_MODES[placementKey];
    const placementGainDb = placementCfg.gainDb;
    const placementFreqHz = placementKey === 'outdoor'
      ? Math.round(clamp(1.45 * fMin, Math.max(85, hpfHz), 240))
      : placementCfg.freqHz;

    const fitKey = (isHeadphone && FIT_MODES[opts.fitMode]) ? opts.fitMode : 'sealed';
    const fitCfg = FIT_MODES[fitKey];
    const fitGainDb = fitCfg.gainDb;
    const fitFreqHz = fitCfg.freqHz;
    const fitSecGainDb = fitCfg.secondaryGainDb;
    const fitSecFreqHz = fitCfg.secondaryFreqHz;

    const sibDefault = Boolean(spk && spk.sibilanceGuardDefault) || isAntiFatigue;
    const sibEnabled = opts.sibilanceGuardEnabled === undefined || opts.sibilanceGuardEnabled === null
      ? sibDefault
      : Boolean(opts.sibilanceGuardEnabled);
    const rawSibHz = opts.sibilanceGuardHz !== undefined && opts.sibilanceGuardHz !== null
      ? opts.sibilanceGuardHz
      : (spk && spk.sibilanceGuardHz);
    const sibHz = clamp(Number.isFinite(Number(rawSibHz)) && Number(rawSibHz) > 0 ? Number(rawSibHz) : 6800, 4500, 10000);
    const defaultSibCut = sibEnabled ? -3.5 : 0.0;
    const rawSibCut = opts.sibilanceCutDb !== undefined && opts.sibilanceCutDb !== null
      ? Number(opts.sibilanceCutDb)
      : defaultSibCut;
    const sibCutDb = sibEnabled
      ? clamp(Number.isFinite(rawSibCut) ? rawSibCut : defaultSibCut, -8.0, 0.0)
      : 0.0;

    const cleanNotches = normalizeNotchFilters(opts.notchFilters, fMax);

    // Contribución combinada por banda
    const minSafeFreq = Math.max(isHeadphone ? 40 : 60, hpfHz * 0.8);
    const effectBandOffsets = ISO_BANDS_HZ.map((freq) => {
      let delta = 0;
      if (safeBassGainDb > 0 && freq >= minSafeFreq) {
        delta += safeBassGainDb * bellWeight(freq, safeBassHz, 0.55);
      }
      if (vocalClarityPct > 0) {
        delta += vocalClarityCutDb * bellWeight(freq, 250, 0.45);
        delta += vocalClarityBoostDb * bellWeight(freq, 1750, 0.72);
      }
      if (placementKey === 'wall' || placementKey === 'corner') {
        delta += evalShelfDb(freq, placementFreqHz, 0.7071, placementGainDb, 'low', DEFAULT_SAMPLE_RATE_HZ);
      } else if (placementKey === 'outdoor' && freq >= Math.max(70, hpfHz * 0.85)) {
        delta += placementGainDb * bellWeight(freq, placementFreqHz, 0.60);
      }
      if (isHeadphone && Math.abs(fitGainDb) >= 0.01) {
        delta += evalShelfDb(freq, fitFreqHz, 0.7071, fitGainDb, 'low', DEFAULT_SAMPLE_RATE_HZ);
      }
      if (isHeadphone && Math.abs(fitSecGainDb) >= 0.01) {
        delta += evalPeakingDb(freq, fitSecFreqHz, 1.2, fitSecGainDb, DEFAULT_SAMPLE_RATE_HZ);
      }
      if (sibEnabled && Math.abs(sibCutDb) >= 0.01) {
        delta += evalPeakingDb(freq, sibHz, 2.6, sibCutDb, DEFAULT_SAMPLE_RATE_HZ);
      }
      for (const nf of cleanNotches) {
        delta += evalPeakingDb(freq, nf.fc, nf.q, nf.gainDb, DEFAULT_SAMPLE_RATE_HZ);
      }
      return roundToHalfDb(delta);
    });

    const combinedGains = finalGains.map((g, i) => clamp(roundToHalfDb(g + effectBandOffsets[i]), -12, 12));

    // 9. Pre-Ganancia segura anti-clipping
    let maxBandBoost = Math.max(0, ...finalGains);
    const outdoorBoostDb = placementKey === 'outdoor' ? placementGainDb : 0;
    const fitPosLowDb = isHeadphone ? Math.max(0, fitGainDb) : 0;
    const fitPosMidDb = isHeadphone ? Math.max(0, fitSecGainDb) : 0;
    if (
      safeBassGainDb > 0 ||
      vocalClarityBoostDb > 0 ||
      psychoBassHeadroomDb > 0 ||
      bassShelfDb > 0 ||
      trebleShelfDb > 0 ||
      outdoorBoostDb > 0 ||
      fitPosLowDb > 0 ||
      fitPosMidDb > 0
    ) {
      let nearestIdx = 0;
      let minBassDist = Infinity;
      let nearestOutdoorIdx = 0;
      let minOutdoorDist = Infinity;
      ISO_BANDS_HZ.forEach((f, idx) => {
        const d = Math.abs(f - safeBassHz);
        if (d < minBassDist) {
          minBassDist = d;
          nearestIdx = idx;
        }
        const doDist = Math.abs(f - placementFreqHz);
        if (doDist < minOutdoorDist) {
          minOutdoorDist = doDist;
          nearestOutdoorIdx = idx;
        }
      });

      const peakAtSafeBass =
        safeBassGainDb +
        Math.max(0, finalGains[nearestIdx] || 0) +
        Math.max(0, bassShelfDb) +
        outdoorBoostDb +
        fitPosLowDb;

      const peakAtOutdoor = outdoorBoostDb > 0
        ? outdoorBoostDb + Math.max(0, finalGains[nearestOutdoorIdx] || 0) + Math.max(0, bassShelfDb)
        : 0;

      const peakAtPsychoBass = psychoBassHeadroomDb > 0
        ? psychoBassHeadroomDb + Math.max(0, combinedGains[2] || 0, combinedGains[3] || 0)
        : 0;
      const peakAtVocal = vocalClarityBoostDb + fitPosMidDb + Math.max(0, finalGains[5] || 0, finalGains[6] || 0);
      const peakAtShelfLow = Math.max(0, bassShelfDb) + fitPosLowDb + Math.max(0, finalGains[0] || 0, finalGains[1] || 0, finalGains[2] || 0);
      const peakAtShelfHigh = Math.max(0, trebleShelfDb) + Math.max(0, finalGains[8] || 0, finalGains[9] || 0);

      maxBandBoost = Math.max(
        maxBandBoost,
        ...combinedGains,
        peakAtSafeBass,
        peakAtOutdoor,
        peakAtPsychoBass,
        peakAtVocal,
        peakAtShelfLow,
        peakAtShelfHigh
      );
    }

    const rawPreGain = -roundToHalfDb(maxBandBoost + 1.0);
    const preGainDb = Math.abs(rawPreGain) < 1e-6 ? 0 : rawPreGain;
    const preGainLinear = Math.pow(10, preGainDb / 20);

    // 10. Parámetros del limitador protector y compresor suave
    let limiterThresholdDb;
    if (isHeadphone) {
      limiterThresholdDb = -1.5;
      if (fitCfg.limiterCeilingDb !== null && fitCfg.limiterCeilingDb !== undefined) {
        limiterThresholdDb = Math.min(limiterThresholdDb, Number(fitCfg.limiterCeilingDb));
      }
      if (isNightDialogue || isAntiFatigue) {
        limiterThresholdDb = Math.min(limiterThresholdDb, -2.5);
      }
    } else {
      limiterThresholdDb = -1.0;
      if (pRms <= 10) {
        limiterThresholdDb = -3.0;
      } else if (pRms <= 40) {
        limiterThresholdDb = -2.0;
      }
      if (isNightDialogue) {
        limiterThresholdDb = Math.min(limiterThresholdDb, -3.0);
      }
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

    const monoRecommended = Boolean(spk && (spk.monoRecommended || spk.channel_mode === 'mono'));
    const routing = computeChannelRouting({
      monoMode: Boolean(opts.monoMode),
      balanceLr: opts.balanceLr,
      swapLr: opts.swapLr,
      invertLeft: opts.invertLeft,
      invertRight: opts.invertRight,
      invertPolarity: opts.invertPolarity
    });

    const cfDefault = Boolean(spk && spk.crossfeedDefault);
    const cfRequested = opts.crossfeedEnabled === undefined || opts.crossfeedEnabled === null
      ? cfDefault
      : Boolean(opts.crossfeedEnabled);
    const rawCfStrength = opts.crossfeedStrength !== undefined && opts.crossfeedStrength !== null
      ? Number(opts.crossfeedStrength)
      : 0.28;
    const cfStrength = clamp(Number.isFinite(rawCfStrength) ? rawCfStrength : 0.28, 0.0, 0.45);
    const cfEffective = (!routing.monoMode && (isHeadphone || opts.crossfeedEnabled === true))
      ? Boolean(cfRequested && cfStrength > 0.01)
      : false;
    const cfDirectGain = cfEffective ? Number((1.0 / (1.0 + cfStrength)).toFixed(6)) : 1.0;
    const cfCrossGain = cfEffective ? Number((cfStrength / (1.0 + cfStrength)).toFixed(6)) : 0.0;

    return {
      deviceClass: resolvedDeviceClass,
      bandsHz: ISO_BANDS_HZ,
      qFactor: EQ_FILTER_Q,
      hpfHz,
      hpfQ: 0.707,
      baseGains,
      presetId: preset.id,
      presetLabel: preset.fullLabel || preset.label,
      presetOffsets: preset.offsets,
      nightMode: isNightDialogue,
      finalGains,
      combinedGains,
      effectBandOffsets,
      placement: {
        id: placementKey,
        label: placementCfg.label,
        shortLabel: placementCfg.shortLabel,
        kind: placementCfg.kind,
        freqHz: placementFreqHz,
        gainDb: placementGainDb
      },
      fit: {
        id: fitKey,
        label: fitCfg.label,
        shortLabel: fitCfg.shortLabel,
        freqHz: fitFreqHz,
        gainDb: isHeadphone ? fitGainDb : 0.0,
        secondaryFreqHz: fitSecFreqHz,
        secondaryGainDb: isHeadphone ? fitSecGainDb : 0.0
      },
      sibilanceGuard: {
        enabled: sibEnabled,
        freqHz: Number(sibHz.toFixed(1)),
        gainDb: roundToHalfDb(sibCutDb),
        q: 2.6
      },
      crossfeed: {
        enabled: cfEffective,
        requested: cfRequested,
        strength: Number(cfStrength.toFixed(3)),
        cutoffHz: CROSSFEED_CUTOFF_HZ,
        directGain: cfDirectGain,
        crossGain: cfCrossGain
      },
      notchFilters: cleanNotches,
      monoRecommended,
      recommendedPlacement: String((spk && spk.recommendedPlacement) || 'free'),
      recommendedFit: String((spk && (spk.recommendedFit || spk.recommended_fit)) || 'sealed'),
      routing,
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
   * Evalúa la magnitud combinada (en dB) analítica de toda la cadena de filtros sobre freqsHz.
   */
  function evaluateCombinedResponseDb(freqsHz, dsp, options) {
    const opts = options || {};
    const hpfOn = opts.hpfEnabled !== false;
    const sampleRate = Number(opts.fs) || DEFAULT_SAMPLE_RATE_HZ;
    const bassShelfDb = Number(opts.bassDb) || 0;
    const trebleShelfDb = Number(opts.trebleDb) || 0;
    const bands = (dsp && dsp.bandsHz) || ISO_BANDS_HZ;
    const gains = (dsp && dsp.finalGains) || [];
    const fx = (dsp && dsp.effects) || {};
    const placement = (dsp && dsp.placement) || {};
    const fit = (dsp && dsp.fit) || {};
    const sib = (dsp && dsp.sibilanceGuard) || {};
    const isHeadphone = (dsp && dsp.deviceClass) === 'headphone';
    const minSafeBassFloor = isHeadphone ? 45 : 85;
    const notches = normalizeNotchFilters(dsp && dsp.notchFilters, sampleRate * 0.45);
    const out = [];

    for (let i = 0; i < freqsHz.length; i += 1) {
      const f = Math.max(1, Number(freqsHz[i]) || 20);
      let db = 0;

      if (hpfOn && dsp && dsp.hpfHz > 10) {
        const ratio = dsp.hpfHz / f;
        const magSq = 1 / (1 + Math.pow(ratio, 8));
        db += 10 * Math.log10(Math.max(1e-8, magSq));
      }

      for (let b = 0; b < bands.length; b += 1) {
        const gainDb = gains[b] || 0;
        if (Math.abs(gainDb) > 0.01) {
          db += evalPeakingDb(f, bands[b], (dsp && dsp.qFactor) || EQ_FILTER_Q, gainDb, sampleRate);
        }
      }

      if (fx.safeBassGainDb && Math.abs(fx.safeBassGainDb) > 0.01) {
        const effectiveBassFc = Math.max(Number(fx.safeBassHz) || 135, minSafeBassFloor, hpfOn && dsp ? dsp.hpfHz : 0);
        db += evalPeakingDb(f, effectiveBassFc, 1.05, fx.safeBassGainDb, sampleRate);
      }
      if (fx.vocalClarityCutDb && Math.abs(fx.vocalClarityCutDb) > 0.01) {
        db += evalPeakingDb(f, 250, 1.4, fx.vocalClarityCutDb, sampleRate);
      }
      if (fx.vocalClarityBoostDb && Math.abs(fx.vocalClarityBoostDb) > 0.01) {
        db += evalPeakingDb(f, 1750, 0.85, fx.vocalClarityBoostDb, sampleRate);
      }

      if (Math.abs(bassShelfDb) > 0.01) {
        db += evalShelfDb(f, 140, 0.7071, bassShelfDb, 'low', sampleRate);
      }
      if (Math.abs(trebleShelfDb) > 0.01) {
        db += evalShelfDb(f, 6000, 0.7071, trebleShelfDb, 'high', sampleRate);
      }

      if (placement.kind === 'low_shelf' && Math.abs(placement.gainDb || 0) >= 0.01) {
        db += evalShelfDb(f, placement.freqHz || 180, 0.7071, placement.gainDb, 'low', sampleRate);
      } else if (placement.kind === 'safe_boost' && Math.abs(placement.gainDb || 0) >= 0.01) {
        const safeOutFc = Math.max(Number(placement.freqHz) || 180, 85, hpfOn && dsp ? dsp.hpfHz : 0);
        db += evalPeakingDb(f, safeOutFc, 1.05, placement.gainDb, sampleRate);
      }

      if (fit && Math.abs(Number(fit.gainDb) || 0) >= 0.01) {
        db += evalShelfDb(f, Number(fit.freqHz) || 110, 0.7071, Number(fit.gainDb), 'low', sampleRate);
      }
      if (fit && Math.abs(Number(fit.secondaryGainDb) || 0) >= 0.01) {
        db += evalPeakingDb(f, Number(fit.secondaryFreqHz) || 6000, 1.2, Number(fit.secondaryGainDb), sampleRate);
      }
      if (sib && sib.enabled && Math.abs(Number(sib.gainDb) || 0) >= 0.01) {
        db += evalPeakingDb(f, Number(sib.freqHz) || 6800, Number(sib.q) || 2.6, Number(sib.gainDb), sampleRate);
      }

      for (const nf of notches) {
        db += evalPeakingDb(f, nf.fc, nf.q, nf.gainDb, sampleRate);
      }

      out.push(Math.max(-80, db));
    }

    return out;
  }

  /**
   * Estima la sonoridad RMS perceptual (dB) de una configuración DSP respecto a 0 dB plano.
   */
  function estimatePerceivedLoudnessDb(dsp, options) {
    if (!dsp || typeof dsp !== 'object' || Object.keys(dsp).length === 0) {
      return 0.0;
    }
    const opts = options || {};
    const preDb = Number(dsp.preGainDb ?? dsp.pre_gain_db ?? 0) || 0;
    const comp = dsp.compressor || {};
    const makeupDb = comp.enabled
      ? (Number(comp.makeupDb ?? comp.makeup_db ?? 0) || 0) * 0.45
      : 0;

    const respDb = evaluateCombinedResponseDb(PERCEPTUAL_FREQS_HZ, dsp, opts);
    let energySum = 0;
    for (let i = 0; i < respDb.length; i += 1) {
      const linSq = Math.pow(10, clamp(respDb[i], -48, 24) / 10);
      energySum += PERCEPTUAL_WEIGHTS[i] * linSq;
    }
    const avgEnergy = Math.max(1e-6, energySum / PERCEPTUAL_WEIGHT_SUM);
    const eqRmsDb = 10 * Math.log10(avgEnergy);
    return Number(clamp(preDb + makeupDb + eqRmsDb, -24, 12).toFixed(2));
  }

  /**
   * Calcula atenuaciones seguras (<= 0.0 dB) por memoria (Slot A, Slot B, Original/Bypass)
   * para igualar exactamente el volumen perceptual sin introducir clipping digital.
   */
  function computeLoudnessMatchedTrims(slots, fs) {
    if (!slots || typeof slots !== 'object') {
      return {};
    }
    const keys = Object.keys(slots);
    if (keys.length === 0) return {};

    const loudnessMap = {};
    for (const slotKey of keys) {
      const cfg = slots[slotKey];
      if (!cfg || cfg.bypassed) {
        loudnessMap[slotKey] = 0.0;
        continue;
      }
      const dsp = cfg.dsp !== undefined ? cfg.dsp : cfg;
      loudnessMap[slotKey] = estimatePerceivedLoudnessDb(dsp, {
        hpfEnabled: cfg.hpfEnabled !== false && cfg.hpf_enabled !== false,
        bassDb: Number(cfg.bassDb ?? cfg.bass_db ?? 0) || 0,
        trebleDb: Number(cfg.trebleDb ?? cfg.treble_db ?? 0) || 0,
        fs
      });
    }

    const targetLoudness = Math.min(...Object.values(loudnessMap));
    const trims = {};
    for (const slotKey of keys) {
      let trimDb = Number(clamp(targetLoudness - loudnessMap[slotKey], -18.0, 0.0).toFixed(2));
      if (Math.abs(trimDb) < 0.05) trimDb = 0.0;
      trims[slotKey] = trimDb;
    }
    return trims;
  }

  function computeLoudnessMatchedLinear(slots, fs) {
    const trims = computeLoudnessMatchedTrims(slots, fs);
    const out = {};
    for (const key of Object.keys(trims)) {
      out[key] = Number(Math.pow(10, trims[key] / 20).toFixed(6));
    }
    return out;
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
      presetId: opts.presetId || activeDsp.presetId || 'flat_target',
      placementMode: opts.placementMode || (activeDsp.placement && activeDsp.placement.id) || 'free',
      fitMode: opts.fitMode || (activeDsp.fit && activeDsp.fit.id) || 'sealed'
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

    const loudnessMatchedTrimsDb = computeLoudnessMatchedTrims({
      A: { dsp: activeDsp },
      B: { dsp: compareDsp },
      bypass: null
    });

    return {
      compareSpeaker,
      compareDsp,
      hpfDiffHz,
      preGainDiffDb,
      dominantFreqHz,
      dominantDeltaDb,
      hpfText,
      preGainText,
      tonalSummary,
      loudnessMatchedTrimsDb
    };
  }

  /**
   * Busca bocinas o audífonos por clase de dispositivo, categoría, modelo, marca o alias locales.
   */
  function searchSpeakers(speakers, query, options) {
    const opts = options || {};
    const list = Array.isArray(speakers) ? speakers : [];
    const deviceClassFilter = opts.deviceClass || '';
    const categoryFilter = opts.category || '';
    const cleanQuery = (query || '').trim().toLowerCase();

    return list.filter((spk) => {
      if (deviceClassFilter && deviceClassFilter !== 'all') {
        if (inferDeviceClass(spk) !== deviceClassFilter) {
          return false;
        }
      }
      if (categoryFilter && categoryFilter !== 'all') {
        if (String(spk.category || '') !== categoryFilter) {
          return false;
        }
      }
      if (!cleanQuery) {
        return true;
      }
      const specs = spk.specs || {};
      const haystack = [
        spk.model_name || '',
        spk.brand || '',
        spk.category || '',
        specs.form_factor || '',
        specs.driver_type || '',
        spk.claimed_pmpo_label || '',
        ...(Array.isArray(spk.model_aliases) ? spk.model_aliases : []),
        ...(Array.isArray(spk.bluetooth_keywords) ? spk.bluetooth_keywords : [])
      ].join(' ').toLowerCase();
      return haystack.includes(cleanQuery);
    });
  }

  /**
   * Valida los datos ingresados manualmente (bocina o audífono) antes de construir un perfil.
   */
  function validateManualSpeakerInput(input) {
    const errors = [];
    const data = input || {};
    const isHeadphone = inferDeviceClass(data, data.deviceClass || data.device_class) === 'headphone';
    const modelName = (data.model_name || '').trim();
    const brand = (data.brand || '').trim();
    const fMin = Number(data.freq_min_hz);
    const fMax = Number(data.freq_max_hz);
    const pRms = Number(data.power_rms_watts);
    const impedance = Number(data.impedance_ohms);

    const minFMin = isHeadphone ? 18 : 30;
    const maxFMax = isHeadphone ? 40000 : 24000;
    const minPower = isHeadphone ? 0.01 : 1;
    const maxImpedance = isHeadphone ? 600 : 16;

    if (modelName.length < 3) {
      errors.push(`El nombre descriptivo ${isHeadphone ? 'del audífono' : 'de la bocina'} debe tener al menos 3 caracteres.`);
    }
    if (brand.length < 2) {
      errors.push('La marca o etiqueta (ej. "Genérica") debe tener al menos 2 caracteres.');
    }
    if (!Number.isFinite(fMin) || fMin < minFMin || fMin > 300) {
      errors.push(`La frecuencia mínima debe estar entre ${minFMin} Hz y 300 Hz.`);
    }
    if (!Number.isFinite(fMax) || fMax < 8000 || fMax > maxFMax) {
      errors.push(`La frecuencia máxima debe estar entre 8000 Hz y ${maxFMax} Hz.`);
    }
    if (Number.isFinite(fMin) && Number.isFinite(fMax) && fMin >= fMax) {
      errors.push('La frecuencia mínima debe ser menor que la máxima.');
    }
    if (!Number.isFinite(pRms) || pRms < minPower || pRms > 500) {
      errors.push(
        isHeadphone
          ? 'La potencia de entrada debe estar entre 0.01 W (10 mW) y 500 W (nunca uses PMPO).'
          : 'La potencia RMS estimada/real debe estar entre 1 W y 500 W (nunca uses PMPO).'
      );
    }
    if (!Number.isFinite(impedance) || impedance < 2 || impedance > maxImpedance) {
      errors.push(`La impedancia debe estar entre 2 y ${maxImpedance} ohmios.`);
    }

    return {
      valid: errors.length === 0,
      errors
    };
  }

  function toSlug(text) {
    return (text || 'dispositivo-personalizado')
      .toLowerCase()
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 60) || 'dispositivo-personalizado';
  }

  function buildSpeakerExportJson(speaker, dspMeta) {
    const spk = speaker || {};
    const specs = spk.specs || {};
    const devClass = inferDeviceClass(spk, spk.deviceClass);
    const isHeadphone = devClass === 'headphone';
    const id = spk.id && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(spk.id)
      ? spk.id
      : toSlug(spk.model_name);

    const payload = {
      id,
      deviceClass: devClass,
      model_name: spk.model_name,
      brand: spk.brand || 'Genérica',
      category: spk.category || (isHeadphone ? 'over_ear_closed' : 'compact_portable'),
      is_generic_category_profile: Boolean(spk.is_generic_category_profile),
      confidence_level: spk.confidence_level || 'estimado',
      data_source: spk.data_source || 'Reporte comunitario desde Open Speaker EQ',
      claimed_pmpo_label: isHeadphone ? null : (spk.claimed_pmpo_label || null),
      model_aliases: Array.isArray(spk.model_aliases) ? spk.model_aliases : [],
      specs: {
        freq_min_hz: Number(specs.freq_min_hz),
        freq_max_hz: Number(specs.freq_max_hz),
        impedance_ohms: Number(specs.impedance_ohms || (isHeadphone ? 32 : 4)),
        power_rms_watts: Number(specs.power_rms_watts),
        power_peak_watts: specs.power_peak_watts ? Number(specs.power_peak_watts) : null,
        sensitivity_db: specs.sensitivity_db ? Number(specs.sensitivity_db) : null,
        driver_type: specs.driver_type || (isHeadphone ? 'dynamic_headphone' : 'full_range'),
        enclosure_type: specs.enclosure_type || (isHeadphone ? 'closed_back_plastic' : 'passive_radiator_compact')
      },
      connections: Array.isArray(spk.connections) && spk.connections.length > 0
        ? spk.connections
        : [isHeadphone ? 'aux' : 'bluetooth'],
      monoRecommended: Boolean(spk.monoRecommended),
      notchHintsHz: Array.isArray(spk.notchHintsHz) ? spk.notchHintsHz : [],
      notes: spk.notes || ''
    };

    if (specs.form_factor) {
      payload.specs.form_factor = specs.form_factor;
    }

    if (isHeadphone) {
      payload.recommendedFit = spk.recommendedFit || 'sealed';
      payload.crossfeedDefault = spk.crossfeedDefault !== undefined ? Boolean(spk.crossfeedDefault) : true;
      payload.sibilanceGuardDefault = Boolean(spk.sibilanceGuardDefault);
      if (spk.sibilanceGuardHz) {
        payload.sibilanceGuardHz = Number(spk.sibilanceGuardHz);
      }
    } else {
      payload.recommendedPlacement = spk.recommendedPlacement || 'free';
    }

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
    MONO_SUM_GAIN,
    MAX_NOTCH_FILTERS,
    DEFAULT_SAMPLE_RATE_HZ,
    CROSSFEED_CUTOFF_HZ,
    ENCLOSURE_HPF_FACTOR,
    PLACEMENT_ORDER,
    PLACEMENT_MODES,
    FIT_ORDER,
    FIT_MODES,
    USE_PRESETS,
    HEADPHONE_PRESET_ORDER,
    HEADPHONE_PRESETS,
    ALL_PRESETS,
    EMBEDDED_SPEAKERS,
    clamp,
    roundToHalfDb,
    inferDeviceClass,
    getPresetDefinition,
    normalizeNotchFilters,
    downmixStereoToMonoSample,
    computeChannelRouting,
    calculateDspProfile,
    evaluateCombinedResponseDb,
    estimatePerceivedLoudnessDb,
    computeLoudnessMatchedTrims,
    computeLoudnessMatchedLinear,
    compareDspProfiles,
    searchSpeakers,
    validateManualSpeakerInput,
    toSlug,
    buildSpeakerExportJson
  };

  const EqCalc = api;

  if (typeof globalThis !== 'undefined') {
    globalThis.EqCalc = EqCalc;
    globalThis.OpenSpeakerEqCalculator = EqCalc;
  }
  if (typeof window !== 'undefined') {
    window.EqCalc = EqCalc;
    window.OpenSpeakerEqCalculator = EqCalc;
  }
  if (typeof self !== 'undefined') {
    self.EqCalc = EqCalc;
    self.OpenSpeakerEqCalculator = EqCalc;
  }
  if (typeof globalScope !== 'undefined' && globalScope) {
    globalScope.EqCalc = EqCalc;
    globalScope.OpenSpeakerEqCalculator = EqCalc;
  }
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = EqCalc;
  }
})(
  typeof globalThis !== 'undefined'
    ? globalThis
    : (typeof self !== 'undefined'
      ? self
      : (typeof window !== 'undefined'
        ? window
        : (typeof global !== 'undefined' ? global : {})))
);
