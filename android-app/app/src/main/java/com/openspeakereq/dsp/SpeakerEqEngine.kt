package com.openspeakereq.dsp

import android.media.audiofx.DynamicsProcessing
import android.util.Log

/**
 * SpeakerEqEngine.kt
 * Motor DSP nativo para Android 9+ (API 28+) basado en android.media.audiofx.DynamicsProcessing.
 *
 * Estructura de procesamiento:
 *   InputGain (Pre-Ganancia segura)
 *   -> PreEq de 2 bandas (corte HPF protector para bocinas pequeñas)
 *   -> PostEq de 10 bandas ISO (31 Hz - 16 kHz)
 *   -> Limiter nativo (ratio 20:1, attack 3 ms, release 150 ms)
 */
class SpeakerEqEngine(private val audioSessionId: Int) {

    private var dynamicsProcessing: DynamicsProcessing? = null
    private var currentProfile: EqCalculator.DspProfile? = null
    private var bypassed: Boolean = false
    private var hpfEnabled: Boolean = true
    private var limiterEnabled: Boolean = true

    /**
     * Inicializa el efecto nativo DynamicsProcessing asociado a la sesión de audio indicada.
     */
    fun initialize(): Boolean {
        if (dynamicsProcessing != null) {
            return true
        }

        return try {
            val config = DynamicsProcessing.Config.Builder(
                DynamicsProcessing.VARIANT_FAVOR_FREQUENCY_RESOLUTION,
                2,       // Canales estéreo (L y R)
                true,    // preEqInUse (2 bandas para aproximar HPF)
                2,       // preEqBandCount
                false,   // mbcInUse (no usamos compresor multibanda)
                0,
                true,    // postEqInUse (10 bandas ISO)
                10,      // postEqBandCount
                true     // limiterInUse
            )
                .setPreferredFrameDuration(10.0f)
                .build()

            dynamicsProcessing = DynamicsProcessing(0, audioSessionId, config).apply {
                enabled = !bypassed
            }

            currentProfile?.let { applyProfile(it) }
            true
        } catch (ex: Exception) {
            Log.e(TAG, "No se pudo inicializar DynamicsProcessing en sesión $audioSessionId", ex)
            false
        }
    }

    /**
     * Aplica la curva calculada por EqCalculator al procesador nativo de Android.
     */
    fun applyProfile(profile: EqCalculator.DspProfile) {
        currentProfile = profile
        val dp = dynamicsProcessing ?: return

        try {
            // 1. Pre-Ganancia segura (InputGain en dB)
            val inputGainDb = if (bypassed) 0.0f else profile.preGainDb.toFloat()
            dp.setInputGainAllChannelsTo(inputGainDb)

            // 2. PreEq de 2 bandas simulando el corte pasa-altos (HPF) bajo hpfHz
            // En DynamicsProcessing.Eq, cutoffFrequency define el límite superior de cada banda.
            val preEq = DynamicsProcessing.Eq(true, hpfEnabled && !bypassed, 2)
            val hpf = profile.hpfHz.toFloat().coerceIn(30f, 300f)
            val subHalfGain = if (hpfEnabled && !bypassed) -24.0f else 0.0f
            val hpfCutoffGain = if (hpfEnabled && !bypassed) -6.0f else 0.0f

            preEq.setBand(0, DynamicsProcessing.EqBand(hpfEnabled && !bypassed, hpf * 0.5f, subHalfGain))
            preEq.setBand(1, DynamicsProcessing.EqBand(hpfEnabled && !bypassed, hpf, hpfCutoffGain))
            dp.setPreEqAllChannelsTo(preEq)

            // 3. PostEq de 10 bandas ISO (31 Hz a 16 kHz)
            val postEq = DynamicsProcessing.Eq(true, !bypassed, 10)
            for (i in 0 until 10) {
                val freqUpper = when (i) {
                    9 -> 20000.0f
                    else -> {
                        // Punto medio geométrico hacia la siguiente banda ISO
                        val fCur = profile.bandsHz[i].toDouble()
                        val fNext = profile.bandsHz[i + 1].toDouble()
                        kotlin.math.sqrt(fCur * fNext).toFloat()
                    }
                }
                val gainDb = if (bypassed) 0.0f else profile.finalGains[i].toFloat()
                postEq.setBand(i, DynamicsProcessing.EqBand(!bypassed, freqUpper, gainDb))
            }
            dp.setPostEqAllChannelsTo(postEq)

            // 4. Limitador nativo protector (attack y release en milisegundos en Android)
            val limActive = limiterEnabled && !bypassed
            val limiter = DynamicsProcessing.Limiter(
                true,
                limActive,
                0,
                profile.limiter.attackMs,
                profile.limiter.releaseMs,
                profile.limiter.ratio.toFloat(),
                profile.limiter.thresholdDb.toFloat(),
                0.0f
            )
            dp.setLimiterAllChannelsTo(limiter)

            dp.enabled = !bypassed
        } catch (ex: Exception) {
            Log.e(TAG, "Error al aplicar parámetros DSP en sesión $audioSessionId", ex)
        }
    }

    /**
     * Activa o desactiva el modo Bypass A/B sin destruir la instancia de DynamicsProcessing.
     */
    fun setBypass(isBypassed: Boolean) {
        bypassed = isBypassed
        currentProfile?.let { applyProfile(it) }
    }

    fun setHpfEnabled(enabled: Boolean) {
        hpfEnabled = enabled
        currentProfile?.let { applyProfile(it) }
    }

    fun setLimiterEnabled(enabled: Boolean) {
        limiterEnabled = enabled
        currentProfile?.let { applyProfile(it) }
    }

    fun release() {
        try {
            dynamicsProcessing?.release()
        } catch (_: Exception) {
        } finally {
            dynamicsProcessing = null
        }
    }

    companion object {
        private const val TAG = "SpeakerEqEngine"
    }
}
