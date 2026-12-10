package com.openspeakereq.data

import android.content.Context
import android.net.Uri
import com.openspeakereq.dsp.EqCalculator
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant

/**
 * BackupManager.kt
 * Exporta e importa respaldos universales .json compatibles con Web PWA v2.1 (sin permisos de almacenamiento):
 *  - Perfiles personalizados de bocinas y audífonos (esquema data/speakers.json v2.1)
 *  - Asociaciones de dispositivos Bluetooth -> perfil de bocina o audífono
 *  - Ajustes DSP actuales (preset, 10 bandas, efectos, HPF, limitador, Fit & Seal, Crossfeed, Anti-Sibilancia)
 */
object BackupManager {

    private const val PREFS_CUSTOM_SPEAKERS = "open_speaker_eq_custom_speakers"
    private const val KEY_CUSTOM_SPEAKERS_JSON = "custom_speakers_json_array"
    private const val BT_PREFS_NAME = "open_speaker_eq_bt_prefs"
    private const val BT_KEY_PREFIX = "bt_map_"

    data class DspBackupState(
        val activeSpeakerId: String,
        val presetId: String,
        val userBandOffsets: DoubleArray,
        val micBandOffsets: DoubleArray,
        val bassBoostPct: Int,
        val vocalClarityPct: Int,
        val safeLoudnessPct: Int,
        val stereoWidthPct: Int,
        val hpfEnabled: Boolean,
        val limiterEnabled: Boolean,
        val adaptiveLoudnessEnabled: Boolean,
        val globalModeEnabled: Boolean,
        val placementMode: String = "free",
        val notchFilters: List<EqCalculator.NotchFilter> = emptyList(),
        val loudnessMatchEnabled: Boolean = true,
        val deviceClass: String = "speaker",
        val fitMode: String = "sealed",
        val crossfeedEnabled: Boolean = false,
        val sibilanceGuardEnabled: Boolean = false,
        val sibilanceGuardHz: Double = 6800.0,
        val sibilanceCutDb: Double = -3.5
    )

    data class ImportResult(
        val customSpeakersAdded: Int,
        val bluetoothBindingsAdded: Int,
        val importedDspState: DspBackupState?
    )

    fun loadCustomSpeakers(context: Context): List<EqCalculator.SpeakerProfile> {
        val raw = context.getSharedPreferences(PREFS_CUSTOM_SPEAKERS, Context.MODE_PRIVATE)
            .getString(KEY_CUSTOM_SPEAKERS_JSON, "[]") ?: "[]"
        return try {
            val arr = JSONArray(raw)
            val result = mutableListOf<EqCalculator.SpeakerProfile>()
            for (i in 0 until arr.length()) {
                parseSpeakerJson(arr.optJSONObject(i))?.let { result.add(it) }
            }
            result
        } catch (_: Exception) {
            emptyList()
        }
    }

    fun saveCustomSpeakers(context: Context, customSpeakers: List<EqCalculator.SpeakerProfile>) {
        val arr = JSONArray()
        customSpeakers.distinctBy { it.id }.forEach { spk ->
            arr.put(speakerToJson(spk))
        }
        context.getSharedPreferences(PREFS_CUSTOM_SPEAKERS, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_CUSTOM_SPEAKERS_JSON, arr.toString())
            .apply()
    }

    fun exportBackupToUri(
        context: Context,
        uri: Uri,
        state: DspBackupState
    ): Result<String> {
        return try {
            val customSpeakers = loadCustomSpeakers(context)
            val btBindings = loadBluetoothBindings(context)

            val root = JSONObject().apply {
                put("schema_version", "2.1.0")
                put("app", "OpenSpeaker EQ")
                put("platform", "android")
                put("exported_at", Instant.now().toString())
                put("active_speaker_id", state.activeSpeakerId)
                put("device_class", state.deviceClass)
                put("dsp_settings", JSONObject().apply {
                    put("preset_id", state.presetId)
                    put("user_band_offsets_db", doubleArrayToJson(state.userBandOffsets))
                    put("mic_band_offsets_db", doubleArrayToJson(state.micBandOffsets))
                    put("bass_boost_pct", state.bassBoostPct)
                    put("vocal_clarity_pct", state.vocalClarityPct)
                    put("safe_loudness_pct", state.safeLoudnessPct)
                    put("stereo_width_pct", state.stereoWidthPct)
                    put("hpf_enabled", state.hpfEnabled)
                    put("limiter_enabled", state.limiterEnabled)
                    put("adaptive_loudness_enabled", state.adaptiveLoudnessEnabled)
                    put("global_mode_enabled", state.globalModeEnabled)
                    put("placement_mode", state.placementMode)
                    put("loudness_match_enabled", state.loudnessMatchEnabled)
                    put("fit_mode", state.fitMode)
                    put("crossfeed_enabled", state.crossfeedEnabled)
                    put("sibilance_guard_enabled", state.sibilanceGuardEnabled)
                    put("sibilance_guard_hz", state.sibilanceGuardHz)
                    put("sibilance_cut_db", state.sibilanceCutDb)
                    put("notch_filters", JSONArray().apply {
                        state.notchFilters.forEach { nf ->
                            put(JSONObject().apply {
                                put("fc", nf.fc)
                                put("gainDb", nf.gainDb)
                                put("q", nf.q)
                            })
                        }
                    })
                })
                put("bluetooth_bindings", JSONObject().apply {
                    btBindings.forEach { (deviceName, speakerId) -> put(deviceName, speakerId) }
                })
                put("custom_speakers", JSONArray().apply {
                    customSpeakers.forEach { put(speakerToJson(it)) }
                })
            }

            context.contentResolver.openOutputStream(uri)?.use { out ->
                out.write(root.toString(2).toByteArray(Charsets.UTF_8))
                out.flush()
            } ?: return Result.failure(IllegalStateException("No se pudo abrir el archivo de destino."))

            Result.success(
                "Respaldo guardado (${customSpeakers.size} perfiles personalizados, ${btBindings.size} enlaces Bluetooth)."
            )
        } catch (ex: Exception) {
            Result.failure(ex)
        }
    }

