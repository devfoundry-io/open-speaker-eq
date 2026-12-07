/**
 * psychoBassWorklet.js
 * AudioWorkletProcessor para graves psicoacústicos ("missing fundamental")
 * en altavoces compactos sin sobrecargar la excursión mecánica del cono.
 *
 * Flujo por canal (fuera del hilo principal):
 *   Entrada -> Pasa-banda subgrave (~55 Hz a ~115 Hz según fMin)
 *   -> Generador armónico suave (tanh + componente asimétrico de 2.º armónico)
 *   -> Bloqueador de continua (HPF 20 Hz) -> Pasa-banda armónico (110 Hz – 280 Hz)
 *   -> Suma segura controlada por parámetro `intensity` (0.0 – 1.0)
 */

class PsychoBassProcessor extends AudioWorkletProcessor {
  static get parameterDescriptors() {
    return [
      {
        name: 'intensity',
        defaultValue: 0,
        minValue: 0,
        maxValue: 1,
        automationRate: 'k-rate'
      },
      {
        name: 'fMin',
        defaultValue: 100,
        minValue: 30,
        maxValue: 300,
        automationRate: 'k-rate'
      }
    ];
  }

  constructor() {
    super();
    this.channelStates = [];
    this.lastFMin = -1;
    this.lastSampleRate = -1;

    // Coeficientes biquad compartidos para los filtros del trabajo en AudioWorklet
    this.inHp = { b0: 1, b1: 0, b2: 0, a1: 0, a2: 0 };
    this.inLp = { b0: 1, b1: 0, b2: 0, a1: 0, a2: 0 };
    this.outHp = { b0: 1, b1: 0, b2: 0, a1: 0, a2: 0 };
    this.outLp = { b0: 1, b1: 0, b2: 0, a1: 0, a2: 0 };
    this.dcCoeffR = 0.997;

    this.updateCoefficients(100);
  }

  ensureChannelStates(count) {
    while (this.channelStates.length < count) {
      this.channelStates.push({
        inHpX1: 0, inHpX2: 0, inHpY1: 0, inHpY2: 0,
        inLpX1: 0, inLpX2: 0, inLpY1: 0, inLpY2: 0,
        dcX1: 0, dcY1: 0,
        outHpX1: 0, outHpX2: 0, outHpY1: 0, outHpY2: 0,
        outLpX1: 0, outLpX2: 0, outLpY1: 0, outLpY2: 0
      });
    }
  }

  computeBiquadHighpass(fc, q, fs) {
    const safeFc = Math.max(15, Math.min(fs * 0.45, fc));
    const w0 = (2 * Math.PI * safeFc) / fs;
    const cosW0 = Math.cos(w0);
    const alpha = Math.sin(w0) / (2 * q);
    const a0 = 1 + alpha;
    return {
      b0: ((1 + cosW0) / 2) / a0,
      b1: (-(1 + cosW0)) / a0,
      b2: ((1 + cosW0) / 2) / a0,
      a1: (-2 * cosW0) / a0,
      a2: (1 - alpha) / a0
    };
  }

  computeBiquadLowpass(fc, q, fs) {
    const safeFc = Math.max(20, Math.min(fs * 0.45, fc));
    const w0 = (2 * Math.PI * safeFc) / fs;
    const cosW0 = Math.cos(w0);
    const alpha = Math.sin(w0) / (2 * q);
    const a0 = 1 + alpha;
    return {
      b0: ((1 - cosW0) / 2) / a0,
      b1: (1 - cosW0) / a0,
      b2: ((1 - cosW0) / 2) / a0,
      a1: (-2 * cosW0) / a0,
      a2: (1 - alpha) / a0
    };
  }

  updateCoefficients(fMin) {
    const clampedFMin = Math.max(30, Math.min(300, Number(fMin) || 100));
    const fs = Math.max(8000, sampleRate || 48000);

    if (
      Math.abs(clampedFMin - this.lastFMin) < 0.5 &&
      Math.abs(fs - this.lastSampleRate) < 1
    ) {
      return;
    }

    this.lastFMin = clampedFMin;
    this.lastSampleRate = fs;

    // Banda subgrave de entrada adaptada a fMin (aprox. 55 Hz – 115 Hz)
    const subLowHz = Math.max(50, Math.min(68, Math.round(clampedFMin * 0.56)));
    const subHighHz = Math.max(110, Math.min(130, Math.round(clampedFMin * 1.15)));

    this.inHp = this.computeBiquadHighpass(subLowHz, 0.707, fs);
    this.inLp = this.computeBiquadLowpass(subHighHz, 0.707, fs);

    // Bloqueador de corriente continua (20 Hz) para eliminar el offset DC de la asimetría par
    this.dcCoeffR = Math.exp((-2 * Math.PI * 20) / fs);

    // Pasa-banda de salida estrictamente en la zona armónica audible (110 Hz – 280 Hz)
    this.outHp = this.computeBiquadHighpass(110, 0.707, fs);
    this.outLp = this.computeBiquadLowpass(280, 0.707, fs);
  }

