package com.openspeakereq.ui

import android.Manifest
import android.annotation.SuppressLint
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.content.pm.PackageManager
import android.content.res.ColorStateList
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.media.audiofx.AudioEffect
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.IBinder
import android.provider.Settings
import android.text.Editable
import android.text.TextWatcher
import android.view.View
import android.widget.AdapterView
import android.widget.ArrayAdapter
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.Spinner
import android.widget.TextView
import android.widget.Toast
import android.widget.ViewFlipper
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import com.google.android.material.bottomnavigation.BottomNavigationView
import com.google.android.material.button.MaterialButton
import com.google.android.material.chip.ChipGroup
import com.google.android.material.materialswitch.MaterialSwitch
import com.google.android.material.slider.LabelFormatter
import com.google.android.material.slider.Slider
import java.util.Locale
import com.openspeakereq.R
import com.openspeakereq.bluetooth.BluetoothProfileManager
import com.openspeakereq.dsp.EqCalculator
import com.openspeakereq.dsp.SpeakerEqEngine
import com.openspeakereq.service.AudioGlobalService
import kotlin.concurrent.thread
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.round
import kotlin.math.sin
import kotlin.random.Random

/**
 * MainActivity.kt
 * Interfaz Material Design 3 de 4 pestañas para Open Speaker EQ en Android 9 a 16.
 * Controla AudioGlobalService (Sesiones Inteligentes / Modo Global), efectos DSP seguros,
 * auto-perfil Bluetooth opcional y acceso genérico a ajustes de sonido del sistema.
 */
class MainActivity : AppCompatActivity(), AudioGlobalService.ServiceListener {

    private lateinit var allSpeakers: List<EqCalculator.SpeakerProfile>
    private var filteredSpeakers: List<EqCalculator.SpeakerProfile> = emptyList()
    private lateinit var activeSpeaker: EqCalculator.SpeakerProfile

    private var selectedPreset = EqCalculator.UsePreset.FLAT_TARGET
    private val userBandOffsets = DoubleArray(10)
    private val micBandOffsets = DoubleArray(10)
    private var bassBoostPct = 0
    private var vocalClarityPct = 0
    private var safeLoudnessPct = 0
    private var stereoWidthPct = 100
    private var isBypassed = false
    private var hpfEnabled = true
    private var limiterEnabled = true
    private var globalModeEnabled = false

    private var audioService: AudioGlobalService? = null
    private var isBound = false
    private lateinit var btManager: BluetoothProfileManager
    private var currentBtSpeakerName: String? = null

    private var testAudioTrack: AudioTrack? = null
    private var testEngine: SpeakerEqEngine? = null
    @Volatile
    private var isTestingNoise = false
    @Volatile
    private var isCalibratingMic = false

    private lateinit var tabFlipper: ViewFlipper
    private lateinit var bottomNav: BottomNavigationView
    private lateinit var topStatusText: TextView
    private lateinit var abToggleButton: MaterialButton
    private lateinit var serviceStatusText: TextView
    private lateinit var btConnectedText: TextView
    private lateinit var serviceToggleButton: MaterialButton
    private lateinit var testNoiseButton: MaterialButton
    private lateinit var speakerSearchInput: EditText
    private lateinit var speakerSpinner: Spinner
    private lateinit var speakerDetailsText: TextView
    private lateinit var presetChipGroup: ChipGroup

    private lateinit var eqTelemetryText: TextView
    private lateinit var eqCurveView: EqCurveView
    private lateinit var eqBandsContainer: LinearLayout
    private lateinit var resetBandsButton: MaterialButton
    private val bandSliders = mutableListOf<Slider>()
    private val bandDbTexts = mutableListOf<TextView>()
    private var isProgrammaticBandUpdate = false