    fun importBackupFromUri(context: Context, uri: Uri): Result<ImportResult> {
        return try {
            val text = context.contentResolver.openInputStream(uri)?.bufferedReader(Charsets.UTF_8)
                ?.use { it.readText() }
                ?: return Result.failure(IllegalStateException("No se pudo leer el archivo seleccionado."))

            val root = JSONObject(text)
            val existingCustom = loadCustomSpeakers(context).associateBy { it.id }.toMutableMap()
            var addedSpeakers = 0

            val arrayCandidates = root.optJSONArray("custom_speakers") ?: root.optJSONArray("speakers")
            if (arrayCandidates != null) {
                for (i in 0 until arrayCandidates.length()) {
                    val parsed = parseSpeakerJson(arrayCandidates.optJSONObject(i))
                    if (parsed != null) {
                        existingCustom[parsed.id] = parsed
                        addedSpeakers++
                    }
                }
            } else if (root.has("specs") && root.has("model_name")) {
                val parsed = parseSpeakerJson(root)
                if (parsed != null) {
                    existingCustom[parsed.id] = parsed
                    addedSpeakers++
                }
            }

            if (addedSpeakers > 0) {
                saveCustomSpeakers(context, existingCustom.values.toList())
            }

            var addedBt = 0
            val btObj = root.optJSONObject("bluetooth_bindings")
            if (btObj != null) {
                val btEditor = context.getSharedPreferences(BT_PREFS_NAME, Context.MODE_PRIVATE).edit()
                val keys = btObj.keys()
                while (keys.hasNext()) {
                    val devName = keys.next().trim()
                    val spkId = btObj.optString(devName).trim()
                    if (devName.isNotEmpty() && spkId.isNotEmpty()) {
                        btEditor.putString("$BT_KEY_PREFIX$devName", spkId)
                        addedBt++
                    }
                }
                btEditor.apply()
            }

            val dspObj = root.optJSONObject("dsp_settings")
            val importedDsp = if (dspObj != null) {
                val notchArr = dspObj.optJSONArray("notch_filters")
                val importedNotches = mutableListOf<EqCalculator.NotchFilter>()
                if (notchArr != null) {
                    for (i in 0 until notchArr.length()) {
                        val nObj = notchArr.optJSONObject(i) ?: continue
                        val fc = nObj.optDouble("fc", nObj.optDouble("freq_hz", Double.NaN))
                        if (!fc.isNaN()) {
                            importedNotches.add(
                                EqCalculator.NotchFilter(
                                    fc = fc,
                                    gainDb = nObj.optDouble("gainDb", nObj.optDouble("gain_db", -4.0)),
                                    q = nObj.optDouble("q", 6.0)
                                )
                            )
                        }
                    }
                }
                DspBackupState(
                    activeSpeakerId = root.optString("active_speaker_id", ""),
                    presetId = dspObj.optString("preset_id", EqCalculator.UsePreset.FLAT_TARGET.id),
                    userBandOffsets = jsonToDoubleArray(dspObj.optJSONArray("user_band_offsets_db")),
                    micBandOffsets = jsonToDoubleArray(dspObj.optJSONArray("mic_band_offsets_db")),
                    bassBoostPct = dspObj.optInt("bass_boost_pct", 0).coerceIn(0, 100),
                    vocalClarityPct = dspObj.optInt("vocal_clarity_pct", 0).coerceIn(0, 100),
                    safeLoudnessPct = dspObj.optInt("safe_loudness_pct", 0).coerceIn(0, 100),
                    stereoWidthPct = dspObj.optInt("stereo_width_pct", 100).coerceIn(50, 150),
                    hpfEnabled = dspObj.optBoolean("hpf_enabled", true),
                    limiterEnabled = dspObj.optBoolean("limiter_enabled", true),
                    adaptiveLoudnessEnabled = dspObj.optBoolean("adaptive_loudness_enabled", false),
                    globalModeEnabled = dspObj.optBoolean("global_mode_enabled", false),
                    placementMode = dspObj.optString("placement_mode", "free"),
                    notchFilters = EqCalculator.normalizeNotchFilters(importedNotches),
                    loudnessMatchEnabled = dspObj.optBoolean("loudness_match_enabled", true),
                    deviceClass = root.optString("device_class", "speaker"),
                    fitMode = dspObj.optString("fit_mode", "sealed"),
                    crossfeedEnabled = dspObj.optBoolean("crossfeed_enabled", false),
                    sibilanceGuardEnabled = dspObj.optBoolean("sibilance_guard_enabled", false),
                    sibilanceGuardHz = dspObj.optDouble("sibilance_guard_hz", 6800.0).coerceIn(4500.0, 10000.0),
                    sibilanceCutDb = dspObj.optDouble("sibilance_cut_db", -3.5).coerceIn(-8.0, 0.0)
                )
            } else {
                null
            }

            Result.success(ImportResult(addedSpeakers, addedBt, importedDsp))
        } catch (ex: Exception) {
            Result.failure(ex)
        }
    }

