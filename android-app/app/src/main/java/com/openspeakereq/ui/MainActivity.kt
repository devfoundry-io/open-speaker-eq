package com.openspeakereq.ui

import android.Manifest
import android.annotation.SuppressLint
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.content.pm.PackageManager
import android.content.res.ColorStateList
import android.media.AudioFormat
import android.media.AudioRecord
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
import android.widget.HorizontalScrollView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.Spinner
import android.widget.TextView
import android.widget.Toast
import android.widget.ViewFlipper
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import com.google.android.material.bottomnavigation.BottomNavigationView
import com.google.android.material.button.MaterialButton
import com.google.android.material.chip.Chip
import com.google.android.material.chip.ChipGroup
import com.google.android.material.materialswitch.MaterialSwitch
import com.google.android.material.slider.LabelFormatter
import com.google.android.material.slider.Slider
import com.openspeakereq.R
import com.openspeakereq.bluetooth.BluetoothProfileManager
import com.openspeakereq.data.BackupManager
import com.openspeakereq.dsp.AdaptiveLoudnessController
import com.openspeakereq.dsp.EqCalculator
import com.openspeakereq.dsp.ToneGeneratorEngine
import com.openspeakereq.service.AudioGlobalService
import com.openspeakereq.widget.OpenSpeakerWidgetProvider
import java.util.Locale
import kotlin.concurrent.thread
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.round
import kotlin.math.sin

/**
 * MainActivity.kt
 * Interfaz Material Design 3 v2.1 de 4 pestañas para OpenSpeaker EQ en Android 9 a 17.
 * Soporta Bocinas + Audífonos (Over-Ear, On-Ear, IEM/Chi-Fi, TWS, Gaming, Open-Ear/Óseo),
 * Ajuste & Sello (Fit & Seal), Crossfeed (<700 Hz), Guardia Anti-Sibilancia (4.5–10 kHz),
 * AudioGlobalService (Dual-Stage DynamicsProcessing), Comparación A/B ≡dB y Respaldos .json.
 */
class MainActivity : AppCompatActivity(), AudioGlobalService.ServiceListener {

    private data class EqSnapshot(
        val presetId: String,
        val placement: EqCalculator.PlacementMode,
        val fit: EqCalculator.FitMode,
        val userOffsets: DoubleArray,
        val notches: List<EqCalculator.NotchFilter>
    )

    private var allSpeakers: List<EqCalculator.SpeakerProfile> = emptyList()
    private var filteredSpeakers: List<EqCalculator.SpeakerProfile> = emptyList()
    private lateinit var activeSpeaker: EqCalculator.SpeakerProfile

    private var selectedDeviceClass = "speaker"
    private var selectedHeadphoneCategory = "all"
    private var selectedPresetId = EqCalculator.UsePreset.FLAT_TARGET.id
    private var selectedPlacement = EqCalculator.PlacementMode.FREE
    private var selectedFit = EqCalculator.FitMode.SEALED
    private var crossfeedEnabled = false
    private var sibilanceGuardEnabled = false
    private var sibilanceGuardHz = 6800.0
    private var sibilanceCutDb = -3.5

    private val userBandOffsets = DoubleArray(10)
    private val micBandOffsets = DoubleArray(10)
    private val activeNotches = mutableListOf<EqCalculator.NotchFilter>()
    private val undoStack = ArrayDeque<EqSnapshot>()
    private val redoStack = ArrayDeque<EqSnapshot>()

    private var bassBoostPct = 0
    private var vocalClarityPct = 0
    private var safeLoudnessPct = 0
    private var stereoWidthPct = 100
    private var isBypassed = false
    private var loudnessMatchEnabled = true
    private var hpfEnabled = true
    private var limiterEnabled = true
    private var globalModeEnabled = false

    private var audioService: AudioGlobalService? = null
    private var isBound = false
    private lateinit var btManager: BluetoothProfileManager
    private lateinit var adaptiveLoudnessController: AdaptiveLoudnessController
    private lateinit var toneGeneratorEngine: ToneGeneratorEngine

    @Volatile
    private var isCalibratingMic = false
    private var isProgrammaticBandUpdate = false
    private var isProgrammaticPresetUpdate = false
    private var isProgrammaticPlacementUpdate = false
    private var isProgrammaticFitUpdate = false
    private var isProgrammaticClassUpdate = false
    private var isProgrammaticCategoryUpdate = false
    private var isProgrammaticSwitchUpdate = false

    private lateinit var tabFlipper: ViewFlipper
    private lateinit var bottomNav: BottomNavigationView
    private lateinit var topStatusText: TextView
    private lateinit var abToggleButton: MaterialButton
    private lateinit var serviceStatusText: TextView
    private lateinit var btConnectedText: TextView
    private lateinit var serviceToggleButton: MaterialButton
    private lateinit var testNoiseButton: MaterialButton

    private lateinit var speakerProfileHeading: TextView
    private lateinit var deviceClassChipGroup: ChipGroup
    private lateinit var headphoneCategoryScroll: HorizontalScrollView
    private lateinit var headphoneCategoryChipGroup: ChipGroup
    private lateinit var speakerSearchInput: EditText
    private lateinit var speakerSpinner: Spinner
    private lateinit var speakerDetailsText: TextView

    private lateinit var presetChipGroup: ChipGroup
    private lateinit var presetChips: List<Chip>

    private lateinit var placementCard: LinearLayout
    private lateinit var placementChipGroup: ChipGroup
    private lateinit var placementMetaText: TextView

    private lateinit var headphoneFitCard: LinearLayout
    private lateinit var fitChipGroup: ChipGroup
    private lateinit var fitMetaText: TextView
    private lateinit var crossfeedSwitch: MaterialSwitch
    private lateinit var sibilanceGuardSwitch: MaterialSwitch
    private lateinit var headphoneSafetyMetaText: TextView

    private lateinit var eqTelemetryText: TextView
    private lateinit var eqCurveView: EqCurveView
    private lateinit var eqBandsContainer: LinearLayout
    private lateinit var resetBandsButton: MaterialButton
    private val bandSliders = mutableListOf<Slider>()
    private val bandDbTexts = mutableListOf<TextView>()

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
    private lateinit var adaptiveLoudnessSwitch: MaterialSwitch
    private lateinit var adaptiveLoudnessMetaText: TextView
    private lateinit var sibilanceSlidersLayout: LinearLayout
    private lateinit var sibilanceHzSlider: Slider
    private lateinit var sibilanceHzValueText: TextView
    private lateinit var sibilanceCutSlider: Slider
    private lateinit var sibilanceCutValueText: TextView
    private lateinit var hpfSwitch: MaterialSwitch
    private lateinit var limiterSwitch: MaterialSwitch

    private lateinit var micCalibrateButton: MaterialButton
    private lateinit var clearMicButton: MaterialButton
    private lateinit var micResultText: TextView
    private lateinit var toneModeGroup: RadioGroup
    private lateinit var toneModePink: RadioButton
    private lateinit var toneModeSweep: RadioButton
    private lateinit var toneLiveFreqText: TextView
    private lateinit var tonePlayStopButton: MaterialButton

    private lateinit var globalModeSwitch: MaterialSwitch
    private lateinit var globalModeStatusText: TextView
    private lateinit var autoBtSwitch: MaterialSwitch
    private lateinit var bindBtSpeakerButton: MaterialButton
    private lateinit var systemSoundSettingsButton: MaterialButton
    private lateinit var exportBackupButton: MaterialButton
    private lateinit var importBackupButton: MaterialButton
    private lateinit var backupStatusText: TextView
    private lateinit var openGithubButton: MaterialButton
    private lateinit var openPatreonButton: MaterialButton

