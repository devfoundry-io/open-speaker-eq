package com.openspeakereq.dsp

import android.content.Context
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.log2
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.round

/**
 * EqCalculator.kt
 * Motor matemático DSP puro para Open Speaker EQ (idéntico a eqCalculator.js).
 *
 * Reglas estrictas:
 *  - Nunca usar cifras comerciales PMPO en ningún cálculo DSP.
 *  - Solo usa especificaciones RMS reales o estimadas.
 *  - Recalcula Pre-Ganancia negativa automáticamente para evitar clipping.
 */
object EqCalculator {

    val ISO_BANDS_HZ = intArrayOf(31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
    const val EQ_FILTER_Q = 1.414f

    enum class UsePreset(val id: String, val label: String, val offsets: DoubleArray) {
        FLAT_TARGET("flat_target", "Corrección Base", doubleArrayOf(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)),
        MUSIC("music", "Música Balanceada", doubleArrayOf(0.0, 1.0, 1.5, -0.5, 0.0, 0.0, 0.5, 1.0, 1.5, 1.0)),
        VOICE("voice", "Voz / Podcast", doubleArrayOf(-3.0, -3.0, -2.0, -1.0, 1.5, 2.5, 3.0, 1.5, -1.0, -2.0)),
        CINEMA("cinema", "Cine / Diálogos", doubleArrayOf(-1.0, 1.0, 1.5, -1.5, 1.0, 2.0, 2.5, 1.5, 0.5, 0.0)),
        BASS_SAFE("bass_safe", "Graves Seguros", doubleArrayOf(0.0, 1.5, 3.0, 1.0, -0.5, 0.0, 0.0, 0.5, 1.0, 0.5))
    }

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
        val baseEqGains: DoubleArray? = null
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
        val finalGains: DoubleArray,
        val combinedGains: DoubleArray,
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

    fun calculateDspProfile(
        speaker: SpeakerProfile,
        preset: UsePreset = UsePreset.FLAT_TARGET,
        userOffsetsDb: DoubleArray = DoubleArray(10),
        micOffsetsDb: DoubleArray = DoubleArray(10),
        bassBoostPct: Int = 0,
        vocalClarityPct: Int = 0,
        safeLoudnessPct: Int = 0
    ): DspProfile {
        val specs = speaker.specs
        val fMin = clamp(specs.freqMinHz, 30.0, 300.0)
        val fMax = clamp(specs.freqMaxHz, 8000.0, 24000.0)
        val pRms = clamp(specs.powerRmsWatts, 1.0, 500.0)

        // 1. Corte pasa-altos (HPF) según tipo de gabinete
        val kEnclosure = when (specs.enclosureType) {
            "passive_radiator_compact" -> 1.00
            "bass_reflex_plastic" -> 0.95
            "bass_reflex_plastic_large" -> 0.90
            else -> 1.00
        }
        val hpfHz = round(fMin * kEnclosure).toInt()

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

        // 8. Efectos DSP seguros
        // 8a. Safe Bass Boost centrado en ~1.35 * fMin entre [80, 160] Hz (0 a +6.0 dB)
        val cleanBassPct = bassBoostPct.coerceIn(0, 100)
        val safeBassHz = round(clamp(1.35 * fMin, 80.0, 160.0)).toInt()
        val safeBassGainDb = roundToHalfDb((cleanBassPct / 100.0) * 6.0)

        // 8b. Claridad Vocal (1–3 kHz hasta +4.5 dB + limpieza 250 Hz hasta -1.5 dB)
        val cleanVocalPct = vocalClarityPct.coerceIn(0, 100)
        val vocalClarityBoostDb = roundToHalfDb((cleanVocalPct / 100.0) * 4.5)
        val vocalClarityCutDb = roundToHalfDb(-(cleanVocalPct / 100.0) * 1.5)

        // 8c. Safe Loudness (tope estricto +6.0 dB = 600 mB en Android)
        val cleanLoudnessPct = safeLoudnessPct.coerceIn(0, 100)
        val safeLoudnessGainDb = clamp(roundToHalfDb((cleanLoudnessPct / 100.0) * 6.0), 0.0, 6.0)

        // Combinación integrada dentro de las 10 bandas para DynamicsProcessing PostEq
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
            clamp(roundToHalfDb(finalGains[i] + delta), -12.0, 12.0)
        }

        // 9. Pre-Ganancia segura anti-clipping
        var maxGain = 0.0
        for (g in finalGains) if (g > maxGain) maxGain = g
        for (g in combinedGains) if (g > maxGain) maxGain = g

        val preGainDb = -roundToHalfDb(maxGain + 1.0)
        val preGainLinear = 10.0.pow(preGainDb / 20.0)

        // 10. Limitador según potencia RMS
        val limThreshold = when {
            pRms <= 10.0 -> -3.0
            pRms <= 40.0 -> -2.0
            else -> -1.0
        }

        return DspProfile(
            bandsHz = ISO_BANDS_HZ,
            qFactor = EQ_FILTER_Q,
            hpfHz = hpfHz,
            baseGains = baseGains,
            presetId = preset.id,
            finalGains = finalGains,
            combinedGains = combinedGains,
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
            val channelMode = if (obj.isNull("channel_mode")) null else obj.optString("channel_mode", "").ifBlank { null }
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
                    baseEqGains = baseEqArray
                )
            )
        }
        return list
    }
}
