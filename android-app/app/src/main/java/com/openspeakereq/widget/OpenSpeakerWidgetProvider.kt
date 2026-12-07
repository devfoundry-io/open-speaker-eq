package com.openspeakereq.widget

import android.app.ForegroundServiceStartNotAllowedException
import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.os.Build
import android.util.Log
import android.widget.RemoteViews
import androidx.core.content.ContextCompat
import com.openspeakereq.R
import com.openspeakereq.dsp.EqCalculator
import com.openspeakereq.service.AudioGlobalService
import com.openspeakereq.ui.MainActivity

/**
 * OpenSpeakerWidgetProvider.kt
 * Proveedor nativo de widgets 1x1 (Compacto) y 4x1 (Barra de Control) para Android 9 a 17.
 * Todas las acciones usan FLAG_IMMUTABLE y actualizan estado persistido + AudioGlobalService.
 */
open class OpenSpeakerWidgetProvider : AppWidgetProvider() {

    override fun onUpdate(
        context: Context,
        appWidgetManager: AppWidgetManager,
        appWidgetIds: IntArray
    ) {
        for (appWidgetId in appWidgetIds) {
            updateSingleWidget(context, appWidgetManager, appWidgetId)
        }
    }

    override fun onReceive(context: Context, intent: Intent) {
        super.onReceive(context, intent)
        val action = intent.action ?: return
        val prefs = context.getSharedPreferences(WIDGET_PREFS, Context.MODE_PRIVATE)

        when (action) {
            ACTION_WIDGET_TOGGLE_AB -> {
                val nextBypassed = !prefs.getBoolean(KEY_BYPASSED, false)
                prefs.edit().putBoolean(KEY_BYPASSED, nextBypassed).apply()
                forwardServiceCommand(
                    context,
                    Intent(context, AudioGlobalService::class.java).apply {
                        this.action = AudioGlobalService.ACTION_SET_BYPASS
                        putExtra(AudioGlobalService.EXTRA_BYPASSED, nextBypassed)
                    }
                )
                requestWidgetUpdate(context)
            }

            ACTION_WIDGET_PRESET_BASE -> applyWidgetPreset(context, EqCalculator.UsePreset.FLAT_TARGET.id)
            ACTION_WIDGET_PRESET_VOICE -> applyWidgetPreset(context, EqCalculator.UsePreset.VOICE.id)
            ACTION_WIDGET_PRESET_BASS -> applyWidgetPreset(context, EqCalculator.UsePreset.BASS_SAFE.id)
        }
    }

    private fun applyWidgetPreset(context: Context, presetId: String) {
        val prefs = context.getSharedPreferences(WIDGET_PREFS, Context.MODE_PRIVATE)
        prefs.edit().putString(KEY_PRESET_ID, presetId).apply()
        forwardServiceCommand(
            context,
            Intent(context, AudioGlobalService::class.java).apply {
                action = AudioGlobalService.ACTION_APPLY_PRESET
                putExtra(AudioGlobalService.EXTRA_PRESET_ID, presetId)
            }
        )
        requestWidgetUpdate(context)
    }

