package com.openspeakereq.dsp

import android.media.audiofx.DynamicsProcessing
import android.media.audiofx.Virtualizer
import android.util.Log
import kotlin.math.exp
import kotlin.math.log2
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.round

/**
 * SpeakerEqEngine.kt
 * Motor DSP Dual-Stage nativo para Android 9 a 17 (API 28+) basado en DynamicsProcessing.
 *
 * Cadena de procesamiento estrictamente separada:
 *   InputGain (Pre-Ganancia global que suma PreEQ + PostEQ para 0 clipping digital)
 *   -> PreEQ (12 bandas): 2 bandas sub-HPF progresivo en fMin + 10 bandas base de hardware + Safe Bass
 *   -> MBC (3 bandas): Volumen Inteligente / Nivelador (<= +6.0 dB) y control de picos en graves
 *   -> PostEQ (10 bandas): Presets rápidos + offsets personales + mic + Claridad Vocal + Loudness Adaptativo
 *   -> Limiter nativo (ratio 20:1, attack 3 ms, release 150 ms)
 *   + Expansor Estéreo opcional (Virtualizer envuelto en try/catch)
 */
class SpeakerEqEngine(private val audioSessionId: Int) {

    private val lock = Any()
    private var dynamicsProcessing: DynamicsProcessing? = null
    @Suppress("DEPRECATION")
    private var virtualizer: Virtualizer? = null
    private var virtualizerSupported: Boolean = false
    @Volatile
    private var released: Boolean = false

    private var currentProfile: EqCalculator.DspProfile? = null
    private var adaptiveLoudnessOffsets: DoubleArray = DoubleArray(10)
    private var bypassed: Boolean = false
    private var hpfEnabled: Boolean = true
    private var limiterEnabled: Boolean = true
    private var stereoWidthPct: Int = 100

