import Foundation
import AVFoundation
import Accelerate
import Combine

public final class AudioDspEngine: ObservableObject {
    public static let shared = AudioDspEngine()

    private let engine = AVAudioEngine()
    private let playerNode = AVAudioPlayerNode()
    private let eqNode = AVAudioUnitEQ(numberOfBands: 12) // 10 ISO + HPF + Notch/Sibilance
    private let mixerNode = AVAudioMixerNode()
    private let limiterNode = AVAudioUnitDynamicsProcessor()

    private var sourceNode: AVAudioSourceNode?
    public let testSignalGenerator = TestSignalGenerator()

    @Published public var rtaSpectrum: [Float] = Array(repeating: 0.0, count: 32)
    @Published public var isRunning: Bool = false
    @Published public var currentRms: Float = 0.0

    private var isBypassed: Bool = false
    private var cancellables = Set<AnyCancellable>()

    private init() {
        setupAudioEngine()
    }

    private func setupAudioEngine() {
        engine.attach(playerNode)
        engine.attach(eqNode)
        engine.attach(mixerNode)
        engine.attach(limiterNode)

        let format = engine.outputNode.inputFormat(forBus: 0)

        // Connect nodes
        engine.connect(playerNode, to: eqNode, format: format)
        engine.connect(eqNode, to: mixerNode, format: format)
        engine.connect(mixerNode, to: limiterNode, format: format)
        engine.connect(limiterNode, to: engine.outputNode, format: format)

        // Configure Limiter (-0.8 dBFS ceiling)
        limiterNode.threshold.value = -0.8
        limiterNode.headRoom.value = 0.5
        limiterNode.expansionRatio.value = 1.0
        limiterNode.attackTime.value = 0.005
        limiterNode.releaseTime.value = 0.05
        limiterNode.masterGain.value = 0.0

        setupRtaTap(format: format)

        do {
            try engine.start()
            isRunning = true
        } catch {
            print("Error iniciando AVAudioEngine: \(error)")
        }
    }

    public func applyDspProfile(result: DspProfileResult, bypassed: Bool, tabVolume: Float, balance: Float, mono: Bool) {
        self.isBypassed = bypassed
        let bands = eqNode.bands

        if bypassed {
            for b in bands { b.bypass = true }
            mixerNode.outputVolume = tabVolume
            return
        }

        // Band 0: HPF
        let hpf = bands[0]
        hpf.filterType = .highPass
        hpf.frequency = Float(result.hpfHz)
        hpf.gain = 0
        hpf.bandwidth = 0.7
        hpf.bypass = false

        // Bands 1-10: ISO 10 bands + user offsets + preset
        for (i, hz) in result.bandsHz.enumerated() {
            let b = bands[i + 1]
            b.filterType = .parametric
            b.frequency = Float(hz)
            b.gain = Float(result.finalGains[i])
            b.bandwidth = 1.0
            b.bypass = false
        }

        // Band 11: Notch or Sibilance
        let notchBand = bands[11]
        if let firstNotch = result.notchFilters.first {
            notchBand.filterType = .parametric
            notchBand.frequency = Float(firstNotch.fc)
            notchBand.gain = Float(firstNotch.gainDb)
            notchBand.bandwidth = Float(firstNotch.q)
            notchBand.bypass = false
        } else {
            notchBand.bypass = true
        }

        // Mixer volume & Preamp
        let preampLinear = pow(10.0, Float(result.preGainDb) / 20.0)
        mixerNode.outputVolume = tabVolume * preampLinear
        mixerNode.pan = balance
    }

    private func setupRtaTap(format: AVAudioFormat) {
        mixerNode.installTap(onBus: 0, bufferSize: 1024, format: format) { [weak self] buffer, _ in
            guard let self = self, let channelData = buffer.floatChannelData else { return }
            let channelDataValue = channelData.pointee
            let frameLength = UInt32(buffer.frameLength)

            var rms: Float = 0
            vDSP_rmsqv(channelDataValue, 1, &rms, vDSP_Length(frameLength))
            DispatchQueue.main.async {
                self.currentRms = rms
            }
        }
    }

    public func toggleTestSignal(type: TestSignalType, frequency: Double, enabled: Bool) {
        testSignalGenerator.signalType = type
        testSignalGenerator.sineFrequency = frequency
        testSignalGenerator.isPlaying = enabled

        if enabled && sourceNode == nil {
            let format = engine.outputNode.inputFormat(forBus: 0)
            let node = testSignalGenerator.makeSourceNode(sampleRate: format.sampleRate)
            sourceNode = node
            engine.attach(node)
            engine.connect(node, to: eqNode, format: format)
            if !engine.isRunning {
                try? engine.start()
            }
            node.play()
        } else if !enabled, let node = sourceNode {
            node.stop()
            engine.detach(node)
            sourceNode = nil
        }
    }

    public func playTrack(url: URL) {
        guard url.startAccessingSecurityScopedResource() else { return }
        defer { url.stopAccessingSecurityScopedResource() }

        do {
            let file = try AVAudioFile(forReading: url)
            playerNode.stop()
            playerNode.scheduleFile(file, at: nil) { [weak self] in
                self?.playerNode.play()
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
        playerNode.play()
    }
}