    private lateinit var safeBassSlider: Slider
    private lateinit var safeBassValueText: TextView
    private lateinit var safeBassMetaText: TextView
    private lateinit var vocalClaritySlider: Slider
    private lateinit var vocalClarityValueText: TextView
    private lateinit var vocalClarityMetaText: TextView
    private lateinit var safeLoudnessSlider: Slider
    private lateinit var safeLoudnessValueText: TextView
    private lateinit var safeLoudnessMetaText: TextView
    private lateinit var stereoWidthSlider: Slider
    private lateinit var stereoWidthValueText: TextView
    private lateinit var stereoWidthMetaText: TextView
    private lateinit var hpfSwitch: MaterialSwitch
    private lateinit var limiterSwitch: MaterialSwitch

    private lateinit var micCalibrateButton: MaterialButton
    private lateinit var clearMicButton: MaterialButton
    private lateinit var micResultText: TextView
    private lateinit var globalModeSwitch: MaterialSwitch
    private lateinit var globalModeStatusText: TextView
    private lateinit var autoBtSwitch: MaterialSwitch
    private lateinit var bindBtSpeakerButton: MaterialButton
    private lateinit var systemSoundSettingsButton: MaterialButton
    private lateinit var openGithubButton: MaterialButton
    private lateinit var openPatreonButton: MaterialButton

