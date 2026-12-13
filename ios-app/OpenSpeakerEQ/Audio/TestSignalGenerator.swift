import Foundation
import AVFoundation

public enum TestSignalType: String, CaseIterable, Identifiable, Sendable {
    case pinkNoise = "Ruido Rosa (Ajuste Fino)"
    case whiteNoise = "Ruido Blanco"
    case sineTone = "Tono Senoidal (Resonancias)"
    case channelTest = "Prueba L / R / Mono"

    public var id: String { rawValue }
}

private final class SignalRenderState: @unchecked Sendable {
    private let lock = NSLock()
    private var phase: Double = 0.0
    private var pinkB0: Double = 0.0
    private var pinkB1: Double = 0.0
    private var pinkB2: Double = 0.0
    private var pinkB3: Double = 0.0
    private var pinkB4: Double = 0.0
    private var pinkB5: Double = 0.0
    private var pinkB6: Double = 0.0

    private var _signalType: TestSignalType = .pinkNoise
    private var _sineFrequency: Double = 1000.0
    private var _isPlaying: Bool = false

    var signalType: TestSignalType {
        get { lock.lock(); defer { lock.unlock() }; return _signalType }
        set { lock.lock(); _signalType = newValue; lock.unlock() }
    }

    var sineFrequency: Double {
        get { lock.lock(); defer { lock.unlock() }; return _sineFrequency }
        set { lock.lock(); _sineFrequency = newValue; lock.unlock() }
    }

    var isPlaying: Bool {
        get { lock.lock(); defer { lock.unlock() }; return _isPlaying }
        set { lock.lock(); _isPlaying = newValue; lock.unlock() }
    }

    func render(frameCount: AVAudioFrameCount, sampleRate: Double, audioBufferList: UnsafeMutablePointer<AudioBufferList>) -> OSStatus {
        let abl = UnsafeMutableAudioBufferListPointer(audioBufferList)

        lock.lock()
        let active = _isPlaying
        let mode = _signalType
        let freq = max(20.0, _sineFrequency)
        lock.unlock()

        if !active || sampleRate <= 0 {
            for buffer in abl {
                if let mData = buffer.mData {
                    memset(mData, 0, Int(buffer.mDataByteSize))
                }
            }
            return noErr
        }

        let frames = Int(frameCount)
        let bufferCount = abl.count
        let safeRate = max(8000.0, sampleRate)

        for frame in 0..<frames {
            let sample: Float

            switch mode {
            case .pinkNoise:
                let white = Double.random(in: -1.0...1.0)
                pinkB0 = 0.99886 * pinkB0 + white * 0.0555179
                pinkB1 = 0.99332 * pinkB1 + white * 0.0750759
                pinkB2 = 0.96900 * pinkB2 + white * 0.1538520
                pinkB3 = 0.86650 * pinkB3 + white * 0.3104856
                pinkB4 = 0.55000 * pinkB4 + white * 0.5329522
                pinkB5 = -0.7616 * pinkB5 - white * 0.0168980
                let pink = pinkB0 + pinkB1 + pinkB2 + pinkB3 + pinkB4 + pinkB5 + pinkB6 + white * 0.5362
                pinkB6 = white * 0.115926
                sample = Float(pink * 0.08)

            case .whiteNoise:
                sample = Float.random(in: -0.05...0.05)

            case .sineTone:
                let increment = (2.0 * Double.pi * freq) / safeRate
                phase += increment
                if phase > 2.0 * Double.pi { phase -= 2.0 * Double.pi }
                sample = Float(sin(phase) * 0.1)

            case .channelTest:
                let increment = (2.0 * Double.pi * 440.0) / safeRate
                phase += increment
                if phase > 2.0 * Double.pi { phase -= 2.0 * Double.pi }
                sample = Float(sin(phase) * 0.08)
            }

            for bufIdx in 0..<bufferCount {
                guard let mData = abl[bufIdx].mData else { continue }
                let channelsInBuffer = max(1, Int(abl[bufIdx].mNumberChannels))
                let capacity = Int(abl[bufIdx].mDataByteSize) / MemoryLayout<Float>.stride
                let ptr = mData.assumingMemoryBound(to: Float.self)

                if channelsInBuffer == 1 {
                    if frame < capacity {
                        let outSample = (mode == .channelTest && bufIdx != 0) ? 0.0 : sample
                        ptr[frame] = outSample
                    }
                } else {
                    for ch in 0..<channelsInBuffer {
                        let idx = frame * channelsInBuffer + ch
                        if idx < capacity {
                            let outSample = (mode == .channelTest && ch != 0) ? 0.0 : sample
                            ptr[idx] = outSample
                        }
                    }
                }
            }
        }

        return noErr
    }
}

public final class TestSignalGenerator: @unchecked Sendable {
    private let renderState = SignalRenderState()

    public var signalType: TestSignalType {
        get { renderState.signalType }
        set { renderState.signalType = newValue }
    }

    public var sineFrequency: Double {
        get { renderState.sineFrequency }
        set { renderState.sineFrequency = newValue }
    }

    public var isPlaying: Bool {
        get { renderState.isPlaying }
        set { renderState.isPlaying = newValue }
    }

    public init() {}

    public func makeSourceNode(format: AVAudioFormat) -> AVAudioSourceNode {
        let state = renderState
        let sampleRate = format.sampleRate > 0 ? format.sampleRate : 48000.0
        return AVAudioSourceNode(format: format) { _, _, frameCount, audioBufferList in
            state.render(frameCount: frameCount, sampleRate: sampleRate, audioBufferList: audioBufferList)
        }
    }
}
