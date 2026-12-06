package com.openspeakereq.bluetooth

import android.Manifest
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.media.AudioDeviceCallback
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import androidx.core.content.ContextCompat

/**
 * BluetoothProfileManager.kt
 * Gestiona de forma opcional y segura la asociación entre el nombre de una bocina Bluetooth
 * conectada y un perfil guardado en SharedPreferences, cargándolo automáticamente al conectarse.
 *
 * Solo solicita BLUETOOTH_CONNECT en Android 12+ si el usuario activa 'Auto-perfil por Bluetooth'.
 */
class BluetoothProfileManager(
    private val context: Context,
    private val onConnectedDeviceChanged: (deviceName: String?, mappedSpeakerId: String?) -> Unit
) {

    private val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
    private val audioManager = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    private var isMonitoring = false

    private val audioDeviceCallback = object : AudioDeviceCallback() {
        override fun onAudioDevicesAdded(addedDevices: Array<out AudioDeviceInfo>?) {
            notifyCurrentConnectedSpeaker()
        }

        override fun onAudioDevicesRemoved(removedDevices: Array<out AudioDeviceInfo>?) {
            notifyCurrentConnectedSpeaker()
        }
    }

    private val btReceiver = object : BroadcastReceiver() {
        override fun onReceive(ctx: Context?, intent: Intent?) {
            if (intent == null) return
            when (intent.action) {
                BluetoothDevice.ACTION_ACL_CONNECTED,
                BluetoothDevice.ACTION_ACL_DISCONNECTED,
                BluetoothAdapter.ACTION_CONNECTION_STATE_CHANGED -> {
                    notifyCurrentConnectedSpeaker()
                }
            }
        }
    }

    fun hasBluetoothPermission(): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.BLUETOOTH_CONNECT
            ) == PackageManager.PERMISSION_GRANTED
        } else {
            true
        }
    }

    fun isAutoProfileEnabled(): Boolean {
        return prefs.getBoolean(KEY_AUTO_BT_ENABLED, false)
    }

    fun setAutoProfileEnabled(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_AUTO_BT_ENABLED, enabled).apply()
        if (enabled) {
            startMonitoring()
            notifyCurrentConnectedSpeaker()
        } else {
            stopMonitoring()
        }
    }

    fun startMonitoring() {
        if (isMonitoring) return
        audioManager.registerAudioDeviceCallback(audioDeviceCallback, Handler(Looper.getMainLooper()))
        val filter = IntentFilter().apply {
            addAction(BluetoothDevice.ACTION_ACL_CONNECTED)
            addAction(BluetoothDevice.ACTION_ACL_DISCONNECTED)
            addAction(BluetoothAdapter.ACTION_CONNECTION_STATE_CHANGED)
        }
        ContextCompat.registerReceiver(
            context,
            btReceiver,
            filter,
            ContextCompat.RECEIVER_EXPORTED
        )
        isMonitoring = true
    }

    fun stopMonitoring() {
        if (!isMonitoring) return
        try {
            audioManager.unregisterAudioDeviceCallback(audioDeviceCallback)
        } catch (_: Exception) {
        }
        try {
            context.unregisterReceiver(btReceiver)
        } catch (_: Exception) {
        }
        isMonitoring = false
    }

    fun getConnectedBluetoothSpeakerName(): String? {
        // 1. Consulta mediante AudioManager (seguro en todas las versiones)
        val outputs = audioManager.getDevices(AudioManager.GET_DEVICES_OUTPUTS)
        for (dev in outputs) {
            val isBt = dev.type == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP ||
                dev.type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO ||
                (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S &&
                    (dev.type == AudioDeviceInfo.TYPE_BLE_HEADSET ||
                        dev.type == AudioDeviceInfo.TYPE_BLE_SPEAKER))
            if (isBt) {
                val label = dev.productName?.toString()?.trim()
                if (!label.isNullOrEmpty()) return label
            }
        }

        // 2. Respaldo via BluetoothManager si hay permiso BLUETOOTH_CONNECT
        if (!hasBluetoothPermission()) return null
        return try {
            val btMgr = context.getSystemService(Context.BLUETOOTH_SERVICE) as? BluetoothManager
            val adapter = btMgr?.adapter ?: return null
            val bonded = adapter.bondedDevices ?: return null
            bonded.firstOrNull { device ->
                try {
                    val method = device.javaClass.getMethod("isConnected")
                    (method.invoke(device) as? Boolean) == true
                } catch (_: Exception) {
                    false
                }
            }?.name?.trim()
        } catch (_: SecurityException) {
            null
        } catch (_: Exception) {
            null
        }
    }

    fun associateSpeakerWithDevice(deviceName: String, speakerId: String) {
        val cleanName = deviceName.trim()
        if (cleanName.isEmpty()) return
        prefs.edit().putString("$KEY_MAP_PREFIX$cleanName", speakerId).apply()
    }

    fun getAssociatedSpeakerId(deviceName: String?): String? {
        if (deviceName.isNullOrBlank()) return null
        return prefs.getString("$KEY_MAP_PREFIX${deviceName.trim()}", null)
    }

    /**
     * Coincidencia opcional por palabras clave sugeridas (ej. "Echo Show", "HM-805", "HM805")
     * usada solo cuando el usuario activó Auto-perfil y no tiene una asociación manual guardada.
     */
    fun matchSuggestedSpeakerId(
        deviceName: String?,
        speakers: List<com.openspeakereq.dsp.EqCalculator.SpeakerProfile>
    ): String? {
        if (deviceName.isNullOrBlank()) return null
        val normalized = deviceName.trim().lowercase()
        for (spk in speakers) {
            for (kw in spk.bluetoothKeywords) {
                val cleanKw = kw.trim().lowercase()
                if (cleanKw.isNotEmpty() && normalized.contains(cleanKw)) {
                    return spk.id
                }
            }
        }
        return null
    }

    fun notifyCurrentConnectedSpeaker() {
        val name = getConnectedBluetoothSpeakerName()
        val mapped = if (isAutoProfileEnabled()) getAssociatedSpeakerId(name) else null
        onConnectedDeviceChanged(name, mapped)
    }

    companion object {
        private const val PREFS_NAME = "open_speaker_eq_bt_prefs"
        private const val KEY_AUTO_BT_ENABLED = "auto_bt_profile_enabled"
        private const val KEY_MAP_PREFIX = "bt_map_"
    }
}
