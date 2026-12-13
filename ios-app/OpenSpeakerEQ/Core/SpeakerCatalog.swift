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

    public init(freqMinHz: Double, freqMaxHz: Double, powerRmsWatts: Double?, impedanceOhms: Double?) {
        self.freqMinHz = freqMinHz
        self.freqMaxHz = freqMaxHz
        self.powerRmsWatts = powerRmsWatts
        self.impedanceOhms = impedanceOhms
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
        if let dc = deviceClass, !dc.isEmpty { return dc }
        let lower = id.lowercased()
        if lower.hasPrefix("hp-") || lower.hasPrefix("hp_") ||
            lower.contains("iem") || lower.contains("tws") ||
            lower.contains("over_ear") || lower.contains("over-ear") ||
            lower.contains("gaming") || lower.contains("open_ear") || lower.contains("open-ear") {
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
        case baseEqGains = "base_eq_gains"
        case baseGains = "base_gains"
    }

    public init(
        id: String,
        modelName: String,
        category: String,
        deviceClass: String?,
        confidenceLevel: String?,
        recommendedPlacement: String?,
        recommendedFit: String?,
        monoRecommended: Bool?,
        notchHintsHz: [Double]?,
        sibilanceGuardHz: Double?,
        specs: SpeakerSpecs,
        baseGains: [Double]
    ) {
        self.id = id
        self.modelName = modelName
        self.category = category
        self.deviceClass = deviceClass
        self.confidenceLevel = confidenceLevel
        self.recommendedPlacement = recommendedPlacement
        self.recommendedFit = recommendedFit
        self.monoRecommended = monoRecommended
        self.notchHintsHz = notchHintsHz
        self.sibilanceGuardHz = sibilanceGuardHz
        self.specs = specs
        self.baseGains = baseGains
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(String.self, forKey: .id)
        modelName = try container.decode(String.self, forKey: .modelName)
        category = try container.decode(String.self, forKey: .category)
        deviceClass = try container.decodeIfPresent(String.self, forKey: .deviceClass)
        confidenceLevel = try container.decodeIfPresent(String.self, forKey: .confidenceLevel)
        recommendedPlacement = try container.decodeIfPresent(String.self, forKey: .recommendedPlacement)
        recommendedFit = try container.decodeIfPresent(String.self, forKey: .recommendedFit)
        monoRecommended = try container.decodeIfPresent(Bool.self, forKey: .monoRecommended)
        notchHintsHz = try container.decodeIfPresent([Double].self, forKey: .notchHintsHz)
        sibilanceGuardHz = try container.decodeIfPresent(Double.self, forKey: .sibilanceGuardHz)
        specs = try container.decode(SpeakerSpecs.self, forKey: .specs)
        if let eqGains = try container.decodeIfPresent([Double].self, forKey: .baseEqGains) {
            baseGains = eqGains
        } else if let legacyGains = try container.decodeIfPresent([Double].self, forKey: .baseGains) {
            baseGains = legacyGains
        } else {
            baseGains = []
        }
    }

    public func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(id, forKey: .id)
        try container.encode(modelName, forKey: .modelName)
        try container.encode(category, forKey: .category)
        try container.encodeIfPresent(deviceClass, forKey: .deviceClass)
        try container.encodeIfPresent(confidenceLevel, forKey: .confidenceLevel)
        try container.encodeIfPresent(recommendedPlacement, forKey: .recommendedPlacement)
        try container.encodeIfPresent(recommendedFit, forKey: .recommendedFit)
        try container.encodeIfPresent(monoRecommended, forKey: .monoRecommended)
        try container.encodeIfPresent(notchHintsHz, forKey: .notchHintsHz)
        try container.encodeIfPresent(sibilanceGuardHz, forKey: .sibilanceGuardHz)
        try container.encode(specs, forKey: .specs)
        try container.encode(baseGains, forKey: .baseEqGains)
    }
}

public struct CatalogContainer: Codable, Sendable {
    public var speakers: [SpeakerModel]
}

public final class SpeakerCatalog: @unchecked Sendable {
    public static let shared = SpeakerCatalog()

    public static let fallbackSpeakers: [SpeakerModel] = [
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
            id: "hp-chifi-hybrid-iem",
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

    public private(set) var speakers: [SpeakerModel] = []

    private init() {
        loadCatalog()
    }

    public func loadCatalog() {
        let candidateURLs: [URL?] = [
            Bundle.main.url(forResource: "speakers", withExtension: "json"),
            Bundle(for: SpeakerCatalog.self).url(forResource: "speakers", withExtension: "json")
        ]

        for url in candidateURLs.compactMap({ $0 }) {
            if let data = try? Data(contentsOf: url),
               let container = try? JSONDecoder().decode(CatalogContainer.self, from: data),
               !container.speakers.isEmpty {
                self.speakers = container.speakers
                return
            }
        }

        self.speakers = Self.fallbackSpeakers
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
