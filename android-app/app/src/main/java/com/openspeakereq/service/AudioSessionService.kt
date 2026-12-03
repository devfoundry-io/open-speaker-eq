package com.openspeakereq.service

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.ServiceInfo
import android.media.audiofx.AudioEffect
import android.os.Binder
import android.os.Build
import android.os.IBinder
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import com.openspeakereq.dsp.EqCalculator
import com.openspeakereq.dsp.SpeakerEqEngine
import com.openspeakereq.ui.MainActivity

/**
 * AudioSessionService.kt
 * ForegroundService encargado de escuchar las sesiones de audio abiertas por
 * reproductores externos (ACTION_OPEN_AUDIO_EFFECT_CONTROL_SESSION) y acoplar
 * el motor SpeakerEqEngine (DynamicsProcessing) a cada sesión activa.
 *
 * NOTA TÉCNICA SOBRE FABRICANTES (Xiaomi/HyperOS, Samsung, etc.):
 *  - Algunos reproductores (ej. ciertas apps de streaming) no emiten el broadcast
 *    estándar de sesión de audio o bloquean efectos externos.
 *  - En dispositivos Xiaomi / Redmi con HyperOS (ej. Redmi 15C), es necesario
 *    desactivar "Xiaomi Sound" o "Dolby Atmos" en los ajustes del teléfono para
 *    evitar que el DSP del fabricante compita o sobrescriba DynamicsProcessing.
 */
class AudioSessionService : Service() {

    inner class LocalBinder : Binder() {
        fun getService(): AudioSessionService = this@AudioSessionService
    }

    private val binder = LocalBinder()
    private val sessionEngines = mutableMapOf<Int, SpeakerEqEngine>()

    private var activeProfile: EqCalculator.DspProfile? = null
    private var isBypassed: Boolean = false
    private var hpfEnabled: Boolean = true
    private var limiterEnabled: Boolean = true

    private val audioSessionReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent == null) return
            val sessionId = intent.getIntExtra(AudioEffect.EXTRA_AUDIO_SESSION, AudioEffect.ERROR)
            if (sessionId == AudioEffect.ERROR || sessionId <= 0) return

            when (intent.action) {
                AudioEffect.ACTION_OPEN_AUDIO_EFFECT_CONTROL_SESSION -> {
                    val pkg = intent.getStringExtra(AudioEffect.EXTRA_PACKAGE_NAME) ?: "desconocida"
                    Log.i(TAG, "Sesión de audio abierta ($sessionId) por paquete: $pkg")
                    attachEngineToSession(sessionId)
                }
                AudioEffect.ACTION_CLOSE_AUDIO_EFFECT_CONTROL_SESSION -> {
                    Log.i(TAG, "Sesión de audio cerrada ($sessionId)")
                    releaseSessionEngine(sessionId)
                }
            }
        }
    }

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
        startForegroundCompat()

        val filter = IntentFilter().apply {
            addAction(AudioEffect.ACTION_OPEN_AUDIO_EFFECT_CONTROL_SESSION)
            addAction(AudioEffect.ACTION_CLOSE_AUDIO_EFFECT_CONTROL_SESSION)
        }
        ContextCompat.registerReceiver(
            this,
            audioSessionReceiver,
            filter,
            ContextCompat.RECEIVER_EXPORTED
        )
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        startForegroundCompat()
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder = binder

    override fun onDestroy() {
        try {
            unregisterReceiver(audioSessionReceiver)
        } catch (_: Exception) {
        }
        sessionEngines.values.forEach { it.release() }
        sessionEngines.clear()
        super.onDestroy()
    }

    fun updateDspProfile(profile: EqCalculator.DspProfile) {
        activeProfile = profile
        sessionEngines.values.forEach { engine ->
            engine.applyProfile(profile)
        }
    }

    fun setBypass(bypass: Boolean) {
        isBypassed = bypass
        sessionEngines.values.forEach { it.setBypass(bypass) }
    }

    fun setHpfEnabled(enabled: Boolean) {
        hpfEnabled = enabled
        sessionEngines.values.forEach { it.setHpfEnabled(enabled) }
    }

    fun setLimiterEnabled(enabled: Boolean) {
        limiterEnabled = enabled
        sessionEngines.values.forEach { it.setLimiterEnabled(enabled) }
    }

    fun attachEngineToSession(sessionId: Int) {
        if (sessionEngines.containsKey(sessionId)) return
        val engine = SpeakerEqEngine(sessionId)
        if (engine.initialize()) {
            engine.setBypass(isBypassed)
            engine.setHpfEnabled(hpfEnabled)
            engine.setLimiterEnabled(limiterEnabled)
            activeProfile?.let { engine.applyProfile(it) }
            sessionEngines[sessionId] = engine
        }
    }

    fun releaseSessionEngine(sessionId: Int) {
        sessionEngines.remove(sessionId)?.release()
    }

    fun activeSessionsCount(): Int = sessionEngines.size

    private fun startForegroundCompat() {
        val notification = buildNotification()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(
                NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
    }

    private fun buildNotification(): Notification {
        val openAppIntent = Intent(this, MainActivity::class.java)
        val pendingIntent = PendingIntent.getActivity(
            this,
            0,
            openAppIntent,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )

        val statusText = if (isBypassed) "EQ en Bypass (APAGADO)" else "Protección DSP activa"
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("Open Speaker EQ")
            .setContentText(statusText)
            .setSmallIcon(android.R.drawable.ic_lock_silent_mode_off)
            .setContentIntent(pendingIntent)
            .setOngoing(true)
            .build()
    }

    private fun createNotificationChannel() {
        val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channel = NotificationChannel(
            CHANNEL_ID,
            "Motor DSP Open Speaker EQ",
            NotificationManager.IMPORTANCE_LOW
        ).apply {
            description = "Mantiene activo el procesador DynamicsProcessing para bocinas Bluetooth."
        }
        manager.createNotificationChannel(channel)
    }

    companion object {
        private const val TAG = "AudioSessionService"
        private const val CHANNEL_ID = "open_speaker_eq_dsp_channel"
        private const val NOTIFICATION_ID = 1042
    }
}