    private lateinit var loudnessMatchButton: MaterialButton
    private lateinit var undoEqButton: MaterialButton
    private lateinit var redoEqButton: MaterialButton
    private lateinit var notchHintsGroup: ChipGroup
    private lateinit var notchFreqInput: EditText
    private lateinit var addNotchButton: MaterialButton
    private lateinit var activeNotchesContainer: LinearLayout
    private lateinit var sleep15Button: MaterialButton
    private lateinit var sleep30Button: MaterialButton
    private lateinit var sleep60Button: MaterialButton
    private lateinit var sleepCancelButton: MaterialButton
    private lateinit var sleepStatusText: TextView

    private val exportBackupLauncher = registerForActivityResult(
        ActivityResultContracts.CreateDocument("application/json")
    ) { uri ->
        if (uri == null) return@registerForActivityResult
        val state = BackupManager.DspBackupState(
            activeSpeakerId = activeSpeaker.id,
            presetId = selectedPresetId,
            userBandOffsets = userBandOffsets.copyOf(),
            micBandOffsets = micBandOffsets.copyOf(),
            bassBoostPct = bassBoostPct,
            vocalClarityPct = vocalClarityPct,
            safeLoudnessPct = safeLoudnessPct,
            stereoWidthPct = stereoWidthPct,
            hpfEnabled = hpfEnabled,
            limiterEnabled = limiterEnabled,
            adaptiveLoudnessEnabled = adaptiveLoudnessController.isEnabled(),
            globalModeEnabled = globalModeEnabled,
            placementMode = selectedPlacement.id,
            notchFilters = activeNotches.toList(),
            loudnessMatchEnabled = loudnessMatchEnabled,
            deviceClass = selectedDeviceClass,
            fitMode = selectedFit.id,
            crossfeedEnabled = crossfeedEnabled,
            sibilanceGuardEnabled = sibilanceGuardEnabled,
            sibilanceGuardHz = sibilanceGuardHz,
            sibilanceCutDb = sibilanceCutDb
        )
        val result = BackupManager.exportBackupToUri(this, uri, state)
        result.onSuccess { msg ->
            backupStatusText.text = msg
            Toast.makeText(this, "Respaldo .json exportado.", Toast.LENGTH_SHORT).show()
        }.onFailure { err ->
            backupStatusText.text = "Error al exportar: ${err.message}"
        }
    }

    private val importBackupLauncher = registerForActivityResult(
        ActivityResultContracts.OpenDocument()
    ) { uri ->
        if (uri == null) return@registerForActivityResult
        val result = BackupManager.importBackupFromUri(this, uri)
        result.onSuccess { imported ->
            reloadSpeakerCatalog()
            imported.importedDspState?.let { applyImportedDspState(it) }
            val summary = "Importado: ${imported.customSpeakersAdded} perfil(es), ${imported.bluetoothBindingsAdded} enlace(s) BT."
            backupStatusText.text = summary
            Toast.makeText(this, summary, Toast.LENGTH_LONG).show()
            syncDspState()
        }.onFailure { err ->
            backupStatusText.text = "Error al importar: ${err.message}"
        }
    }

