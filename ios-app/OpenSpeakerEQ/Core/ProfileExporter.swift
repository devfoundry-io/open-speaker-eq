import Foundation
import UIKit
import CoreImage.CIFilterBuiltins

public final class ProfileExporter {
    public static func exportEqualizerApo(speaker: SpeakerModel, result: DspProfileResult) -> String {
        var lines: [String] = []
        lines.append("# OpenSpeaker EQ Profile v2.1")
        lines.append("# Device: \(speaker.modelName)")
        lines.append("Preamp: \(result.preGainDb) dB")
        for (hz, gain) in zip(result.bandsHz, result.finalGains) {
            let hzStr = hz >= 1000 ? "\(Int(hz/1000))k" : "\(Int(hz))"
            lines.append("Filter: ON PK Fc \(Int(hz)) Hz Gain \(gain) dB Q 1.414")
        }
        for (idx, notch) in result.notchFilters.enumerated() {
            lines.append("Filter: ON PK Fc \(Int(notch.fc)) Hz Gain \(notch.gainDb) dB Q \(notch.q)")
        }
        return lines.joined(separator: "\n")
    }

    public static func exportEasyEffectsJson(speaker: SpeakerModel, result: DspProfileResult) -> String {
        let dict: [String: Any] = [
            "input_device": speaker.modelName,
            "preamp": result.preGainDb,
            "bands": zip(result.bandsHz, result.finalGains).map { ["frequency": $0.0, "gain": $0.1, "mode": "PK"] }
        ]
        if let data = try? JSONSerialization.data(withJSONObject: dict, options: [.prettyPrinted]),
           let str = String(data: data, encoding: .utf8) {
            return str
        }
        return "{}"
    }

    public static func generateQRCode(from string: String) -> UIImage? {
        let context = CIContext()
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(string.utf8)
        filter.correctionLevel = "M"

        if let outputImage = filter.outputImage {
            let transformed = outputImage.transformed(by: CGAffineTransform(scaleX: 8.0, y: 8.0))
            if let cgImage = context.createCGImage(transformed, from: transformed.extent) {
                return UIImage(cgImage: cgImage)
            }
        }
        return nil
    }
}
