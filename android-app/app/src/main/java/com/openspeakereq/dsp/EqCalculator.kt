package com.openspeakereq.dsp

import android.content.Context
import org.json.JSONObject
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.log10
import kotlin.math.log2
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.round
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * EqCalculator.kt
 * Motor matemático DSP puro v2.0 para Open Speaker EQ (paridad con eqCalculator.js y eq_calculator.py).
 *
 * Reglas estrictas:
 *  - Nunca usar cifras comerciales PMPO en ningún cálculo DSP.
 *  - Solo usa especificaciones RMS reales o estimadas.
 *  - Recalcula Pre-Ganancia negativa automáticamente para evitar clipping.
 */
object EqCalculator {

    val ISO_BANDS_HZ = intArrayOf(31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
    const val EQ_FILTER_Q = 1.414f
    const val MAX_NOTCH_FILTERS = 4
    const val DEFAULT_SAMPLE_RATE_HZ = 48000.0

    private val PERCEPTUAL_FREQS_HZ: DoubleArray
    private val PERCEPTUAL_WEIGHTS: DoubleArray
    private val PERCEPTUAL_WEIGHT_SUM: Double

    init {
        val freqs = DoubleArray(32)
        val weights = DoubleArray(32)
        var sum = 0.0
        for (i in 0 until 32) {
            val f = 60.0 * (14000.0 / 60.0).pow(i / 31.0)
            val w = 0.65 + 0.55 * exp(-0.5 * (log2(f / 1400.0) / 1.45).pow(2.0))
            freqs[i] = f
            weights[i] = w
            sum += w
        }
        PERCEPTUAL_FREQS_HZ = freqs
        PERCEPTUAL_WEIGHTS = weights
        PERCEPTUAL_WEIGHT_SUM = sum
    }

    enum class UsePreset(val id: String, val label: String, val offsets: DoubleArray) {
        FLAT_TARGET("flat_target", "Corrección Base", doubleArrayOf(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)),
        MUSIC("music", "Música Balanceada", doubleArrayOf(0.0, 1.0, 1.5, -0.5, 0.0, 0.0, 0.5, 1.0, 1.5, 1.0)),
        VOICE("voice", "Voz / Podcast", doubleArrayOf(-3.0, -3.0, -2.0, -1.0, 1.5, 2.5, 3.0, 1.5, -1.0, -2.0)),
        CINEMA("cinema", "Cine / Diálogos", doubleArrayOf(-1.0, 1.0, 1.5, -1.5, 1.0, 2.0, 2.5, 1.5, 0.5, 0.0)),
        BASS_SAFE("bass_safe", "Graves Seguros", doubleArrayOf(0.0, 1.5, 3.0, 1.0, -0.5, 0.0, 0.0, 0.5, 1.0, 0.5)),
        NIGHT_DIALOGUE("night-dialogue", "Modo Noche / Diálogos", doubleArrayOf(0.0, -4.0, -2.5, -2.0, 0.0, 0.0, 3.0, 2.0, 0.0, 0.0))
    }

    enum class PlacementMode(
        val id: String,
        val shortLabel: String,
        val label: String,
        val gainDb: Double,
        val freqHz: Double,
        val kind: String
    ) {
        FREE("free", "Libre", "Libre / Escritorio", 0.0, 180.0, "none"),
        WALL("wall", "Pared", "Contra Pared (-2.5 dB <180 Hz)", -2.5, 180.0, "low_shelf"),
        CORNER("corner", "Esquina", "En Esquina (-4.5 dB <180 Hz)", -4.5, 180.0, "low_shelf"),
        OUTDOOR("outdoor", "Exterior", "Exterior (+2.0 dB sobre fMin)", 2.0, 180.0, "safe_boost");

        companion object {
            fun fromId(id: String?): PlacementMode {
                return entries.firstOrNull { it.id == id } ?: FREE
            }
        }
    }

    data class NotchFilter(
        val fc: Double,
        val gainDb: Double = -4.0,
        val q: Double = 6.0
    )

    data class SpeakerSpecs(
        val freqMinHz: Double,
        val freqMaxHz: Double,
        val impedanceOhms: Double,
        val powerRmsWatts: Double,
        val driverType: String,
        val enclosureType: String
    )

    data class SpeakerProfile(
        val id: String,
        val modelName: String,
        val brand: String,
        val category: String,
        val confidenceLevel: String,
        val dataSource: String,
        val claimedPmpoLabel: String?,
        val aliases: List<String>,
        val notes: String,
        val specs: SpeakerSpecs,
        val channelMode: String? = null,
        val bluetoothKeywords: List<String> = emptyList(),
        val baseEqGains: DoubleArray? = null,
        val recommendedPlacement: String = "free",
        val monoRecommended: Boolean = false,
        val notchHintsHz: List<Double> = emptyList()
    )

    data class LimiterConfig(
        val thresholdDb: Double,
        val ratio: Double = 20.0,
        val attackMs: Float = 3.0f,
        val releaseMs: Float = 150.0f,
        val kneeDb: Float = 0.0f
    )

    data class DspEffects(
        val bassBoostPct: Int,
        val safeBassHz: Int,
        val safeBassGainDb: Double,
        val vocalClarityPct: Int,
        val vocalClarityBoostDb: Double,
        val vocalClarityCutDb: Double,
        val safeLoudnessPct: Int,
        val safeLoudnessGainDb: Double
    )

    data class DspProfile(
        val bandsHz: IntArray,
        val qFactor: Float,
        val hpfHz: Int,
        val baseGains: DoubleArray,
        val presetId: String,
        val nightMode: Boolean,
        val finalGains: DoubleArray,
        val combinedGains: DoubleArray,
        val placementMode: PlacementMode,
        val placementFreqHz: Int,
        val placementGainDb: Double,
        val notchFilters: List<NotchFilter>,
        val effects: DspEffects,
        val preGainDb: Double,
        val preGainLinear: Double,
        val limiter: LimiterConfig
    )

    private fun clamp(value: Double, minVal: Double, maxVal: Double): Double {
        return max(minVal, min(maxVal, value))
    }

    private fun roundToHalfDb(value: Double): Double {
        return round(value * 2.0) / 2.0
    }

    private fun bellWeight(freqHz: Double, centerHz: Double, sigmaOctaves: Double): Double {
        val octDist = log2(max(1.0, freqHz) / max(1.0, centerHz))
        return exp(-0.5 * (octDist / sigmaOctaves).pow(2.0))
    }

    private fun evalBiquadMagnitudeDb(
        freq: Double,
        fs: Double,
        b0: Double,
        b1: Double,
        b2: Double,
        a1: Double,
        a2: Double
    ): Double {
        val safeFs = max(8000.0, fs)
        val safeF = clamp(freq, 1.0, safeFs * 0.499)
        val w = (2.0 * PI * safeF) / safeFs
        val cos1 = cos(w)
        val cos2 = cos(2.0 * w)
        val sin1 = sin(w)
        val sin2 = sin(2.0 * w)

        val numRe = b0 + b1 * cos1 + b2 * cos2
        val numIm = -b1 * sin1 - b2 * sin2
        val denRe = 1.0 + a1 * cos1 + a2 * cos2
        val denIm = -a1 * sin1 - a2 * sin2
        val magSq = (numRe * numRe + numIm * numIm) / max(1e-12, denRe * denRe + denIm * denIm)
        return 10.0 * log10(max(1e-8, magSq))
    }

    fun evalPeakingDb(
        freqHz: Double,
        fc: Double,
        q: Double,
        gainDb: Double,
        fs: Double = DEFAULT_SAMPLE_RATE_HZ
    ): Double {
        if (abs(gainDb) < 0.005) return 0.0
        val safeFs = max(8000.0, fs)
        val safeFc = clamp(fc, 10.0, safeFs * 0.48)
        val safeQ = clamp(q, 0.1, 25.0)
        val a = 10.0.pow(clamp(gainDb, -30.0, 30.0) / 40.0)
        val w0 = (2.0 * PI * safeFc) / safeFs
        val cosW0 = cos(w0)
        val alpha = sin(w0) / (2.0 * safeQ)
        val b0 = 1.0 + alpha * a
        val b1 = -2.0 * cosW0
        val b2 = 1.0 - alpha * a
        val a0 = max(1e-9, 1.0 + alpha / a)
        val a1 = -2.0 * cosW0
        val a2 = 1.0 - alpha / a
        return evalBiquadMagnitudeDb(freqHz, safeFs, b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)
    }

    fun evalLowShelfDb(
        freqHz: Double,
        fc: Double,
        s: Double,
        gainDb: Double,
        fs: Double = DEFAULT_SAMPLE_RATE_HZ
    ): Double {
        if (abs(gainDb) < 0.005) return 0.0
        val safeFs = max(8000.0, fs)
        val safeFc = clamp(fc, 15.0, safeFs * 0.48)
        val safeS = clamp(s, 0.2, 2.0)
        val a = 10.0.pow(clamp(gainDb, -30.0, 30.0) / 40.0)
        val w0 = (2.0 * PI * safeFc) / safeFs
        val cosW0 = cos(w0)
        val sinW0 = sin(w0)
        val sqrtTerm = max(0.01, (a + 1.0 / a) * (1.0 / safeS - 1.0) + 2.0)
        val alpha = (sinW0 / 2.0) * sqrt(sqrtTerm)
        val twoSqrtAAlpha = 2.0 * sqrt(a) * alpha

        val b0 = a * ((a + 1.0) - (a - 1.0) * cosW0 + twoSqrtAAlpha)
        val b1 = 2.0 * a * ((a - 1.0) - (a + 1.0) * cosW0)
        val b2 = a * ((a + 1.0) - (a - 1.0) * cosW0 - twoSqrtAAlpha)
        val a0 = max(1e-9, (a + 1.0) + (a - 1.0) * cosW0 + twoSqrtAAlpha)
        val a1 = -2.0 * ((a - 1.0) + (a + 1.0) * cosW0)
        val a2 = (a + 1.0) + (a - 1.0) * cosW0 - twoSqrtAAlpha
        return evalBiquadMagnitudeDb(freqHz, safeFs, b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)
    }

    fun normalizeNotchFilters(notchFilters: List<NotchFilter>, fMax: Double = 16000.0): List<NotchFilter> {
        val upperFc = clamp(fMax, 400.0, 16000.0)
        val cleaned = mutableListOf<NotchFilter>()
        for (nf in notchFilters) {
            val fc = round(clamp(nf.fc, 30.0, upperFc) * 10.0) / 10.0
            val gainDb = roundToHalfDb(clamp(nf.gainDb, -12.0, 0.0))
            val qVal = round(clamp(nf.q, 1.0, 16.0) * 100.0) / 100.0
            if (abs(gainDb) < 0.05) continue
            cleaned.add(NotchFilter(fc = fc, gainDb = gainDb, q = qVal))
            if (cleaned.size >= MAX_NOTCH_FILTERS) break
        }
        return cleaned
    }

    fun calculateDspProfile(
        speaker: SpeakerProfile,
        preset: UsePreset = UsePreset.FLAT_TARGET,
        userOffsetsDb: DoubleArray = DoubleArray(10),
        micOffsetsDb: DoubleArray = DoubleArray(10),
        bassBoostPct: Int = 0,
        vocalClarityPct: Int = 0,
        safeLoudnessPct: Int = 0,
        placementMode: PlacementMode = PlacementMode.FREE,
        notchFilters: List<NotchFilter> = emptyList()
    ): DspProfile {
        val specs = speaker.specs
        val fMin = clamp(specs.freqMinHz, 30.0, 300.0)
        val fMax = clamp(specs.freqMaxHz, 8000.0, 24000.0)
        val pRms = clamp(specs.powerRmsWatts, 1.0, 500.0)
        val isNightDialogue = preset == UsePreset.NIGHT_DIALOGUE

        // 1. Corte pasa-altos (HPF) según tipo de gabinete y modo noche
        val kEnclosure = when (specs.enclosureType) {
            "passive_radiator_compact" -> 1.00
            "bass_reflex_plastic" -> 0.95
            "bass_reflex_plastic_large" -> 0.90
            else -> 1.00
        }
        val baseHpfHz = round(fMin * kEnclosure).toInt()
        val hpfHz = if (isNightDialogue) {
            max(110, round(fMin * 1.25).toInt())
        } else {
            baseHpfHz
        }

        val rawBase = DoubleArray(ISO_BANDS_HZ.size) { 0.0 }

        // 2. Atenuación progresiva por debajo de fMin
        for (i in ISO_BANDS_HZ.indices) {
            val freq = ISO_BANDS_HZ[i].toDouble()
            if (freq < fMin) {
                val octavesBelow = log2(fMin / freq)
                rawBase[i] += clamp(-6.0 * octavesBelow, -12.0, 0.0)
            }
        }

        // 3. Compensación de punch en la banda >= fMin más cercana a 1.25 * fMin
        val targetPunchHz = 1.25 * fMin
        var punchBandIdx = -1
        var bestDist = Double.MAX_VALUE
        for (i in ISO_BANDS_HZ.indices) {
            val freq = ISO_BANDS_HZ[i].toDouble()
            if (freq >= fMin) {
                val dist = abs(freq - targetPunchHz)
                if (dist < bestDist) {
                    bestDist = dist
                    punchBandIdx = i
                }
            }
        }
        if (punchBandIdx != -1) {
            var punchDb = clamp(1.5 + 0.08 * pRms, 0.0, 3.0)
            if (pRms < 10.0) {
                punchDb = min(punchDb, 2.0)
            }
            rawBase[punchBandIdx] += punchDb
        }

        // 4. Atenuación de resonancia de caja plástica
        val idx250 = ISO_BANDS_HZ.indexOf(250)
        val idx500 = ISO_BANDS_HZ.indexOf(500)
        when (specs.enclosureType) {
            "passive_radiator_compact", "bass_reflex_plastic" -> {
                rawBase[idx250] -= 2.0
                rawBase[idx500] -= 1.0
            }
            "bass_reflex_plastic_large" -> {
                rawBase[idx250] -= 1.5
            }
        }

        // 5. Control de estridencia en medios-altos
        val idx2k = ISO_BANDS_HZ.indexOf(2000)
        val idx4k = ISO_BANDS_HZ.indexOf(4000)
        if (specs.driverType == "full_range") {
            rawBase[idx2k] -= 1.5
            rawBase[idx4k] -= 2.0
        } else if (specs.driverType == "2_way_woofer_tweeter") {
            rawBase[idx2k] -= 1.0
            rawBase[idx4k] -= 2.5
        }

        // 6. Compensación de agudos según extensión superior
        val idx8k = ISO_BANDS_HZ.indexOf(8000)
        val idx16k = ISO_BANDS_HZ.indexOf(16000)
        rawBase[idx8k] += if (fMax <= 15000.0) 2.0 else 1.0
        rawBase[idx16k] += if (fMax >= 16000.0) 1.0 else 0.0

        // 7. Curva base y final (10 bandas ISO)
        val customBase = speaker.baseEqGains
        val baseGains = if (customBase != null && customBase.size == ISO_BANDS_HZ.size) {
            DoubleArray(10) { i -> clamp(roundToHalfDb(customBase[i]), -5.0, 4.5) }
        } else {
            DoubleArray(10) { i -> clamp(roundToHalfDb(rawBase[i]), -12.0, 12.0) }
        }

        val finalGains = DoubleArray(10) { i ->
            val userExtra = if (i < userOffsetsDb.size) userOffsetsDb[i] else 0.0
            val micExtra = if (i < micOffsetsDb.size) micOffsetsDb[i] else 0.0
            clamp(roundToHalfDb(baseGains[i] + preset.offsets[i] + userExtra + micExtra), -12.0, 12.0)
        }

        // 8. Efectos DSP seguros + Posición Acústica + Notch
        val cleanBassPct = bassBoostPct.coerceIn(0, 100)
        val safeBassHz = round(clamp(1.35 * fMin, 80.0, 160.0)).toInt()
        val safeBassGainDb = roundToHalfDb((cleanBassPct / 100.0) * 6.0)

        val cleanVocalPct = vocalClarityPct.coerceIn(0, 100)
        val vocalClarityBoostDb = roundToHalfDb((cleanVocalPct / 100.0) * 4.5)
        val vocalClarityCutDb = roundToHalfDb(-(cleanVocalPct / 100.0) * 1.5)

        val cleanLoudnessPct = safeLoudnessPct.coerceIn(0, 100)
        val safeLoudnessGainDb = clamp(roundToHalfDb((cleanLoudnessPct / 100.0) * 6.0), 0.0, 6.0)

        val placementFreqHz = if (placementMode == PlacementMode.OUTDOOR) {
            round(clamp(1.45 * fMin, max(85.0, hpfHz.toDouble()), 240.0)).toInt()
        } else {
            placementMode.freqHz.toInt()
        }
        val placementGainDb = placementMode.gainDb
        val cleanNotches = normalizeNotchFilters(notchFilters, fMax)

        // Combinación integrada dentro de las 10 bandas para curva y DynamicsProcessing
        val combinedGains = DoubleArray(10) { i ->
            val freq = ISO_BANDS_HZ[i].toDouble()
            var delta = 0.0
            if (safeBassGainDb > 0.0 && freq >= max(60.0, hpfHz * 0.8)) {
                delta += safeBassGainDb * bellWeight(freq, safeBassHz.toDouble(), 0.55)
            }
            if (cleanVocalPct > 0) {
                delta += vocalClarityCutDb * bellWeight(freq, 250.0, 0.45)
                delta += vocalClarityBoostDb * bellWeight(freq, 1750.0, 0.72)
            }
            if (placementMode == PlacementMode.WALL || placementMode == PlacementMode.CORNER) {
                delta += evalLowShelfDb(freq, placementFreqHz.toDouble(), 0.7071, placementGainDb)
            } else if (placementMode == PlacementMode.OUTDOOR && freq >= max(70.0, hpfHz * 0.85)) {
                delta += placementGainDb * bellWeight(freq, placementFreqHz.toDouble(), 0.60)
            }
            for (nf in cleanNotches) {
                delta += evalPeakingDb(freq, nf.fc, nf.q, nf.gainDb)
            }
            clamp(roundToHalfDb(finalGains[i] + delta), -12.0, 12.0)
        }

        // 9. Pre-Ganancia segura anti-clipping
        var maxGain = 0.0
        for (g in finalGains) if (g > maxGain) maxGain = g
        for (g in combinedGains) if (g > maxGain) maxGain = g
        if (placementMode == PlacementMode.OUTDOOR) {
            var nearestIdx = 0
            var minDist = Double.MAX_VALUE
            for (i in ISO_BANDS_HZ.indices) {
                val d = abs(ISO_BANDS_HZ[i].toDouble() - placementFreqHz.toDouble())
                if (d < minDist) {
                    minDist = d
                    nearestIdx = i
                }
            }
            maxGain = max(maxGain, placementGainDb + max(0.0, finalGains[nearestIdx]))
        }

        val preGainDb = -roundToHalfDb(maxGain + 1.0)
        val preGainLinear = 10.0.pow(preGainDb / 20.0)

        // 10. Limitador según potencia RMS y Modo Noche
        var limThreshold = when {
            pRms <= 10.0 -> -3.0
            pRms <= 40.0 -> -2.0
            else -> -1.0
        }
        if (isNightDialogue) {
            limThreshold = min(limThreshold, -3.0)
        }

        return DspProfile(
            bandsHz = ISO_BANDS_HZ,
            qFactor = EQ_FILTER_Q,
            hpfHz = hpfHz,
            baseGains = baseGains,
            presetId = preset.id,
            nightMode = isNightDialogue,
            finalGains = finalGains,
            combinedGains = combinedGains,
            placementMode = placementMode,
            placementFreqHz = placementFreqHz,
            placementGainDb = placementGainDb,
            notchFilters = cleanNotches,
            effects = DspEffects(
                bassBoostPct = cleanBassPct,
                safeBassHz = safeBassHz,
                safeBassGainDb = safeBassGainDb,
                vocalClarityPct = cleanVocalPct,
                vocalClarityBoostDb = vocalClarityBoostDb,
                vocalClarityCutDb = vocalClarityCutDb,
                safeLoudnessPct = cleanLoudnessPct,
                safeLoudnessGainDb = safeLoudnessGainDb
            ),
            preGainDb = preGainDb,
            preGainLinear = preGainLinear,
            limiter = LimiterConfig(thresholdDb = limThreshold)
        )
    }

    fun evaluateCombinedResponseDb(
        freqsHz: DoubleArray,
        dsp: DspProfile,
        hpfEnabled: Boolean = true
    ): DoubleArray {
        val out = DoubleArray(freqsHz.size)
        for (i in freqsHz.indices) {
            val f = max(1.0, freqsHz[i])
            var db = 0.0

            if (hpfEnabled && dsp.hpfHz > 10) {
                val ratio = dsp.hpfHz.toDouble() / f
                val magSq = 1.0 / (1.0 + ratio.pow(8.0))
                db += 10.0 * log10(max(1e-8, magSq))
            }

            for (b in dsp.bandsHz.indices) {
                val g = dsp.finalGains[b]
                if (abs(g) > 0.01) {
                    db += evalPeakingDb(f, dsp.bandsHz[b].toDouble(), dsp.qFactor.toDouble(), g)
                }
            }

            val fx = dsp.effects
            if (abs(fx.safeBassGainDb) > 0.01) {
                val effBass = max(fx.safeBassHz.toDouble(), max(85.0, if (hpfEnabled) dsp.hpfHz.toDouble() else 0.0))
                db += evalPeakingDb(f, effBass, 1.05, fx.safeBassGainDb)
            }
            if (abs(fx.vocalClarityCutDb) > 0.01) {
                db += evalPeakingDb(f, 250.0, 1.4, fx.vocalClarityCutDb)
            }
            if (abs(fx.vocalClarityBoostDb) > 0.01) {
                db += evalPeakingDb(f, 1750.0, 0.85, fx.vocalClarityBoostDb)
            }

            if (dsp.placementMode.kind == "low_shelf" && abs(dsp.placementGainDb) >= 0.01) {
                db += evalLowShelfDb(f, dsp.placementFreqHz.toDouble(), 0.7071, dsp.placementGainDb)
            } else if (dsp.placementMode.kind == "safe_boost" && abs(dsp.placementGainDb) >= 0.01) {
                val safeOutFc = max(dsp.placementFreqHz.toDouble(), max(85.0, if (hpfEnabled) dsp.hpfHz.toDouble() else 0.0))
                db += evalPeakingDb(f, safeOutFc, 1.05, dsp.placementGainDb)
            }

            for (nf in dsp.notchFilters) {
                db += evalPeakingDb(f, nf.fc, nf.q, nf.gainDb)
            }

            out[i] = max(-80.0, db)
        }
        return out
    }

    fun estimatePerceivedLoudnessDb(dsp: DspProfile, hpfEnabled: Boolean = true): Double {
        val respDb = evaluateCombinedResponseDb(PERCEPTUAL_FREQS_HZ, dsp, hpfEnabled)
        var energySum = 0.0
        for (i in respDb.indices) {
            val linSq = 10.0.pow(clamp(respDb[i], -48.0, 24.0) / 10.0)
            energySum += PERCEPTUAL_WEIGHTS[i] * linSq
        }
        val avgEnergy = max(1e-6, energySum / PERCEPTUAL_WEIGHT_SUM)
        val eqRmsDb = 10.0 * log10(avgEnergy)
        val makeupContribution = if (dsp.effects.safeLoudnessPct > 0 || dsp.nightMode) {
            dsp.effects.safeLoudnessGainDb * 0.45
        } else {
            0.0
        }
        return (round(clamp(dsp.preGainDb + makeupContribution + eqRmsDb, -24.0, 12.0) * 100.0) / 100.0)
    }

    /**
     * Devuelve los trims seguros (<= 0.0 dB) para igualar sonoridad perceptual entre EQ activo y Bypass.
     * Pair(activeTrimDb, bypassTrimDb).
     */
    fun computeLoudnessMatchedActiveVsBypassDb(
        dsp: DspProfile,
        hpfEnabled: Boolean = true
    ): Pair<Double, Double> {
        val activeLoudness = estimatePerceivedLoudnessDb(dsp, hpfEnabled)
        val bypassLoudness = 0.0
        val target = min(activeLoudness, bypassLoudness)
        var activeTrim = round(clamp(target - activeLoudness, -18.0, 0.0) * 100.0) / 100.0
        var bypassTrim = round(clamp(target - bypassLoudness, -18.0, 0.0) * 100.0) / 100.0
        if (abs(activeTrim) < 0.05) activeTrim = 0.0
        if (abs(bypassTrim) < 0.05) bypassTrim = 0.0
        return activeTrim to bypassTrim
    }

    fun searchSpeakers(speakers: List<SpeakerProfile>, query: String): List<SpeakerProfile> {
        val clean = query.trim().lowercase()
        if (clean.isEmpty()) return speakers
        return speakers.filter { spk ->
            val haystack = buildString {
                append(spk.modelName).append(' ')
                append(spk.brand).append(' ')
                append(spk.category).append(' ')
                append(spk.claimedPmpoLabel ?: "").append(' ')
                append(spk.aliases.joinToString(" ")).append(' ')
                append(spk.bluetoothKeywords.joinToString(" "))
            }.lowercase()
            haystack.contains(clean)
        }
    }

    fun loadSpeakersFromAssets(context: Context): List<SpeakerProfile> {
        val jsonText = context.assets.open("speakers.json").bufferedReader().use { it.readText() }
        val root = JSONObject(jsonText)
        val array = root.getJSONArray("speakers")
        val list = mutableListOf<SpeakerProfile>()

        for (i in 0 until array.length()) {
            val obj = array.getJSONObject(i)
            val specsObj = obj.getJSONObject("specs")
            val aliasList = mutableListOf<String>()
            val aliasesJson = obj.optJSONArray("model_aliases")
            if (aliasesJson != null) {
                for (j in 0 until aliasesJson.length()) {
                    aliasList.add(aliasesJson.optString(j))
                }
            }
            val btKeywords = mutableListOf<String>()
            val btJson = obj.optJSONArray("bluetooth_keywords")
            if (btJson != null) {
                for (j in 0 until btJson.length()) {
                    val kw = btJson.optString(j).trim()
                    if (kw.isNotEmpty()) btKeywords.add(kw)
                }
            }
            val baseEqJson = obj.optJSONArray("base_eq_gains")
            val baseEqArray = if (baseEqJson != null && baseEqJson.length() == ISO_BANDS_HZ.size) {
                DoubleArray(ISO_BANDS_HZ.size) { j -> baseEqJson.optDouble(j, 0.0) }
            } else {
                null
            }
            val notchHints = mutableListOf<Double>()
            val hintsJson = obj.optJSONArray("notchHintsHz")
            if (hintsJson != null) {
                for (j in 0 until hintsJson.length()) {
                    val v = hintsJson.optDouble(j, Double.NaN)
                    if (!v.isNaN() && v in 30.0..16000.0) notchHints.add(v)
                }
            }
            val channelMode = if (obj.isNull("channel_mode")) null else obj.optString("channel_mode", "").ifBlank { null }
            val recPlacement = obj.optString("recommendedPlacement", "free").ifBlank { "free" }
            val monoRec = obj.optBoolean("monoRecommended", channelMode == "mono")
            val specs = SpeakerSpecs(
                freqMinHz = specsObj.getDouble("freq_min_hz"),
                freqMaxHz = specsObj.getDouble("freq_max_hz"),
                impedanceOhms = specsObj.getDouble("impedance_ohms"),
                powerRmsWatts = specsObj.getDouble("power_rms_watts"),
                driverType = specsObj.getString("driver_type"),
                enclosureType = specsObj.getString("enclosure_type")
            )
            list.add(
                SpeakerProfile(
                    id = obj.getString("id"),
                    modelName = obj.getString("model_name"),
                    brand = obj.getString("brand"),
                    category = obj.getString("category"),
                    confidenceLevel = obj.getString("confidence_level"),
                    dataSource = obj.getString("data_source"),
                    claimedPmpoLabel = if (obj.isNull("claimed_pmpo_label")) null else obj.optString("claimed_pmpo_label"),
                    aliases = aliasList,
                    notes = obj.optString("notes", ""),
                    specs = specs,
                    channelMode = channelMode,
                    bluetoothKeywords = btKeywords,
                    baseEqGains = baseEqArray,
                    recommendedPlacement = recPlacement,
                    monoRecommended = monoRec,
                    notchHintsHz = notchHints
                )
            )
        }
        return list
    }
}
