/**
 * desktopBridge.js
 * Puente en tiempo real y exportadores multiplataforma para ecualización global en PC:
 *   - Windows: Equalizer APO (.txt) con File System Access API (debounce 80 ms)
 *   - Linux (PipeWire): EasyEffects (.json)
 *   - macOS / Linux: CamillaDSP (.yml)
 */
(function (globalScope) {
  'use strict';

  function round1(val) {
    const n = Number(val || 0);
    if (!Number.isFinite(n) || Math.abs(n) < 0.05) return '0.0';
    return n.toFixed(1);
  }

  /**
   * Genera el bloque exacto de filtros para Equalizer APO (Windows).
   */
  function generateEqualizerApoConfig(speaker, dsp, state) {
    const st = state || {};
    const isHeadphone = Boolean(
      (dsp && dsp.deviceClass === 'headphone') ||
      (speaker && (speaker.deviceClass === 'headphone' || speaker.device_class === 'headphone'))
    );
    const classLabel = isHeadphone ? 'Audífono' : 'Bocina';
    const spkName = (speaker && speaker.model_name) || (isHeadphone ? 'Audífono genérico' : 'Bocina genérica');
    const presetId = (dsp && dsp.presetId) || st.presetId || (isHeadphone ? 'harman_smooth' : 'flat_target');
    const lines = [
      '# OpenSpeaker EQ - Configuración para Equalizer APO (Windows)',
      `# ${classLabel}: ${spkName}`,
      `# Preset: ${presetId} | Estándar: solo RMS real`,
      ''
    ];

    if (st.bypassed) {
      lines.push('# Estado: Bypass A/B activo (audio sin procesar)');
      lines.push('Preamp: 0 dB');
      lines.push('');
      return lines.join('\n');
    }

    const hpfEnabled = st.hpfEnabled !== false;
    const fx = (dsp && dsp.effects) || {};
    const preGainDb = dsp ? Number(dsp.preGainDb) : -3.0;

    lines.push(`# Pre-Ganancia automática anti-clipping`);
    lines.push(`Preamp: ${round1(preGainDb)} dB`);
    lines.push('');

    if (hpfEnabled && dsp && dsp.hpfHz) {
      lines.push('# Filtro Paso Alto protector 24 dB/oct (2x Butterworth Q=0.707)');
      lines.push(`Filter: ON HPQ Fc ${Math.round(dsp.hpfHz)} Hz Q 0.707`);
      lines.push(`Filter: ON HPQ Fc ${Math.round(dsp.hpfHz)} Hz Q 0.707`);
      lines.push('');
    }

    lines.push('# Ecualizador de 10 bandas ISO (Q=1.414)');
    const bands = (dsp && dsp.bandsHz) || [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];
    const gains = (dsp && dsp.finalGains) || new Array(10).fill(0);
    for (let i = 0; i < bands.length; i += 1) {
      lines.push(`Filter: ON PK Fc ${bands[i]} Hz Gain ${round1(gains[i])} dB Q 1.414`);
    }

    if (fx.safeBassGainDb && Math.abs(fx.safeBassGainDb) >= 0.1) {
      lines.push('');
      lines.push('# Refuerzo de Bajos Seguro (dinámico sobre fMin)');
      lines.push(`Filter: ON PK Fc ${Math.round(fx.safeBassHz || 135)} Hz Gain ${round1(fx.safeBassGainDb)} dB Q 1.050`);
    }

    if (fx.vocalClarityPct && fx.vocalClarityPct > 0) {
      lines.push('');
      lines.push('# Claridad Vocal');
      if (Math.abs(fx.vocalClarityCutDb || 0) >= 0.1) {
        lines.push(`Filter: ON PK Fc 250 Hz Gain ${round1(fx.vocalClarityCutDb)} dB Q 1.400`);
      }
      if (Math.abs(fx.vocalClarityBoostDb || 0) >= 0.1) {
        lines.push(`Filter: ON PK Fc 1750 Hz Gain ${round1(fx.vocalClarityBoostDb)} dB Q 0.850`);
      }
    }

    const placement = dsp && dsp.placement;
    if (placement && Math.abs(Number(placement.gainDb) || 0) >= 0.1) {
      lines.push('');
      lines.push(`# Posición Acústica (${placement.label || placement.id || 'libre'})`);
      if (placement.kind === 'low_shelf' || placement.filterType === 'lowshelf') {
        lines.push(`Filter: ON LSC Fc ${Math.round(placement.freqHz || 180)} Hz Gain ${round1(placement.gainDb)} dB`);
      } else {
        lines.push(`Filter: ON PK Fc ${Math.round(placement.freqHz || 120)} Hz Gain ${round1(placement.gainDb)} dB Q ${Number(placement.q || 1.05).toFixed(2)}`);
      }
    }

    const fit = dsp && dsp.fit;
    if (isHeadphone && fit && (Math.abs(Number(fit.gainDb) || 0) >= 0.1 || Math.abs(Number(fit.secondaryGainDb) || 0) >= 0.1)) {
      lines.push('');
      lines.push(`# Ajuste / Sello de Audífono (${fit.label || fit.id || 'sealed'})`);
      if (Math.abs(Number(fit.gainDb) || 0) >= 0.1) {
        lines.push(`Filter: ON LSC Fc ${Math.round(fit.freqHz || 110)} Hz Gain ${round1(fit.gainDb)} dB`);
      }
      if (Math.abs(Number(fit.secondaryGainDb) || 0) >= 0.1) {
        lines.push(`Filter: ON PK Fc ${Math.round(fit.secondaryFreqHz || 6000)} Hz Gain ${round1(fit.secondaryGainDb)} dB Q 1.20`);
      }
    }

    const sib = dsp && dsp.sibilanceGuard;
    if (sib && sib.enabled && Math.abs(Number(sib.gainDb) || 0) >= 0.1) {
      lines.push('');
      lines.push('# Guardia Anti-Sibilancia');
      lines.push(`Filter: ON PK Fc ${Math.round(sib.freqHz || 6800)} Hz Gain ${round1(sib.gainDb)} dB Q ${Number(sib.q || 2.6).toFixed(2)}`);
    }

    const cf = dsp && dsp.crossfeed;
    if (cf && cf.enabled) {
      lines.push('');
      lines.push(`# Crossfeed Natural activo (< ${Math.round(cf.cutoffHz || 700)} Hz, cruce ${Math.round((cf.strength || 0.28) * 100)}%)`);
      lines.push(`# Nota: Equalizer APO aplica crossfeed en canal matriz o vía app OpenSpeaker EQ Desktop.`);
    }

    const notches = (dsp && Array.isArray(dsp.notchFilters)) ? dsp.notchFilters : [];
    if (notches.length > 0) {
      lines.push('');
      lines.push('# Filtros Notch de Resonancia');
      notches.forEach((n) => {
        lines.push(`Filter: ON PK Fc ${Math.round(n.fc || n.freqHz || 250)} Hz Gain ${round1(n.gainDb)} dB Q ${Number(n.q || 6).toFixed(2)}`);
      });
    }

    const bassShelf = Number(st.bassDb) || 0;
    const trebleShelf = Number(st.trebleDb) || 0;
    if (Math.abs(bassShelf) >= 0.1 || Math.abs(trebleShelf) >= 0.1) {
      lines.push('');
      lines.push('# Ajuste fino de tono (Shelves)');
      if (Math.abs(bassShelf) >= 0.1) {
        lines.push(`Filter: ON LSC Fc 140 Hz Gain ${round1(bassShelf)} dB`);
      }
      if (Math.abs(trebleShelf) >= 0.1) {
        lines.push(`Filter: ON HSC Fc 6000 Hz Gain ${round1(trebleShelf)} dB`);
      }
    }

    lines.push('');
    return lines.join('\n');
  }

  /**
   * Genera un preset JSON válido para EasyEffects (Linux / PipeWire).
   */
  function generateEasyEffectsConfig(speaker, dsp, state) {
    const st = state || {};
    const bypassed = Boolean(st.bypassed);
    const hpfEnabled = st.hpfEnabled !== false;
    const limiterEnabled = st.limiterEnabled !== false;
    const stereoWidthPct = Math.max(50, Math.min(150, Number(st.stereoWidthPct) || 100));

    const bands = (dsp && dsp.bandsHz) || [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];
    const gains = (dsp && (dsp.combinedGains || dsp.finalGains)) || new Array(10).fill(0);
    const fx = (dsp && dsp.effects) || {};

    const buildChannelBands = () => {
      const obj = {};
      for (let i = 0; i < bands.length; i += 1) {
        obj[`band${i}`] = {
          frequency: bands[i],
          gain: bypassed ? 0 : Number(gains[i] || 0),
          mode: 'RLC (BT)',
          mute: false,
          q: 1.414,
          slope: 'x1',
          solo: false,
          type: 'Bell',
          width: 4.0
        };
      }
      return obj;
    };

    const stereoLevel = Number(((stereoWidthPct - 100) / 50).toFixed(2));
    const limThreshold = dsp && dsp.limiter ? Number(dsp.limiter.thresholdDb) : -3.0;

    return {
      output: {
        blocklist: [],
        plugins_order: [
          'filter#0',
          'equalizer#0',
          'compressor#0',
          'stereo_tools#0',
          'limiter#0'
        ],
        'filter#0': {
          bypass: bypassed || !hpfEnabled,
          frequency: dsp ? Math.round(dsp.hpfHz) : 100,
          'input-gain': 0.0,
          mode: '24dB/oct Butterworth',
          'output-gain': 0.0,
          resonance: 0.707,
          type: 'High-pass'
        },
        'equalizer#0': {
          balance: Number((Math.max(-100, Math.min(100, Number(st.balanceLr) || 0)) / 100).toFixed(2)),
          bypass: bypassed,
          'input-gain': bypassed ? 0.0 : Number(dsp ? dsp.preGainDb : -3.0),
          left: buildChannelBands(),
          mode: 'IIR',
          'num-bands': 10,
          'output-gain': 0.0,
          'pitch-left': 0.0,
          'pitch-right': 0.0,
          right: buildChannelBands(),
          'split-channels': false
        },
        'compressor#0': {
          attack: 15.0,
          boost: 0.0,
          bypass: bypassed || !((dsp && dsp.compressor && dsp.compressor.enabled) || fx.safeLoudnessPct > 0),
          'dry-wet': 1.0,
          'input-gain': 0.0,
          knee: -6.0,
          makeup: Number(fx.safeLoudnessGainDb || 0),
          mode: 'Downward',
          'output-gain': 0.0,
          ratio: Number((dsp && dsp.compressor ? dsp.compressor.ratio : (1.0 + ((fx.safeLoudnessPct || 0) / 100) * 1.8)).toFixed(2)),
          release: 220.0,
          threshold: Number(dsp && dsp.compressor ? dsp.compressor.thresholdDb : -22.0)
        },
        'stereo_tools#0': {
          balance: 0.0,
          bypass: bypassed || (stereoWidthPct === 100 && !st.monoMode),
          'input-gain': 0.0,
          mode: 'LR > LR (Stereo Default)',
          'output-gain': 0.0,
          'sbal': 0.0,
          'slev': 0.0,
          'stereo-base': st.monoMode ? -1.0 : stereoLevel,
          'stereo-phase': 0.0
        },
        'limiter#0': {
          alr: false,
          attack: 3.0,
          bypass: bypassed || !limiterEnabled,
          dithering: 'None',
          'external-sidechain': false,
          'gain-boost': false,
          'input-gain': 0.0,
          lookahead: 3.0,
          mode: 'Herm Thin',
          'output-gain': 0.0,
          oversampling: 'None',
          release: 150.0,
          'sidechain-preamp': 0.0,
          'stereo-link': 100.0,
          threshold: limThreshold
        }
      }
    };
  }

  /**
   * Genera configuración YAML válida para CamillaDSP (macOS / Linux).
   */
  function generateCamillaDspConfig(speaker, dsp, state) {
    const st = state || {};
    const isHeadphone = Boolean(
      (dsp && dsp.deviceClass === 'headphone') ||
      (speaker && (speaker.deviceClass === 'headphone' || speaker.device_class === 'headphone'))
    );
    const spkName = (speaker && speaker.model_name) || (isHeadphone ? 'Audífono genérico' : 'Bocina genérica');
    const bypassed = Boolean(st.bypassed);
    const hpfEnabled = st.hpfEnabled !== false;
    const bands = (dsp && dsp.bandsHz) || [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];
    const gains = (dsp && (dsp.finalGains || dsp.combinedGains)) || new Array(10).fill(0);
    const preGainDb = bypassed ? 0.0 : Number(dsp ? dsp.preGainDb : -3.0);
    const hpfHz = dsp ? Math.round(dsp.hpfHz) : 100;
    const fx = (dsp && dsp.effects) || {};

    const yaml = [
      `# OpenSpeaker EQ - CamillaDSP (${isHeadphone ? 'Audífono' : 'Bocina'}: ${spkName})`,
      'devices:',
      '  samplerate: 48000',
      '  chunksize: 1024',
      '',
      'filters:',
      '  preamp:',
      '    type: Gain',
      '    parameters:',
      `      gain: ${round1(preGainDb)}`,
      '      inverted: false',
      '      mute: false'
    ];

    const activeFilterNames = ['preamp'];

    if (!bypassed && hpfEnabled) {
      yaml.push(
        '  hpf_stage1:',
        '    type: Biquad',
        '    parameters:',
        '      type: Highpass',
        `      freq: ${hpfHz}`,
        '      q: 0.707',
        '  hpf_stage2:',
        '    type: Biquad',
        '    parameters:',
        '      type: Highpass',
        `      freq: ${hpfHz}`,
        '      q: 0.707'
      );
      activeFilterNames.push('hpf_stage1', 'hpf_stage2');
    }

    if (!bypassed) {
      for (let i = 0; i < bands.length; i += 1) {
        const name = `eq_band_${bands[i]}`;
        yaml.push(
          `  ${name}:`,
          '    type: Biquad',
          '    parameters:',
          '      type: Peaking',
          `      freq: ${bands[i]}`,
          '      q: 1.414',
          `      gain: ${round1(gains[i])}`
        );
        activeFilterNames.push(name);
      }

      if (fx.safeBassGainDb && Math.abs(fx.safeBassGainDb) >= 0.1) {
        yaml.push(
          '  safe_bass:',
          '    type: Biquad',
          '    parameters:',
          '      type: Peaking',
          `      freq: ${Math.round(fx.safeBassHz || 135)}`,
          '      q: 1.05',
          `      gain: ${round1(fx.safeBassGainDb)}`
        );
        activeFilterNames.push('safe_bass');
      }

      if (fx.vocalClarityPct && fx.vocalClarityPct > 0) {
        if (Math.abs(fx.vocalClarityCutDb || 0) >= 0.1) {
          yaml.push(
            '  vocal_cut:',
            '    type: Biquad',
            '    parameters:',
            '      type: Peaking',
            '      freq: 250',
            '      q: 1.40',
            `      gain: ${round1(fx.vocalClarityCutDb)}`
          );
          activeFilterNames.push('vocal_cut');
        }
        if (Math.abs(fx.vocalClarityBoostDb || 0) >= 0.1) {
          yaml.push(
            '  vocal_boost:',
            '    type: Biquad',
            '    parameters:',
            '      type: Peaking',
            '      freq: 1750',
            '      q: 0.85',
            `      gain: ${round1(fx.vocalClarityBoostDb)}`
          );
          activeFilterNames.push('vocal_boost');
        }
      }

      const placement = dsp && dsp.placement;
      if (placement && Math.abs(Number(placement.gainDb) || 0) >= 0.1) {
        const isShelf = placement.kind === 'low_shelf' || placement.filterType === 'lowshelf';
        yaml.push(
          '  placement_comp:',
          '    type: Biquad',
          '    parameters:',
          `      type: ${isShelf ? 'Lowshelf' : 'Peaking'}`,
          `      freq: ${Math.round(placement.freqHz || 180)}`,
          `      q: ${Number(placement.q || (isShelf ? 0.707 : 1.05)).toFixed(2)}`,
          `      gain: ${round1(placement.gainDb)}`
        );
        activeFilterNames.push('placement_comp');
      }

      const fit = dsp && dsp.fit;
      if (isHeadphone && fit && Math.abs(Number(fit.gainDb) || 0) >= 0.1) {
        yaml.push(
          '  fit_low:',
          '    type: Biquad',
          '    parameters:',
          '      type: Lowshelf',
          `      freq: ${Math.round(fit.freqHz || 110)}`,
          '      q: 0.707',
          `      gain: ${round1(fit.gainDb)}`
        );
        activeFilterNames.push('fit_low');
      }
      if (isHeadphone && fit && Math.abs(Number(fit.secondaryGainDb) || 0) >= 0.1) {
        yaml.push(
          '  fit_midhigh:',
          '    type: Biquad',
          '    parameters:',
          '      type: Peaking',
          `      freq: ${Math.round(fit.secondaryFreqHz || 6000)}`,
          '      q: 1.20',
          `      gain: ${round1(fit.secondaryGainDb)}`
        );
        activeFilterNames.push('fit_midhigh');
      }

      const sib = dsp && dsp.sibilanceGuard;
      if (sib && sib.enabled && Math.abs(Number(sib.gainDb) || 0) >= 0.1) {
        yaml.push(
          '  sibilance_guard:',
          '    type: Biquad',
          '    parameters:',
          '      type: Peaking',
          `      freq: ${Math.round(sib.freqHz || 6800)}`,
          `      q: ${Number(sib.q || 2.6).toFixed(2)}`,
          `      gain: ${round1(sib.gainDb)}`
        );
        activeFilterNames.push('sibilance_guard');
      }

      const notches = (dsp && Array.isArray(dsp.notchFilters)) ? dsp.notchFilters : [];
      notches.forEach((n, idx) => {
        const name = `notch_${idx}`;
        yaml.push(
          `  ${name}:`,
          '    type: Biquad',
          '    parameters:',
          '      type: Peaking',
          `      freq: ${Math.round(n.fc || n.freqHz || 250)}`,
          `      q: ${Number(n.q || 6).toFixed(2)}`,
          `      gain: ${round1(n.gainDb)}`
        );
        activeFilterNames.push(name);
      });

      if (dsp && dsp.crossfeed && dsp.crossfeed.enabled) {
        yaml.push(`# Crossfeed Natural activo (< ${Math.round(dsp.crossfeed.cutoffHz || 700)} Hz, fuerza ${Math.round((dsp.crossfeed.strength || 0.28) * 100)}%)`);
      }
    }

    yaml.push('', 'pipeline:');
    for (const ch of [0, 1]) {
      yaml.push('  - type: Filter');
      yaml.push(`    channel: ${ch}`);
      yaml.push('    names:');
      activeFilterNames.forEach((n) => yaml.push(`      - ${n}`));
    }
    yaml.push('');

    return yaml.join('\n');
  }

  class DesktopLiveBridge {
    constructor() {
      this.fileHandle = null;
      this.fileName = '';
      this.debounceTimer = null;
      this.debounceMs = 80;
      this.lastSyncAt = null;
    }

    supportsFileSystemAccess() {
      return typeof globalScope.showSaveFilePicker === 'function';
    }

    isConnected() {
      return Boolean(this.fileHandle);
    }

    async connectAndWriteInitial(initialText) {
      if (!this.supportsFileSystemAccess()) {
        throw new Error('Tu navegador no admite escritura directa en disco.');
      }
      const handle = await globalScope.showSaveFilePicker({
        suggestedName: 'openspeaker_eq.txt',
        types: [
          {
            description: 'Configuración Equalizer APO (.txt)',
            accept: { 'text/plain': ['.txt'] }
          }
        ]
      });
      this.fileHandle = handle;
      this.fileName = handle.name || 'openspeaker_eq.txt';
      await this.writeNow(initialText);
      return { fileName: this.fileName };
    }

    async writeNow(content) {
      if (!this.fileHandle) return false;
      const writable = await this.fileHandle.createWritable();
      await writable.write(content);
      await writable.close();
      this.lastSyncAt = new Date();
      return true;
    }

    scheduleSync(speaker, dsp, state, onWritten, onError) {
      if (!this.fileHandle) return;
      if (this.debounceTimer) {
        clearTimeout(this.debounceTimer);
      }
      this.debounceTimer = setTimeout(async () => {
        this.debounceTimer = null;
        try {
          const txt = generateEqualizerApoConfig(speaker, dsp, state);
          await this.writeNow(txt);
          if (onWritten) onWritten(this.fileName);
        } catch (err) {
          if (onError) onError(err);
        }
      }, this.debounceMs);
    }

    disconnect() {
      if (this.debounceTimer) {
        clearTimeout(this.debounceTimer);
        this.debounceTimer = null;
      }
      this.fileHandle = null;
      this.fileName = '';
    }
  }

  function downloadConfigFile(filename, content, mimeType) {
    const blob = new Blob([content], { type: mimeType || 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const api = {
    generateEqualizerApoConfig,
    generateEasyEffectsConfig,
    generateCamillaDspConfig,
    DesktopLiveBridge,
    downloadConfigFile
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  globalScope.OpenSpeakerDesktopBridge = api;
})(typeof window !== 'undefined' ? window : globalThis);
