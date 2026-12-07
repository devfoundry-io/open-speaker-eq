package com.openspeakereq.dsp

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.media.AudioManager
import android.os.Build
import android.util.Log
import androidx.core.content.ContextCompat
import kotlin.math.exp
import kotlin.math.log2
import kotlin.math.max
import kotlin.math.pow
import kotlin.math.round

/**
 * AdaptiveLoudnessController.kt
 * Compensación fisiológica automática (curvas de igual sonoridad) en tiempo real según el
 * volumen multimedia STREAM_MUSIC del sistema:
 *  - Por debajo del 45% de volumen: añade hasta +3.5 dB en graves superiores (110–140 Hz,
 *    respetando estrictamente el límite inferior fMin / HPF) y +2.5 dB suaves en aire (10 kHz).
 *  - Entre 45% y 80%: reduce gradualmente la compensación hasta 0.0 dB.
 *  - De 80% a 100%: neutro (0.0 dB).
 */
class AdaptiveLoudnessController(
    private val context: Context,
    private val onCompensationChanged: (volumePct: Int, offsetsDb: DoubleArray) -> Unit
) {

    private val audioManager = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    private var enabled: Boolean = false
    private var currentSpeakerFMinHz: Double = 100.0
    private var currentVolumePct: Int = readMusicVolumePct()
    private var receiverRegistered: Boolean = false

    private val volumeReceiver = object : BroadcastReceiver() {
        override fun onReceive(ctx: Context?, intent: Intent?) {
            if (intent == null) return
            val streamType = intent.getIntExtra(EXTRA_VOLUME_STREAM_TYPE, AudioManager.STREAM_MUSIC)
            if (streamType == AudioManager.STREAM_MUSIC) {
                refreshAndNotify()
            }
        }
    }

    fun isEnabled(): Boolean = enabled

    fun setEnabled(isEnabled: Boolean) {
        enabled = isEnabled
        if (isEnabled) {
            startMonitoring()
        } else {
            stopMonitoring()
        }
        refreshAndNotify()
    }

    fun updateSpeakerFMin(fMinHz: Double) {
        val next = fMinHz.coerceIn(30.0, 300.0)
        if (kotlin.math.abs(next - currentSpeakerFMinHz) < 0.1) return
        currentSpeakerFMinHz = next
        if (enabled) {
            refreshAndNotify()
        }
    }

    fun startMonitoring() {
        if (receiverRegistered) return
        val filter = IntentFilter(ACTION_VOLUME_CHANGED)
        try {
            ContextCompat.registerReceiver(
                context,
                volumeReceiver,
                filter,
                ContextCompat.RECEIVER_EXPORTED
            )
            receiverRegistered = true
        } catch (ex: Exception) {
            Log.w(TAG, "No se pudo registrar observador de volumen: ${ex.message}")
        }
        currentVolumePct = readMusicVolumePct()
    }

    fun stopMonitoring() {
        if (!receiverRegistered) return
        try {
            context.unregisterReceiver(volumeReceiver)
        } catch (_: Exception) {
        } finally {
            receiverRegistered = false
        }
    }

    fun getCurrentVolumePct(): Int {
        currentVolumePct = readMusicVolumePct()
        return currentVolumePct
    }

    fun getCurrentOffsets(): DoubleArray {
        currentVolumePct = readMusicVolumePct()
        return computeOffsets(currentVolumePct, currentSpeakerFMinHz, enabled)
    }

    fun getStatusSummary(): String {
        val vol = getCurrentVolumePct()
        if (!enabled) {
            return "Desactivado · Volumen actual: $vol% (0.0 dB)"
        }
        val scale = computeScale(vol)
        if (scale <= 0.0) {
            return "Volumen $vol% (>= 80%) · Curva plana (0.0 dB)"
        }
        val bassGain = roundToHalfDb(MAX_BASS_COMP_DB * scale)
        val airGain = roundToHalfDb(MAX_AIR_COMP_DB * scale)
        val bassCenter = computeBassCenterHz(currentSpeakerFMinHz).toInt()
        return "Volumen $vol% · +$bassGain dB @ $bassCenter Hz · +$airGain dB @ 10 kHz"
    }

    private fun refreshAndNotify() {
        val vol = readMusicVolumePct()
        currentVolumePct = vol
        onCompensationChanged(vol, computeOffsets(vol, currentSpeakerFMinHz, enabled))
    }

    private fun readMusicVolumePct(): Int {
        return try {
            val current = audioManager.getStreamVolume(AudioManager.STREAM_MUSIC)
            val maxVol = audioManager.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
            val minVol = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                audioManager.getStreamMinVolume(AudioManager.STREAM_MUSIC)
            } else {
                0
            }
            val span = max(1, maxVol - minVol)
            (((current - minVol).toFloat() / span.toFloat()) * 100.0f)
                .toInt()
                .coerceIn(0, 100)
        } catch (_: Exception) {
            50
        }
    }

    private fun computeScale(volumePct: Int): Double {
        return when {
            volumePct <= LOW_VOL_THRESHOLD_PCT -> 1.0
            volumePct >= HIGH_VOL_THRESHOLD_PCT -> 0.0
            else -> (HIGH_VOL_THRESHOLD_PCT - volumePct).toDouble() /
                (HIGH_VOL_THRESHOLD_PCT - LOW_VOL_THRESHOLD_PCT).toDouble()
        }
    }

    private fun computeBassCenterHz(fMinHz: Double): Double {
        return max(110.0, fMinHz * 1.25).coerceIn(110.0, 140.0)
    }

    private fun computeOffsets(volumePct: Int, fMinHz: Double, isEnabled: Boolean): DoubleArray {
        val offsets = DoubleArray(10)
        if (!isEnabled) return offsets

        val scale = computeScale(volumePct)
        if (scale <= 0.0) return offsets

        val bassCenterHz = computeBassCenterHz(fMinHz)
        val safeFloorHz = max(85.0, fMinHz * 0.95)
        val targetBassDb = MAX_BASS_COMP_DB * scale
        val targetAirDb = MAX_AIR_COMP_DB * scale

        for (i in EqCalculator.ISO_BANDS_HZ.indices) {
            val freq = EqCalculator.ISO_BANDS_HZ[i].toDouble()
            var delta = 0.0
            if (freq >= safeFloorHz && freq <= 300.0) {
                delta += targetBassDb * bellWeight(freq, bassCenterHz, 0.42)
            }
            if (freq >= 4000.0) {
                delta += targetAirDb * bellWeight(freq, 10000.0, 0.55)
            }
            offsets[i] = roundToHalfDb(delta).coerceIn(0.0, 4.0)
        }
        return offsets
    }

    private fun bellWeight(freqHz: Double, centerHz: Double, sigmaOctaves: Double): Double {
        val octDist = log2(max(1.0, freqHz) / max(1.0, centerHz))
        return exp(-0.5 * (octDist / sigmaOctaves).pow(2.0))
    }

    private fun roundToHalfDb(value: Double): Double = round(value * 2.0) / 2.0

    companion object {
        private const val TAG = "AdaptiveLoudness"
        private const val ACTION_VOLUME_CHANGED = "android.media.VOLUME_CHANGED_ACTION"
        private const val EXTRA_VOLUME_STREAM_TYPE = "android.media.EXTRA_VOLUME_STREAM_TYPE"
        private const val LOW_VOL_THRESHOLD_PCT = 45
        private const val HIGH_VOL_THRESHOLD_PCT = 80
        private const val MAX_BASS_COMP_DB = 3.5
        private const val MAX_AIR_COMP_DB = 2.5
    }
}
