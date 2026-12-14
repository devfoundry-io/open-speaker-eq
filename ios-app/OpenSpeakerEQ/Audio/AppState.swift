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
        setupEngineSync()
        updateEngine()
    }

    private func setupEngineSync() {
        let deviceSignals: [AnyPublisher<Void, Never>] = [
            signal($deviceClassView),
            signal($selectedSpeakerId),
            signal($presetId),
            signal($userOffsetsDb),
            signal($placementMode),
            signal($fitMode)
        ]

        let effectSignals: [AnyPublisher<Void, Never>] = [
            signal($bassBoostPct),
            signal($vocalClarityPct),
            signal($safeLoudnessPct),
            signal($tabVolumePct),
            signal($hpfEnabled),
            signal($limiterEnabled),
            signal($bypassed)
        ]

        let routingSignals: [AnyPublisher<Void, Never>] = [
            signal($crossfeedEnabled),
            signal($sibilanceGuardEnabled),
            signal($sibilanceCutDb),
            signal($notchFilters),
            signal($monoMode),
            signal($balanceLr),
            signal($swapLr),
            signal($invertPolarity)
        ]

        let allSignals: [AnyPublisher<Void, Never>] = deviceSignals + effectSignals + routingSignals
        Publishers.MergeMany(allSignals)
            .receive(on: DispatchQueue.main)
            .sink { [weak self] (_: Void) in
                self?.updateEngine()
            }
            .store(in: &cancellables)
    }

    private func signal<T>(_ publisher: Published<T>.Publisher) -> AnyPublisher<Void, Never> {
        publisher
            .map { (_: T) -> Void in () }
            .eraseToAnyPublisher()
    }

    public var activeSpeaker: SpeakerModel {
        let all: [SpeakerModel] = SpeakerCatalog.shared.speakers
        return all.first(where: { (speaker: SpeakerModel) -> Bool in
            speaker.id == selectedSpeakerId
        }) ?? all.first ?? SpeakerCatalog.fallbackSpeakers[0]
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
        let matches: [SpeakerModel] = SpeakerCatalog.shared.search(
            query: "",
            deviceClass: newClass,
            category: hpCategoryFilter
        )
        if !matches.contains(where: { (speaker: SpeakerModel) -> Bool in
            speaker.id == selectedSpeakerId
        }), let first = matches.first {
            selectedSpeakerId = first.id
        }
    }

    public func updateEngine() {
        let result: DspProfileResult = currentDspResult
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
