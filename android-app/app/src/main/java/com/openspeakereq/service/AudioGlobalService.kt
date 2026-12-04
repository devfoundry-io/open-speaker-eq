package com.openspeakereq.service

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Binder
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import com.openspeakereq.R
import com.openspeakereq.dsp.EqCalculator
import com.openspeakereq.ui.MainActivity

/**
 * AudioGlobalService.kt
 * Servicio persistente en primer plano (FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK)
 * compatible con Android 9 a 16.
 *
 * Muestra una notificación persistente con botones rápidos:
 *  - [Pausar/Activar EQ (A/B)]
 *  - [Detener servicio]
 * e indica el perfil activo y el modo ('Sesión detectada' o 'Global').
 */
class AudioGlobalService : Service() {

    inner class LocalBinder : Binder() {
        fun getService(): AudioGlobalService = this@AudioGlobalService
    }

    interface ServiceListener {
        fun onServiceStateChanged(isRunning: Boolean, isBypassed: Boolean)
    }

    private val binder = LocalBinder()
    private lateinit var sessionManager: SessionManager
    private var listener: ServiceListener? = null

    private var activeSpeakerName: String = "Perfil base"
    private var isBypassed: Boolean = false
    private var isServiceRunning: Boolean = false
    private val largeLogoBitmap: Bitmap? by lazy {
        BitmapFactory.decodeResource(resources, R.drawable.app_logo_header)
    }

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
        sessionManager = SessionManager(this) {
            refreshNotificationIfRunning()
            listener?.onServiceStateChanged(isServiceRunning, isBypassed)
        }
        sessionManager.startListening()
        isServiceRunning = true
        startForegroundCompat()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_TOGGLE_AB -> {
                isBypassed = !isBypassed
                sessionManager.setBypass(isBypassed)
                refreshNotificationIfRunning()
                listener?.onServiceStateChanged(isServiceRunning, isBypassed)
                return START_STICKY
            }
            ACTION_STOP_SERVICE -> {
                stopServiceGracefully()
                return START_NOT_STICKY
            }
        }
        isServiceRunning = true
        startForegroundCompat()
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder = binder

    override fun onDestroy() {
        isServiceRunning = false
        sessionManager.stopListening()
        super.onDestroy()
    }

    fun setServiceListener(cb: ServiceListener?) {
        listener = cb
    }

    fun updateState(
        speakerName: String,
        profile: EqCalculator.DspProfile,
        bypassed: Boolean,
        hpfEnabled: Boolean,
        limiterEnabled: Boolean,
        stereoWidthPct: Int,
        globalModeEnabled: Boolean
    ) {
        activeSpeakerName = speakerName
        isBypassed = bypassed
        sessionManager.setBypass(bypassed)
        sessionManager.setHpfEnabled(hpfEnabled)
        sessionManager.setLimiterEnabled(limiterEnabled)
        sessionManager.setStereoWidth(stereoWidthPct)
        sessionManager.updateProfile(profile)
        if (sessionManager.isGlobalModeRequested() != globalModeEnabled) {
            sessionManager.setGlobalModeEnabled(globalModeEnabled)
        }
        refreshNotificationIfRunning()
    }

    fun setBypass(bypassed: Boolean) {
        isBypassed = bypassed
        sessionManager.setBypass(bypassed)
        refreshNotificationIfRunning()
    }

    fun isServiceRunning(): Boolean = isServiceRunning
    fun isBypassed(): Boolean = isBypassed
    fun activeSessionsCount(): Int = sessionManager.activeSessionsCount()
    fun isGlobalModeActive(): Boolean = sessionManager.isGlobalModeActive()
    fun getStatusSummary(): String = sessionManager.getDetailedStatus()
    fun isVirtualizerSupported(): Boolean = sessionManager.isVirtualizerSupported()

    private fun stopServiceGracefully() {
        isServiceRunning = false
        listener?.onServiceStateChanged(false, isBypassed)
        sessionManager.stopListening()
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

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

    private fun refreshNotificationIfRunning() {
        if (!isServiceRunning) return
        val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        manager.notify(NOTIFICATION_ID, buildNotification())
    }

    private fun buildNotification(): Notification {
        val openAppIntent = Intent(this, MainActivity::class.java)
        val contentPending = PendingIntent.getActivity(
            this,
            0,
            openAppIntent,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )

        val toggleIntent = Intent(this, AudioGlobalService::class.java).apply {
            action = ACTION_TOGGLE_AB
        }
        val togglePending = PendingIntent.getService(
            this,
            1,
            toggleIntent,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )

        val stopIntent = Intent(this, AudioGlobalService::class.java).apply {
            action = ACTION_STOP_SERVICE
        }
        val stopPending = PendingIntent.getService(
            this,
            2,
            stopIntent,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )

        val modeLabel = sessionManager.getModeBadgeText()
        val stateLabel = if (isBypassed) "EQ Pausado (Bypass)" else "EQ Activo"
        val toggleActionTitle = if (isBypassed) "Activar EQ (A/B)" else "Pausar EQ (A/B)"

        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("Open Speaker EQ · $stateLabel")
            .setContentText("$modeLabel · $activeSpeakerName")
            .setStyle(
                NotificationCompat.BigTextStyle()
                    .bigText("Modo: $modeLabel\nPerfil: $activeSpeakerName\n${sessionManager.getDetailedStatus()}")
            )
            .setSmallIcon(R.drawable.ic_stat_eq)
            .setLargeIcon(largeLogoBitmap)
            .setContentIntent(contentPending)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .addAction(0, toggleActionTitle, togglePending)
            .addAction(0, "Detener servicio", stopPending)
            .build()
    }

    private fun createNotificationChannel() {
        val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channel = NotificationChannel(
            CHANNEL_ID,
            "Motor DSP Open Speaker EQ",
            NotificationManager.IMPORTANCE_LOW
        ).apply {
            description = "Mantiene activo el procesador DSP en segundo plano para bocinas y audífonos."
        }
        manager.createNotificationChannel(channel)
    }

    companion object {
        const val ACTION_TOGGLE_AB = "com.openspeakereq.action.TOGGLE_AB"
        const val ACTION_STOP_SERVICE = "com.openspeakereq.action.STOP_SERVICE"
        private const val CHANNEL_ID = "open_speaker_eq_global_channel"
        private const val NOTIFICATION_ID = 1042
    }
}
