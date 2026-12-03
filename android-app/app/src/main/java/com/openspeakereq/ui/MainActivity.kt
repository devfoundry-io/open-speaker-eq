package com.openspeakereq.ui

import android.Manifest
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.os.Build
import android.os.Bundle
import android.os.IBinder
import android.view.View
import android.widget.AdapterView
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.CheckBox
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Spinner
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import com.openspeakereq.dsp.EqCalculator
import com.openspeakereq.dsp.SpeakerEqEngine
import com.openspeakereq.service.AudioSessionService
import kotlin.concurrent.thread
import kotlin.random.Random

/**
 * MainActivity.kt
 * Pantalla funcional ligera en Views nativas (sin Compose ni librerías pesadas)
 * para seleccionar una categoría de bocina, alternar A/B y probar el motor
 * DynamicsProcessing directamente en un Redmi 15C (Android 16) o superior.
 */
class MainActivity : AppCompatActivity() {

    private lateinit var speakers: List<EqCalculator.SpeakerProfile>
    private var selectedSpeakerIndex = 0
    private var selectedPreset = EqCalculator.UsePreset.FLAT_TARGET
    private var isBypassed = false
    private var hpfEnabled = true
    private var limiterEnabled = true

    private var audioSessionService: AudioSessionService? = null
    private var isBound = false

    // Reproductor interno de prueba (Ruido Rosa por AudioTrack) para verificar DynamicsProcessing en el teléfono
    private var testAudioTrack: AudioTrack? = null
    private var testEngine: SpeakerEqEngine? = null
    @Volatile
    private var isTestingNoise = false

    private lateinit var abButton: Button
    private lateinit var testNoiseButton: Button
    private lateinit var speakerDetailsText: TextView
    private lateinit var dspSummaryText: TextView

    private val serviceConnection = object : ServiceConnection {
        override fun onServiceConnected(name: ComponentName?, service: IBinder?) {
            val binder = service as AudioSessionService.LocalBinder
            audioSessionService = binder.getService()
            isBound = true
            syncDspState()
        }

        override fun onServiceDisconnected(name: ComponentName?) {
            audioSessionService = null
            isBound = false
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        requestNotificationPermissionIfNeeded()
        speakers = EqCalculator.loadSpeakersFromAssets(this)

        // Iniciamos el servicio en segundo plano para escuchar sesiones de reproductores externos
        val serviceIntent = Intent(this, AudioSessionService::class.java)
        ContextCompat.startForegroundService(this, serviceIntent)
        bindService(serviceIntent, serviceConnection, Context.BIND_AUTO_CREATE)

        setContentView(buildUi())
        syncDspState()
    }

    override fun onDestroy() {
        stopInternalPinkNoiseTest()
        if (isBound) {
            unbindService(serviceConnection)
            isBound = false
        }
        super.onDestroy()
    }

    private fun buildUi(): View {
        val rootScroll = ScrollView(this).apply {
            setBackgroundColor(Color.parseColor("#0B0F14"))
        }

        val container = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            val pad = dp(16)
            setPadding(pad, pad, pad, pad)
        }

        val title = TextView(this).apply {
            text = "Open Speaker EQ (Android DSP)"
            textSize = 20f
            setTypeface(null, Typeface.BOLD)
            setTextColor(Color.parseColor("#EEF2F6"))
        }
        container.addView(title)

        val hyperOsNotice = TextView(this).apply {
            text = "Aviso Xiaomi / HyperOS (Redmi 15C): Desactiva 'Xiaomi Sound / Dolby' en Ajustes de sonido antes de probar para evitar conflictos con DynamicsProcessing."
            textSize = 13f
            setTextColor(Color.parseColor("#FBBF24"))
            setPadding(0, dp(8), 0, dp(12))
        }
        container.addView(hyperOsNotice)

        // Botón principal A/B
        abButton = Button(this).apply {
            text = "EQ: ACTIVADO"
            setOnClickListener {
                isBypassed = !isBypassed
                syncDspState()
            }
        }
        container.addView(abButton)

        // Selector de bocina
        val speakerLabel = TextView(this).apply {
            text = "Categoría / Perfil de bocina:"
            textSize = 14f
            setTextColor(Color.parseColor("#A2B0C2"))
            setPadding(0, dp(14), 0, dp(4))
        }
        container.addView(speakerLabel)

        val speakerSpinner = Spinner(this).apply {
            val names = speakers.map { it.modelName }
            adapter = ArrayAdapter(this@MainActivity, android.R.layout.simple_spinner_dropdown_item, names)
            onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
                override fun onItemSelected(parent: AdapterView<*>?, view: View?, position: Int, id: Long) {
                    selectedSpeakerIndex = position
                    syncDspState()
                }

                override fun onNothingSelected(parent: AdapterView<*>?) {}
            }
        }
        container.addView(speakerSpinner)

