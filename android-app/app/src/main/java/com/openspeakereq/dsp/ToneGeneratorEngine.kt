package com.openspeakereq.dsp

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.os.Handler
import android.os.Looper
import kotlin.math.PI
import kotlin.math.pow
import kotlin.math.sin
import kotlin.random.Random

/**
 * ToneGeneratorEngine.kt
 * Generador ligero de señales de diagnóstico mediante AudioTrack (MODE_STREAM) sin archivos MP3/WAV:
 *  - Ruido Rosa (filtro de Paul Kellet sobre ruido blanco).
 *  - Barrido Logarítmico (40 Hz a 16 kHz en 10 segundos) con reporte en vivo de Hz actuales
 *    para verificar auditivamente el corte pasa-altos (HPF) aplicado al altavoz.
 */
class ToneGeneratorEngine(
    private val onFrequencyTick: (mode: ToneMode, currentHz: Double?, isRunning: Boolean) -> Unit
) {

    enum class ToneMode {
        PINK_NOISE,
        LOG_SWEEP
    }

    private val mainHandler = Handler(Looper.getMainLooper())
    private val stateLock = Any()

    @Volatile
    private var isPlaying: Boolean = false
    private var currentMode: ToneMode = ToneMode.PINK_NOISE
    private var audioTrack: AudioTrack? = null
    private var dspEngine: SpeakerEqEngine? = null
    private var workerThread: Thread? = null

    fun isRunning(): Boolean = isPlaying
    fun getCurrentMode(): ToneMode = currentMode

    fun start(
        mode: ToneMode,
        profile: EqCalculator.DspProfile,
        bypassed: Boolean,
        hpfEnabled: Boolean,
        limiterEnabled: Boolean,
        stereoWidthPct: Int,
        adaptiveOffsetsDb: DoubleArray,
        loudnessTrimDb: Float = 0.0f
    ) {
        stop()

        val minBuf = AudioTrack.getMinBufferSize(
            SAMPLE_RATE,
            AudioFormat.CHANNEL_OUT_STEREO,
            AudioFormat.ENCODING_PCM_16BIT
        ).coerceAtLeast(4096)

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
                    .setSampleRate(SAMPLE_RATE)
                    .setChannelMask(AudioFormat.CHANNEL_OUT_STEREO)
                    .build()
            )
            .setBufferSizeInBytes(minBuf * 2)
            .setTransferMode(AudioTrack.MODE_STREAM)
            .build()

        val engine = SpeakerEqEngine(track.audioSessionId).apply {
            initialize()
            setBypass(bypassed)
            setHpfEnabled(hpfEnabled)
            setLimiterEnabled(limiterEnabled)
            setStereoWidth(stereoWidthPct)
            setLoudnessTrimDb(loudnessTrimDb)
            setAdaptiveLoudnessOffsets(adaptiveOffsetsDb)
            applyProfile(profile)
        }

        synchronized(stateLock) {
            audioTrack = track
            dspEngine = engine
            currentMode = mode
            isPlaying = true
        }

        track.play()
        postTick(mode, if (mode == ToneMode.LOG_SWEEP) SWEEP_START_HZ else null, true)

        workerThread = Thread({
            runSynthesisLoop(track, mode)
        }, "OpenSpeakerToneGen").apply { start() }
    }

    fun updateDspState(
        profile: EqCalculator.DspProfile,
        bypassed: Boolean,
        hpfEnabled: Boolean,
        limiterEnabled: Boolean,
        stereoWidthPct: Int,
        adaptiveOffsetsDb: DoubleArray,
        loudnessTrimDb: Float = 0.0f
    ) {
        dspEngine?.let { eng ->
            eng.setBypass(bypassed)
            eng.setHpfEnabled(hpfEnabled)
            eng.setLimiterEnabled(limiterEnabled)
            eng.setStereoWidth(stereoWidthPct)
            eng.setLoudnessTrimDb(loudnessTrimDb)
            eng.setAdaptiveLoudnessOffsets(adaptiveOffsetsDb)
            eng.applyProfile(profile)
        }
    }

    fun stop() {
        val oldThread: Thread?
        val oldTrack: AudioTrack?
        val oldEngine: SpeakerEqEngine?

        synchronized(stateLock) {
            isPlaying = false
            oldThread = workerThread
            workerThread = null
            oldTrack = audioTrack
            audioTrack = null
            oldEngine = dspEngine
            dspEngine = null
        }

        try {
            oldTrack?.pause()
            oldTrack?.flush()
            oldTrack?.stop()
        } catch (_: Exception) {
        }

        try {
            oldThread?.join(250)
        } catch (_: InterruptedException) {
        }

        try {
            oldTrack?.release()
        } catch (_: Exception) {
        }

        try {
            oldEngine?.release()
        } catch (_: Exception) {
        }

        postTick(currentMode, null, false)
    }

    private fun runSynthesisLoop(track: AudioTrack, mode: ToneMode) {
        val buffer = ShortArray(FRAMES_PER_BUFFER * 2)
        var b0 = 0.0; var b1 = 0.0; var b2 = 0.0
        var b3 = 0.0; var b4 = 0.0; var b5 = 0.0; var b6 = 0.0

        var sweepPhase = 0.0
        var sweepSampleIndex = 0L
        val sweepTotalSamples = (SAMPLE_RATE * SWEEP_DURATION_SEC).toLong()
        val fadeSamples = (SAMPLE_RATE * 0.05).toLong()
        var lastUiTickMs = 0L

        while (isPlaying) {
            var idx = 0
            var reportedHz: Double? = null

            if (mode == ToneMode.PINK_NOISE) {
                while (idx < buffer.size) {
                    val white = Random.nextDouble(-1.0, 1.0)
                    b0 = 0.99886 * b0 + white * 0.0555179
                    b1 = 0.99332 * b1 + white * 0.0750759
                    b2 = 0.96900 * b2 + white * 0.1538520
                    b3 = 0.86650 * b3 + white * 0.3104856
                    b4 = 0.55000 * b4 + white * 0.5329522
                    b5 = -0.7616 * b5 - white * 0.0168980
                    val pink = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362) * 0.045
                    b6 = white * 0.115926
                    val pcm = (pink.coerceIn(-1.0, 1.0) * Short.MAX_VALUE).toInt().toShort()
                    buffer[idx] = pcm
                    buffer[idx + 1] = pcm
                    idx += 2
                }
            } else {
                while (idx < buffer.size) {
                    val pos = sweepSampleIndex % sweepTotalSamples
                    val progress = pos.toDouble() / sweepTotalSamples.toDouble()
                    val instHz = SWEEP_START_HZ * (SWEEP_END_HZ / SWEEP_START_HZ).pow(progress)
                    reportedHz = instHz

                    val env = when {
                        pos < fadeSamples -> pos.toDouble() / fadeSamples.toDouble()
                        pos > sweepTotalSamples - fadeSamples ->
                            (sweepTotalSamples - pos).toDouble() / fadeSamples.toDouble()
                        else -> 1.0
                    }.coerceIn(0.0, 1.0)

                    sweepPhase = (sweepPhase + 2.0 * PI * instHz / SAMPLE_RATE.toDouble()) % (2.0 * PI)
                    val sampleVal = sin(sweepPhase) * env * 0.28
                    val pcm = (sampleVal.coerceIn(-1.0, 1.0) * Short.MAX_VALUE).toInt().toShort()
                    buffer[idx] = pcm
                    buffer[idx + 1] = pcm
                    sweepSampleIndex++
                    idx += 2
                }

                val now = System.currentTimeMillis()
                if (now - lastUiTickMs >= 65L && reportedHz != null) {
                    lastUiTickMs = now
                    postTick(mode, reportedHz, true)
                }
            }

            if (!isPlaying) break
            val written = try {
                track.write(buffer, 0, buffer.size)
            } catch (_: Exception) {
                break
            }
            if (written < 0) break
        }
    }

    private fun postTick(mode: ToneMode, hz: Double?, running: Boolean) {
        mainHandler.post {
            onFrequencyTick(mode, hz, running)
        }
    }

    companion object {
        private const val SAMPLE_RATE = 44100
        private const val FRAMES_PER_BUFFER = 512
        private const val SWEEP_START_HZ = 40.0
        private const val SWEEP_END_HZ = 16000.0
        private const val SWEEP_DURATION_SEC = 10.0
    }
}