  process(inputs, outputs, parameters) {
    const input = inputs[0];
    const output = outputs[0];
    if (!output || output.length === 0) {
      return true;
    }
    if (!input || input.length === 0) {
      for (let ch = 0; ch < output.length; ch += 1) {
        output[ch].fill(0);
      }
      return true;
    }

    const intensityRaw = parameters.intensity && parameters.intensity.length > 0
      ? parameters.intensity[0]
      : 0;
    const fMinRaw = parameters.fMin && parameters.fMin.length > 0
      ? parameters.fMin[0]
      : 100;

    const intensity = Math.max(0, Math.min(1, intensityRaw));
    this.updateCoefficients(fMinRaw);

    const channelCount = Math.min(input.length, output.length);
    this.ensureChannelStates(channelCount);

    // Bypass de costo mínimo cuando la intensidad es 0%
    if (intensity <= 0.0001) {
      for (let ch = 0; ch < output.length; ch += 1) {
        const src = input[Math.min(ch, input.length - 1)];
        output[ch].set(src);
      }
      return true;
    }

    const { inHp, inLp, outHp, outLp, dcCoeffR } = this;
    const drive = 1.8 + intensity * 2.2;
    const mixGain = intensity * 0.52;

    for (let ch = 0; ch < output.length; ch += 1) {
      const inBuf = input[Math.min(ch, input.length - 1)];
      const outBuf = output[ch];
      const st = this.channelStates[Math.min(ch, this.channelStates.length - 1)];

      for (let i = 0; i < inBuf.length; i += 1) {
        const x = inBuf[i];

        // 1. Pasa-altos subgrave (inHp)
        const hpY =
          inHp.b0 * x +
          inHp.b1 * st.inHpX1 +
          inHp.b2 * st.inHpX2 -
          inHp.a1 * st.inHpY1 -
          inHp.a2 * st.inHpY2;
        st.inHpX2 = st.inHpX1;
        st.inHpX1 = x;
        st.inHpY2 = st.inHpY1;
        st.inHpY1 = hpY;

        // 2. Pasa-bajos subgrave (inLp)
        const subBand =
          inLp.b0 * hpY +
          inLp.b1 * st.inLpX1 +
          inLp.b2 * st.inLpX2 -
          inLp.a1 * st.inLpY1 -
          inLp.a2 * st.inLpY2;
        st.inLpX2 = st.inLpX1;
        st.inLpX1 = hpY;
        st.inLpY2 = st.inLpY1;
        st.inLpY1 = subBand;

        // 3. Generación suave de 2.º y 3.er armónico
        const driven = subBand * drive;
        const oddHarmonics = Math.tanh(driven);
        const evenHarmonic = 0.28 * subBand * driven;
        const shaped = oddHarmonics + evenHarmonic;

        // 4. Bloqueador DC (20 Hz) para proteger la bobina móvil
        const dcFiltered = shaped - st.dcX1 + dcCoeffR * st.dcY1;
        st.dcX1 = shaped;
        st.dcY1 = dcFiltered;

        // 5. Pasa-banda de salida (110 Hz – 280 Hz)
        const outHpY =
          outHp.b0 * dcFiltered +
          outHp.b1 * st.outHpX1 +
          outHp.b2 * st.outHpX2 -
          outHp.a1 * st.outHpY1 -
          outHp.a2 * st.outHpY2;
        st.outHpX2 = st.outHpX1;
        st.outHpX1 = dcFiltered;
        st.outHpY2 = st.outHpY1;
        st.outHpY1 = outHpY;

        const harmonicsOut =
          outLp.b0 * outHpY +
          outLp.b1 * st.outLpX1 +
          outLp.b2 * st.outLpX2 -
          outLp.a1 * st.outLpY1 -
          outLp.a2 * st.outLpY2;
        st.outLpX2 = st.outLpX1;
        st.outLpX1 = outHpY;
        st.outLpY2 = st.outLpY1;
        st.outLpY1 = harmonicsOut;

        // 6. Mezcla controlada con protección dura [-1, 1]
        const summed = x + harmonicsOut * mixGain;
        outBuf[i] = summed > 1 ? 1 : (summed < -1 ? -1 : summed);
      }
    }

    return true;
  }
}

registerProcessor('psycho-bass-processor', PsychoBassProcessor);
