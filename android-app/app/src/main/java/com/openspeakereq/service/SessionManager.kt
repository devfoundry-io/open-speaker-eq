package com.openspeakereq.service

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.media.audiofx.AudioEffect
import android.util.Log
import androidx.core.content.ContextCompat
import com.openspeakereq.dsp.EqCalculator
import com.openspeakereq.dsp.SpeakerEqEngine
import java.util.concurrent.ConcurrentHashMap

/**
 * SessionManager.kt
 * Motor híbrido de enlace de audio (Android 9 a 16):
 *  - Modo 1 (por defecto): BroadcastReceiver escuchando sesiones activas en ConcurrentHashMap.
 *  - Modo 2 (experimental opcional): audioSessionId = 0 envuelto en try/catch estricto.
 *    Si el sistema operativo rechaza sessionId = 0, nunca cierra la app y mantiene el Modo 1.
 */
class SessionManager(
    private val context: Context,
    private val onStatusChanged: () -> Unit
) {

    private val sessionEngines = ConcurrentHashMap<Int, SpeakerEqEngine>()
    private val sessionPackages = ConcurrentHashMap<Int, String>()

    private var globalEngine: SpeakerEqEngine? = null
    private var globalModeRequested: Boolean = false
    private var globalModeActive: Boolean = false
    private var globalFallbackNotice: String? = null

    private var activeProfile: EqCalculator.DspProfile? = null
    private var bypassed: Boolean = false
    private var hpfEnabled: Boolean = true
    private var limiterEnabled: Boolean = true
    private var stereoWidthPct: Int = 100
    private var receiverRegistered: Boolean = false

    private val sessionReceiver = object : BroadcastReceiver() {
        override fun onReceive(ctx: Context?, intent: Intent?) {
            if (intent == null) return
            val sessionId = intent.getIntExtra(AudioEffect.EXTRA_AUDIO_SESSION, AudioEffect.ERROR)
            if (sessionId == AudioEffect.ERROR || sessionId <= 0) return

            when (intent.action) {
                AudioEffect.ACTION_OPEN_AUDIO_EFFECT_CONTROL_SESSION -> {
                    val pkg = intent.getStringExtra(AudioEffect.EXTRA_PACKAGE_NAME) ?: "reproductor"
                    Log.i(TAG, "Sesión abierta ($sessionId) por: $pkg")
                    sessionPackages[sessionId] = pkg
                    attachSessionEngine(sessionId)
                    onStatusChanged()
                }
                AudioEffect.ACTION_CLOSE_AUDIO_EFFECT_CONTROL_SESSION -> {
                    Log.i(TAG, "Sesión cerrada ($sessionId)")
                    sessionPackages.remove(sessionId)
                    releaseSessionEngine(sessionId)
                    onStatusChanged()
                }
            }
        }
    }

    fun startListening() {
        if (receiverRegistered) return
        val filter = IntentFilter().apply {
            addAction(AudioEffect.ACTION_OPEN_AUDIO_EFFECT_CONTROL_SESSION)
            addAction(AudioEffect.ACTION_CLOSE_AUDIO_EFFECT_CONTROL_SESSION)
        }
        ContextCompat.registerReceiver(
            context,
            sessionReceiver,
            filter,
            ContextCompat.RECEIVER_EXPORTED
        )
        receiverRegistered = true
    }

    fun stopListening() {
        if (receiverRegistered) {
            try {
                context.unregisterReceiver(sessionReceiver)
            } catch (_: Exception) {
            }
            receiverRegistered = false
        }
        releaseAll()
    }

    fun setGlobalModeEnabled(enabled: Boolean) {
        globalModeRequested = enabled
        if (!enabled) {
            releaseGlobalEngine()
            globalFallbackNotice = null
            onStatusChanged()
            return
        }

        if (globalEngine != null && globalModeActive) {
            onStatusChanged()
            return
        }

        try {
            val candidate = SpeakerEqEngine(0)
            val ok = candidate.initialize()
            if (ok) {
                applyCurrentSettingsToEngine(candidate)
                globalEngine = candidate
                globalModeActive = true
                globalFallbackNotice = null
                Log.i(TAG, "Modo Global experimental (sessionId = 0) activado.")
            } else {
                candidate.release()
                globalEngine = null
                globalModeActive = false
                globalFallbackNotice = "Modo global no soportado por este sistema; usando detección por sesión"
            }
        } catch (ex: Exception) {
            Log.w(TAG, "Sistema rechazó audioSessionId = 0: ${ex.message}")
            releaseGlobalEngine()
            globalFallbackNotice = "Modo global no soportado por este sistema; usando detección por sesión"
        }
        onStatusChanged()
    }

    fun isGlobalModeActive(): Boolean = globalModeActive
    fun isGlobalModeRequested(): Boolean = globalModeRequested

    fun getModeBadgeText(): String {
        return if (globalModeActive) "Global" else "Sesión detectada"
    }

    fun getDetailedStatus(): String {
        val fallback = globalFallbackNotice
        if (fallback != null && globalModeRequested && !globalModeActive) {
            return fallback
        }
        if (globalModeActive) {
            return "Modo Global activo (bus principal) + ${sessionEngines.size} sesión(es)"
        }
        return if (sessionEngines.isEmpty()) {
            "Detección por sesión lista (reproduce audio en otra app)"
        } else {
            "Sesiones activas: ${sessionEngines.size} (${sessionPackages.values.distinct().joinToString(", ")})"
        }
    }

    fun activeSessionsCount(): Int = sessionEngines.size

    fun isVirtualizerSupported(): Boolean {
        globalEngine?.let { return it.isVirtualizerSupported() }
        val firstSession = sessionEngines.values.firstOrNull()
        return firstSession?.isVirtualizerSupported() ?: true
    }

    fun updateProfile(profile: EqCalculator.DspProfile) {
        activeProfile = profile
        globalEngine?.applyProfile(profile)
        sessionEngines.values.forEach { it.applyProfile(profile) }
    }

    fun setBypass(isBypassed: Boolean) {
        bypassed = isBypassed
        globalEngine?.setBypass(isBypassed)
        sessionEngines.values.forEach { it.setBypass(isBypassed) }
    }

    fun setHpfEnabled(enabled: Boolean) {
        hpfEnabled = enabled
        globalEngine?.setHpfEnabled(enabled)
        sessionEngines.values.forEach { it.setHpfEnabled(enabled) }
    }

    fun setLimiterEnabled(enabled: Boolean) {
        limiterEnabled = enabled
        globalEngine?.setLimiterEnabled(enabled)
        sessionEngines.values.forEach { it.setLimiterEnabled(enabled) }
    }

    fun setStereoWidth(widthPct: Int) {
        stereoWidthPct = widthPct.coerceIn(50, 150)
        globalEngine?.setStereoWidth(stereoWidthPct)
        sessionEngines.values.forEach { it.setStereoWidth(stereoWidthPct) }
    }

    private fun attachSessionEngine(sessionId: Int) {
        if (sessionEngines.containsKey(sessionId)) return
        val engine = SpeakerEqEngine(sessionId)
        if (engine.initialize()) {
            applyCurrentSettingsToEngine(engine)
            sessionEngines[sessionId] = engine
        } else {
            engine.release()
        }
    }

    private fun applyCurrentSettingsToEngine(engine: SpeakerEqEngine) {
        engine.setBypass(bypassed)
        engine.setHpfEnabled(hpfEnabled)
        engine.setLimiterEnabled(limiterEnabled)
        engine.setStereoWidth(stereoWidthPct)
        activeProfile?.let { engine.applyProfile(it) }
    }

    private fun releaseSessionEngine(sessionId: Int) {
        sessionEngines.remove(sessionId)?.release()
    }

    private fun releaseGlobalEngine() {
        try {
            globalEngine?.release()
        } catch (_: Exception) {
        } finally {
            globalEngine = null
            globalModeActive = false
        }
    }

    private fun releaseAll() {
        releaseGlobalEngine()
        sessionEngines.values.forEach { it.release() }
        sessionEngines.clear()
        sessionPackages.clear()
    }

    companion object {
        private const val TAG = "SessionManager"
    }
}
