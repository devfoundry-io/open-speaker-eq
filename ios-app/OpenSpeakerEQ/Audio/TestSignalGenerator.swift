import Foundation
import AVFoundation

public enum TestSignalType: String, CaseIterable, Identifiable {
    case pinkNoise = "Ruido Rosa (Ajuste Fino)"
    case whiteNoise = "Ruido Blanco"
    case sineTone = "Tono Senoidal (Resonancias)"
    case channelTest = "Prueba L / R / Mono"

    public var id: String { rawValue }
}

public final class TestSignalGenerator {
    private var phase: Double = 0.0
    private var pinkB0: Double = 0, pinkB1: Double = 0, pinkB2: Double = 0, pinkB3: Double = 0, pinkB4: Double = 0, pinkB5: Double = 0, pinkB6: Double = 0

    public var signalType: TestSignalType = .pinkNoise
    public var sineFrequency: Double = 1000.0 // Hz
    public var isPlaying: Bool = false

    public func makeSourceNode(sampleRate: Double) -> AVAudioSourceNode {
        return AVAudioSourceNode { [weak self] _, _, frameCount, audioBufferList in
            guard let self = self, self.isPlaying else {
                let abl = UnsafeMutableAudioBufferListPointer(audioBufferList)
                for buffer in abl {
                    memset(buffer.mData, 0, Int(buffer.byteSize))
                }
                return noErr
            }

            let abl = UnsafeMutableAudioBufferListPointer(audioBufferList)
            let channelCount = abl.count

            for frame in 0..<Int(frameCount) {
                let sample: Float

                switch self.signalType {
                case .pinkNoise:
                    // Paul Kellet filter approximation for pink noise (-3dB/oct)
                    let white = Double.random(in: -1.0...1.0)
                    pinkB0 = 0.99886 * pinkB0 + white * 0.0555179
                    pinkB1 = 0.99332 * pinkB1 + white * 0.0750759
                    pinkB2 = 0.96900 * pinkB2 + white * 0.1538520
                    pinkB3 = 0.86650 * pinkB3 + white * 0.3104856
                    pinkB4 = 0.55000 * pinkB4 + white * 0.5329522
                    pinkB5 = -0.7616 * pinkB5 - white * 0.0168980
                    let pink = pinkB0 + pinkB1 + pinkB2 + pinkB3 + pinkB4 + pinkB5 + pinkB6 + white * 0.5362
                    pinkB6 = white * 0.115926
                    sample = Float(pink * 0.08) // normalized safe gain

                case .whiteNoise:
                    sample = Float.random(in: -0.05...0.05)

                case .sineTone:
                    let increment = (2.0 * Double.pi * self.sineFrequency) / sampleRate
                    self.phase += increment
                    if self.phase > 2.0 * Double.pi { self.phase -= 2.0 * Double.pi }
                    sample = Float(sin(self.phase) * 0.1)

                case .channelTest:
                    let increment = (2.0 * Double.pi * 440.0) / sampleRate
                    self.phase += increment
                    if self.phase > 2.0 * Double.pi { self.phase -= 2.0 * Double.pi }
                    sample = Float(sin(self.phase) * 0.08)
                }

                for ch in 0..<channelCount {
                    let ptr = abl[ch].mData?.assumingMemoryBound(to: Float.ofSize(1) ? Float.self : Float.self)
                    // If channel test, we can isolate L/R on ch 0 and ch 1
                    let finalSample: Float
                    if self.signalType == .channelTest {
                        if ch == 0 { finalSample = sample } // Left only
                        else { finalSample = 0.0 }
                    } else {
                        finalSample = sample
                    }
                    ptr?[frame] = finalSample
                }
            }
            return noErr
        }
    }
}
private extension Float {
    static func ofSize(_: Int) -> Bool { return true }
}