    private fun loadBluetoothBindings(context: Context): Map<String, String> {
        val all = context.getSharedPreferences(BT_PREFS_NAME, Context.MODE_PRIVATE).all
        val out = linkedMapOf<String, String>()
        all.forEach { (key, value) ->
            if (key.startsWith(BT_KEY_PREFIX) && value is String && value.isNotBlank()) {
                out[key.removePrefix(BT_KEY_PREFIX)] = value
            }
        }
        return out
    }

    private fun parseSpeakerJson(obj: JSONObject?): EqCalculator.SpeakerProfile? {
        if (obj == null) return null
        val specsObj = obj.optJSONObject("specs") ?: return null
        val modelName = obj.optString("model_name", "").trim()
        val id = obj.optString("id", "").trim().ifEmpty {
            modelName.lowercase().replace(Regex("[^a-z0-9]+"), "-").trim('-')
        }
        if (id.isEmpty() || modelName.isEmpty()) return null

        val aliases = mutableListOf<String>()
        val aliasesArr = obj.optJSONArray("model_aliases")
        if (aliasesArr != null) {
            for (i in 0 until aliasesArr.length()) {
                val item = aliasesArr.optString(i).trim()
                if (item.isNotEmpty()) aliases.add(item)
            }
        }

        val btKeywords = mutableListOf<String>()
        val btArr = obj.optJSONArray("bluetooth_keywords")
        if (btArr != null) {
            for (i in 0 until btArr.length()) {
                val item = btArr.optString(i).trim()
                if (item.isNotEmpty()) btKeywords.add(item)
            }
        }

        val baseArr = obj.optJSONArray("base_eq_gains")
        val baseGains = if (baseArr != null && baseArr.length() == 10) {
            DoubleArray(10) { i -> baseArr.optDouble(i, 0.0).coerceIn(-12.0, 12.0) }
        } else {
            null
        }

        val category = obj.optString("category", "compact_portable")
        val formFactor = if (specsObj.isNull("form_factor")) null else specsObj.optString("form_factor").ifBlank { null }
        val rawClass = obj.optString("deviceClass", obj.optString("device_class", "")).trim().lowercase()
        val isHeadphone = rawClass == "headphone" || rawClass == "headphones" ||
            category.lowercase() in EqCalculator.HEADPHONE_CATEGORY_IDS ||
            (formFactor != null && EqCalculator.HEADPHONE_FORM_FACTOR_KEYWORDS.any { formFactor.lowercase().contains(it) })
        val resolvedClass = if (isHeadphone) "headphone" else "speaker"

        val specs = EqCalculator.SpeakerSpecs(
            freqMinHz = specsObj.optDouble("freq_min_hz", if (isHeadphone) 22.0 else 100.0)
                .coerceIn(if (isHeadphone) 18.0 else 30.0, 300.0),
            freqMaxHz = specsObj.optDouble("freq_max_hz", if (isHeadphone) 20000.0 else 15000.0)
                .coerceIn(8000.0, if (isHeadphone) 40000.0 else 24000.0),
            impedanceOhms = specsObj.optDouble("impedance_ohms", if (isHeadphone) 32.0 else 4.0)
                .coerceIn(1.0, if (isHeadphone) 600.0 else 32.0),
            powerRmsWatts = specsObj.optDouble("power_rms_watts", if (isHeadphone) 0.03 else 6.0)
                .coerceIn(if (isHeadphone) 0.01 else 1.0, 500.0),
            driverType = specsObj.optString("driver_type", if (isHeadphone) "dynamic_headphone" else "full_range"),
            enclosureType = specsObj.optString("enclosure_type", if (isHeadphone) "closed_back_plastic" else "passive_radiator_compact"),
            formFactor = formFactor
        )

        val notchHints = mutableListOf<Double>()
        val hintsArr = obj.optJSONArray("notchHintsHz")
        if (hintsArr != null) {
            for (i in 0 until hintsArr.length()) {
                val hz = hintsArr.optDouble(i, Double.NaN)
                if (!hz.isNaN() && hz in 30.0..16000.0) notchHints.add(hz)
            }
        }
        val channelMode = if (obj.isNull("channel_mode")) null else obj.optString("channel_mode").ifBlank { null }

        return EqCalculator.SpeakerProfile(
            id = id,
            modelName = modelName,
            brand = obj.optString("brand", "Personalizada"),
            category = category,
            confidenceLevel = obj.optString("confidence_level", "estimado"),
            dataSource = obj.optString("data_source", "Respaldo JSON importado"),
            claimedPmpoLabel = if (obj.isNull("claimed_pmpo_label")) null else obj.optString("claimed_pmpo_label"),
            aliases = aliases,
            notes = obj.optString("notes", ""),
            specs = specs,
            channelMode = channelMode,
            bluetoothKeywords = btKeywords,
            baseEqGains = baseGains,
            recommendedPlacement = obj.optString("recommendedPlacement", "free").ifBlank { "free" },
            monoRecommended = obj.optBoolean("monoRecommended", channelMode == "mono"),
            notchHintsHz = notchHints,
            deviceClass = resolvedClass,
            recommendedFit = obj.optString("recommendedFit", "sealed").ifBlank { "sealed" },
            crossfeedDefault = obj.optBoolean("crossfeedDefault", isHeadphone),
            sibilanceGuardDefault = obj.optBoolean("sibilanceGuardDefault", false),
            sibilanceGuardHz = obj.optDouble("sibilanceGuardHz", 6800.0).coerceIn(4500.0, 10000.0)
        )
    }

