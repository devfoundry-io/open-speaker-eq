import Foundation
import AVFoundation
import MediaPlayer
import UniformTypeIdentifiers

public struct LocalTrack: Identifiable, Sendable {
    public let id = UUID()
    public let url: URL
    public let title: String
    public let artist: String
}

public final class LocalLibraryManager: ObservableObject {
    public static let shared = LocalLibraryManager()

    @Published public var playlist: [LocalTrack] = []
    @Published public var currentIndex: Int = 0
    @Published public var isPlaying: Bool = false
    @Published public var currentDuration: Double = 0.0
    @Published public var currentTime: Double = 0.0

    private init() {
        setupRemoteTransportControls()
    }

    public func addTrack(url: URL) {
        guard url.startAccessingSecurityScopedResource() else { return }
        defer { url.stopAccessingSecurityScopedResource() }

        let asset = AVAsset(url: url)
        let title = url.lastPathComponent
        let track = LocalTrack(url: url, title: title, artist: "Local Audio")
        playlist.append(track)
        if playlist.count == 1 {
            currentIndex = 0
        }
    }

    public func removeTrack(at index: IndexSet) {
        playlist.remove(atOffsets: index)
        if currentIndex >= playlist.count {
            currentIndex = max(0, playlist.count - 1)
        }
    }

    private func setupRemoteTransportControls() {
        let commandCenter = MPRemoteCommandCenter.shared()
        commandCenter.playCommand.addTarget { [weak self] _ in
            self?.isPlaying = true
            return .success
        }
        commandCenter.pauseCommand.addTarget { [weak self] _ in
            self?.isPlaying = false
            return .success
        }
        commandCenter.nextTrackCommand.addTarget { [weak self] _ in
            guard let self = self, !self.playlist.isEmpty else { return .commandFailed }
            self.currentIndex = (self.currentIndex + 1) % self.playlist.count
            return .success
        }
        commandCenter.previousTrackCommand.addTarget { [weak self] _ in
            guard let self = self, !self.playlist.isEmpty else { return .commandFailed }
            self.currentIndex = (self.currentIndex - 1 + self.playlist.count) % self.playlist.count
            return .success
        }
    }

    public func updateNowPlaying(title: String, duration: Double, elapsed: Double) {
        var info = [String: Any]()
        info[MPMediaItemPropertyTitle] = title
        info[MPMediaItemPropertyArtist] = "OpenSpeaker EQ Hi-Fi"
        info[MPMediaItemPropertyPlaybackDuration] = duration
        info[MPNowPlayingInfoPropertyElapsedPlaybackTime] = elapsed
        MPNowPlayingInfoCenter.default().nowPlayingInfo = info
    }
}
