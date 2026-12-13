import Foundation
import AVFoundation
import AudioToolbox
import Accelerate
import Combine

@MainActor
public final class AudioDspEngine: ObservableObject {
    public static let shared = AudioDspEngine()

    private let engine = AVAudioEngine()
    private let playerNode = AVAudioPlayerNode()
    private let inputMixerNode = AVAudioMixerNode()
    private let eqNode = AVAudioUnitEQ(numberOfBands: 12) // 0: HPF, 1..10: ISO, 11: Notch
    private let mixerNode = AVAudioMixerNode()
    private let limiterNode: AVAudioUnitEffect = {
        let desc = AudioComponentDescription(
            componentType: kAudioUnitType_Effect,
            componentSubType: kAudioUnitSubType_DynamicsProcessor,
            componentManufacturer: kAudioUnitManufacturer_Apple,
            componentFlags: 0,
            componentFlagsMask: 0
        )
        return AVAudioUnitEffect(audioComponentDescription: desc)
    }()

    private var sourceNode: AVAudioSourceNode?
    private var playbackToken: Int = 0
    public let testSignalGenerator = TestSignalGenerator()

    @Published public var rtaSpectrum: [Float] = Array(repeating: 0.0, count: 32)
    @Published public var isRunning: Bool = false
    @Published public var currentRms: Float = 0.0

    private var isBypassed: Bool = false

    private init() {
        setupAudioEngine()
    }