    private val serviceConnection = object : ServiceConnection {
        override fun onServiceConnected(name: ComponentName?, service: IBinder?) {
            val binder = service as AudioGlobalService.LocalBinder
            val svc = binder.getService()
            audioService = svc
            isBound = true
            svc.setServiceListener(this@MainActivity)
            isBypassed = svc.isBypassed()
            syncDspState()
        }

        override fun onServiceDisconnected(name: ComponentName?) {
            audioService?.setServiceListener(null)
            audioService = null
            isBound = false
            updateServiceUi()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        allSpeakers = EqCalculator.loadSpeakersFromAssets(this)
        filteredSpeakers = allSpeakers
        activeSpeaker = allSpeakers.first()

        bindViews()
        setupBluetoothManager()
        setupBandSliders()
        setupListeners()
        populateSpeakerSpinner()

        startGlobalAudioServiceWithPermission()
        syncDspState()
    }

    override fun onDestroy() {
        stopInternalPinkNoiseTest()
        isCalibratingMic = false
        btManager.stopMonitoring()
        if (isBound) {
            audioService?.setServiceListener(null)
            unbindService(serviceConnection)
            isBound = false
        }
        super.onDestroy()
    }

    override fun onServiceStateChanged(isRunning: Boolean, isBypassed: Boolean) {
        runOnUiThread {
            this.isBypassed = isBypassed
            syncDspState()
        }
    }

    private fun bindViews() {
        findViewById<ImageView>(R.id.topLogoImage)?.clipToOutline = true
        tabFlipper = findViewById(R.id.tabFlipper)
        bottomNav = findViewById(R.id.bottomNav)
        topStatusText = findViewById(R.id.topStatusText)
        abToggleButton = findViewById(R.id.abToggleButton)
        serviceStatusText = findViewById(R.id.serviceStatusText)
        btConnectedText = findViewById(R.id.btConnectedText)
        serviceToggleButton = findViewById(R.id.serviceToggleButton)
        testNoiseButton = findViewById(R.id.testNoiseButton)
        speakerSearchInput = findViewById(R.id.speakerSearchInput)
        speakerSpinner = findViewById(R.id.speakerSpinner)
        speakerSpinner.setPopupBackgroundResource(R.drawable.bg_card_oled)
        speakerDetailsText = findViewById(R.id.speakerDetailsText)
        presetChipGroup = findViewById(R.id.presetChipGroup)

        eqTelemetryText = findViewById(R.id.eqTelemetryText)
        eqCurveView = findViewById(R.id.eqCurveView)
        eqBandsContainer = findViewById(R.id.eqBandsContainer)
        resetBandsButton = findViewById(R.id.resetBandsButton)

        safeBassSlider = findViewById(R.id.safeBassSlider)
        safeBassValueText = findViewById(R.id.safeBassValueText)
        safeBassMetaText = findViewById(R.id.safeBassMetaText)
        vocalClaritySlider = findViewById(R.id.vocalClaritySlider)
        vocalClarityValueText = findViewById(R.id.vocalClarityValueText)
        vocalClarityMetaText = findViewById(R.id.vocalClarityMetaText)
        safeLoudnessSlider = findViewById(R.id.safeLoudnessSlider)
        safeLoudnessValueText = findViewById(R.id.safeLoudnessValueText)
        safeLoudnessMetaText = findViewById(R.id.safeLoudnessMetaText)
        stereoWidthSlider = findViewById(R.id.stereoWidthSlider)
        stereoWidthValueText = findViewById(R.id.stereoWidthValueText)
        stereoWidthMetaText = findViewById(R.id.stereoWidthMetaText)
        hpfSwitch = findViewById(R.id.hpfSwitch)
        limiterSwitch = findViewById(R.id.limiterSwitch)

        micCalibrateButton = findViewById(R.id.micCalibrateButton)
        clearMicButton = findViewById(R.id.clearMicButton)
        micResultText = findViewById(R.id.micResultText)
        globalModeSwitch = findViewById(R.id.globalModeSwitch)
        globalModeStatusText = findViewById(R.id.globalModeStatusText)
        autoBtSwitch = findViewById(R.id.autoBtSwitch)
        bindBtSpeakerButton = findViewById(R.id.bindBtSpeakerButton)
        systemSoundSettingsButton = findViewById(R.id.systemSoundSettingsButton)
        openGithubButton = findViewById(R.id.openGithubButton)
        openPatreonButton = findViewById(R.id.openPatreonButton)
    }

    private fun setupBluetoothManager() {
        btManager = BluetoothProfileManager(this) { deviceName, mappedSpeakerId ->
            runOnUiThread {
                currentBtSpeakerName = deviceName
                btConnectedText.text = if (deviceName != null) {
                    "Bluetooth conectado: $deviceName"
                } else {
                    "Bluetooth: sin bocina conectada"
                }
                val resolvedSpeakerId = mappedSpeakerId
                    ?: if (btManager.isAutoProfileEnabled()) btManager.matchSuggestedSpeakerId(deviceName, allSpeakers) else null
                if (resolvedSpeakerId != null) {
                    val matched = allSpeakers.firstOrNull { it.id == resolvedSpeakerId }
                    if (matched != null && matched.id != activeSpeaker.id) {
                        activeSpeaker = matched
                        populateSpeakerSpinner()
                        syncDspState()
                        Toast.makeText(
                            this,
                            "Perfil cargado para $deviceName",
                            Toast.LENGTH_SHORT
                        ).show()
                    }
                }
            }
        }
        autoBtSwitch.isChecked = btManager.isAutoProfileEnabled()
        if (btManager.isAutoProfileEnabled()) {
            btManager.startMonitoring()
        }
        btManager.notifyCurrentConnectedSpeaker()
    }

    private fun setupBandSliders() {
        eqBandsContainer.removeAllViews()
        bandSliders.clear()
        bandDbTexts.clear()

        for (i in EqCalculator.ISO_BANDS_HZ.indices) {
            val hz = EqCalculator.ISO_BANDS_HZ[i]
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = android.view.Gravity.CENTER_VERTICAL
                setPadding(0, dp(4), 0, dp(4))
            }

            val freqText = TextView(this).apply {
                text = if (hz >= 1000) "${hz / 1000} kHz" else "$hz Hz"
                width = dp(62)
                setTextColor(ContextCompat.getColor(this@MainActivity, R.color.text_secondary))
                textSize = 12f
                typeface = android.graphics.Typeface.MONOSPACE
            }

            val cyanColor = ContextCompat.getColor(this, R.color.accent_cyan)
            val borderColor = ContextCompat.getColor(this, R.color.oled_border)
            val slider = Slider(this).apply {
                valueFrom = -12.0f
                valueTo = 12.0f
                stepSize = 0.5f
                value = 0.0f
                labelBehavior = LabelFormatter.LABEL_GONE
                thumbTintList = ColorStateList.valueOf(cyanColor)
                trackActiveTintList = ColorStateList.valueOf(cyanColor)
                trackInactiveTintList = ColorStateList.valueOf(borderColor)
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                addOnChangeListener { _, value, fromUser ->
                    if (!fromUser || isProgrammaticBandUpdate) return@addOnChangeListener
                    val basePlusPreset = EqCalculator.calculateDspProfile(
                        speaker = activeSpeaker,
                        preset = selectedPreset,
                        userOffsetsDb = DoubleArray(10),
                        micOffsetsDb = micBandOffsets
                    ).finalGains[i]
                    userBandOffsets[i] = round((value.toDouble() - basePlusPreset) * 2.0) / 2.0
                    syncDspState()
                }
            }

            val dbText = TextView(this).apply {
                text = "0.0"
                width = dp(52)
                gravity = android.view.Gravity.END
                setTextColor(ContextCompat.getColor(this@MainActivity, R.color.accent_cyan))
                textSize = 12f
                typeface = android.graphics.Typeface.MONOSPACE
            }

            row.addView(freqText)
            row.addView(slider)
            row.addView(dbText)
            eqBandsContainer.addView(row)

            bandSliders.add(slider)
            bandDbTexts.add(dbText)
        }
    }

