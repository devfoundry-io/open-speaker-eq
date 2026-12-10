package com.openspeakereq.service

import android.app.ForegroundServiceStartNotAllowedException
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
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.util.Log
import androidx.core.app.NotificationCompat
import com.openspeakereq.R
import com.openspeakereq.dsp.EqCalculator
import com.openspeakereq.ui.MainActivity
import com.openspeakereq.widget.OpenSpeakerWidgetProvider

/**
 * AudioGlobalService.kt
 * Servicio persistente en primer plano (FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK)
 * endurecido para Android 9 a 17.
 *
 * Maneja de forma segura excepciones de primer plano (ForegroundServiceStartNotAllowedException
 * y SecurityException), libera sesiones de DynamicsProcessing al instante y sincroniza estado
 * con la notificación y los widgets de pantalla de inicio (1x1 y 4x1).
 */
class AudioGlobalService : Service() {

    inner class LocalBinder : Binder() {
        fun getService(): AudioGlobalService = this@AudioGlobalService
    }

    interface ServiceListener {
        fun onServiceStateChanged(isRunning: Boolean, isBypassed: Boolean)
        fun onPresetAppliedFromWidget(presetId: String) {}
        fun onSleepTimerTick(remainingSec: Int) {}
    }

    private val binder = LocalBinder()
    private val mainHandler = Handler(Looper.getMainLooper())
    private lateinit var sessionManager: SessionManager
    private var listener: ServiceListener? = null

    private var activeSpeakerName: String = "Perfil base"
    private var lastProfile: EqCalculator.DspProfile? = null
    private var isBypassed: Boolean = false
    private var isServiceRunning: Boolean = false
    private var foregroundPromoted: Boolean = false
    private var sleepEndTimeMs: Long = 0L

    private val sleepTickRunnable = object : Runnable {
        override fun run() {
            if (sleepEndTimeMs <= 0L) return
            val remMs = sleepEndTimeMs - System.currentTimeMillis()
            if (remMs <= 0L) {
                sleepEndTimeMs = 0L
                listener?.onSleepTimerTick(0)
                stopServiceGracefully()
                return
            }
            val remSec = ((remMs + 999L) / 1000L).toInt()
            listener?.onSleepTimerTick(remSec)
            mainHandler.postDelayed(this, 1000L)
        }
    }