    private func resolvedAudioFormat() -> AVAudioFormat {
        let outputFormat = engine.outputNode.inputFormat(forBus: 0)
        if outputFormat.sampleRate > 0 && outputFormat.channelCount > 0 {
            return outputFormat
        }
        return AVAudioFormat(standardFormatWithSampleRate: 48000, channels: 2)
            ?? AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: 48000, channels: 2, interleaved: false)!
    }

    private func configureLimiter() {
        let unit = limiterNode.audioUnit
        let scope = AudioUnitScope(kAudioUnitScope_Global)

        AudioUnitSetParameter(unit, AudioUnitParameterID(kDynamicsProcessorParam_Threshold), scope, 0, -1.0, 0)
        AudioUnitSetParameter(unit, AudioUnitParameterID(kDynamicsProcessorParam_HeadRoom), scope, 0, 1.0, 0)
        AudioUnitSetParameter(unit, AudioUnitParameterID(kDynamicsProcessorParam_ExpansionRatio), scope, 0, 1.0, 0)
        AudioUnitSetParameter(unit, AudioUnitParameterID(kDynamicsProcessorParam_AttackTime), scope, 0, 0.001, 0)
        AudioUnitSetParameter(unit, AudioUnitParameterID(kDynamicsProcessorParam_ReleaseTime), scope, 0, 0.05, 0)
        AudioUnitSetParameter(unit, AudioUnitParameterID(kDynamicsProcessorParam_OverallGain), scope, 0, 0.0, 0)
    }

    private func setupAudioEngine() {
        engine.attach(playerNode)
        engine.attach(inputMixerNode)
        engine.attach(eqNode)
        engine.attach(mixerNode)
        engine.attach(limiterNode)

        let format = resolvedAudioFormat()

        engine.connect(playerNode, to: inputMixerNode, format: format)
        engine.connect(inputMixerNode, to: eqNode, format: format)
        engine.connect(eqNode, to: mixerNode, format: format)
        engine.connect(mixerNode, to: limiterNode, format: format)
        engine.connect(limiterNode, to: engine.outputNode, format: format)

        engine.prepare()
        configureLimiter()
        setupRtaTap(format: format)

        do {
            try engine.start()
            isRunning = true
        } catch {
            isRunning = false
            print("Error iniciando AVAudioEngine: \(error)")
        }
    }

    private nonisolated static func computeRms(from buffer: AVAudioPCMBuffer) -> Float {
        guard let channelData = buffer.floatChannelData, buffer.frameLength > 0 else {
            return 0.0
        }
        let samples = UnsafeBufferPointer(start: channelData[0], count: Int(buffer.frameLength))
        return vDSP.rootMeanSquare(samples)
    }

    private static func qToOctaveBandwidth(_ q: Double) -> Float {
        let safeQ = max(0.5, q)
        let bw = (2.0 / log(2.0)) * asinh(1.0 / (2.0 * safeQ))
        return Float(max(0.05, min(5.0, bw)))
    }

    public func applyDspProfile(result: DspProfileResult, bypassed: Bool, tabVolume: Float, balance: Float, mono: Bool) {
        self.isBypassed = bypassed
        let bands = eqNode.bands

        if bypassed {
            for b in bands { b.bypass = true }
            mixerNode.outputVolume = max(0.0, min(1.5, tabVolume))
            mixerNode.pan = mono ? 0.0 : max(-1.0, min(1.0, balance))
            return
        }

        let hpf = bands[0]
        hpf.filterType = .highPass
        hpf.frequency = Float(result.hpfHz)
        hpf.gain = 0.0
        hpf.bandwidth = 0.7
        hpf.bypass = false

        for (i, hz) in result.bandsHz.enumerated() where i + 1 < bands.count {
            let b = bands[i + 1]
            b.filterType = .parametric
            b.frequency = Float(hz)
            b.gain = Float(i < result.finalGains.count ? result.finalGains[i] : 0.0)
            b.bandwidth = 1.0
            b.bypass = false
        }

        let notchBand = bands[11]
        if let firstNotch = result.notchFilters.first {
            notchBand.filterType = .parametric
            notchBand.frequency = Float(firstNotch.fc)
            notchBand.gain = Float(firstNotch.gainDb)
            notchBand.bandwidth = Self.qToOctaveBandwidth(firstNotch.q)
            notchBand.bypass = false
        } else {
            notchBand.bypass = true
        }

        let preampLinear = pow(10.0, Float(result.preGainDb) / 20.0)
        mixerNode.outputVolume = max(0.0, min(1.5, tabVolume * preampLinear))
        mixerNode.pan = mono ? 0.0 : max(-1.0, min(1.0, balance))
    }

    private func setupRtaTap(format: AVAudioFormat) {
        mixerNode.removeTap(onBus: 0)
        mixerNode.installTap(onBus: 0, bufferSize: 1024, format: format) { [weak self] buffer, _ in
            let rms = AudioDspEngine.computeRms(from: buffer)
            Task { @MainActor [weak self] in
                self?.currentRms = rms
            }
        }
    }

    public func toggleTestSignal(type: TestSignalType, frequency: Double, enabled: Bool) {
        testSignalGenerator.signalType = type
        testSignalGenerator.sineFrequency = frequency
        testSignalGenerator.isPlaying = enabled

        if enabled && sourceNode == nil {
            let format = resolvedAudioFormat()
            let node = testSignalGenerator.makeSourceNode(format: format)
            sourceNode = node
            engine.attach(node)
            engine.connect(node, to: inputMixerNode, format: format)
            if !engine.isRunning {
                try? engine.start()
                isRunning = engine.isRunning
            }
        } else if !enabled, let node = sourceNode {
            engine.disconnectNodeOutput(node)
            engine.detach(node)
            sourceNode = nil
        }
    }

    public func playTrack(url: URL) {
        let didAccess = url.startAccessingSecurityScopedResource()
        defer {
            if didAccess {
                url.stopAccessingSecurityScopedResource()
            }
        }

        do {
            let file = try AVAudioFile(forReading: url)
            playbackToken += 1
            let activeToken = playbackToken
            playerNode.stop()
            if !engine.isRunning {
                try engine.start()
                isRunning = engine.isRunning
            }
            playerNode.scheduleFile(file, at: nil) { [weak self] in
                Task { @MainActor [weak self] in
                    guard let self = self, self.playbackToken == activeToken else { return }
                    LocalLibraryManager.shared.isPlaying = false
                }
            }
            playerNode.play()
        } catch {
            print("Error reproduciendo archivo de audio: \(error)")
        }
    }

    public func pauseTrack() {
        playerNode.pause()
    }

    public func resumeTrack() {
        if !engine.isRunning {
            try? engine.start()
            isRunning = engine.isRunning
        }
        playerNode.play()
    }
}
