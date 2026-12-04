package com.openspeakereq.dsp

import android.media.audiofx.DynamicsProcessing
import android.media.audiofx.Virtualizer
import android.util.Log
import kotlin.math.sqrt

/**
 * SpeakerEqEngine.kt
 * Motor DSP nativo para Android 9 a 16 (API 28+) basado en DynamicsProcessing.
 *
 * Cadena de procesamiento segura:
 *   InputGain (Pre-Ganancia segura)
 *   -> PreEq de 2 bandas (corte HPF 24 dB/oct protector)
 *   -> MBC de 3 bandas (Volumen Inteligente / Nivelador con tope estricto +6 dB antes del limitador)
 *   -> PostEq de 10 bandas ISO (incluye Refuerzo de Bajos Seguro y Claridad Vocal)
 *   -> Limiter nativo (ratio 20:1, attack 3 ms, release 150 ms)
 *   + Expansor Estéreo opcional (Virtualizer envuelto en try/catch)
 */
class SpeakerEqEngine(private val audioSessionId: Int) {

    private var dynamicsProcessing: DynamicsProcessing? = null
    @Suppress("DEPRECATION")
    private var virtualizer: Virtualizer? = null
    private var virtualizerSupported: Boolean = false

    private var currentProfile: EqCalculator.DspProfile? = null
    private var bypassed: Boolean = false
    private var hpfEnabled: Boolean = true
    private var limiterEnabled: Boolean = true
    private var stereoWidthPct: Int = 100

    fun initialize(): Boolean {
        if (dynamicsProcessing != null) {
            return true
        }

        val dpReady = try {
            val config = DynamicsProcessing.Config.Builder(
                DynamicsProcessing.VARIANT_FAVOR_FREQUENCY_RESOLUTION,
                2,       // Estéreo (L y R)
                true,    // preEqInUse (2 bandas HPF)
                2,       // preEqBandCount
                true,    // mbcInUse (Nivelador Seguro antes del limitador)
                3,       // mbcBandCount (graves / medios / agudos)
                true,    // postEqInUse (10 bandas ISO + efectos integrados)
                10,      // postEqBandCount
                true     // limiterInUse
            )
                .setPreferredFrameDuration(10.0f)
                .build()

            dynamicsProcessing = DynamicsProcessing(0, audioSessionId, config).apply {
                enabled = !bypassed
            }
            true
        } catch (ex: Exception) {
            Log.e(TAG, "No se pudo inicializar DynamicsProcessing en sesión $audioSessionId", ex)
            false
        }

        if (!dpReady) {
            return false
        }

        initVirtualizerSafely()
        currentProfile?.let { applyProfile(it) }
        return true
    }

    @Suppress("DEPRECATION")
    private fun initVirtualizerSafely() {
        try {
            val v = Virtualizer(0, audioSessionId)
            val supported = v.strengthSupported
            virtualizer = v
            virtualizerSupported = supported
            applyStereoWidthInternal()
        } catch (ex: Exception) {
            Log.w(TAG, "Expansor estéreo (Virtualizer) no soportado en sesión $audioSessionId: ${ex.message}")
            virtualizer = null
            virtualizerSupported = false
        }
    }

    fun isVirtualizerSupported(): Boolean = virtualizerSupported

    fun applyProfile(profile: EqCalculator.DspProfile) {
        currentProfile = profile
        val dp = dynamicsProcessing ?: return

        try {
            // 1. Pre-Ganancia segura
            val inputGainDb = if (bypassed) 0.0f else profile.preGainDb.toFloat()
            dp.setInputGainAllChannelsTo(inputGainDb)

            // 2. PreEq de 2 bandas simulando el corte pasa-altos (HPF)
            val preEqActive = hpfEnabled && !bypassed
            val preEq = DynamicsProcessing.Eq(true, preEqActive, 2)
            val hpf = profile.hpfHz.toFloat().coerceIn(30f, 300f)
            val subHalfGain = if (preEqActive) -24.0f else 0.0f
            val hpfCutoffGain = if (preEqActive) -6.0f else 0.0f

            preEq.setBand(0, DynamicsProcessing.EqBand(preEqActive, hpf * 0.5f, subHalfGain))
            preEq.setBand(1, DynamicsProcessing.EqBand(preEqActive, hpf, hpfCutoffGain))
            dp.setPreEqAllChannelsTo(preEq)

            // 3. MBC (Volumen Inteligente / Nivelador con tope estricto <= +6.0 dB antes del limitador)
            val loudPct = profile.effects.safeLoudnessPct.coerceIn(0, 100)
            val mbcActive = !bypassed && loudPct > 0
            val mbcFrac = loudPct / 100.0f
            val mbcPostGain = (mbcFrac * 6.0f).coerceIn(0.0f, 6.0f)
            val mbcRatio = 1.0f + mbcFrac * 1.35f
            val mbcCutoffs = floatArrayOf(250.0f, 2500.0f, 20000.0f)

            val mbc = DynamicsProcessing.Mbc(true, mbcActive, 3)
            for (b in 0 until 3) {
                mbc.setBand(
                    b,
                    DynamicsProcessing.MbcBand(
                        mbcActive,
                        mbcCutoffs[b],
                        15.0f,
                        200.0f,
                        if (mbcActive) mbcRatio else 1.0f,
                        -20.0f,
                        10.0f,
                        -90.0f,
                        1.0f,
                        0.0f,
                        if (mbcActive) mbcPostGain else 0.0f
                    )
                )
            }
            dp.setMbcAllChannelsTo(mbc)

            // 4. PostEq de 10 bandas ISO (incluye Safe Bass Boost y Claridad Vocal)
            val postEq = DynamicsProcessing.Eq(true, !bypassed, 10)
            for (i in 0 until 10) {
                val freqUpper = when (i) {
                    9 -> 20000.0f
                    else -> {
                        val fCur = profile.bandsHz[i].toDouble()
                        val fNext = profile.bandsHz[i + 1].toDouble()
                        sqrt(fCur * fNext).toFloat()
                    }
                }
                val gainDb = if (bypassed) 0.0f else profile.combinedGains[i].toFloat()
                postEq.setBand(i, DynamicsProcessing.EqBand(!bypassed, freqUpper, gainDb))
            }
            dp.setPostEqAllChannelsTo(postEq)

            // 5. Limitador nativo protector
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
            applyStereoWidthInternal()
        } catch (ex: Exception) {
            Log.e(TAG, "Error al aplicar parámetros DSP en sesión $audioSessionId", ex)
        }
    }

    @Suppress("DEPRECATION")
    private fun applyStereoWidthInternal() {
        val v = virtualizer ?: return
        if (!virtualizerSupported) return
        try {
            val active = !bypassed && stereoWidthPct > 100
            val strength = if (active) ((stereoWidthPct - 100) * 20).coerceIn(0, 1000) else 0
            v.setStrength(strength.toShort())
            v.enabled = active
        } catch (ex: Exception) {
            Log.w(TAG, "No se pudo ajustar Virtualizer: ${ex.message}")
            virtualizerSupported = false
        }
    }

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

    fun setStereoWidth(widthPct: Int) {
        stereoWidthPct = widthPct.coerceIn(50, 150)
        applyStereoWidthInternal()
    }

    fun release() {
        try {
            virtualizer?.release()
        } catch (_: Exception) {
        } finally {
            virtualizer = null
        }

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
