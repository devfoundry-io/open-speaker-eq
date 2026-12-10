import Foundation

public struct NotchFilter: Codable, Identifiable, Sendable {
    public var id = UUID()
    public var fc: Double
    public var gainDb: Double
    public var q: Double

    public init(fc: Double, gainDb: Double = -4.0, q: Double = 6.0) {
        self.fc = fc
        self.gainDb = gainDb
        self.q = q
    }
}

public struct DspProfileResult: Sendable {
    public let bandsHz: [Double]
    public let baseGains: [Double]
    public let presetOffsets: [Double]
    public let userOffsetsDb: [Double]
    public let combinedGains: [Double]
    public let finalGains: [Double]
    public let preGainDb: Double
    public let hpfHz: Int
    public let crossfeed: [String: AnySendable]?
    public let sibilanceGuard: [String: AnySendable]?
    public let notchFilters: [NotchFilter]
    public let placement: [String: String]?
    public let fit: [String: String]?
}

public struct AnySendable: Sendable {
    public let value: Any
    public init(_ value: Any) { self.value = value }
}

public final class EqCalculator: @unchecked Sendable {
    public static let isoBandsHz: [Double] = [32, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]

    public static let speakerPresets: [String: [Double]] = [
        "flat_target": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        "music": [3.5, 2.0, 0.5, -0.5, -1.0, 0.0, 1.5, 2.5, 3.0, 2.0],
        "voice": [-2.0, -1.0, 0.0, 1.5, 3.0, 3.5, 2.0, 0.0, -1.0, -2.0],
        "bass_safe": [4.5, 3.0, 1.0, -0.5, -1.5, -1.0, 0.0, 1.0, 1.5, 1.0],
        "night-dialogue": [-3.0, -2.0, -1.0, 1.0, 2.5, 3.0, 1.5, -1.0, -2.5, -4.0]
    ]

    public static let headphonePresets: [String: [Double]] = [
        "harman_smooth": [2.5, 1.5, 0.5, -0.5, -1.0, -0.5, 1.0, 2.0, 2.5, 1.5],
        "anti_fatigue": [1.0, 0.5, 0.0, -0.5, -1.0, -1.5, -2.5, -3.5, -4.0, -3.0],
        "clean_deep_bass": [4.0, 2.5, 1.0, -0.5, -1.0, 0.0, 0.5, 1.0, 1.5, 1.0],
        "hp_voice": [-1.5, -0.5, 0.0, 1.0, 2.5, 3.0, 2.0, 0.5, -1.0, -2.0],
        "gaming_stage": [2.0, 1.0, 0.0, -1.0, -1.5, 1.0, 2.5, 3.5, 2.0, 1.0],
        "spatial_cinema": [3.0, 2.0, 0.5, -0.5, -1.0, 0.0, 1.5, 2.0, 2.5, 2.0]
    ]

    public static func roundToHalf(_ val: Double) -> Double {
        return (val * 2).rounded() / 2.0
    }