    private fun setupListeners() {
        bottomNav.setOnItemSelectedListener { item ->
            val idx = when (item.itemId) {
                R.id.nav_inicio -> 0
                R.id.nav_ecualizador -> 1
                R.id.nav_efectos -> 2
                R.id.nav_ajustes -> 3
                else -> 0
            }
            tabFlipper.displayedChild = idx
            true
        }

        abToggleButton.setOnClickListener {
            isBypassed = !isBypassed
            syncDspState()
        }

        serviceToggleButton.setOnClickListener {
            if (audioService?.isServiceRunning() == true) {
                val stopIntent = Intent(this, AudioGlobalService::class.java).apply {
                    action = AudioGlobalService.ACTION_STOP_SERVICE
                }
                startService(stopIntent)
            } else {
                startGlobalAudioServiceWithPermission()
            }
        }

        testNoiseButton.setOnClickListener {
            if (isTestingNoise) stopInternalPinkNoiseTest() else startInternalPinkNoiseTest()
        }

        speakerSearchInput.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {
                filteredSpeakers = EqCalculator.searchSpeakers(allSpeakers, s?.toString() ?: "")
                if (filteredSpeakers.isNotEmpty() && filteredSpeakers.none { it.id == activeSpeaker.id }) {
                    activeSpeaker = filteredSpeakers.first()
                }
                populateSpeakerSpinner()
                syncDspState()
            }
            override fun afterTextChanged(s: Editable?) {}
        })

        speakerSpinner.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: AdapterView<*>?, view: View?, position: Int, id: Long) {
                if (position in filteredSpeakers.indices) {
                    val chosen = filteredSpeakers[position]
                    if (chosen.id != activeSpeaker.id) {
                        activeSpeaker = chosen
                        userBandOffsets.fill(0.0)
                        syncDspState()
                    }
                }
            }
            override fun onNothingSelected(parent: AdapterView<*>?) {}
        }

        presetChipGroup.setOnCheckedStateChangeListener { _, checkedIds ->
            val id = checkedIds.firstOrNull() ?: return@setOnCheckedStateChangeListener
            selectedPreset = when (id) {
                R.id.chipMusic -> EqCalculator.UsePreset.MUSIC
                R.id.chipVoice -> EqCalculator.UsePreset.VOICE
                R.id.chipCinema -> EqCalculator.UsePreset.CINEMA
                R.id.chipBassSafe -> EqCalculator.UsePreset.BASS_SAFE
                else -> EqCalculator.UsePreset.FLAT_TARGET
            }
            syncDspState()
        }

        resetBandsButton.setOnClickListener {
            userBandOffsets.fill(0.0)
            micBandOffsets.fill(0.0)
            bassBoostPct = 0
            vocalClarityPct = 0
            safeLoudnessPct = 0
            stereoWidthPct = 100
            safeBassSlider.value = 0f
            vocalClaritySlider.value = 0f
            safeLoudnessSlider.value = 0f
            stereoWidthSlider.value = 100f
            micResultText.text = "Sin medición aplicada."
            syncDspState()
        }

        safeBassSlider.addOnChangeListener { _, value, fromUser ->
            if (!fromUser) return@addOnChangeListener
            bassBoostPct = value.toInt()
            syncDspState()
        }

        vocalClaritySlider.addOnChangeListener { _, value, fromUser ->
            if (!fromUser) return@addOnChangeListener
            vocalClarityPct = value.toInt()
            syncDspState()
        }

        safeLoudnessSlider.addOnChangeListener { _, value, fromUser ->
            if (!fromUser) return@addOnChangeListener
            safeLoudnessPct = value.toInt()
            syncDspState()
        }

        stereoWidthSlider.addOnChangeListener { _, value, fromUser ->
            if (!fromUser) return@addOnChangeListener
            stereoWidthPct = value.toInt()
            syncDspState()
        }

        hpfSwitch.setOnCheckedChangeListener { _, checked ->
            hpfEnabled = checked
            syncDspState()
        }

        limiterSwitch.setOnCheckedChangeListener { _, checked ->
            limiterEnabled = checked
            syncDspState()
        }

        micCalibrateButton.setOnClickListener {
            startRoomCalibration()
        }

        clearMicButton.setOnClickListener {
            micBandOffsets.fill(0.0)
            micResultText.text = "Ajuste de micrófono eliminado."
            syncDspState()
        }

        globalModeSwitch.setOnCheckedChangeListener { _, checked ->
            globalModeEnabled = checked
            syncDspState()
        }

        autoBtSwitch.setOnCheckedChangeListener { _, checked ->
            if (checked && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && !btManager.hasBluetoothPermission()) {
                ActivityCompat.requestPermissions(
                    this,
                    arrayOf(Manifest.permission.BLUETOOTH_CONNECT),
                    REQ_BLUETOOTH_CONNECT
                )
            } else {
                btManager.setAutoProfileEnabled(checked)
            }
        }

        bindBtSpeakerButton.setOnClickListener {
            val btName = btManager.getConnectedBluetoothSpeakerName()
            if (btName == null) {
                Toast.makeText(
                    this,
                    "Conecta primero una bocina Bluetooth para asociarla.",
                    Toast.LENGTH_SHORT
                ).show()
            } else {
                btManager.associateSpeakerWithDevice(btName, activeSpeaker.id)
                Toast.makeText(
                    this,
                    "Bocina '$btName' asociada a ${activeSpeaker.modelName}",
                    Toast.LENGTH_LONG
                ).show()
            }
        }

        systemSoundSettingsButton.setOnClickListener {
            openSystemSoundEffects()
        }

        openGithubButton.setOnClickListener {
            openUrl("https://github.com/devfoundry-io/open-speaker-eq")
        }

        openPatreonButton.setOnClickListener {
            openUrl("https://www.patreon.com/devfoundry_io")
        }
    }

    private fun populateSpeakerSpinner() {
        val names = if (filteredSpeakers.isEmpty()) {
            listOf("Sin coincidencias")
        } else {
            filteredSpeakers.map { it.modelName }
        }
        val adapter = ArrayAdapter(
            this,
            R.layout.spinner_item_oled,
            names
        )
        adapter.setDropDownViewResource(R.layout.spinner_dropdown_item_oled)
        speakerSpinner.adapter = adapter
        val idx = filteredSpeakers.indexOfFirst { it.id == activeSpeaker.id }
        if (idx >= 0) {
            speakerSpinner.setSelection(idx)
        }
    }

    private fun syncDspState() {
        val dsp = EqCalculator.calculateDspProfile(
            speaker = activeSpeaker,
            preset = selectedPreset,
            userOffsetsDb = userBandOffsets,
            micOffsetsDb = micBandOffsets,
            bassBoostPct = bassBoostPct,
            vocalClarityPct = vocalClarityPct,
            safeLoudnessPct = safeLoudnessPct
        )

        val activeColor = ContextCompat.getColor(
            this,
            if (isBypassed) R.color.state_amber else R.color.state_active
        )
        val inkColor = ContextCompat.getColor(
            this,
            if (isBypassed) R.color.state_amber_ink else R.color.state_active_ink
        )
        abToggleButton.text = if (isBypassed) "EQ: BYPASS" else "EQ: ON"
        abToggleButton.backgroundTintList = ColorStateList.valueOf(activeColor)
        abToggleButton.setTextColor(inkColor)

        audioService?.updateState(
            speakerName = activeSpeaker.modelName,
            profile = dsp,
            bypassed = isBypassed,
            hpfEnabled = hpfEnabled,
            limiterEnabled = limiterEnabled,
            stereoWidthPct = stereoWidthPct,
            globalModeEnabled = globalModeEnabled
        )

        testEngine?.let { eng ->
            eng.setBypass(isBypassed)
            eng.setHpfEnabled(hpfEnabled)
            eng.setLimiterEnabled(limiterEnabled)
            eng.setStereoWidth(stereoWidthPct)
            eng.applyProfile(dsp)
        }

        speakerDetailsText.text = buildString {
            appendLine("Confianza: ${activeSpeaker.confidenceLevel} · ${activeSpeaker.specs.powerRmsWatts.toInt()} W RMS (${activeSpeaker.specs.freqMinHz.toInt()}–${activeSpeaker.specs.freqMaxHz.toInt()} Hz)")
            activeSpeaker.claimedPmpoLabel?.let { appendLine("Caja: $it") }
            append(activeSpeaker.notes)
        }

        val fx = dsp.effects
        eqTelemetryText.text = "Pre-Ganancia: ${dsp.preGainDb} dB · HPF: ${if (hpfEnabled) "${dsp.hpfHz} Hz" else "Off"} · Limitador: ${if (limiterEnabled) "${dsp.limiter.thresholdDb} dBFS" else "Off"}"

        safeBassValueText.text = "${fx.bassBoostPct}%"
        safeBassMetaText.text = "Centrado en ${fx.safeBassHz} Hz · +${fx.safeBassGainDb} dB (protege 20–40 Hz)"
        vocalClarityValueText.text = "${fx.vocalClarityPct}%"
        vocalClarityMetaText.text = "Presencia 1–3 kHz: +${fx.vocalClarityBoostDb} dB · Limpieza 250 Hz: ${fx.vocalClarityCutDb} dB"
        safeLoudnessValueText.text = "${fx.safeLoudnessPct}%"
        safeLoudnessMetaText.text = "Compresión MBC + ganancia: +${fx.safeLoudnessGainDb} dB (máx. +6.0 dB)"

        val virtSupported = audioService?.isVirtualizerSupported() ?: (testEngine?.isVirtualizerSupported() ?: true)
        stereoWidthSlider.isEnabled = virtSupported
        stereoWidthValueText.text = if (virtSupported) "$stereoWidthPct%" else "N/D"
        stereoWidthMetaText.text = when {
            !virtSupported -> "Este dispositivo no soporta Virtualizer; control deshabilitado"
            activeSpeaker.channelMode == "mono" -> "Dispositivo MONO: mantén en 100% (neutro) para evitar cancelación de fase"
            else -> "Ajuste espacial seguro dentro de la sesión activa"
        }

        isProgrammaticBandUpdate = true
        for (i in dsp.finalGains.indices) {
            if (i < bandSliders.size) {
                bandSliders[i].value = dsp.finalGains[i].toFloat().coerceIn(-12f, 12f)
            }
            if (i < bandDbTexts.size) {
                val g = dsp.finalGains[i]
                bandDbTexts[i].text = if (abs(g) < 0.05) {
                    "0.0"
                } else {
                    String.format(Locale.US, "%+.1f", g)
                }
            }
        }
        isProgrammaticBandUpdate = false

        eqCurveView.updateCurve(dsp, hpfEnabled, isBypassed)
        updateServiceUi()
    }

    private fun updateServiceUi() {
        val svc = audioService
        if (svc == null || !svc.isServiceRunning()) {
            topStatusText.text = if (isBypassed) "Bypass · Servicio detenido" else "Servicio detenido"
            topStatusText.setTextColor(ContextCompat.getColor(this, R.color.state_amber))
            serviceStatusText.text = "Servicio en segundo plano detenido."
            serviceToggleButton.text = "Activar Servicio"
            return
        }

        val modeTxt = if (svc.isGlobalModeActive()) "Global" else "Sesión detectada"
        topStatusText.text = if (isBypassed) "Bypass · $modeTxt" else "Activo · $modeTxt"
        topStatusText.setTextColor(
            ContextCompat.getColor(
                this,
                if (isBypassed) R.color.state_amber else R.color.state_active
            )
        )
        serviceStatusText.text = svc.getStatusSummary()
        globalModeStatusText.text = svc.getStatusSummary()
        serviceToggleButton.text = "Detener Servicio"
    }

    private fun startGlobalAudioServiceWithPermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val granted = ContextCompat.checkSelfPermission(
                this,
                Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED
            if (!granted) {
                ActivityCompat.requestPermissions(
                    this,
                    arrayOf(Manifest.permission.POST_NOTIFICATIONS),
                    REQ_POST_NOTIFICATIONS
                )
                return
            }
        }
        launchAndBindGlobalService()
    }

    private fun launchAndBindGlobalService() {
        val intent = Intent(this, AudioGlobalService::class.java)
        ContextCompat.startForegroundService(this, intent)
        bindService(intent, serviceConnection, Context.BIND_AUTO_CREATE)
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        val granted = grantResults.isNotEmpty() && grantResults[0] == PackageManager.PERMISSION_GRANTED
        when (requestCode) {
            REQ_POST_NOTIFICATIONS -> {
                if (granted) {
                    launchAndBindGlobalService()
                } else {
                    Toast.makeText(
                        this,
                        "Sin permiso de notificaciones, el servicio global no puede mantenerse activo.",
                        Toast.LENGTH_LONG
                    ).show()
                }
            }
            REQ_BLUETOOTH_CONNECT -> {
                if (granted) {
                    btManager.setAutoProfileEnabled(true)
                } else {
                    autoBtSwitch.isChecked = false
                    btManager.setAutoProfileEnabled(false)
                }
            }
            REQ_RECORD_AUDIO -> {
                if (granted) startRoomCalibration()
            }
        }
    }

    private fun openSystemSoundEffects() {
        try {
            val panelIntent = Intent(AudioEffect.ACTION_DISPLAY_AUDIO_EFFECT_CONTROL_PANEL).apply {
                putExtra(AudioEffect.EXTRA_PACKAGE_NAME, packageName)
                putExtra(AudioEffect.EXTRA_CONTENT_TYPE, AudioEffect.CONTENT_TYPE_MUSIC)
            }
            startActivity(panelIntent)
        } catch (_: Exception) {
            try {
                startActivity(Intent(Settings.ACTION_SOUND_SETTINGS))
            } catch (_: Exception) {
                Toast.makeText(this, "No se pudo abrir Ajustes de sonido.", Toast.LENGTH_SHORT).show()
            }
        }
    }

    private fun openUrl(url: String) {
        try {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        } catch (_: Exception) {
        }
    }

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
        testNoiseButton.text = "Detener Ruido Rosa"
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
            testNoiseButton.text = "Probar Ruido Rosa"
        }
    }

    @SuppressLint("MissingPermission")
    private fun startRoomCalibration() {
        if (isCalibratingMic) return
        val hasMic = ContextCompat.checkSelfPermission(
            this,
            Manifest.permission.RECORD_AUDIO
        ) == PackageManager.PERMISSION_GRANTED

        if (!hasMic) {
            ActivityCompat.requestPermissions(
                this,
                arrayOf(Manifest.permission.RECORD_AUDIO),
                REQ_RECORD_AUDIO
            )
            return
        }

        isCalibratingMic = true
        micCalibrateButton.isEnabled = false
        micResultText.text = "Emitiendo Ruido Rosa y midiendo habitación (4 s)..."
        if (!isTestingNoise) {
            startInternalPinkNoiseTest()
        }

        thread(start = true, name = "RoomMicCalThread") {
            val sampleRate = 44100
            val bufSize = max(4096, AudioRecord.getMinBufferSize(sampleRate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT))
            var recorder: AudioRecord? = null
            try {
                recorder = AudioRecord(
                    MediaRecorder.AudioSource.VOICE_RECOGNITION,
                    sampleRate,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT,
                    bufSize
                )
                recorder.startRecording()

                val pcm = ShortArray(2048)
                val bandEnergies = DoubleArray(10)
                var frames = 0
                val endTime = System.currentTimeMillis() + 3600L

                while (System.currentTimeMillis() < endTime && isCalibratingMic) {
                    val read = recorder.read(pcm, 0, pcm.size)
                    if (read > 0) {
                        for (b in 2 until 10) {
                            bandEnergies[b] += goertzelPower(pcm, read, EqCalculator.ISO_BANDS_HZ[b].toDouble(), sampleRate)
                        }
                        frames++
                    }
                }

                if (frames > 0) {
                    val dbLevels = DoubleArray(10) { b ->
                        10.0 * log10(max(1e-9, bandEnergies[b] / frames))
                    }
                    val refDb = (dbLevels[4] + dbLevels[5] + dbLevels[6]) / 3.0
                    for (b in 0 until 10) {
                        micBandOffsets[b] = if (b < 2) {
                            0.0 // Ignoramos 31 y 62 Hz por atenuación natural de micrófonos móviles
                        } else {
                            val rawDiff = refDb - dbLevels[b]
                            val scaled = (rawDiff * 0.5).coerceIn(-4.5, 4.5)
                            round(scaled * 2.0) / 2.0
                        }
                    }
                }

                runOnUiThread {
                    stopInternalPinkNoiseTest()
                    isCalibratingMic = false
                    micCalibrateButton.isEnabled = true
                    micResultText.text = "Calibración aplicada (31/62 Hz ignorados): ${micBandOffsets.joinToString(", ") { "${it}dB" }}"
                    syncDspState()
                }
            } catch (ex: Exception) {
                runOnUiThread {
                    stopInternalPinkNoiseTest()
                    isCalibratingMic = false
                    micCalibrateButton.isEnabled = true
                    micResultText.text = "No se pudo completar la medición: ${ex.message}"
                }
            } finally {
                try {
                    recorder?.stop()
                    recorder?.release()
                } catch (_: Exception) {
                }
            }
        }
    }

    private fun goertzelPower(samples: ShortArray, count: Int, targetHz: Double, sampleRate: Int): Double {
        val omega = 2.0 * PI * targetHz / sampleRate
        val coeff = 2.0 * cos(omega)
        var q0: Double
        var q1 = 0.0
        var q2 = 0.0
        for (i in 0 until count) {
            val s = samples[i] / 32768.0
            q0 = coeff * q1 - q2 + s
            q2 = q1
            q1 = q0
        }
        val real = q1 - q2 * cos(omega)
        val imag = q2 * sin(omega)
        return abs(real * real + imag * imag)
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    companion object {
        private const val REQ_POST_NOTIFICATIONS = 100
        private const val REQ_BLUETOOTH_CONNECT = 101
        private const val REQ_RECORD_AUDIO = 102
    }
}