    private val serviceConnection = object : ServiceConnection {
        override fun onServiceConnected(name: ComponentName?, service: IBinder?) {
            val binder = service as AudioGlobalService.LocalBinder
            val svc = binder.getService()
            audioService = svc
            isBound = true
            svc.setServiceListener(this@MainActivity)
            isBypassed = svc.isBypassed()
            updateSleepStatusUi(svc.getSleepTimerRemainingSec())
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

        reloadSpeakerCatalog()
        activeSpeaker = filteredSpeakers.firstOrNull() ?: allSpeakers.first()
        selectedDeviceClass = EqCalculator.inferDeviceClass(activeSpeaker)
        selectedPlacement = EqCalculator.PlacementMode.fromId(activeSpeaker.recommendedPlacement)
        selectedFit = EqCalculator.FitMode.fromId(activeSpeaker.recommendedFit)
        crossfeedEnabled = activeSpeaker.crossfeedDefault
        sibilanceGuardEnabled = activeSpeaker.sibilanceGuardDefault
        sibilanceGuardHz = activeSpeaker.sibilanceGuardHz
        sibilanceCutDb = if (sibilanceGuardEnabled) -3.5 else 0.0

        bindViews()
        setupEnginesAndControllers()
        setupBluetoothManager()
        setupBandSliders()
        setupListeners()
        syncDeviceClassUi()
        populateSpeakerSpinner()
        selectPlacementChip(selectedPlacement)
        selectFitChip(selectedFit)
        renderNotchUi()
        restoreStateFromWidgetPrefs()

        startGlobalAudioServiceWithPermission()
        syncDspState()
    }

    override fun onResume() {
        super.onResume()
        restoreStateFromWidgetPrefs()
        adaptiveLoudnessMetaText.text = adaptiveLoudnessController.getStatusSummary()
        audioService?.let { updateSleepStatusUi(it.getSleepTimerRemainingSec()) }
        syncDspState()
    }

    override fun onStop() {
        super.onStop()
        if (!isCalibratingMic && toneGeneratorEngine.isRunning()) {
            toneGeneratorEngine.stop()
        }
    }

    override fun onDestroy() {
        isCalibratingMic = false
        toneGeneratorEngine.stop()
        adaptiveLoudnessController.stopMonitoring()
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

    override fun onPresetAppliedFromWidget(presetId: String) {
        runOnUiThread {
            selectedPresetId = EqCalculator.resolvePreset(presetId).id
            selectPresetChipById(selectedPresetId)
            syncDspState()
        }
    }

    override fun onSleepTimerTick(remainingSec: Int) {
        runOnUiThread {
            updateSleepStatusUi(remainingSec)
        }
    }

    private fun reloadSpeakerCatalog() {
        val builtIn = EqCalculator.loadSpeakersFromAssets(this)
        val custom = BackupManager.loadCustomSpeakers(this)
        val merged = linkedMapOf<String, EqCalculator.SpeakerProfile>()
        builtIn.forEach { merged[it.id] = it }
        custom.forEach { merged[it.id] = it }
        allSpeakers = merged.values.toList()
        applyCatalogFilter()
        if (::activeSpeaker.isInitialized) {
            activeSpeaker = allSpeakers.firstOrNull { it.id == activeSpeaker.id } ?: (filteredSpeakers.firstOrNull() ?: allSpeakers.first())
        }
    }

    private fun applyCatalogFilter() {
        val query = if (::speakerSearchInput.isInitialized) speakerSearchInput.text.toString() else ""
        val cat = if (selectedDeviceClass == "headphone") selectedHeadphoneCategory else null
        filteredSpeakers = EqCalculator.searchSpeakers(
            speakers = allSpeakers,
            query = query,
            deviceClass = selectedDeviceClass,
            category = cat
        )
    }

    private fun applySelectedProfileDefaults(chosen: EqCalculator.SpeakerProfile) {
        activeSpeaker = chosen
        selectedDeviceClass = EqCalculator.inferDeviceClass(chosen)
        userBandOffsets.fill(0.0)
        activeNotches.clear()
        selectedPlacement = EqCalculator.PlacementMode.fromId(chosen.recommendedPlacement)
        selectedFit = EqCalculator.FitMode.fromId(chosen.recommendedFit)
        crossfeedEnabled = chosen.crossfeedDefault
        sibilanceGuardEnabled = chosen.sibilanceGuardDefault
        sibilanceGuardHz = chosen.sibilanceGuardHz
        sibilanceCutDb = if (sibilanceGuardEnabled) -3.5 else 0.0

        val isHpPreset = EqCalculator.HeadphonePreset.entries.any { it.id == selectedPresetId }
        val isSpkPreset = EqCalculator.UsePreset.entries.any { it.id == selectedPresetId }
        if (selectedDeviceClass == "headphone" && !isHpPreset) {
            selectedPresetId = EqCalculator.HeadphonePreset.HARMAN_SMOOTH.id
        } else if (selectedDeviceClass != "headphone" && !isSpkPreset) {
            selectedPresetId = EqCalculator.UsePreset.FLAT_TARGET.id
        }

        adaptiveLoudnessController.updateSpeakerFMin(chosen.specs.freqMinHz)
        syncDeviceClassUi()
        selectPlacementChip(selectedPlacement)
        selectFitChip(selectedFit)
        renderNotchUi()
    }

    private fun setupEnginesAndControllers() {
        adaptiveLoudnessController = AdaptiveLoudnessController(this) { _, _ ->
            runOnUiThread {
                if (::adaptiveLoudnessMetaText.isInitialized) {
                    adaptiveLoudnessMetaText.text = adaptiveLoudnessController.getStatusSummary()
                }
                syncDspState()
            }
        }
        adaptiveLoudnessController.updateSpeakerFMin(activeSpeaker.specs.freqMinHz)

        toneGeneratorEngine = ToneGeneratorEngine { mode, currentHz, running ->
            updateToneGeneratorUi(mode, currentHz, running)
        }
    }

    private fun bindViews() {
        findViewById<ImageView>(R.id.topLogoImage)?.clipToOutline = true
        tabFlipper = findViewById(R.id.tabFlipper)
        bottomNav = findViewById(R.id.bottomNav)
        topStatusText = findViewById(R.id.topStatusText)
        loudnessMatchButton = findViewById(R.id.loudnessMatchButton)
        abToggleButton = findViewById(R.id.abToggleButton)
        serviceStatusText = findViewById(R.id.serviceStatusText)
        btConnectedText = findViewById(R.id.btConnectedText)
        serviceToggleButton = findViewById(R.id.serviceToggleButton)
        testNoiseButton = findViewById(R.id.testNoiseButton)

        speakerProfileHeading = findViewById(R.id.speakerProfileHeading)
        deviceClassChipGroup = findViewById(R.id.deviceClassChipGroup)
        headphoneCategoryScroll = findViewById(R.id.headphoneCategoryScroll)
        headphoneCategoryChipGroup = findViewById(R.id.headphoneCategoryChipGroup)
        speakerSearchInput = findViewById(R.id.speakerSearchInput)
        speakerSpinner = findViewById(R.id.speakerSpinner)
        speakerSpinner.setPopupBackgroundResource(R.drawable.bg_card_oled)
        speakerDetailsText = findViewById(R.id.speakerDetailsText)

        presetChipGroup = findViewById(R.id.presetChipGroup)
        presetChips = listOf(
            findViewById(R.id.chipFlat),
            findViewById(R.id.chipMusic),
            findViewById(R.id.chipVoice),
            findViewById(R.id.chipCinema),
            findViewById(R.id.chipBassSafe),
            findViewById(R.id.chipNightDialogue)
        )

        placementCard = findViewById(R.id.placementCard)
        placementChipGroup = findViewById(R.id.placementChipGroup)
        placementMetaText = findViewById(R.id.placementMetaText)

        headphoneFitCard = findViewById(R.id.headphoneFitCard)
        fitChipGroup = findViewById(R.id.fitChipGroup)
        fitMetaText = findViewById(R.id.fitMetaText)
        crossfeedSwitch = findViewById(R.id.crossfeedSwitch)
        sibilanceGuardSwitch = findViewById(R.id.sibilanceGuardSwitch)
        headphoneSafetyMetaText = findViewById(R.id.headphoneSafetyMetaText)

        eqTelemetryText = findViewById(R.id.eqTelemetryText)
        eqCurveView = findViewById(R.id.eqCurveView)
        eqBandsContainer = findViewById(R.id.eqBandsContainer)
        undoEqButton = findViewById(R.id.undoEqButton)
        redoEqButton = findViewById(R.id.redoEqButton)
        resetBandsButton = findViewById(R.id.resetBandsButton)
        notchHintsGroup = findViewById(R.id.notchHintsGroup)
        notchFreqInput = findViewById(R.id.notchFreqInput)
        addNotchButton = findViewById(R.id.addNotchButton)
        activeNotchesContainer = findViewById(R.id.activeNotchesContainer)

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
        adaptiveLoudnessSwitch = findViewById(R.id.adaptiveLoudnessSwitch)
        adaptiveLoudnessMetaText = findViewById(R.id.adaptiveLoudnessMetaText)
        sibilanceSlidersLayout = findViewById(R.id.sibilanceSlidersLayout)
        sibilanceHzSlider = findViewById(R.id.sibilanceHzSlider)
        sibilanceHzValueText = findViewById(R.id.sibilanceHzValueText)
        sibilanceCutSlider = findViewById(R.id.sibilanceCutSlider)
        sibilanceCutValueText = findViewById(R.id.sibilanceCutValueText)
        hpfSwitch = findViewById(R.id.hpfSwitch)
        limiterSwitch = findViewById(R.id.limiterSwitch)

        micCalibrateButton = findViewById(R.id.micCalibrateButton)
        clearMicButton = findViewById(R.id.clearMicButton)
        micResultText = findViewById(R.id.micResultText)
        toneModeGroup = findViewById(R.id.toneModeGroup)
        toneModePink = findViewById(R.id.toneModePink)
        toneModeSweep = findViewById(R.id.toneModeSweep)
        toneLiveFreqText = findViewById(R.id.toneLiveFreqText)
        tonePlayStopButton = findViewById(R.id.tonePlayStopButton)

        globalModeSwitch = findViewById(R.id.globalModeSwitch)
        globalModeStatusText = findViewById(R.id.globalModeStatusText)
        autoBtSwitch = findViewById(R.id.autoBtSwitch)
        bindBtSpeakerButton = findViewById(R.id.bindBtSpeakerButton)
        systemSoundSettingsButton = findViewById(R.id.systemSoundSettingsButton)
        sleep15Button = findViewById(R.id.sleep15Button)
        sleep30Button = findViewById(R.id.sleep30Button)
        sleep60Button = findViewById(R.id.sleep60Button)
        sleepCancelButton = findViewById(R.id.sleepCancelButton)
        sleepStatusText = findViewById(R.id.sleepStatusText)
        exportBackupButton = findViewById(R.id.exportBackupButton)
        importBackupButton = findViewById(R.id.importBackupButton)
        backupStatusText = findViewById(R.id.backupStatusText)
        openGithubButton = findViewById(R.id.openGithubButton)
        openPatreonButton = findViewById(R.id.openPatreonButton)
    }

    private fun setupBluetoothManager() {
        btManager = BluetoothProfileManager(this) { deviceName, mappedSpeakerId ->
            runOnUiThread {
                currentBtSpeakerText(deviceName)
                val resolvedSpeakerId = mappedSpeakerId
                    ?: if (btManager.isAutoProfileEnabled()) btManager.matchSuggestedSpeakerId(deviceName, allSpeakers) else null
                if (resolvedSpeakerId != null) {
                    val matched = allSpeakers.firstOrNull { it.id == resolvedSpeakerId }
                    if (matched != null && matched.id != activeSpeaker.id) {
                        applySelectedProfileDefaults(matched)
                        applyCatalogFilter()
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

    private fun currentBtSpeakerText(deviceName: String?) {
        btConnectedText.text = if (deviceName != null) {
            "Bluetooth conectado: $deviceName"
        } else {
            "Bluetooth: sin dispositivo externo conectado"
        }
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
                addOnSliderTouchListener(object : Slider.OnSliderTouchListener {
                    override fun onStartTrackingTouch(slider: Slider) {
                        pushUndoSnapshot()
                    }
                    override fun onStopTrackingTouch(slider: Slider) {}
                })
                addOnChangeListener { _, value, fromUser ->
                    if (!fromUser || isProgrammaticBandUpdate) return@addOnChangeListener
                    val basePlusPreset = EqCalculator.calculateDspProfile(
                        speaker = activeSpeaker,
                        presetId = selectedPresetId,
                        userOffsetsDb = DoubleArray(10),
                        micOffsetsDb = micBandOffsets,
                        placementMode = selectedPlacement,
                        notchFilters = activeNotches,
                        fitMode = selectedFit,
                        crossfeedEnabled = crossfeedEnabled,
                        sibilanceGuardEnabled = sibilanceGuardEnabled,
                        sibilanceGuardHz = sibilanceGuardHz,
                        sibilanceCutDb = sibilanceCutDb
                    ).finalGains[i]
                    userBandOffsets[i] = round((value.toDouble() - basePlusPreset) * 2.0) / 2.0
                    syncDspState()
                }
            }

            freqText.setOnClickListener {
                pushUndoSnapshot()
                userBandOffsets[i] = 0.0
                syncDspState()
                Toast.makeText(this, "${freqText.text} restablecida a 0.0 dB", Toast.LENGTH_SHORT).show()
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

        loudnessMatchButton.setOnClickListener {
            loudnessMatchEnabled = !loudnessMatchEnabled
            syncDspState()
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
            if (toneGeneratorEngine.isRunning() && toneGeneratorEngine.getCurrentMode() == ToneGeneratorEngine.ToneMode.PINK_NOISE) {
                toneGeneratorEngine.stop()
            } else {
                toneModePink.isChecked = true
                startDiagnosticTone(ToneGeneratorEngine.ToneMode.PINK_NOISE)
            }
        }

        tonePlayStopButton.setOnClickListener {
            if (toneGeneratorEngine.isRunning()) {
                toneGeneratorEngine.stop()
            } else {
                val mode = if (toneModeSweep.isChecked) {
                    ToneGeneratorEngine.ToneMode.LOG_SWEEP
                } else {
                    ToneGeneratorEngine.ToneMode.PINK_NOISE
                }
                startDiagnosticTone(mode)
            }
        }

        deviceClassChipGroup.setOnCheckedStateChangeListener { _, checkedIds ->
            if (isProgrammaticClassUpdate) return@setOnCheckedStateChangeListener
            val id = checkedIds.firstOrNull() ?: return@setOnCheckedStateChangeListener
            selectedDeviceClass = if (id == R.id.chipClassHeadphone) "headphone" else "speaker"
            if (selectedDeviceClass == "headphone") {
                selectedHeadphoneCategory = "all"
                selectCategoryChip("all")
            }
            applyCatalogFilter()
            val candidate = filteredSpeakers.firstOrNull()
            if (candidate != null) {
                applySelectedProfileDefaults(candidate)
            } else {
                syncDeviceClassUi()
            }
            populateSpeakerSpinner()
            syncDspState()
        }

        headphoneCategoryChipGroup.setOnCheckedStateChangeListener { _, checkedIds ->
            if (isProgrammaticCategoryUpdate) return@setOnCheckedStateChangeListener
            val id = checkedIds.firstOrNull() ?: return@setOnCheckedStateChangeListener
            selectedHeadphoneCategory = when (id) {
                R.id.chipHpCatOverEar -> "over_ear_closed"
                R.id.chipHpCatOnEar -> "on_ear_portable"
                R.id.chipHpCatIem -> "iem_wired"
                R.id.chipHpCatTws -> "tws_in_ear"
                R.id.chipHpCatGaming -> "gaming_headset"
                R.id.chipHpCatOpenEar -> "open_ear_bone"
                else -> "all"
            }
            applyCatalogFilter()
            if (filteredSpeakers.isNotEmpty() && filteredSpeakers.none { it.id == activeSpeaker.id }) {
                applySelectedProfileDefaults(filteredSpeakers.first())
            }
            populateSpeakerSpinner()
            syncDspState()
        }

        speakerSearchInput.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {
                applyCatalogFilter()
                if (filteredSpeakers.isNotEmpty() && filteredSpeakers.none { it.id == activeSpeaker.id }) {
                    applySelectedProfileDefaults(filteredSpeakers.first())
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
                        applySelectedProfileDefaults(chosen)
                        syncDspState()
                    }
                }
            }
            override fun onNothingSelected(parent: AdapterView<*>?) {}
        }

        presetChipGroup.setOnCheckedStateChangeListener { _, checkedIds ->
            if (isProgrammaticPresetUpdate) return@setOnCheckedStateChangeListener
            val id = checkedIds.firstOrNull() ?: return@setOnCheckedStateChangeListener
            val idx = presetChips.indexOfFirst { it.id == id }
            if (idx !in 0..5) return@setOnCheckedStateChangeListener
            pushUndoSnapshot()
            selectedPresetId = if (selectedDeviceClass == "headphone") {
                EqCalculator.HeadphonePreset.entries[idx].id
            } else {
                EqCalculator.UsePreset.entries[idx].id
            }
            if (selectedPresetId == EqCalculator.HeadphonePreset.ANTI_FATIGUE.id && selectedDeviceClass == "headphone") {
                sibilanceGuardEnabled = true
                if (sibilanceCutDb > -2.0) sibilanceCutDb = -3.5
            }
            syncDspState()
        }

        placementChipGroup.setOnCheckedStateChangeListener { _, checkedIds ->
            if (isProgrammaticPlacementUpdate) return@setOnCheckedStateChangeListener
            val id = checkedIds.firstOrNull() ?: return@setOnCheckedStateChangeListener
            pushUndoSnapshot()
            selectedPlacement = when (id) {
                R.id.chipPlaceWall -> EqCalculator.PlacementMode.WALL
                R.id.chipPlaceCorner -> EqCalculator.PlacementMode.CORNER
                R.id.chipPlaceOutdoor -> EqCalculator.PlacementMode.OUTDOOR
                else -> EqCalculator.PlacementMode.FREE
            }
            syncDspState()
        }

        fitChipGroup.setOnCheckedStateChangeListener { _, checkedIds ->
            if (isProgrammaticFitUpdate) return@setOnCheckedStateChangeListener
            val id = checkedIds.firstOrNull() ?: return@setOnCheckedStateChangeListener
            pushUndoSnapshot()
            selectedFit = when (id) {
                R.id.chipFitLoose -> EqCalculator.FitMode.LOOSE
                R.id.chipFitFabric -> EqCalculator.FitMode.FABRIC_OPEN
                R.id.chipFitCommute -> EqCalculator.FitMode.COMMUTE
                else -> EqCalculator.FitMode.SEALED
            }
            syncDspState()
        }

        crossfeedSwitch.setOnCheckedChangeListener { _, checked ->
            if (isProgrammaticSwitchUpdate) return@setOnCheckedChangeListener
            crossfeedEnabled = checked
            syncDspState()
        }

        sibilanceGuardSwitch.setOnCheckedChangeListener { _, checked ->
            if (isProgrammaticSwitchUpdate) return@setOnCheckedChangeListener
            sibilanceGuardEnabled = checked
            if (checked && sibilanceCutDb >= -0.05) {
                sibilanceCutDb = -3.5
            }
            syncDspState()
        }

        sibilanceHzSlider.addOnChangeListener { _, value, fromUser ->
            if (!fromUser) return@addOnChangeListener
            sibilanceGuardHz = value.toDouble()
            syncDspState()
        }

        sibilanceCutSlider.addOnChangeListener { _, value, fromUser ->
            if (!fromUser) return@addOnChangeListener
            sibilanceCutDb = value.toDouble()
            if (sibilanceCutDb < -0.05 && !sibilanceGuardEnabled) {
                sibilanceGuardEnabled = true
            }
            syncDspState()
        }

        undoEqButton.setOnClickListener { performUndo() }
        redoEqButton.setOnClickListener { performRedo() }

        addNotchButton.setOnClickListener {
            val rawHz = notchFreqInput.text?.toString()?.trim()?.toDoubleOrNull()
            if (rawHz == null || rawHz < 30.0 || rawHz > 16000.0) {
                Toast.makeText(this, "Ingresa una frecuencia válida (30–16000 Hz).", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            addNotchFrequency(rawHz)
            notchFreqInput.setText("")
        }

        resetBandsButton.setOnClickListener {
            pushUndoSnapshot()
            userBandOffsets.fill(0.0)
            micBandOffsets.fill(0.0)
            activeNotches.clear()
            selectedPlacement = EqCalculator.PlacementMode.fromId(activeSpeaker.recommendedPlacement)
            selectedFit = EqCalculator.FitMode.fromId(activeSpeaker.recommendedFit)
            crossfeedEnabled = activeSpeaker.crossfeedDefault
            sibilanceGuardEnabled = activeSpeaker.sibilanceGuardDefault
            sibilanceGuardHz = activeSpeaker.sibilanceGuardHz
            sibilanceCutDb = if (sibilanceGuardEnabled) -3.5 else 0.0
            selectPlacementChip(selectedPlacement)
            selectFitChip(selectedFit)
            renderNotchUi()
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

        adaptiveLoudnessSwitch.setOnCheckedChangeListener { _, checked ->
            if (isProgrammaticSwitchUpdate) return@setOnCheckedChangeListener
            adaptiveLoudnessController.setEnabled(checked)
            adaptiveLoudnessMetaText.text = adaptiveLoudnessController.getStatusSummary()
            syncDspState()
        }

        hpfSwitch.setOnCheckedChangeListener { _, checked ->
            if (isProgrammaticSwitchUpdate) return@setOnCheckedChangeListener
            hpfEnabled = checked
            syncDspState()
        }

        limiterSwitch.setOnCheckedChangeListener { _, checked ->
            if (isProgrammaticSwitchUpdate) return@setOnCheckedChangeListener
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
            if (isProgrammaticSwitchUpdate) return@setOnCheckedChangeListener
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
                    "Conecta primero una bocina o audífonos Bluetooth para asociarlos.",
                    Toast.LENGTH_SHORT
                ).show()
            } else {
                btManager.associateSpeakerWithDevice(btName, activeSpeaker.id)
                Toast.makeText(
                    this,
                    "Dispositivo '$btName' asociado a ${activeSpeaker.modelName}",
                    Toast.LENGTH_LONG
                ).show()
            }
        }

        systemSoundSettingsButton.setOnClickListener {
            openSystemSoundEffects()
        }

        sleep15Button.setOnClickListener { scheduleSleepMinutes(15) }
        sleep30Button.setOnClickListener { scheduleSleepMinutes(30) }
        sleep60Button.setOnClickListener { scheduleSleepMinutes(60) }
        sleepCancelButton.setOnClickListener { scheduleSleepMinutes(0) }

        exportBackupButton.setOnClickListener {
            exportBackupLauncher.launch("openspeaker-eq-backup.json")
        }

        importBackupButton.setOnClickListener {
            importBackupLauncher.launch(arrayOf("application/json", "text/plain"))
        }

        openGithubButton.setOnClickListener {
            openUrl("https://github.com/devfoundry-io/open-speaker-eq")
        }

        openPatreonButton.setOnClickListener {
            openUrl("https://www.patreon.com/devfoundry_io")
        }
    }

    private fun startDiagnosticTone(mode: ToneGeneratorEngine.ToneMode) {
        val dsp = computeCurrentDspProfile()
        val adaptiveOffsets = adaptiveLoudnessController.getCurrentOffsets()
        val trimDb = computeCurrentLoudnessTrimDb(dsp)
        toneGeneratorEngine.start(
            mode = mode,
            profile = dsp,
            bypassed = isBypassed,
            hpfEnabled = hpfEnabled,
            limiterEnabled = limiterEnabled,
            stereoWidthPct = stereoWidthPct,
            adaptiveOffsetsDb = adaptiveOffsets,
            loudnessTrimDb = trimDb
        )
    }

    private fun updateToneGeneratorUi(mode: ToneGeneratorEngine.ToneMode, currentHz: Double?, running: Boolean) {
        if (!::testNoiseButton.isInitialized || !::tonePlayStopButton.isInitialized) return
        if (!running) {
            testNoiseButton.text = "Probar Ruido Rosa"
            tonePlayStopButton.text = getString(R.string.tone_play)
            toneLiveFreqText.text = getString(R.string.tone_idle_readout)
            return
        }

        tonePlayStopButton.text = getString(R.string.tone_stop)
        if (mode == ToneGeneratorEngine.ToneMode.PINK_NOISE) {
            testNoiseButton.text = "Detener Ruido Rosa"
            toneLiveFreqText.text = "Emitiendo Ruido Rosa (20 Hz–20 kHz) · HPF activo en pantalla"
        } else {
            testNoiseButton.text = "Detener Señal"
            val hzInt = currentHz?.toInt() ?: 40
            toneLiveFreqText.text = String.format(
                Locale.US,
                "Frecuencia actual: %d Hz (HPF: %d Hz)",
                hzInt,
                activeSpeaker.specs.freqMinHz.toInt()
            )
        }
    }

    private fun computeCurrentDspProfile(): EqCalculator.DspProfile {
        return EqCalculator.calculateDspProfile(
            speaker = activeSpeaker,
            presetId = selectedPresetId,
            userOffsetsDb = userBandOffsets,
            micOffsetsDb = micBandOffsets,
            bassBoostPct = bassBoostPct,
            vocalClarityPct = vocalClarityPct,
            safeLoudnessPct = safeLoudnessPct,
            placementMode = selectedPlacement,
            notchFilters = activeNotches,
            fitMode = selectedFit,
            crossfeedEnabled = crossfeedEnabled,
            sibilanceGuardEnabled = sibilanceGuardEnabled,
            sibilanceGuardHz = sibilanceGuardHz,
            sibilanceCutDb = sibilanceCutDb
        )
    }

    private fun computeCurrentLoudnessTrimDb(dsp: EqCalculator.DspProfile): Float {
        if (!loudnessMatchEnabled) return 0.0f
        val (activeTrim, bypassTrim) = EqCalculator.computeLoudnessMatchedActiveVsBypassDb(dsp, hpfEnabled)
        return (if (isBypassed) bypassTrim else activeTrim).toFloat()
    }

    private fun pushUndoSnapshot() {
        undoStack.addLast(
            EqSnapshot(
                presetId = selectedPresetId,
                placement = selectedPlacement,
                fit = selectedFit,
                userOffsets = userBandOffsets.copyOf(),
                notches = activeNotches.toList()
            )
        )
        while (undoStack.size > 30) undoStack.removeFirst()
        redoStack.clear()
        updateUndoRedoButtons()
    }

    private fun applyEqSnapshot(snap: EqSnapshot) {
        selectedPresetId = snap.presetId
        selectedPlacement = snap.placement
        selectedFit = snap.fit
        for (i in 0 until 10) userBandOffsets[i] = snap.userOffsets[i]
        activeNotches.clear()
        activeNotches.addAll(EqCalculator.normalizeNotchFilters(snap.notches, activeSpeaker.specs.freqMaxHz))
        selectPresetChipById(selectedPresetId)
        selectPlacementChip(selectedPlacement)
        selectFitChip(selectedFit)
        renderNotchUi()
        syncDspState()
    }

    private fun performUndo() {
        if (undoStack.isEmpty()) return
        redoStack.addLast(
            EqSnapshot(selectedPresetId, selectedPlacement, selectedFit, userBandOffsets.copyOf(), activeNotches.toList())
        )
        val snap = undoStack.removeLast()
        applyEqSnapshot(snap)
        updateUndoRedoButtons()
    }

    private fun performRedo() {
        if (redoStack.isEmpty()) return
        undoStack.addLast(
            EqSnapshot(selectedPresetId, selectedPlacement, selectedFit, userBandOffsets.copyOf(), activeNotches.toList())
        )
        val snap = redoStack.removeLast()
        applyEqSnapshot(snap)
        updateUndoRedoButtons()
    }

    private fun updateUndoRedoButtons() {
        if (!::undoEqButton.isInitialized || !::redoEqButton.isInitialized) return
        undoEqButton.isEnabled = undoStack.isNotEmpty()
        redoEqButton.isEnabled = redoStack.isNotEmpty()
        undoEqButton.alpha = if (undoStack.isNotEmpty()) 1.0f else 0.4f
        redoEqButton.alpha = if (redoStack.isNotEmpty()) 1.0f else 0.4f
    }

    private fun addNotchFrequency(hz: Double) {
        if (activeNotches.size >= EqCalculator.MAX_NOTCH_FILTERS) {
            Toast.makeText(this, "Máximo ${EqCalculator.MAX_NOTCH_FILTERS} filtros Notch simultáneos.", Toast.LENGTH_SHORT).show()
            return
        }
        pushUndoSnapshot()
        activeNotches.add(EqCalculator.NotchFilter(fc = hz, gainDb = -4.0, q = 6.0))
        val normalized = EqCalculator.normalizeNotchFilters(activeNotches, activeSpeaker.specs.freqMaxHz)
        activeNotches.clear()
        activeNotches.addAll(normalized)
        renderNotchUi()
        syncDspState()
    }

    private fun renderNotchUi() {
        if (!::notchHintsGroup.isInitialized || !::activeNotchesContainer.isInitialized) return
        notchHintsGroup.removeAllViews()
        val cyan = ContextCompat.getColor(this, R.color.accent_cyan)
        val border = ContextCompat.getColor(this, R.color.oled_border)
        val textPrimary = ContextCompat.getColor(this, R.color.text_primary)
        val controlBg = ContextCompat.getColor(this, R.color.oled_control)

        for (hintHz in activeSpeaker.notchHintsHz) {
            val chip = Chip(this).apply {
                text = "+ ${hintHz.toInt()} Hz"
                setTextColor(textPrimary)
                chipBackgroundColor = ColorStateList.valueOf(controlBg)
                chipStrokeColor = ColorStateList.valueOf(border)
                chipStrokeWidth = dp(1).toFloat()
                setOnClickListener { addNotchFrequency(hintHz) }
            }
            notchHintsGroup.addView(chip)
        }

        activeNotchesContainer.removeAllViews()
        if (activeNotches.isEmpty()) {
            val emptyTxt = TextView(this).apply {
                text = "Sin filtros Notch activos. Toca una sugerencia o escribe Hz."
                setTextColor(ContextCompat.getColor(this@MainActivity, R.color.text_secondary))
                textSize = 12f
            }
            activeNotchesContainer.addView(emptyTxt)
            return
        }

        activeNotches.forEachIndexed { idx, nf ->
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = android.view.Gravity.CENTER_VERTICAL
                setPadding(0, dp(3), 0, dp(3))
            }
            val label = TextView(this).apply {
                text = String.format(Locale.US, "%.0f Hz · %.1f dB · Q=%.1f", nf.fc, nf.gainDb, nf.q)
                setTextColor(cyan)
                textSize = 12f
                typeface = android.graphics.Typeface.MONOSPACE
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
            }
            val removeBtn = MaterialButton(this, null, com.google.android.material.R.attr.materialButtonOutlinedStyle).apply {
                text = "Quitar"
                isAllCaps = false
                textSize = 11f
                setTextColor(ContextCompat.getColor(this@MainActivity, R.color.state_amber))
                strokeColor = ColorStateList.valueOf(border)
                insetTop = 0
                insetBottom = 0
                minHeight = dp(34)
                setOnClickListener {
                    pushUndoSnapshot()
                    if (idx in activeNotches.indices) activeNotches.removeAt(idx)
                    renderNotchUi()
                    syncDspState()
                }
            }
            row.addView(label)
            row.addView(removeBtn)
            activeNotchesContainer.addView(row)
        }
    }

    private fun scheduleSleepMinutes(minutes: Int) {
        val svc = audioService
        if (svc == null) {
            Toast.makeText(this, "Activa primero el servicio para usar el temporizador.", Toast.LENGTH_SHORT).show()
            return
        }
        if (minutes <= 0) {
            svc.cancelSleepTimer()
            updateSleepStatusUi(0)
        } else {
            svc.scheduleSleepTimer(minutes)
            updateSleepStatusUi(minutes * 60)
        }
    }

    private fun updateSleepStatusUi(remainingSec: Int) {
        if (!::sleepStatusText.isInitialized) return
        if (remainingSec <= 0) {
            sleepStatusText.text = getString(R.string.sleep_timer_idle)
            sleepStatusText.setTextColor(ContextCompat.getColor(this, R.color.text_secondary))
        } else {
            val mins = remainingSec / 60
            val secs = remainingSec % 60
            sleepStatusText.text = String.format(Locale.US, "Se detendrá en %02d:%02d", mins, secs)
            sleepStatusText.setTextColor(ContextCompat.getColor(this, R.color.accent_cyan))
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

    private fun syncDeviceClassUi() {
        val isHeadphone = selectedDeviceClass == "headphone"
        isProgrammaticClassUpdate = true
        deviceClassChipGroup.check(if (isHeadphone) R.id.chipClassHeadphone else R.id.chipClassSpeaker)
        isProgrammaticClassUpdate = false

        speakerProfileHeading.text = if (isHeadphone) "Perfil de Audífono" else "Perfil de Bocina"
        speakerSearchInput.hint = if (isHeadphone) {
            "Buscar (IEM, Chi-Fi, TWS, Over-Ear, Gaming, Óseo...)"
        } else {
            "Buscar (Echo Show, HM 805, Soundbar, Trolley...)"
        }

        headphoneCategoryScroll.visibility = if (isHeadphone) View.VISIBLE else View.GONE
        placementCard.visibility = if (isHeadphone) View.GONE else View.VISIBLE
        headphoneFitCard.visibility = if (isHeadphone) View.VISIBLE else View.GONE
        sibilanceSlidersLayout.visibility = if (isHeadphone) View.VISIBLE else View.GONE

        isProgrammaticPresetUpdate = true
        if (isHeadphone) {
            EqCalculator.HeadphonePreset.entries.forEachIndexed { idx, preset ->
                presetChips[idx].text = preset.label
            }
        } else {
            EqCalculator.UsePreset.entries.forEachIndexed { idx, preset ->
                presetChips[idx].text = preset.label
            }
        }
        isProgrammaticPresetUpdate = false
        selectPresetChipById(selectedPresetId)
    }

    private fun selectCategoryChip(categoryId: String) {
        isProgrammaticCategoryUpdate = true
        val chipId = when (categoryId) {
            "over_ear_closed" -> R.id.chipHpCatOverEar
            "on_ear_portable" -> R.id.chipHpCatOnEar
            "iem_wired" -> R.id.chipHpCatIem
            "tws_in_ear" -> R.id.chipHpCatTws
            "gaming_headset" -> R.id.chipHpCatGaming
            "open_ear_bone" -> R.id.chipHpCatOpenEar
            else -> R.id.chipHpCatAll
        }
        headphoneCategoryChipGroup.check(chipId)
        isProgrammaticCategoryUpdate = false
    }

    private fun selectPresetChipById(presetId: String) {
        isProgrammaticPresetUpdate = true
        val idx = if (selectedDeviceClass == "headphone") {
            EqCalculator.HeadphonePreset.entries.indexOfFirst { it.id == presetId }.takeIf { it >= 0 } ?: 0
        } else {
            EqCalculator.UsePreset.entries.indexOfFirst { it.id == presetId }.takeIf { it >= 0 } ?: 0
        }
        presetChipGroup.check(presetChips[idx].id)
        isProgrammaticPresetUpdate = false
    }

    private fun selectPlacementChip(placement: EqCalculator.PlacementMode) {
        isProgrammaticPlacementUpdate = true
        val chipId = when (placement) {
            EqCalculator.PlacementMode.WALL -> R.id.chipPlaceWall
            EqCalculator.PlacementMode.CORNER -> R.id.chipPlaceCorner
            EqCalculator.PlacementMode.OUTDOOR -> R.id.chipPlaceOutdoor
            EqCalculator.PlacementMode.FREE -> R.id.chipPlaceFree
        }
        placementChipGroup.check(chipId)
        isProgrammaticPlacementUpdate = false
    }

    private fun selectFitChip(fit: EqCalculator.FitMode) {
        isProgrammaticFitUpdate = true
        val chipId = when (fit) {
            EqCalculator.FitMode.LOOSE -> R.id.chipFitLoose
            EqCalculator.FitMode.FABRIC_OPEN -> R.id.chipFitFabric
            EqCalculator.FitMode.COMMUTE -> R.id.chipFitCommute
            EqCalculator.FitMode.SEALED -> R.id.chipFitSealed
        }
        fitChipGroup.check(chipId)
        isProgrammaticFitUpdate = false
    }

    private fun restoreStateFromWidgetPrefs() {
        val prefs = getSharedPreferences(OpenSpeakerWidgetProvider.WIDGET_PREFS, Context.MODE_PRIVATE)
        if (!prefs.contains(OpenSpeakerWidgetProvider.KEY_BYPASSED)) return

        isBypassed = prefs.getBoolean(OpenSpeakerWidgetProvider.KEY_BYPASSED, isBypassed)
        val savedSpeakerId = prefs.getString(OpenSpeakerWidgetProvider.KEY_SPEAKER_ID, null)
        if (savedSpeakerId != null && savedSpeakerId != activeSpeaker.id) {
            val matchedSpeaker = allSpeakers.firstOrNull { it.id == savedSpeakerId }
            if (matchedSpeaker != null) {
                applySelectedProfileDefaults(matchedSpeaker)
                applyCatalogFilter()
                populateSpeakerSpinner()
            }
        }
        val presetId = prefs.getString(OpenSpeakerWidgetProvider.KEY_PRESET_ID, selectedPresetId)
        if (presetId != null && presetId != selectedPresetId) {
            selectedPresetId = EqCalculator.resolvePreset(presetId).id
            selectPresetChipById(selectedPresetId)
        }
    }

    private fun applyImportedDspState(state: BackupManager.DspBackupState) {
        allSpeakers.firstOrNull { it.id == state.activeSpeakerId }?.let { matched ->
            applySelectedProfileDefaults(matched)
        }
        selectedDeviceClass = if (state.deviceClass == "headphone" || activeSpeaker.isHeadphone) "headphone" else "speaker"
        selectedPresetId = EqCalculator.resolvePreset(state.presetId).id
        selectedPlacement = EqCalculator.PlacementMode.fromId(state.placementMode)
        selectedFit = EqCalculator.FitMode.fromId(state.fitMode)
        crossfeedEnabled = state.crossfeedEnabled
        sibilanceGuardEnabled = state.sibilanceGuardEnabled
        sibilanceGuardHz = state.sibilanceGuardHz
        sibilanceCutDb = state.sibilanceCutDb

        syncDeviceClassUi()
        selectPlacementChip(selectedPlacement)
        selectFitChip(selectedFit)

        activeNotches.clear()
        activeNotches.addAll(EqCalculator.normalizeNotchFilters(state.notchFilters, activeSpeaker.specs.freqMaxHz))
        renderNotchUi()

        loudnessMatchEnabled = state.loudnessMatchEnabled

        for (i in 0 until 10) {
            userBandOffsets[i] = state.userBandOffsets[i]
            micBandOffsets[i] = state.micBandOffsets[i]
        }
        bassBoostPct = state.bassBoostPct
        vocalClarityPct = state.vocalClarityPct
        safeLoudnessPct = state.safeLoudnessPct
        stereoWidthPct = state.stereoWidthPct
        hpfEnabled = state.hpfEnabled
        limiterEnabled = state.limiterEnabled
        globalModeEnabled = state.globalModeEnabled

        isProgrammaticSwitchUpdate = true
        safeBassSlider.value = bassBoostPct.toFloat()
        vocalClaritySlider.value = vocalClarityPct.toFloat()
        safeLoudnessSlider.value = safeLoudnessPct.toFloat()
        stereoWidthSlider.value = stereoWidthPct.toFloat()
        hpfSwitch.isChecked = hpfEnabled
        limiterSwitch.isChecked = limiterEnabled
        globalModeSwitch.isChecked = globalModeEnabled
        adaptiveLoudnessSwitch.isChecked = state.adaptiveLoudnessEnabled
        crossfeedSwitch.isChecked = crossfeedEnabled
        sibilanceGuardSwitch.isChecked = sibilanceGuardEnabled
        sibilanceHzSlider.value = sibilanceGuardHz.toFloat().coerceIn(4500f, 10000f)
        sibilanceCutSlider.value = sibilanceCutDb.toFloat().coerceIn(-8.0f, 0.0f)
        isProgrammaticSwitchUpdate = false

        adaptiveLoudnessController.setEnabled(state.adaptiveLoudnessEnabled)
        adaptiveLoudnessMetaText.text = adaptiveLoudnessController.getStatusSummary()
        applyCatalogFilter()
        populateSpeakerSpinner()
    }

    private fun syncDspState() {
        val dsp = computeCurrentDspProfile()
        val adaptiveOffsets = adaptiveLoudnessController.getCurrentOffsets()
        val loudnessTrimDb = computeCurrentLoudnessTrimDb(dsp)
        val isHeadphone = dsp.deviceClass == "headphone"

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

        val cyan = ContextCompat.getColor(this, R.color.accent_cyan)
        val muted = ContextCompat.getColor(this, R.color.text_secondary)
        val border = ContextCompat.getColor(this, R.color.oled_border)
        loudnessMatchButton.text = if (loudnessMatchEnabled) "≡dB ON" else "≡dB"
        loudnessMatchButton.setTextColor(if (loudnessMatchEnabled) cyan else muted)
        loudnessMatchButton.strokeColor = ColorStateList.valueOf(if (loudnessMatchEnabled) cyan else border)

        OpenSpeakerWidgetProvider.saveRuntimeSnapshot(
            context = this,
            speakerId = activeSpeaker.id,
            speakerName = activeSpeaker.modelName,
            presetId = selectedPresetId,
            bypassed = isBypassed
        )

        audioService?.updateState(
            speakerName = activeSpeaker.modelName,
            profile = dsp,
            bypassed = isBypassed,
            hpfEnabled = hpfEnabled,
            limiterEnabled = limiterEnabled,
            stereoWidthPct = stereoWidthPct,
            globalModeEnabled = globalModeEnabled,
            adaptiveLoudnessOffsets = adaptiveOffsets,
            loudnessTrimDb = loudnessTrimDb
        )

        if (toneGeneratorEngine.isRunning()) {
            toneGeneratorEngine.updateDspState(
                profile = dsp,
                bypassed = isBypassed,
                hpfEnabled = hpfEnabled,
                limiterEnabled = limiterEnabled,
                stereoWidthPct = stereoWidthPct,
                adaptiveOffsetsDb = adaptiveOffsets,
                loudnessTrimDb = loudnessTrimDb
            )
        }

        speakerDetailsText.text = buildString {
            appendLine("Confianza: ${activeSpeaker.confidenceLevel} · ${EqCalculator.formatPowerAndImpedance(activeSpeaker)} (${activeSpeaker.specs.freqMinHz.toInt()}–${activeSpeaker.specs.freqMaxHz.toInt()} Hz)")
            activeSpeaker.claimedPmpoLabel?.let { appendLine("Caja: $it") }
            append(activeSpeaker.notes)
        }

        val recLabel = EqCalculator.PlacementMode.fromId(activeSpeaker.recommendedPlacement).shortLabel
        placementMetaText.text = "${selectedPlacement.label} · Recomendado: $recLabel"

        val recFitLabel = EqCalculator.FitMode.fromId(activeSpeaker.recommendedFit).shortLabel
        fitMetaText.text = "${dsp.fit.label} · Recomendado: $recFitLabel"
        headphoneSafetyMetaText.text = "Limitador: ${dsp.limiter.thresholdDb} dBFS · Crossfeed: ${if (dsp.crossfeed.enabled) "ON (<700 Hz)" else "OFF"} · De-Ess: ${if (dsp.sibilanceGuard.enabled) "${dsp.sibilanceGuard.freqHz.toInt()} Hz (${dsp.sibilanceGuard.gainDb} dB)" else "OFF"}"

        isProgrammaticSwitchUpdate = true
        crossfeedSwitch.isChecked = crossfeedEnabled
        sibilanceGuardSwitch.isChecked = sibilanceGuardEnabled
        sibilanceHzSlider.value = dsp.sibilanceGuard.freqHz.toFloat().coerceIn(4500f, 10000f)
        sibilanceCutSlider.value = sibilanceCutDb.toFloat().coerceIn(-8.0f, 0.0f)
        isProgrammaticSwitchUpdate = false

        sibilanceHzValueText.text = "${dsp.sibilanceGuard.freqHz.toInt()} Hz"
        sibilanceCutValueText.text = String.format(Locale.US, "%+.1f dB", sibilanceCutDb)

        val fx = dsp.effects
        val trimInfo = if (loudnessMatchEnabled) String.format(Locale.US, " · ≡dB %+.1f dB", loudnessTrimDb) else ""
        val extraInfo = if (isHeadphone && dsp.sibilanceGuard.enabled) " · De-Ess ${dsp.sibilanceGuard.freqHz.toInt()} Hz" else ""
        eqTelemetryText.text = "Pre: ${dsp.preGainDb} dB · HPF: ${if (hpfEnabled) "${dsp.hpfHz} Hz" else "Off"} · Lim: ${if (limiterEnabled) "${dsp.limiter.thresholdDb} dBFS" else "Off"}$extraInfo$trimInfo"

        safeBassValueText.text = "${fx.bassBoostPct}%"
        safeBassMetaText.text = "Centrado en ${fx.safeBassHz} Hz · +${fx.safeBassGainDb} dB (protege bajo ${dsp.hpfHz} Hz)"
        vocalClarityValueText.text = "${fx.vocalClarityPct}%"
        vocalClarityMetaText.text = "Presencia 1–3 kHz: +${fx.vocalClarityBoostDb} dB · Limpieza 250 Hz: ${fx.vocalClarityCutDb} dB"
        safeLoudnessValueText.text = "${fx.safeLoudnessPct}%"
        safeLoudnessMetaText.text = "Compresión MBC + ganancia: +${fx.safeLoudnessGainDb} dB (máx. +5.0 dB)"
        adaptiveLoudnessMetaText.text = adaptiveLoudnessController.getStatusSummary()

        val virtSupported = audioService?.isVirtualizerSupported() ?: true
        stereoWidthSlider.isEnabled = virtSupported && !dsp.crossfeed.enabled
        stereoWidthValueText.text = when {
            !virtSupported -> "N/D"
            dsp.crossfeed.enabled -> "CF"
            else -> "$stereoWidthPct%"
        }
        stereoWidthMetaText.text = when {
            !virtSupported -> "Este dispositivo no soporta Virtualizer; control deshabilitado"
            dsp.crossfeed.enabled -> "Crossfeed activo (<700 Hz): Virtualizer pausado para escena natural sin fatiga"
            activeSpeaker.channelMode == "mono" || activeSpeaker.monoRecommended ->
                "Dispositivo MONO: mantén en 100% (neutro) para evitar cancelación de fase"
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
        updateUndoRedoButtons()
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
        try {
            ContextCompat.startForegroundService(this, intent)
            bindService(intent, serviceConnection, Context.BIND_AUTO_CREATE)
        } catch (ex: Exception) {
            Toast.makeText(
                this,
                "No se pudo iniciar el servicio de audio: ${ex.message}",
                Toast.LENGTH_SHORT
            ).show()
        }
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
        if (!toneGeneratorEngine.isRunning() || toneGeneratorEngine.getCurrentMode() != ToneGeneratorEngine.ToneMode.PINK_NOISE) {
            startDiagnosticTone(ToneGeneratorEngine.ToneMode.PINK_NOISE)
        }

        thread(start = true, name = "RoomMicCalThread") {
            val sampleRate = 44100
            val bufSize = max(
                4096,
                AudioRecord.getMinBufferSize(sampleRate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
            )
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
                            0.0
                        } else {
                            val rawDiff = refDb - dbLevels[b]
                            val scaled = (rawDiff * 0.5).coerceIn(-4.5, 4.5)
                            round(scaled * 2.0) / 2.0
                        }
                    }
                }

                runOnUiThread {
                    toneGeneratorEngine.stop()
                    isCalibratingMic = false
                    micCalibrateButton.isEnabled = true
                    micResultText.text = "Calibración aplicada (31/62 Hz ignorados): ${micBandOffsets.joinToString(", ") { "${it}dB" }}"
                    syncDspState()
                }
            } catch (ex: Exception) {
                runOnUiThread {
                    toneGeneratorEngine.stop()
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