    fun initialize(): Boolean = synchronized(lock) {
        if (released) return false
        if (dynamicsProcessing != null) return true

        val dpReady = try {
            val config = DynamicsProcessing.Config.Builder(
                DynamicsProcessing.VARIANT_FAVOR_FREQUENCY_RESOLUTION,
                2,    // Estéreo (L y R)
                true, // preEqInUse: 2 sub-HPF + 10 corrección física bocina
                PRE_EQ_BAND_COUNT,
                true, // mbcInUse: nivelador + control picos graves
                MBC_BAND_COUNT,
                true, // postEqInUse: usuario + presets + claridad + loudness adaptativo
                POST_EQ_BAND_COUNT,
                true  // limiterInUse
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

        if (!dpReady) return false

        initVirtualizerSafely()
        currentProfile?.let { applyProfileLocked(it) }
        return true
    }

    @Suppress("DEPRECATION")
    private fun initVirtualizerSafely() {
        try {
            val v = Virtualizer(0, audioSessionId)
            virtualizerSupported = v.strengthSupported
            virtualizer = v
            applyStereoWidthLocked()
        } catch (ex: Exception) {
            Log.w(TAG, "Expansor estéreo no soportado en sesión $audioSessionId: ${ex.message}")
            virtualizer = null
            virtualizerSupported = false
        }
    }

    fun isVirtualizerSupported(): Boolean = virtualizerSupported

    fun applyProfile(profile: EqCalculator.DspProfile) = synchronized(lock) {
        currentProfile = profile
        applyProfileLocked(profile)
    }

    fun setAdaptiveLoudnessOffsets(offsetsDb: DoubleArray) = synchronized(lock) {
        adaptiveLoudnessOffsets = DoubleArray(10) { i ->
            if (i < offsetsDb.size) offsetsDb[i].coerceIn(-6.0, 6.0) else 0.0
        }
        currentProfile?.let { applyProfileLocked(it) }
    }

    fun setBypass(isBypassed: Boolean) = synchronized(lock) {
        bypassed = isBypassed
        currentProfile?.let { applyProfileLocked(it) }
    }

    fun setHpfEnabled(enabled: Boolean) = synchronized(lock) {
        hpfEnabled = enabled
        currentProfile?.let { applyProfileLocked(it) }
    }

    fun setLimiterEnabled(enabled: Boolean) = synchronized(lock) {
        limiterEnabled = enabled
        currentProfile?.let { applyProfileLocked(it) }
    }

    fun setStereoWidth(widthPct: Int) = synchronized(lock) {
        stereoWidthPct = widthPct.coerceIn(50, 150)
        applyStereoWidthLocked()
    }

    fun release() = synchronized(lock) {
        released = true
        try {
            virtualizer?.release()
        } catch (_: Exception) {
        } finally {
            virtualizer = null
            virtualizerSupported = false
        }

        try {
            dynamicsProcessing?.release()
        } catch (_: Exception) {
        } finally {
            dynamicsProcessing = null
        }
    }

    private fun applyProfileLocked(profile: EqCalculator.DspProfile) {
        if (released) return
        val dp = dynamicsProcessing ?: return

        try {
            val hpf = profile.hpfHz.toDouble().coerceIn(30.0, 300.0)
            val preEqActive = !bypassed
            val preEqHardware10 = DoubleArray(10)
            val preEqFinal12 = DoubleArray(PRE_EQ_BAND_COUNT)
            val postEqFinal10 = DoubleArray(POST_EQ_BAND_COUNT)

            // 1. PreEQ (12 bandas): 2 bandas sub-HPF + 10 bandas hardware + Safe Bass centrado en 1.35 * fMin
            preEqFinal12[0] = if (hpfEnabled && !bypassed) -24.0 else 0.0
            preEqFinal12[1] = if (hpfEnabled && !bypassed) -18.0 else 0.0

            val safeBassGain = profile.effects.safeBassGainDb
            val safeBassHz = profile.effects.safeBassHz.toDouble()

            for (i in 0 until 10) {
                val freq = profile.bandsHz[i].toDouble()
                val safeBassDelta = if (safeBassGain > 0.0 && freq >= max(60.0, hpf * 0.8)) {
                    safeBassGain * bellWeight(freq, safeBassHz, 0.55)
                } else {
                    0.0
                }
                val basePlusSafeBass = clampHalfDb(profile.baseGains[i] + safeBassDelta, -12.0, 12.0)
                preEqHardware10[i] = basePlusSafeBass

                val withHpf = if (hpfEnabled && freq < hpf) {
                    val hpfTarget = -6.0 * (log2(hpf / freq) + 1.0)
                    min(basePlusSafeBass, hpfTarget).coerceIn(-24.0, 12.0)
                } else {
                    basePlusSafeBass
                }
                preEqFinal12[i + 2] = if (bypassed) 0.0 else withHpf

                // 2. PostEQ (10 bandas): presets + usuario + mic + claridad vocal + Loudness Adaptativo
                val userAndFxOnly = profile.combinedGains[i] - basePlusSafeBass
                val rawPost = userAndFxOnly + adaptiveLoudnessOffsets[i]
                val protectedPost = if (hpfEnabled && freq < hpf * 0.85) {
                    min(rawPost, 0.0)
                } else {
                    rawPost
                }
                postEqFinal10[i] = if (bypassed) 0.0 else clampHalfDb(protectedPost, -12.0, 12.0)
            }

            // 3. Pre-Ganancia global segura: suma real PreEQ + PostEQ para evitar clipping digital
            var peakCombinedSum = 0.0
            for (i in 0 until 10) {
                val combinedBandDb = preEqFinal12[i + 2] + postEqFinal10[i]
                if (combinedBandDb > peakCombinedSum) {
                    peakCombinedSum = combinedBandDb
                }
            }
            val safeInputGainDb = if (bypassed) {
                0.0f
            } else {
                min(profile.preGainDb, -(round(peakCombinedSum * 2.0) / 2.0 + 1.0))
                    .toFloat()
                    .coerceIn(-24.0f, 0.0f)
            }
            dp.setInputGainAllChannelsTo(safeInputGainDb)

            // Aplicar PreEQ (12 bandas en orden ascendente estricto de frecuencia)
            val preEq = DynamicsProcessing.Eq(true, preEqActive, PRE_EQ_BAND_COUNT)
            for (b in 0 until PRE_EQ_BAND_COUNT) {
                val bandEnabled = preEqActive && (b >= 2 || hpfEnabled)
                preEq.setBand(
                    b,
                    DynamicsProcessing.EqBand(
                        bandEnabled,
                        PRE_EQ_CUTOFFS_HZ[b],
                        preEqFinal12[b].toFloat()
                    )
                )
            }
            dp.setPreEqAllChannelsTo(preEq)

            // 4. MBC (3 bandas): Volumen Inteligente (<= +6.0 dB) + control protector de picos en graves
            val loudPct = profile.effects.safeLoudnessPct.coerceIn(0, 100)
            val mbcActive = !bypassed
            val mbcFrac = loudPct / 100.0f
            val mbcPostGain = (mbcFrac * 6.0f).coerceIn(0.0f, 6.0f)
            val mbcRatio = 1.0f + mbcFrac * 1.35f
            val mbcCutoffs = floatArrayOf(250.0f, 2500.0f, 20000.0f)

            val mbc = DynamicsProcessing.Mbc(true, mbcActive, MBC_BAND_COUNT)
            for (b in 0 until MBC_BAND_COUNT) {
                val isBassBand = (b == 0)
                val bandEnabled = mbcActive && (isBassBand || loudPct > 0)
                val ratio = if (isBassBand) max(1.65f, mbcRatio) else if (loudPct > 0) mbcRatio else 1.0f
                val threshold = if (isBassBand && loudPct == 0) -16.0f else -20.0f
                val postGain = if (loudPct > 0) mbcPostGain else 0.0f
                mbc.setBand(
                    b,
                    DynamicsProcessing.MbcBand(
                        bandEnabled,
                        mbcCutoffs[b],
                        if (isBassBand) 10.0f else 15.0f,
                        if (isBassBand) 160.0f else 200.0f,
                        ratio,
                        threshold,
                        10.0f,
                        -90.0f,
                        1.0f,
                        0.0f,
                        postGain
                    )
                )
            }
            dp.setMbcAllChannelsTo(mbc)

            // Aplicar PostEQ (10 bandas ISO)
            val postEq = DynamicsProcessing.Eq(true, !bypassed, POST_EQ_BAND_COUNT)
            for (i in 0 until POST_EQ_BAND_COUNT) {
                postEq.setBand(
                    i,
                    DynamicsProcessing.EqBand(
                        !bypassed,
                        ISO_UPPER_CUTOFFS_HZ[i],
                        postEqFinal10[i].toFloat()
                    )
                )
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
            applyStereoWidthLocked()
        } catch (ex: Exception) {
            Log.e(TAG, "Error al aplicar parámetros DSP dual-stage en sesión $audioSessionId", ex)
        }
    }

    @Suppress("DEPRECATION")
    private fun applyStereoWidthLocked() {
        if (released) return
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

    private fun bellWeight(freqHz: Double, centerHz: Double, sigmaOctaves: Double): Double {
        val octDist = log2(max(1.0, freqHz) / max(1.0, centerHz))
        return exp(-0.5 * (octDist / sigmaOctaves).pow(2.0))
    }

    private fun clampHalfDb(value: Double, minDb: Double, maxDb: Double): Double {
        return (round(value * 2.0) / 2.0).coerceIn(minDb, maxDb)
    }

    companion object {
        private const val TAG = "SpeakerEqEngine"
        private const val PRE_EQ_BAND_COUNT = 12
        private const val MBC_BAND_COUNT = 3
        private const val POST_EQ_BAND_COUNT = 10

        private val ISO_UPPER_CUTOFFS_HZ = floatArrayOf(
            44.0f, 88.0f, 177.0f, 354.0f, 707.0f,
            1414.0f, 2828.0f, 5657.0f, 11314.0f, 20000.0f
        )

        private val PRE_EQ_CUTOFFS_HZ = floatArrayOf(
            20.0f, 28.0f,
            44.0f, 88.0f, 177.0f, 354.0f, 707.0f,
            1414.0f, 2828.0f, 5657.0f, 11314.0f, 20000.0f
        )
    }
}
