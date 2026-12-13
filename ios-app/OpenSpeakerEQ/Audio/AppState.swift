import Foundation
import Combine

@MainActor
public final class AppState: ObservableObject {
    public static let shared = AppState()

    @Published public var deviceClassView: String = "speaker"
    @Published public var hpCategoryFilter: String = "all"
    @Published public var selectedSpeakerId: String = "cat-compact-passive-radiator"
    @Published public var presetId: String = "flat_target"
    @Published public var userOffsetsDb: [Double] = Array(repeating: 0.0, count: 10)
    @Published public var bassBoostPct: Double = 0.0
    @Published public var vocalClarityPct: Double = 0.0
    @Published public var safeLoudnessPct: Double = 0.0
    @Published public var stereoWidthPct: Double = 100.0
    @Published public var tabVolumePct: Double = 100.0
    @Published public var hpfEnabled: Bool = true
    @Published public var limiterEnabled: Bool = true
    @Published public var bypassed: Bool = false
    @Published public var placementMode: String = "free"
    @Published public var fitMode: String = "sealed"
    @Published public var crossfeedEnabled: Bool = true
    @Published public var sibilanceGuardEnabled: Bool = true
    @Published public var sibilanceCutDb: Double = -3.5
    @Published public var notchFilters: [NotchFilter] = []
    @Published public var monoMode: Bool = false
    @Published public var balanceLr: Double = 0.0
    @Published public var swapLr: Bool = false
    @Published public var invertPolarity: Bool = false
    @Published public var loudnessMatch: Bool = true

    @Published public var activeTab: Int = 0

    private var cancellables = Set<AnyCancellable>()

    private init() {
        _ = DeviceRouteManager.shared

        Publishers.MergeMany([
            $deviceClassView.map { _ in () }.eraseToAnyPublisher(),
            $selectedSpeakerId.map { _ in () }.eraseToAnyPublisher(),
            $presetId.map { _ in () }.eraseToAnyPublisher(),
            $userOffsetsDb.map { _ in () }.eraseToAnyPublisher(),
            $bassBoostPct.map { _ in () }.eraseToAnyPublisher(),
            $vocalClarityPct.map { _ in () }.eraseToAnyPublisher(),
            $safeLoudnessPct.map { _ in () }.eraseToAnyPublisher(),
            $tabVolumePct.map { _ in () }.eraseToAnyPublisher(),
            $hpfEnabled.map { _ in () }.eraseToAnyPublisher(),
            $limiterEnabled.map { _ in () }.eraseToAnyPublisher(),
            $bypassed.map { _ in () }.eraseToAnyPublisher(),
            $placementMode.map { _ in () }.eraseToAnyPublisher(),
            $fitMode.map { _ in () }.eraseToAnyPublisher(),
            $crossfeedEnabled.map { _ in () }.eraseToAnyPublisher(),
            $sibilanceGuardEnabled.map { _ in () }.eraseToAnyPublisher(),
            $sibilanceCutDb.map { _ in () }.eraseToAnyPublisher(),
            $notchFilters.map { _ in () }.eraseToAnyPublisher(),
            $monoMode.map { _ in () }.eraseToAnyPublisher(),
            $balanceLr.map { _ in () }.eraseToAnyPublisher(),
            $swapLr.map { _ in () }.eraseToAnyPublisher(),
            $invertPolarity.map { _ in () }.eraseToAnyPublisher()
        ])
        .receive(on: DispatchQueue.main)
        .sink { [weak self] in
            self?.updateEngine()
        }
        .store(in: &cancellables)

        updateEngine()
    }

    public var activeSpeaker: SpeakerModel {
        let all = SpeakerCatalog.shared.speakers
        return all.first(where: { $0.id == selectedSpeakerId }) ?? all.first ?? SpeakerCatalog.fallbackSpeakers[0]
    }

    public var currentDspResult: DspProfileResult {
        return EqCalculator.calculateDspProfile(
            speaker: activeSpeaker,
            deviceClass: deviceClassView,
            presetId: presetId,
            userOffsetsDb: userOffsetsDb,
            bassBoostPct: bassBoostPct,
            vocalClarityPct: vocalClarityPct,
            safeLoudnessPct: safeLoudnessPct,
            placementMode: placementMode,
            fitMode: fitMode,
            crossfeedEnabled: crossfeedEnabled,
            sibilanceGuardEnabled: sibilanceGuardEnabled,
            sibilanceCutDb: sibilanceCutDb,
            notchFilters: notchFilters,
            monoMode: monoMode,
            balanceLr: balanceLr,
            swapLr: swapLr,
            invertPolarity: invertPolarity
        )
    }

    public func switchDeviceClass(_ newClass: String) {
        deviceClassView = newClass
        if newClass == "speaker" {
            hpCategoryFilter = "all"
            if presetId == "harman_smooth" || EqCalculator.headphonePresets[presetId] != nil {
                presetId = "flat_target"
            }
        } else {
            if presetId == "flat_target" || EqCalculator.speakerPresets[presetId] != nil {
                presetId = "harman_smooth"
            }
        }
        let matches = SpeakerCatalog.shared.search(query: "", deviceClass: newClass, category: hpCategoryFilter)
        if !matches.contains(where: { $0.id == selectedSpeakerId }), let first = matches.first {
            selectedSpeakerId = first.id
        }
    }

    public func updateEngine() {
        let result = currentDspResult
        AudioDspEngine.shared.applyDspProfile(
            result: result,
            bypassed: bypassed,
            tabVolume: Float(tabVolumePct / 100.0),
            balance: Float(balanceLr / 100.0),
            mono: monoMode
        )
    }

    public func resetEq() {
        userOffsetsDb = Array(repeating: 0.0, count: 10)
        bassBoostPct = 0.0
        vocalClarityPct = 0.0
        safeLoudnessPct = 0.0
        notchFilters = []
        presetId = (deviceClassView == "headphone") ? "harman_smooth" : "flat_target"
    }
}
