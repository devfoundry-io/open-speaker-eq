package com.openspeakereq.dsp

import android.content.Context
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.log2
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.round

/**
 * EqCalculator.kt
 * Traducción exacta en Kotlin del algoritmo DSP de Open Speaker EQ (eqCalculator.js).
 *
 * Reglas estrictas:
 *  - Nunca usar cifras comerciales PMPO en ningún cálculo DSP.
 *  - Solo usa especificaciones RMS estimadas o medidas.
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
        val notes: String,
        val specs: SpeakerSpecs
    )

    data class LimiterConfig(
        val thresholdDb: Double,
        val ratio: Double = 20.0,
        val attackMs: Float = 3.0f,
        val releaseMs: Float = 150.0f,
        val kneeDb: Float = 0.0f
    )

    data class DspProfile(
        val bandsHz: IntArray,
        val qFactor: Float,
        val hpfHz: Int,
        val baseGains: DoubleArray,
        val presetId: String,
        val finalGains: DoubleArray,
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

    fun calculateDspProfile(
        speaker: SpeakerProfile,
        preset: UsePreset = UsePreset.FLAT_TARGET,
        userOffsetsDb: DoubleArray = DoubleArray(10)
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

        // 7. Redondeo a 0.5 dB y límite [-12, +12] dB
        val baseGains = DoubleArray(10) { i ->
            clamp(roundToHalfDb(rawBase[i]), -12.0, 12.0)
        }

        val finalGains = DoubleArray(10) { i ->
            val userExtra = if (i < userOffsetsDb.size) userOffsetsDb[i] else 0.0
            clamp(roundToHalfDb(baseGains[i] + preset.offsets[i] + userExtra), -12.0, 12.0)
        }

        // 8. Pre-Ganancia segura anti-clipping
        var maxGain = 0.0
        for (g in finalGains) {
            if (g > maxGain) maxGain = g
        }
        val preGainDb = -roundToHalfDb(maxGain + 1.0)
        val preGainLinear = 10.0.pow(preGainDb / 20.0)

        // 9. Limitador según potencia RMS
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
            preGainDb = preGainDb,
            preGainLinear = preGainLinear,
            limiter = LimiterConfig(thresholdDb = limThreshold)
        )
    }

    /**
     * Carga los perfiles de bocina desde assets/speakers.json sin librerías externas.
     */
    fun loadSpeakersFromAssets(context: Context): List<SpeakerProfile> {
        val jsonText = context.assets.open("speakers.json").bufferedReader().use { it.readText() }
        val root = JSONObject(jsonText)
        val array = root.getJSONArray("speakers")
        val list = mutableListOf<SpeakerProfile>()

        for (i in 0 until array.length()) {
            val obj = array.getJSONObject(i)
            val specsObj = obj.getJSONObject("specs")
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
                    notes = obj.optString("notes", ""),
                    specs = specs
                )
            )
        }
        return list
    }
}