    private fun speakerToJson(spk: EqCalculator.SpeakerProfile): JSONObject {
        return JSONObject().apply {
            put("id", spk.id)
            put("deviceClass", spk.deviceClass)
            put("model_name", spk.modelName)
            put("brand", spk.brand)
            put("category", spk.category)
            put("confidence_level", spk.confidenceLevel)
            put("data_source", spk.dataSource)
            put("claimed_pmpo_label", spk.claimedPmpoLabel ?: JSONObject.NULL)
            put("model_aliases", JSONArray(spk.aliases))
            put("specs", JSONObject().apply {
                put("freq_min_hz", spk.specs.freqMinHz)
                put("freq_max_hz", spk.specs.freqMaxHz)
                put("impedance_ohms", spk.specs.impedanceOhms)
                put("power_rms_watts", spk.specs.powerRmsWatts)
                put("driver_type", spk.specs.driverType)
                put("enclosure_type", spk.specs.enclosureType)
                spk.specs.formFactor?.let { put("form_factor", it) }
            })
            if (spk.channelMode != null) put("channel_mode", spk.channelMode)
            if (spk.bluetoothKeywords.isNotEmpty()) put("bluetooth_keywords", JSONArray(spk.bluetoothKeywords))
            if (spk.baseEqGains != null) put("base_eq_gains", doubleArrayToJson(spk.baseEqGains))
            put("recommendedPlacement", spk.recommendedPlacement)
            put("recommendedFit", spk.recommendedFit)
            put("monoRecommended", spk.monoRecommended)
            put("crossfeedDefault", spk.crossfeedDefault)
            put("sibilanceGuardDefault", spk.sibilanceGuardDefault)
            put("sibilanceGuardHz", spk.sibilanceGuardHz)
            if (spk.notchHintsHz.isNotEmpty()) put("notchHintsHz", JSONArray(spk.notchHintsHz))
            put("notes", spk.notes)
        }
    }

    private fun doubleArrayToJson(values: DoubleArray): JSONArray {
        val arr = JSONArray()
        values.forEach { arr.put(it) }
        return arr
    }

    private fun jsonToDoubleArray(arr: JSONArray?): DoubleArray {
        val out = DoubleArray(10)
        if (arr == null) return out
        for (i in 0 until minOf(10, arr.length())) {
            out[i] = arr.optDouble(i, 0.0).coerceIn(-12.0, 12.0)
        }
        return out
    }
}