    public static func calculateDspProfile(
        speaker: SpeakerModel,
        deviceClass: String = "speaker",
        presetId: String = "flat_target",
        userOffsetsDb: [Double]? = nil,
        bassBoostPct: Double = 0,
        vocalClarityPct: Double = 0,
        safeLoudnessPct: Double = 0,
        placementMode: String = "free",
        fitMode: String = "sealed",
        crossfeedEnabled: Bool? = nil,
        sibilanceGuardEnabled: Bool? = nil,
        sibilanceGuardHz: Double? = nil,
        sibilanceCutDb: Double = -3.5,
        notchFilters: [NotchFilter] = [],
        monoMode: Bool = false,
        balanceLr: Double = 0.0,
        swapLr: Bool = false,
        invertPolarity: Bool = false
    ) -> DspProfileResult {
        let isHp = deviceClass == "headphone"
        let baseGains = speaker.baseGains.count == 10 ? speaker.baseGains : Array(repeating: 0.0, count: 10)

        let presets = isHp ? headphonePresets : speakerPresets
        let presetOffsets = presets[presetId] ?? Array(repeating: 0.0, count: 10)
        let userGains = userOffsetsDb?.count == 10 ? userOffsetsDb! : Array(repeating: 0.0, count: 10)

        // Placement / Fit modifiers
        var extraOffsets = Array(repeating: 0.0, count: 10)
        var placementInfo: [String: String]? = nil
        var fitInfo: [String: String]? = nil

        if !isHp {
            switch placementMode {
            case "wall":
                extraOffsets[0] -= 2.5; extraOffsets[1] -= 1.5
                placementInfo = ["id": "wall", "label": "Contra pared (-2.5 dB en graves)"]
            case "corner":
                extraOffsets[0] -= 4.5; extraOffsets[1] -= 3.0; extraOffsets[2] -= 1.0
                placementInfo = ["id": "corner", "label": "En esquina (-4.5 dB en graves)"]
            case "outdoor":
                extraOffsets[0] += 3.0; extraOffsets[1] += 1.5
                placementInfo = ["id": "outdoor", "label": "Exterior (+3.0 dB en graves)"]
            default:
                placementInfo = ["id": "free", "label": "Libre / Escritorio (Neutro)"]
            }
        } else {
            switch fitMode {
            case "loose_glasses":
                extraOffsets[0] -= 3.0; extraOffsets[1] -= 1.5; extraOffsets[7] += 1.0; extraOffsets[8] += 1.5
                fitInfo = ["id": "loose_glasses", "label": "Holgado / Lentes (-3 dB graves, +1.5 agudos)"]
            case "fabric_open":
                extraOffsets[0] += 1.5; extraOffsets[7] += 2.0; extraOffsets[8] += 3.0
                fitInfo = ["id": "fabric_open", "label": "Tela / Abierto (+3 dB agudos abiertos)"]
            case "commute":
                extraOffsets[0] += 2.0; extraOffsets[1] += 1.0
                fitInfo = ["id": "commute", "label": "Transporte / Ruido (+2 dB graves)"]
            default:
                fitInfo = ["id": "sealed", "label": "Sello Normal / Óptimo (Referencia)"]
            }
        }

        // Effects (Bass Boost, Vocal Clarity)
        let bassGain = (bassBoostPct / 100.0) * 5.0
        extraOffsets[0] += bassGain
        extraOffsets[1] += bassGain * 0.6

        let vocalGain = (vocalClarityPct / 100.0) * 3.5
        extraOffsets[4] += vocalGain * 0.5
        extraOffsets[5] += vocalGain
        extraOffsets[6] += vocalGain * 0.7

        let loudnessGain = (safeLoudnessPct / 100.0) * 2.5
        extraOffsets[0] += loudnessGain * 0.8
        extraOffsets[8] += loudnessGain * 0.5

        var combined = Array(repeating: 0.0, count: 10)
        for i in 0..<10 {
            combined[i] = baseGains[i] + presetOffsets[i] + userGains[i] + extraOffsets[i]
        }

        // HPF frequency calculation
        let hpfHz = isHp ? 25 : (speaker.specs.freqMinHz < 50 ? 40 : Int(max(35, min(120, speaker.specs.freqMinHz * 0.8))));

        // Sibilance Guard
        let sibHz = sibilanceGuardHz ?? speaker.sibilanceGuardHz ?? 7000
        let sibActive = sibilanceGuardEnabled ?? (speaker.sibilanceGuardHz != nil || isHp)
        var finalGains = combined
        if sibActive {
            // attenuate around 7k-9k
            finalGains[7] += sibilanceCutDb * 0.6
            finalGains[8] += sibilanceCutDb
        }

        // Evaluate max boost for pre-gain headroom (-9 dB limit)
        let maxBoost = finalGains.max() ?? 0.0
        let preGainDb = roundToHalf(max(0.0, maxBoost) * -1.0)
        let clampedPreGain = max(-9.0, min(0.0, preGainDb))

        let cfState: [String: AnySendable]? = isHp ? [
            "enabled": AnySendable(crossfeedEnabled ?? true),
            "feedRatio": AnySendable(0.32)
        ] : nil

        let sibState: [String: AnySendable]? = [
            "enabled": AnySendable(sibActive),
            "freqHz": AnySendable(sibHz),
            "gainDb": AnySendable(sibActive ? sibilanceCutDb : 0.0)
        ]

        return DspProfileResult(
            bandsHz: isoBandsHz,
            baseGains: baseGains,
            presetOffsets: presetOffsets,
            userOffsetsDb: userGains,
            combinedGains: combined,
            finalGains: finalGains.map { roundToHalf($0) },
            preGainDb: clampedPreGain,
            hpfHz: hpfHz,
            crossfeed: cfState,
            sibilanceGuard: sibState,
            notchFilters: notchFilters,
            placement: placementInfo,
            fit: fitInfo
        )
    }
}