    private val largeLogoBitmap: Bitmap? by lazy {
        BitmapFactory.decodeResource(resources, R.drawable.app_logo_header)
    }

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
        restoreSnapshotFromPrefs()
        sessionManager = SessionManager(this) {
            refreshNotificationIfRunning()
            OpenSpeakerWidgetProvider.requestWidgetUpdate(this)
            listener?.onServiceStateChanged(isServiceRunning, isBypassed)
        }
        sessionManager.startListening()
        isServiceRunning = true
        startForegroundCompat()
        OpenSpeakerWidgetProvider.requestWidgetUpdate(this)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_TOGGLE_AB -> {
                isBypassed = !isBypassed
                persistBypassState(isBypassed)
                sessionManager.setBypass(isBypassed)
                refreshNotificationIfRunning()
                OpenSpeakerWidgetProvider.requestWidgetUpdate(this)
                listener?.onServiceStateChanged(isServiceRunning, isBypassed)
                return START_STICKY
            }
            ACTION_SET_BYPASS -> {
                isBypassed = intent.getBooleanExtra(EXTRA_BYPASSED, false)
                persistBypassState(isBypassed)
                sessionManager.setBypass(isBypassed)
                refreshNotificationIfRunning()
                OpenSpeakerWidgetProvider.requestWidgetUpdate(this)
                listener?.onServiceStateChanged(isServiceRunning, isBypassed)
                return START_STICKY
            }
            ACTION_APPLY_PRESET -> {
                val presetId = intent.getStringExtra(EXTRA_PRESET_ID) ?: EqCalculator.UsePreset.FLAT_TARGET.id
                applyPresetFromWidget(presetId)
                refreshNotificationIfRunning()
                OpenSpeakerWidgetProvider.requestWidgetUpdate(this)
                listener?.onPresetAppliedFromWidget(presetId)
                return START_STICKY
            }
            ACTION_STOP_SERVICE -> {
                stopServiceGracefully()
                return START_NOT_STICKY
            }
        }
        isServiceRunning = true
        if (!foregroundPromoted) {
            startForegroundCompat()
        } else {
            refreshNotificationIfRunning()
        }
        OpenSpeakerWidgetProvider.requestWidgetUpdate(this)
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder = binder

    override fun onDestroy() {
        sleepEndTimeMs = 0L
        mainHandler.removeCallbacks(sleepTickRunnable)
        isServiceRunning = false
        foregroundPromoted = false
        sessionManager.stopListening()
        OpenSpeakerWidgetProvider.requestWidgetUpdate(this)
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
        globalModeEnabled: Boolean,
        adaptiveLoudnessOffsets: DoubleArray = DoubleArray(10),
        loudnessTrimDb: Float = 0.0f
    ) {
        activeSpeakerName = speakerName
        lastProfile = profile
        isBypassed = bypassed

        sessionManager.setBypass(bypassed)
        sessionManager.setHpfEnabled(hpfEnabled)
        sessionManager.setLimiterEnabled(limiterEnabled)
        sessionManager.setStereoWidth(stereoWidthPct)
        sessionManager.setLoudnessTrimDb(loudnessTrimDb)
        sessionManager.setAdaptiveLoudnessOffsets(adaptiveLoudnessOffsets)
        sessionManager.updateProfile(profile)
        if (sessionManager.isGlobalModeRequested() != globalModeEnabled) {
            sessionManager.setGlobalModeEnabled(globalModeEnabled)
        }
        refreshNotificationIfRunning()
        OpenSpeakerWidgetProvider.requestWidgetUpdate(this)
    }

    fun scheduleSleepTimer(minutes: Int) {
        mainHandler.removeCallbacks(sleepTickRunnable)
        if (minutes <= 0) {
            sleepEndTimeMs = 0L
            listener?.onSleepTimerTick(0)
            return
        }
        sleepEndTimeMs = System.currentTimeMillis() + minutes * 60_000L
        listener?.onSleepTimerTick(minutes * 60)
        mainHandler.postDelayed(sleepTickRunnable, 1000L)
    }

    fun cancelSleepTimer() {
        mainHandler.removeCallbacks(sleepTickRunnable)
        sleepEndTimeMs = 0L
        listener?.onSleepTimerTick(0)
    }

    fun getSleepTimerRemainingSec(): Int {
        if (sleepEndTimeMs <= 0L) return 0
        val rem = sleepEndTimeMs - System.currentTimeMillis()
        return if (rem <= 0L) 0 else ((rem + 999L) / 1000L).toInt()
    }

    fun setBypass(bypassed: Boolean) {
        isBypassed = bypassed
        persistBypassState(bypassed)
        sessionManager.setBypass(bypassed)
        refreshNotificationIfRunning()
        OpenSpeakerWidgetProvider.requestWidgetUpdate(this)
    }

    fun isServiceRunning(): Boolean = isServiceRunning
    fun isBypassed(): Boolean = isBypassed
    fun activeSessionsCount(): Int = sessionManager.activeSessionsCount()
    fun isGlobalModeActive(): Boolean = sessionManager.isGlobalModeActive()
    fun getStatusSummary(): String = sessionManager.getDetailedStatus()
    fun isVirtualizerSupported(): Boolean = sessionManager.isVirtualizerSupported()

    private fun restoreSnapshotFromPrefs() {
        val prefs = getSharedPreferences(OpenSpeakerWidgetProvider.WIDGET_PREFS, Context.MODE_PRIVATE)
        activeSpeakerName = prefs.getString(OpenSpeakerWidgetProvider.KEY_SPEAKER_NAME, "Perfil base") ?: "Perfil base"
        isBypassed = prefs.getBoolean(OpenSpeakerWidgetProvider.KEY_BYPASSED, false)
    }

    private fun persistBypassState(bypassed: Boolean) {
        getSharedPreferences(OpenSpeakerWidgetProvider.WIDGET_PREFS, Context.MODE_PRIVATE)
            .edit()
            .putBoolean(OpenSpeakerWidgetProvider.KEY_BYPASSED, bypassed)
            .apply()
    }

    private fun applyPresetFromWidget(presetId: String) {
        val prefs = getSharedPreferences(OpenSpeakerWidgetProvider.WIDGET_PREFS, Context.MODE_PRIVATE)
        val speakerId = prefs.getString(OpenSpeakerWidgetProvider.KEY_SPEAKER_ID, null)
        val builtIn = try {
            EqCalculator.loadSpeakersFromAssets(this)
        } catch (_: Exception) {
            emptyList()
        }
        val custom = try {
            com.openspeakereq.data.BackupManager.loadCustomSpeakers(this)
        } catch (_: Exception) {
            emptyList()
        }
        val speakers = (builtIn + custom).distinctBy { it.id }
        val speaker = speakers.firstOrNull { it.id == speakerId } ?: speakers.firstOrNull() ?: return
        val effectivePresetId = EqCalculator.resolvePreset(presetId).id
        val dsp = EqCalculator.calculateDspProfile(
            speaker = speaker,
            presetId = effectivePresetId,
            placementMode = EqCalculator.PlacementMode.fromId(speaker.recommendedPlacement),
            fitMode = EqCalculator.FitMode.fromId(speaker.recommendedFit)
        )
        activeSpeakerName = speaker.modelName
        lastProfile = dsp
        sessionManager.updateProfile(dsp)
    }

    private fun stopServiceGracefully() {
        isServiceRunning = false
        foregroundPromoted = false
        listener?.onServiceStateChanged(false, isBypassed)
        sessionManager.stopListening()
        try {
            stopForeground(STOP_FOREGROUND_REMOVE)
        } catch (_: Exception) {
        }
        OpenSpeakerWidgetProvider.requestWidgetUpdate(this)
        stopSelf()
    }

    private fun startForegroundCompat() {
        val notification = buildNotification()
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                startForeground(
                    NOTIFICATION_ID,
                    notification,
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK
                )
            } else {
                startForeground(NOTIFICATION_ID, notification)
            }
            foregroundPromoted = true
        } catch (ex: Exception) {
            foregroundPromoted = false
            when {
                Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && isFgsStartNotAllowed(ex) ->
                    Log.w(TAG, "Sistema no permitió iniciar primer plano desde segundo plano: ${ex.message}")
                ex is SecurityException ->
                    Log.w(TAG, "Permiso denegado al promover servicio en primer plano: ${ex.message}")
                else ->
                    Log.w(TAG, "No se pudo promover servicio a primer plano: ${ex.message}")
            }
        }
    }

    @androidx.annotation.RequiresApi(Build.VERSION_CODES.S)
    private fun isFgsStartNotAllowed(ex: Throwable): Boolean {
        return ex is ForegroundServiceStartNotAllowedException
    }

    private fun refreshNotificationIfRunning() {
        if (!isServiceRunning || !foregroundPromoted) return
        try {
            val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            manager.notify(NOTIFICATION_ID, buildNotification())
        } catch (ex: SecurityException) {
            Log.w(TAG, "Sin permiso POST_NOTIFICATIONS al actualizar notificación: ${ex.message}")
        } catch (_: Exception) {
        }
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
        private const val TAG = "AudioGlobalService"
        const val ACTION_TOGGLE_AB = "com.openspeakereq.action.TOGGLE_AB"
        const val ACTION_SET_BYPASS = "com.openspeakereq.action.SET_BYPASS"
        const val ACTION_APPLY_PRESET = "com.openspeakereq.action.APPLY_PRESET"
        const val ACTION_STOP_SERVICE = "com.openspeakereq.action.STOP_SERVICE"
        const val EXTRA_BYPASSED = "extra_bypassed"
        const val EXTRA_PRESET_ID = "extra_preset_id"
        private const val CHANNEL_ID = "open_speaker_eq_global_channel"
        private const val NOTIFICATION_ID = 1042
    }
}
