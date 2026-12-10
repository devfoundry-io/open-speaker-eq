import Foundation
import AVFoundation
import Combine

public final class DeviceRouteManager: ObservableObject {
    public static let shared = DeviceRouteManager()

    @Published public var currentOutputName: String = "Altavoz del iPhone"
    @Published public var isHeadphonesConnected: Bool = false
    @Published public var systemVolume: Float = 1.0

    private var cancellables = Set<AnyCancellable>()

    private init() {
        setupAudioSession()
        observeRouteChanges()
        observeVolume()
    }

    public func setupAudioSession() {
        do {
            let session = AVAudioSession.sharedInstance()
            try session.setCategory(.playback, mode: .default, options: [.mixWithOthers, [.allowBluetooth, .allowBluetoothA2DP]])
            try session.setActive(true)
            updateCurrentRoute()
        } catch {
            print("Error configurando AVAudioSession: \(error)")
        }
    }

    private func updateCurrentRoute() {
        let session = AVAudioSession.sharedInstance()
        systemVolume = session.outputVolume
        let outputs = session.currentRoute.outputs
        if let firstOutput = outputs.first {
            currentOutputName = firstOutput.portName
            let type = firstOutput.portType
            isHeadphonesConnected = (type == .headphones || type == .bluetoothA2DP || type == .bluetoothHFP || type == .bluetoothLE || type == .usbAudio)
        }
    }

    private func observeRouteChanges() {
        NotificationCenter.default.publisher(for: AVAudioSession.routeChangeNotification)
            .sink { [weak self] notification in
                guard let self = self else { return }
                DispatchQueue.main.async {
                    self.updateCurrentRoute()
                }
            }
            .store(in: &cancellables)
    }

    private func observeVolume() {
        let session = AVAudioSession.sharedInstance()
        systemVolume = session.outputVolume
        // Observe output volume changes via KVO if needed or route notification
    }
}
