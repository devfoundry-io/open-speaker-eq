import Foundation

public struct SpeakerSpecs: Codable, Sendable {
    public let freqMinHz: Double
    public let freqMaxHz: Double
    public let powerRmsWatts: Double?
    public let impedanceOhms: Double?

    enum CodingKeys: String, CodingKey {
        case freqMinHz = "freq_min_hz"
        case freqMaxHz = "freq_max_hz"
        case powerRmsWatts = "power_rms_watts"
        case impedanceOhms = "impedance_ohms"
    }
}

public struct SpeakerModel: Codable, Identifiable, Sendable {
    public var id: String
    public var modelName: String
    public var category: String
    public var deviceClass: String?
    public var confidenceLevel: String?
    public var recommendedPlacement: String?
    public var recommendedFit: String?
    public var monoRecommended: Bool?
    public var notchHintsHz: [Double]?
    public var sibilanceGuardHz: Double?
    public var specs: SpeakerSpecs
    public var baseGains: [Double]

    public var inferredDeviceClass: String {
        if let dc = deviceClass { return dc }
        if id.contains("hp_") || id.contains("iem_") || id.contains("tws_") || id.contains("over_ear") || id.contains("gaming") || id.contains("open_ear") {
            return "headphone"
        }
        return "speaker"
    }

    enum CodingKeys: String, CodingKey {
        case id
        case modelName = "model_name"
        case category
        case deviceClass = "deviceClass"
        case confidenceLevel = "confidence_level"
        case recommendedPlacement = "recommendedPlacement"
        case recommendedFit = "recommendedFit"
        case monoRecommended = "monoRecommended"
        case notchHintsHz = "notchHintsHz"
        case sibilanceGuardHz = "sibilanceGuardHz"
        case specs
        case baseGains = "base_gains"
    }
}

public struct CatalogContainer: Codable, Sendable {
    public var speakers: [SpeakerModel]
}

public final class SpeakerCatalog: @unchecked Sendable {
    public static let shared = SpeakerCatalog()

    public private(set) var speakers: [SpeakerModel] = []

    private init() {
        loadCatalog()
    }

    public func loadCatalog() {
        if let url = Bundle.main.url(forResource: "speakers", withExtension: "json"),
           let data = try? Data(contentsOf: url),
           let container = try? JSONDecoder().decode(CatalogContainer.self, from: data) {
            self.speakers = container.speakers
            return
        }

        // Fallback embedded speakers if bundle json is missing
        self.speakers = [
            SpeakerModel(
                id: "cat-compact-passive-radiator",
                modelName: "Bocina Portátil Compacta (Radiador Pasivo)",
                category: "compact_portable",
                deviceClass: "speaker",
                confidenceLevel: "referencia",
                recommendedPlacement: "free",
                recommendedFit: nil,
                monoRecommended: true,
                notchHintsHz: [180, 2500],
                sibilanceGuardHz: nil,
                specs: SpeakerSpecs(freqMinHz: 80, freqMaxHz: 18000, powerRmsWatts: 10, impedanceOhms: 4),
                baseGains: [4.0, 2.5, 1.0, 0.0, -1.0, -1.5, -0.5, 1.0, 2.0, 1.5]
            ),
            SpeakerModel(
                id: "hp_iem_hybrid",
                modelName: "IEM Chi-Fi Híbrido Genérico",
                category: "iem_wired",
                deviceClass: "headphone",
                confidenceLevel: "estándar",
                recommendedPlacement: nil,
                recommendedFit: "sealed",
                monoRecommended: false,
                notchHintsHz: [6200, 8500],
                sibilanceGuardHz: 7200,
                specs: SpeakerSpecs(freqMinHz: 20, freqMaxHz: 20000, powerRmsWatts: 0.05, impedanceOhms: 32),
                baseGains: [1.5, 0.5, -0.5, -1.0, -2.5, -4.0, -2.0, 1.0, 3.5, 2.0]
            )
        ]
    }

    public func search(query: String, deviceClass: String? = nil, category: String = "all") -> [SpeakerModel] {
        return speakers.filter { spk in
            if let dc = deviceClass, spk.inferredDeviceClass != dc {
                return false
            }
            if category != "all" && spk.category != category {
                return false
            }
            if query.isEmpty { return true }
            let q = query.lowercased()
            return spk.modelName.lowercased().contains(q) || spk.category.lowercased().contains(q)
        }
    }
}