        // Selector de preset
        val presetLabel = TextView(this).apply {
            text = "Preset de uso:"
            textSize = 14f
            setTextColor(Color.parseColor("#A2B0C2"))
            setPadding(0, dp(12), 0, dp(4))
        }
        container.addView(presetLabel)

        val presets = EqCalculator.UsePreset.entries
        val presetSpinner = Spinner(this).apply {
            adapter = ArrayAdapter(this@MainActivity, android.R.layout.simple_spinner_dropdown_item, presets.map { it.label })
            onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
                override fun onItemSelected(parent: AdapterView<*>?, view: View?, position: Int, id: Long) {
                    selectedPreset = presets[position]
                    syncDspState()
                }

                override fun onNothingSelected(parent: AdapterView<*>?) {}
            }
        }
        container.addView(presetSpinner)

        // Checkboxes de HPF y Limitador
        val hpfCheck = CheckBox(this).apply {
            text = "Activar corte Pasa-Altos (HPF protector)"
            isChecked = true
            setTextColor(Color.parseColor("#EEF2F6"))
            setOnCheckedChangeListener { _, checked ->
                hpfEnabled = checked
                syncDspState()
            }
        }
        container.addView(hpfCheck)

        val limiterCheck = CheckBox(this).apply {
            text = "Activar Limitador anti-distorsión"
            isChecked = true
            setTextColor(Color.parseColor("#EEF2F6"))
            setOnCheckedChangeListener { _, checked ->
                limiterEnabled = checked
                syncDspState()
            }
        }
        container.addView(limiterCheck)

        // Botón de prueba interna de audio (Ruido Rosa directo al AudioTrack con DynamicsProcessing)
        testNoiseButton = Button(this).apply {
            text = "Probar motor con Ruido Rosa"
            setOnClickListener {
                if (isTestingNoise) {
                    stopInternalPinkNoiseTest()
                } else {
                    startInternalPinkNoiseTest()
                }
            }
        }
        container.addView(testNoiseButton)

        // Detalles de trazabilidad y DSP calculado
        speakerDetailsText = TextView(this).apply {
            textSize = 13f
            setTextColor(Color.parseColor("#A2B0C2"))
            setPadding(0, dp(14), 0, dp(8))
        }
        container.addView(speakerDetailsText)

        dspSummaryText = TextView(this).apply {
            textSize = 13f
            typeface = Typeface.MONOSPACE
            setTextColor(Color.parseColor("#EEF2F6"))
            setBackgroundColor(Color.parseColor("#121821"))
            val p = dp(12)
            setPadding(p, p, p, p)
        }
        container.addView(dspSummaryText)

        rootScroll.addView(container)
        return rootScroll
    }

    private fun syncDspState() {
        val speaker = speakers[selectedSpeakerIndex]
        val dsp = EqCalculator.calculateDspProfile(speaker, selectedPreset)

        abButton.text = if (isBypassed) "EQ: APAGADO (Bypass A/B)" else "EQ: ACTIVADO"
        abButton.setBackgroundColor(
            Color.parseColor(if (isBypassed) "#F59E0B" else "#10B981")
        )
        abButton.setTextColor(Color.parseColor("#0B0F14"))

        audioSessionService?.let { svc ->
            svc.setBypass(isBypassed)
            svc.setHpfEnabled(hpfEnabled)
            svc.setLimiterEnabled(limiterEnabled)
            svc.updateDspProfile(dsp)
        }

        testEngine?.let { eng ->
            eng.setBypass(isBypassed)
            eng.setHpfEnabled(hpfEnabled)
            eng.setLimiterEnabled(limiterEnabled)
            eng.applyProfile(dsp)
        }

        speakerDetailsText.text = buildString {
            appendLine("Confianza: ${speaker.confidenceLevel}")
            appendLine("Fuente: ${speaker.dataSource}")
            speaker.claimedPmpoLabel?.let { appendLine("Etiqueta caja: $it") }
            append("Nota: ${speaker.notes}")
        }

        val bandsFormatted = dsp.bandsHz.indices.joinToString("\n") { i ->
            val hz = dsp.bandsHz[i]
            val g = dsp.finalGains[i]
            val sign = if (g > 0) "+" else ""
            "  ${hz.toString().padStart(5)} Hz : $sign$g dB"
        }

        dspSummaryText.text = buildString {
            appendLine("Pre-Ganancia : ${dsp.preGainDb} dB")
            appendLine("Corte HPF    : ${if (hpfEnabled) "${dsp.hpfHz} Hz" else "Desactivado"}")
            appendLine("Limitador    : ${if (limiterEnabled) "${dsp.limiter.thresholdDb} dBFS (20:1)" else "Desactivado"}")
            appendLine("Sesiones ext.: ${audioSessionService?.activeSessionsCount() ?: 0}")
            appendLine("Curva 10 bandas:")
            append(bandsFormatted)
        }
    }

    /**
     * Genera Ruido Rosa en un AudioTrack propio y acopla SpeakerEqEngine directamente
     * a su audioSessionId para validar el motor sin depender de apps externas.
     */
    private fun startInternalPinkNoiseTest() {
        val sampleRate = 44100
        val minBuf = AudioTrack.getMinBufferSize(
            sampleRate,
            AudioFormat.CHANNEL_OUT_STEREO,
            AudioFormat.ENCODING_PCM_16BIT
        )

        val track = AudioTrack.Builder()
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                    .build()
            )
            .setAudioFormat(
                AudioFormat.Builder()
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .setSampleRate(sampleRate)
                    .setChannelMask(AudioFormat.CHANNEL_OUT_STEREO)
                    .build()
            )
            .setBufferSizeInBytes(minBuf * 2)
            .setTransferMode(AudioTrack.MODE_STREAM)
            .build()

        val engine = SpeakerEqEngine(track.audioSessionId)
        engine.initialize()

        testAudioTrack = track
        testEngine = engine
        isTestingNoise = true
        testNoiseButton.text = "Detener Ruido Rosa de prueba"
        syncDspState()

        track.play()

        thread(start = true, name = "PinkNoiseTestThread") {
            val buffer = ShortArray(1024)
            var b0 = 0.0; var b1 = 0.0; var b2 = 0.0
            var b3 = 0.0; var b4 = 0.0; var b5 = 0.0; var b6 = 0.0

            while (isTestingNoise) {
                var i = 0
                while (i < buffer.size) {
                    val white = Random.nextDouble(-1.0, 1.0)
                    b0 = 0.99886 * b0 + white * 0.0555179
                    b1 = 0.99332 * b1 + white * 0.0750759
                    b2 = 0.96900 * b2 + white * 0.1538520
                    b3 = 0.86650 * b3 + white * 0.3104856
                    b4 = 0.55000 * b4 + white * 0.5329522
                    b5 = -0.7616 * b5 - white * 0.0168980
                    val pink = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362) * 0.045
                    b6 = white * 0.115926
                    val sample = (pink.coerceIn(-1.0, 1.0) * Short.MAX_VALUE).toInt().toShort()
                    buffer[i] = sample
                    if (i + 1 < buffer.size) buffer[i + 1] = sample
                    i += 2
                }
                track.write(buffer, 0, buffer.size)
            }
        }
    }

    private fun stopInternalPinkNoiseTest() {
        isTestingNoise = false
        try {
            testAudioTrack?.pause()
            testAudioTrack?.flush()
            testAudioTrack?.release()
        } catch (_: Exception) {
        }
        testAudioTrack = null
        testEngine?.release()
        testEngine = null
        if (::testNoiseButton.isInitialized) {
            testNoiseButton.text = "Probar motor con Ruido Rosa"
        }
    }

    private fun requestNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val granted = ContextCompat.checkSelfPermission(
                this,
                Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED
            if (!granted) {
                ActivityCompat.requestPermissions(
                    this,
                    arrayOf(Manifest.permission.POST_NOTIFICATIONS),
                    100
                )
            }
        }
    }

    private fun dp(value: Int): Int {
        return (value * resources.displayMetrics.density).toInt()
    }
}