    private fun forwardServiceCommand(context: Context, serviceIntent: Intent) {
        try {
            ContextCompat.startForegroundService(context, serviceIntent)
        } catch (ex: Exception) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && isFgsStartNotAllowed(ex)) {
                Log.w(TAG, "Servicio en primer plano diferido desde segundo plano: ${ex.message}")
            } else {
                Log.w(TAG, "No se pudo reenviar acción al servicio de audio: ${ex.message}")
            }
        }
    }

    @androidx.annotation.RequiresApi(Build.VERSION_CODES.S)
    private fun isFgsStartNotAllowed(ex: Throwable): Boolean {
        return ex is ForegroundServiceStartNotAllowedException
    }

    companion object {
        private const val TAG = "OpenSpeakerWidget"
        const val WIDGET_PREFS = "open_speaker_eq_runtime_state"
        const val KEY_SPEAKER_ID = "active_speaker_id"
        const val KEY_SPEAKER_NAME = "active_speaker_name"
        const val KEY_PRESET_ID = "active_preset_id"
        const val KEY_BYPASSED = "is_bypassed"

        const val ACTION_WIDGET_TOGGLE_AB = "com.openspeakereq.widget.ACTION_TOGGLE_AB"
        const val ACTION_WIDGET_PRESET_BASE = "com.openspeakereq.widget.ACTION_PRESET_BASE"
        const val ACTION_WIDGET_PRESET_VOICE = "com.openspeakereq.widget.ACTION_PRESET_VOICE"
        const val ACTION_WIDGET_PRESET_BASS = "com.openspeakereq.widget.ACTION_PRESET_BASS"

        fun saveRuntimeSnapshot(
            context: Context,
            speakerId: String,
            speakerName: String,
            presetId: String,
            bypassed: Boolean
        ) {
            context.getSharedPreferences(WIDGET_PREFS, Context.MODE_PRIVATE)
                .edit()
                .putString(KEY_SPEAKER_ID, speakerId)
                .putString(KEY_SPEAKER_NAME, speakerName)
                .putString(KEY_PRESET_ID, presetId)
                .putBoolean(KEY_BYPASSED, bypassed)
                .apply()
            requestWidgetUpdate(context)
        }

        fun requestWidgetUpdate(context: Context) {
            val manager = AppWidgetManager.getInstance(context)
            val providers = listOf(
                OpenSpeakerCompactWidgetProvider::class.java,
                OpenSpeakerBarWidgetProvider::class.java
            )
            for (providerClass in providers) {
                val ids = manager.getAppWidgetIds(ComponentName(context, providerClass))
                for (id in ids) {
                    updateSingleWidget(context, manager, id, providerClass)
                }
            }
        }

        private fun updateSingleWidget(
            context: Context,
            manager: AppWidgetManager,
            appWidgetId: Int,
            targetClass: Class<*> = OpenSpeakerWidgetProvider::class.java
        ) {
            val prefs = context.getSharedPreferences(WIDGET_PREFS, Context.MODE_PRIVATE)
            val bypassed = prefs.getBoolean(KEY_BYPASSED, false)
            val speakerName = prefs.getString(KEY_SPEAKER_NAME, "Perfil base") ?: "Perfil base"
            val presetId = prefs.getString(KEY_PRESET_ID, EqCalculator.UsePreset.FLAT_TARGET.id)
                ?: EqCalculator.UsePreset.FLAT_TARGET.id

            val info = manager.getAppWidgetInfo(appWidgetId)
            val isBar = info?.initialLayout == R.layout.widget_bar ||
                targetClass == OpenSpeakerBarWidgetProvider::class.java

            val views = if (isBar) {
                RemoteViews(context.packageName, R.layout.widget_bar).apply {
                    setTextViewText(R.id.widgetSpeakerName, speakerName)
                    setOnClickPendingIntent(
                        R.id.widgetSpeakerName,
                        createLaunchAppPendingIntent(context)
                    )

                    setTextViewText(
                        R.id.widgetAbButton,
                        context.getString(
                            if (bypassed) R.string.widget_status_bypass else R.string.widget_status_on
                        )
                    )
                    setTextColor(
                        R.id.widgetAbButton,
                        Color.parseColor(if (bypassed) "#94A3B8" else "#052E16")
                    )
                    setInt(
                        R.id.widgetAbButton,
                        "setBackgroundResource",
                        if (bypassed) R.drawable.bg_widget_btn_inactive else R.drawable.bg_widget_btn_active
                    )
                    setOnClickPendingIntent(
                        R.id.widgetAbButton,
                        createActionPendingIntent(context, OpenSpeakerBarWidgetProvider::class.java, ACTION_WIDGET_TOGGLE_AB, 10)
                    )

                    bindPresetButton(
                        context,
                        this,
                        R.id.widgetPresetFlat,
                        presetId == EqCalculator.UsePreset.FLAT_TARGET.id,
                        ACTION_WIDGET_PRESET_BASE,
                        11
                    )
                    bindPresetButton(
                        context,
                        this,
                        R.id.widgetPresetVoice,
                        presetId == EqCalculator.UsePreset.VOICE.id,
                        ACTION_WIDGET_PRESET_VOICE,
                        12
                    )
                    bindPresetButton(
                        context,
                        this,
                        R.id.widgetPresetBass,
                        presetId == EqCalculator.UsePreset.BASS_SAFE.id,
                        ACTION_WIDGET_PRESET_BASS,
                        13
                    )
                }
            } else {
                RemoteViews(context.packageName, R.layout.widget_compact).apply {
                    setTextViewText(
                        R.id.widgetCompactStatus,
                        context.getString(
                            if (bypassed) R.string.widget_status_bypass else R.string.widget_status_on
                        )
                    )
                    setTextColor(
                        R.id.widgetCompactStatus,
                        Color.parseColor(if (bypassed) "#94A3B8" else "#22C55E")
                    )
                    setOnClickPendingIntent(
                        R.id.widgetCompactRoot,
                        createActionPendingIntent(context, OpenSpeakerCompactWidgetProvider::class.java, ACTION_WIDGET_TOGGLE_AB, 20)
                    )
                }
            }

            manager.updateAppWidget(appWidgetId, views)
        }

        private fun bindPresetButton(
            context: Context,
            views: RemoteViews,
            viewId: Int,
            selected: Boolean,
            action: String,
            requestCode: Int
        ) {
            views.setInt(
                viewId,
                "setBackgroundResource",
                if (selected) R.drawable.bg_widget_btn_preset_selected else R.drawable.bg_widget_btn_inactive
            )
            views.setTextColor(
                viewId,
                Color.parseColor(if (selected) "#F1F5F9" else "#94A3B8")
            )
            views.setOnClickPendingIntent(
                viewId,
                createActionPendingIntent(context, OpenSpeakerBarWidgetProvider::class.java, action, requestCode)
            )
        }

        private fun createActionPendingIntent(
            context: Context,
            receiverClass: Class<*>,
            action: String,
            requestCode: Int
        ): PendingIntent {
            val intent = Intent(context, receiverClass).apply {
                this.action = action
            }
            return PendingIntent.getBroadcast(
                context,
                requestCode,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
        }

        private fun createLaunchAppPendingIntent(context: Context): PendingIntent {
            val intent = Intent(context, MainActivity::class.java)
            return PendingIntent.getActivity(
                context,
                1,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
        }
    }
}

class OpenSpeakerCompactWidgetProvider : OpenSpeakerWidgetProvider()

class OpenSpeakerBarWidgetProvider : OpenSpeakerWidgetProvider()
