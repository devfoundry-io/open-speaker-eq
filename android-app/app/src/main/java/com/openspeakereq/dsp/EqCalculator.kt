package com.openspeakereq.dsp

import android.content.Context
import org.json.JSONObject
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.floor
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
 * Motor matemático DSP puro v2.1 para OpenSpeaker EQ (paridad con eqCalculator.js y eq_calculator.py).
 * Soporta bocinas + audífonos (Fit & Seal, Anti-Sibilancia 4.5–10 kHz, Crossfeed <700 Hz, HPF >=18 Hz).
 *
 * Reglas estrictas:
 *  - Nunca usar cifras comerciales PMPO en ningún cálculo DSP.
 *  - Solo usa especificaciones RMS reales o estimadas (mW/W y Ω).
 *  - Recalcula Pre-Ganancia negativa automáticamente para evitar clipping.
 */
object EqCalculator {

    val ISO_BANDS_HZ = intArrayOf(31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
    const val EQ_FILTER_Q = 1.414f
    const val MAX_NOTCH_FILTERS = 4
    const val DEFAULT_SAMPLE_RATE_HZ = 48000.0
    const val CROSSFEED_CUTOFF_HZ = 700.0

    val HEADPHONE_FORM_FACTOR_KEYWORDS = setOf(
        "headphone", "over_ear", "on_ear", "iem", "tws",
        "open_ear", "headset", "retro_headband", "earbud"
    )

    val HEADPHONE_CATEGORY_IDS = setOf(
        "over_ear_closed",
        "on_ear_portable",
        "iem_wired",
        "tws_in_ear",
        "gaming_headset",
        "open_ear_bone"
    )

    data class CategoryFilterOption(val id: String, val label: String)

    val HEADPHONE_CATEGORIES = listOf(
        CategoryFilterOption("all", "Todos"),
        CategoryFilterOption("over_ear_closed", "Over-Ear"),
        CategoryFilterOption("on_ear_portable", "On-Ear / Retro"),
        CategoryFilterOption("iem_wired", "IEM / Chi-Fi"),
        CategoryFilterOption("tws_in_ear", "TWS"),
        CategoryFilterOption("gaming_headset", "Gaming"),
        CategoryFilterOption("open_ear_bone", "Open-Ear / Óseo")
    )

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

    data class PresetDefinition(
        val id: String,
        val label: String,
        val fullLabel: String,
        val offsets: DoubleArray
    )

    enum class UsePreset(val id: String, val label: String, val offsets: DoubleArray) {
        FLAT_TARGET("flat_target", "Corrección Base", doubleArrayOf(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)),
        MUSIC("music", "Música Balanceada", doubleArrayOf(0.0, 1.0, 1.5, -0.5, 0.0, 0.0, 0.5, 1.0, 1.5, 1.0)),
        VOICE("voice", "Voz / Podcast", doubleArrayOf(-3.0, -3.0, -2.0, -1.0, 1.5, 2.5, 3.0, 1.5, -1.0, -2.0)),
        CINEMA("cinema", "Cine / Diálogos", doubleArrayOf(-1.0, 1.0, 1.5, -1.5, 1.0, 2.0, 2.5, 1.5, 0.5, 0.0)),
        BASS_SAFE("bass_safe", "Graves Seguros", doubleArrayOf(0.0, 1.5, 3.0, 1.0, -0.5, 0.0, 0.0, 0.5, 1.0, 0.5)),
        NIGHT_DIALOGUE("night-dialogue", "Modo Noche / Diálogos", doubleArrayOf(0.0, -4.0, -2.5, -2.0, 0.0, 0.0, 3.0, 2.0, 0.0, 0.0))
    }

    enum class HeadphonePreset(val id: String, val label: String, val fullLabel: String, val offsets: DoubleArray) {
        HARMAN_SMOOTH("harman_smooth", "Harman Suave", "Curva Harman Suave (Referencia)", doubleArrayOf(1.5, 2.0, 1.0, -1.0, 0.0, 0.0, 1.0, 1.5, -1.0, -0.5)),
        ANTI_FATIGUE("anti_fatigue", "Anti-Fatiga", "Anti-Fatiga / Menos Agudos", doubleArrayOf(0.5, 1.0, 0.5, -0.5, 0.0, 0.5, -0.5, -2.5, -3.5, -2.0)),
        CLEAN_DEEP_BASS("clean_deep_bass", "Graves Limpios", "Graves Limpios y Profundos", doubleArrayOf(3.5, 3.0, 1.0, -2.0, -0.5, 0.0, 0.5, 0.5, -0.5, 0.0)),
        HP_VOICE("hp_voice", "Voces / Clases", "Voces / Clases / Podcasts", doubleArrayOf(-2.5, -2.0, -1.5, -1.0, 1.0, 2.5, 2.5, 1.0, -1.5, -2.0)),
        GAMING_STAGE("gaming_stage", "Juegos / Pasos", "Juegos / Escenario y Pasos", doubleArrayOf(-1.5, -1.0, -1.0, -1.5, 0.5, 1.5, 2.5, 2.0, -0.5, 1.0)),
        SPATIAL_CINEMA("spatial_cinema", "Cine Espacial", "Cine Espacial en Audífonos", doubleArrayOf(2.0, 2.5, 1.0, -1.5, 0.0, 1.5, 2.0, 1.0, 0.0, 1.0))
    }

    fun resolvePreset(presetId: String?): PresetDefinition {
        val spkMatch = UsePreset.entries.firstOrNull { it.id == presetId }
        if (spkMatch != null) {
            return PresetDefinition(spkMatch.id, spkMatch.label, spkMatch.label, spkMatch.offsets)
        }
        val hpMatch = HeadphonePreset.entries.firstOrNull { it.id == presetId }
        if (hpMatch != null) {
            return PresetDefinition(hpMatch.id, hpMatch.label, hpMatch.fullLabel, hpMatch.offsets)
        }
        val fallback = UsePreset.FLAT_TARGET
        return PresetDefinition(fallback.id, fallback.label, fallback.label, fallback.offsets)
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

    enum class FitMode(
        val id: String,
        val shortLabel: String,
        val label: String,
        val gainDb: Double,
        val freqHz: Double,
        val secondaryGainDb: Double,
        val secondaryFreqHz: Double,
        val limiterCeilingDb: Double?
    ) {
        SEALED("sealed", "Sellado", "Sellado / Gomita Firme (0 dB)", 0.0, 110.0, 0.0, 6000.0, null),
        LOOSE("loose", "Suelto", "Ajuste Suelto (+2.5 dB <115 Hz)", 2.5, 115.0, 0.0, 6000.0, null),
        FABRIC_OPEN("fabric-open", "Tela/Abierto", "Tela / Abierto (+1.5 dB graves, -1.0 dB 6 kHz)", 1.5, 105.0, -1.0, 6000.0, null),
        COMMUTE("commute", "Transporte", "Calle / Transporte (Seguridad -2.5 dBFS)", 2.0, 110.0, 2.0, 2700.0, -2.5);

        companion object {
            fun fromId(id: String?): FitMode {
                return entries.firstOrNull { it.id == id } ?: SEALED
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
        val enclosureType: String,
        val formFactor: String? = null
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
        val notchHintsHz: List<Double> = emptyList(),
        val deviceClass: String = "speaker",
        val recommendedFit: String = "sealed",
        val crossfeedDefault: Boolean = false,
        val sibilanceGuardDefault: Boolean = false,
        val sibilanceGuardHz: Double = 6800.0
    ) {
        val isHeadphone: Boolean
            get() = inferDeviceClass(this) == "headphone"
    }

    data class LimiterConfig(
        val thresholdDb: Double,
        val ratio: Double = 20.0,
        val attackMs: Float = 3.0f,
        val releaseMs: Float = 150.0f,
        val kneeDb: Float = 0.0f
    )

    data class FitConfig(
        val id: String,
        val label: String,
        val shortLabel: String,
        val freqHz: Double,
        val gainDb: Double,
        val secondaryFreqHz: Double,
        val secondaryGainDb: Double
    )

    data class SibilanceGuardConfig(
        val enabled: Boolean,
        val freqHz: Double,
        val gainDb: Double,
        val q: Double = 2.6
    )

    data class CrossfeedConfig(
        val enabled: Boolean,
        val requested: Boolean,
        val strength: Double,
        val cutoffHz: Double = CROSSFEED_CUTOFF_HZ,
        val directGain: Double,
        val crossGain: Double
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
        val deviceClass: String,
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
        val fit: FitConfig,
        val sibilanceGuard: SibilanceGuardConfig,
        val crossfeed: CrossfeedConfig,
        val notchFilters: List<NotchFilter>,
        val effects: DspEffects,
        val preGainDb: Double,
        val preGainLinear: Double,
        val limiter: LimiterConfig
    )

    fun inferDeviceClass(speaker: SpeakerProfile?, explicitClass: String? = null): String {
        if (explicitClass == "headphone" || explicitClass == "speaker") return explicitClass
        if (speaker == null) return "speaker"
        val raw = speaker.deviceClass.trim().lowercase()
        if (raw == "headphone" || raw == "headphones") return "headphone"
        if (speaker.category.lowercase() in HEADPHONE_CATEGORY_IDS) return "headphone"
        val ff = speaker.specs.formFactor?.lowercase().orEmpty()
        if (HEADPHONE_FORM_FACTOR_KEYWORDS.any { ff.contains(it) }) return "headphone"
        return "speaker"
    }

    private fun clamp(value: Double, minVal: Double, maxVal: Double): Double {
        return max(minVal, min(maxVal, value))
    }

    private fun roundJs(value: Double): Int {
        return floor(value + 0.5).toInt()
    }

    private fun roundToHalfDb(value: Double): Double {
        val r = floor(value * 2.0 + 0.5) / 2.0
        return if (abs(r) < 1e-6) 0.0 else r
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
        notchFilters: List<NotchFilter> = emptyList(),
        fitMode: FitMode = FitMode.SEALED,
        crossfeedEnabled: Boolean? = null,
        crossfeedStrength: Double = 0.28,
        sibilanceGuardEnabled: Boolean? = null,
        sibilanceGuardHz: Double? = null,
        sibilanceCutDb: Double? = null,
        monoMode: Boolean = false
    ): DspProfile {
        return calculateDspProfile(
            speaker = speaker,
            presetId = preset.id,
            userOffsetsDb = userOffsetsDb,
            micOffsetsDb = micOffsetsDb,
            bassBoostPct = bassBoostPct,
            vocalClarityPct = vocalClarityPct,
            safeLoudnessPct = safeLoudnessPct,
            placementMode = placementMode,
            notchFilters = notchFilters,
            fitMode = fitMode,
            crossfeedEnabled = crossfeedEnabled,
            crossfeedStrength = crossfeedStrength,
            sibilanceGuardEnabled = sibilanceGuardEnabled,
            sibilanceGuardHz = sibilanceGuardHz,
            sibilanceCutDb = sibilanceCutDb,
            monoMode = monoMode
        )
    }

    fun calculateDspProfile(
        speaker: SpeakerProfile,
        presetId: String,
        userOffsetsDb: DoubleArray = DoubleArray(10),
        micOffsetsDb: DoubleArray = DoubleArray(10),
        bassBoostPct: Int = 0,
        vocalClarityPct: Int = 0,
        safeLoudnessPct: Int = 0,
        placementMode: PlacementMode = PlacementMode.FREE,
        notchFilters: List<NotchFilter> = emptyList(),
        fitMode: FitMode = FitMode.SEALED,
        crossfeedEnabled: Boolean? = null,
        crossfeedStrength: Double = 0.28,
        sibilanceGuardEnabled: Boolean? = null,
        sibilanceGuardHz: Double? = null,
        sibilanceCutDb: Double? = null,
        monoMode: Boolean = false
    ): DspProfile {
        val resolvedClass = inferDeviceClass(speaker)
        val isHeadphone = resolvedClass == "headphone"
        val specs = speaker.specs

        val fMin = if (isHeadphone) {
            clamp(specs.freqMinHz, 18.0, 300.0)
        } else {
            clamp(specs.freqMinHz, 30.0, 300.0)
        }
        val fMax = if (isHeadphone) {
            clamp(specs.freqMaxHz, 8000.0, 40000.0)
        } else {
            clamp(specs.freqMaxHz, 8000.0, 24000.0)
        }
        val pRms = if (isHeadphone) {
            clamp(specs.powerRmsWatts, 0.01, 500.0)
        } else {
            clamp(specs.powerRmsWatts, 1.0, 500.0)
        }

        val preset = resolvePreset(presetId)
        val isNightDialogue = preset.id == "night-dialogue"
        val isAntiFatigue = preset.id == "anti_fatigue"

        // 1. Corte pasa-altos (HPF) protector según bocina o audífono
        val kEnclosure = when (specs.enclosureType) {
            "passive_radiator_compact" -> 1.00
            "bass_reflex_plastic" -> 0.95
            "bass_reflex_plastic_large" -> 0.90
            else -> 1.00
        }
        val baseHpfHz = if (isHeadphone) {
            max(18, roundJs(fMin * 0.95))
        } else {
            roundJs(fMin * kEnclosure)
        }
        val hpfHz = when {
            isHeadphone && isNightDialogue -> max(45, roundJs(fMin * 1.15))
            isNightDialogue -> max(110, roundJs(fMin * 1.25))
            else -> baseHpfHz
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

        val idx250 = ISO_BANDS_HZ.indexOf(250)
        val idx500 = ISO_BANDS_HZ.indexOf(500)
        val idx2k = ISO_BANDS_HZ.indexOf(2000)
        val idx4k = ISO_BANDS_HZ.indexOf(4000)
        val idx8k = ISO_BANDS_HZ.indexOf(8000)
        val idx16k = ISO_BANDS_HZ.indexOf(16000)

        if (isHeadphone) {
            if (specs.enclosureType == "closed_back_plastic" || specs.enclosureType == "semi_in_ear") {
                rawBase[idx250] -= 1.5
            }
            if (specs.driverType == "hybrid_dd_ba" || specs.driverType == "iem_dynamic") {
                rawBase[idx4k] -= 1.5
                rawBase[idx8k] -= 2.0
            } else {
                rawBase[idx4k] -= 0.5
            }
            if (fMax <= 17000.0) {
                rawBase[idx8k] += 1.0
                rawBase[idx16k] += 1.5
            }
        } else {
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
            if (specs.driverType == "full_range") {
                rawBase[idx2k] -= 1.5
                rawBase[idx4k] -= 2.0
            } else if (specs.driverType == "2_way_woofer_tweeter") {
                rawBase[idx2k] -= 1.0
                rawBase[idx4k] -= 2.5
            }

            // 6. Compensación de agudos según extensión superior
            rawBase[idx8k] += if (fMax <= 15000.0) 2.0 else 1.0
            rawBase[idx16k] += if (fMax >= 16000.0) 1.0 else 0.0
        }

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

        // 8. Efectos DSP seguros + Posición Acústica + Ajuste/Sello + Anti-Sibilancia + Notch
        val cleanBassPct = bassBoostPct.coerceIn(0, 100)
        val safeBassHz = if (isHeadphone) {
            roundJs(clamp(1.45 * fMin, 45.0, 115.0))
        } else {
            roundJs(clamp(1.35 * fMin, 80.0, 160.0))
        }
        val safeBassGainDb = roundToHalfDb((cleanBassPct / 100.0) * 6.0)

        val cleanVocalPct = vocalClarityPct.coerceIn(0, 100)
        val vocalClarityBoostDb = roundToHalfDb((cleanVocalPct / 100.0) * 4.5)
        val vocalClarityCutDb = roundToHalfDb(-(cleanVocalPct / 100.0) * 1.5)

        val cleanLoudnessPct = safeLoudnessPct.coerceIn(0, 100)
        val safeLoudnessGainDb = roundToHalfDb((cleanLoudnessPct / 100.0) * 5.0)

        val effectivePlacement = if (isHeadphone) PlacementMode.FREE else placementMode
        val placementFreqHz = if (effectivePlacement == PlacementMode.OUTDOOR) {
            roundJs(clamp(1.45 * fMin, max(85.0, hpfHz.toDouble()), 240.0))
        } else {
            effectivePlacement.freqHz.toInt()
        }
        val placementGainDb = effectivePlacement.gainDb

        val effectiveFit = if (isHeadphone) fitMode else FitMode.SEALED
        val fitGainDb = if (isHeadphone) effectiveFit.gainDb else 0.0
        val fitFreqHz = effectiveFit.freqHz
        val fitSecGainDb = if (isHeadphone) effectiveFit.secondaryGainDb else 0.0
        val fitSecFreqHz = effectiveFit.secondaryFreqHz

        val sibDefault = speaker.sibilanceGuardDefault || isAntiFatigue
        val sibEnabled = sibilanceGuardEnabled ?: sibDefault
        val rawSibHz = sibilanceGuardHz ?: speaker.sibilanceGuardHz
        val sibHz = clamp(if (rawSibHz > 0.0) rawSibHz else 6800.0, 4500.0, 10000.0)
        val defaultSibCut = if (sibEnabled) -3.5 else 0.0
        val rawSibCut = sibilanceCutDb ?: defaultSibCut
        val sibCutDb = if (sibEnabled) roundToHalfDb(clamp(rawSibCut, -8.0, 0.0)) else 0.0

        val cleanNotches = normalizeNotchFilters(notchFilters, fMax)

        // Combinación integrada dentro de las 10 bandas para curva y DynamicsProcessing
        val minSafeFreq = max(if (isHeadphone) 40.0 else 60.0, hpfHz * 0.8)
        val combinedGains = DoubleArray(10) { i ->
            val freq = ISO_BANDS_HZ[i].toDouble()
            var delta = 0.0
            if (safeBassGainDb > 0.0 && freq >= minSafeFreq) {
                delta += safeBassGainDb * bellWeight(freq, safeBassHz.toDouble(), 0.55)
            }
            if (cleanVocalPct > 0) {
                delta += vocalClarityCutDb * bellWeight(freq, 250.0, 0.45)
                delta += vocalClarityBoostDb * bellWeight(freq, 1750.0, 0.72)
            }
            if (effectivePlacement == PlacementMode.WALL || effectivePlacement == PlacementMode.CORNER) {
                delta += evalLowShelfDb(freq, placementFreqHz.toDouble(), 0.7071, placementGainDb)
            } else if (effectivePlacement == PlacementMode.OUTDOOR && freq >= max(70.0, hpfHz * 0.85)) {
                delta += placementGainDb * bellWeight(freq, placementFreqHz.toDouble(), 0.60)
            }
            if (isHeadphone && abs(fitGainDb) >= 0.01) {
                delta += evalLowShelfDb(freq, fitFreqHz, 0.7071, fitGainDb)
            }
            if (isHeadphone && abs(fitSecGainDb) >= 0.01) {
                delta += evalPeakingDb(freq, fitSecFreqHz, 1.2, fitSecGainDb)
            }
            if (sibEnabled && abs(sibCutDb) >= 0.01) {
                delta += evalPeakingDb(freq, sibHz, 2.6, sibCutDb)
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

        val outdoorBoostDb = if (effectivePlacement == PlacementMode.OUTDOOR) placementGainDb else 0.0
        val fitPosLowDb = if (isHeadphone) max(0.0, fitGainDb) else 0.0
        val fitPosMidDb = if (isHeadphone) max(0.0, fitSecGainDb) else 0.0

        if (safeBassGainDb > 0.0 || vocalClarityBoostDb > 0.0 || outdoorBoostDb > 0.0 || fitPosLowDb > 0.0 || fitPosMidDb > 0.0) {
            var nearestBassIdx = 0
            var minBassDist = Double.MAX_VALUE
            var nearestOutIdx = 0
            var minOutDist = Double.MAX_VALUE
            for (i in ISO_BANDS_HZ.indices) {
                val f = ISO_BANDS_HZ[i].toDouble()
                val bd = abs(f - safeBassHz.toDouble())
                if (bd < minBassDist) {
                    minBassDist = bd
                    nearestBassIdx = i
                }
                val od = abs(f - placementFreqHz.toDouble())
                if (od < minOutDist) {
                    minOutDist = od
                    nearestOutIdx = i
                }
            }
            val peakSafeBass = safeBassGainDb + max(0.0, finalGains[nearestBassIdx]) + outdoorBoostDb + fitPosLowDb
            val peakOutdoor = if (outdoorBoostDb > 0.0) outdoorBoostDb + max(0.0, finalGains[nearestOutIdx]) else 0.0
            val peakVocal = vocalClarityBoostDb + fitPosMidDb + max(0.0, max(finalGains[5], finalGains[6]))
            val peakFitLow = fitPosLowDb + max(0.0, max(finalGains[0], max(finalGains[1], finalGains[2])))
            maxGain = max(maxGain, max(peakSafeBass, max(peakOutdoor, max(peakVocal, peakFitLow))))
        }

        val rawPre = -roundToHalfDb(maxGain + 1.0)
        val preGainDb = if (abs(rawPre) < 1e-6) 0.0 else rawPre
        val preGainLinear = 10.0.pow(preGainDb / 20.0)

        // 10. Limitador según clase de dispositivo, Fit, RMS y Modo Noche / Anti-Fatiga
        var limThreshold: Double
        if (isHeadphone) {
            limThreshold = -1.5
            effectiveFit.limiterCeilingDb?.let { limThreshold = min(limThreshold, it) }
            if (isNightDialogue || isAntiFatigue) {
                limThreshold = min(limThreshold, -2.5)
            }
        } else {
            limThreshold = when {
                pRms <= 10.0 -> -3.0
                pRms <= 40.0 -> -2.0
                else -> -1.0
            }
            if (isNightDialogue) {
                limThreshold = min(limThreshold, -3.0)
            }
        }

        val cfRequested = crossfeedEnabled ?: speaker.crossfeedDefault
        val cfStrength = clamp(crossfeedStrength, 0.0, 0.45)
        val cfEffective = !monoMode && (isHeadphone || crossfeedEnabled == true) && cfRequested && cfStrength > 0.01
        val cfDirect = if (cfEffective) round((1.0 / (1.0 + cfStrength)) * 1_000_000.0) / 1_000_000.0 else 1.0
        val cfCross = if (cfEffective) round((cfStrength / (1.0 + cfStrength)) * 1_000_000.0) / 1_000_000.0 else 0.0

        return DspProfile(
            deviceClass = resolvedClass,
            bandsHz = ISO_BANDS_HZ,
            qFactor = EQ_FILTER_Q,
            hpfHz = hpfHz,
            baseGains = baseGains,
            presetId = preset.id,
            nightMode = isNightDialogue,
            finalGains = finalGains,
            combinedGains = combinedGains,
            placementMode = effectivePlacement,
            placementFreqHz = placementFreqHz,
            placementGainDb = placementGainDb,
            fit = FitConfig(
                id = effectiveFit.id,
                label = effectiveFit.label,
                shortLabel = effectiveFit.shortLabel,
                freqHz = fitFreqHz,
                gainDb = fitGainDb,
                secondaryFreqHz = fitSecFreqHz,
                secondaryGainDb = fitSecGainDb
            ),
            sibilanceGuard = SibilanceGuardConfig(
                enabled = sibEnabled,
                freqHz = round(sibHz * 10.0) / 10.0,
                gainDb = sibCutDb,
                q = 2.6
            ),
            crossfeed = CrossfeedConfig(
                enabled = cfEffective,
                requested = cfRequested,
                strength = round(cfStrength * 1000.0) / 1000.0,
                cutoffHz = CROSSFEED_CUTOFF_HZ,
                directGain = cfDirect,
                crossGain = cfCross
            ),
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
        val isHeadphone = dsp.deviceClass == "headphone"
        val minSafeBassFloor = if (isHeadphone) 45.0 else 85.0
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
                val effBass = max(fx.safeBassHz.toDouble(), max(minSafeBassFloor, if (hpfEnabled) dsp.hpfHz.toDouble() else 0.0))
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

            if (abs(dsp.fit.gainDb) >= 0.01) {
                db += evalLowShelfDb(f, dsp.fit.freqHz, 0.7071, dsp.fit.gainDb)
            }
            if (abs(dsp.fit.secondaryGainDb) >= 0.01) {
                db += evalPeakingDb(f, dsp.fit.secondaryFreqHz, 1.2, dsp.fit.secondaryGainDb)
            }
            if (dsp.sibilanceGuard.enabled && abs(dsp.sibilanceGuard.gainDb) >= 0.01) {
                db += evalPeakingDb(f, dsp.sibilanceGuard.freqHz, dsp.sibilanceGuard.q, dsp.sibilanceGuard.gainDb)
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

    fun searchSpeakers(
        speakers: List<SpeakerProfile>,
        query: String,
        deviceClass: String? = null,
        category: String? = null
    ): List<SpeakerProfile> {
        val clean = query.trim().lowercase()
        val classFilter = deviceClass?.trim()?.lowercase()?.takeIf { it == "speaker" || it == "headphone" }
        val catFilter = category?.trim()?.lowercase()?.takeIf { it.isNotEmpty() && it != "all" }

        return speakers.filter { spk ->
            if (classFilter != null && inferDeviceClass(spk) != classFilter) {
                return@filter false
            }
            if (catFilter != null && spk.category.lowercase() != catFilter) {
                return@filter false
            }
            if (clean.isEmpty()) return@filter true
            val haystack = buildString {
                append(spk.modelName).append(' ')
                append(spk.brand).append(' ')
                append(spk.category).append(' ')
                append(spk.specs.formFactor ?: "").append(' ')
                append(spk.claimedPmpoLabel ?: "").append(' ')
                append(spk.aliases.joinToString(" ")).append(' ')
                append(spk.bluetoothKeywords.joinToString(" "))
            }.lowercase()
            haystack.contains(clean)
        }
    }

    fun formatPowerAndImpedance(speaker: SpeakerProfile): String {
        val rms = speaker.specs.powerRmsWatts
        val imp = speaker.specs.impedanceOhms.toInt()
        val pwrTxt = if (rms < 1.0) {
            "${(rms * 1000.0).toInt()} mW"
        } else {
            "${rms.toInt()} W RMS"
        }
        return "$pwrTxt · ${imp} Ω"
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
            val formFactor = if (specsObj.isNull("form_factor")) null else specsObj.optString("form_factor", "").ifBlank { null }

            val category = obj.getString("category")
            val rawDeviceClass = obj.optString("deviceClass", obj.optString("device_class", "")).trim().lowercase()
            val resolvedClass = when {
                rawDeviceClass == "headphone" || rawDeviceClass == "headphones" -> "headphone"
                category.lowercase() in HEADPHONE_CATEGORY_IDS -> "headphone"
                formFactor != null && HEADPHONE_FORM_FACTOR_KEYWORDS.any { formFactor.lowercase().contains(it) } -> "headphone"
                else -> "speaker"
            }

            val specs = SpeakerSpecs(
                freqMinHz = specsObj.getDouble("freq_min_hz"),
                freqMaxHz = specsObj.getDouble("freq_max_hz"),
                impedanceOhms = specsObj.getDouble("impedance_ohms"),
                powerRmsWatts = specsObj.getDouble("power_rms_watts"),
                driverType = specsObj.getString("driver_type"),
                enclosureType = specsObj.getString("enclosure_type"),
                formFactor = formFactor
            )
            list.add(
                SpeakerProfile(
                    id = obj.getString("id"),
                    modelName = obj.getString("model_name"),
                    brand = obj.getString("brand"),
                    category = category,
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
                    notchHintsHz = notchHints,
                    deviceClass = resolvedClass,
                    recommendedFit = obj.optString("recommendedFit", "sealed").ifBlank { "sealed" },
                    crossfeedDefault = obj.optBoolean("crossfeedDefault", false),
                    sibilanceGuardDefault = obj.optBoolean("sibilanceGuardDefault", false),
                    sibilanceGuardHz = obj.optDouble("sibilanceGuardHz", 6800.0)
                )
            )
        }
        return list
    }
}
