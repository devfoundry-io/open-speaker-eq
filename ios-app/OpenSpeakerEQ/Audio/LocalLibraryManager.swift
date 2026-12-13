import Foundation
import AVFoundation
import MediaPlayer

public struct LocalTrack: Identifiable, Sendable {
    public let id = UUID()
    public let url: URL
    public let title: String
    public let artist: String
}

@MainActor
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
        let didAccess = url.startAccessingSecurityScopedResource()
        defer {
            if didAccess {
                url.stopAccessingSecurityScopedResource()
            }
        }

        let targetUrl = copyToLocalImportsIfPossible(sourceUrl: url) ?? url
        let title = targetUrl.deletingPathExtension().lastPathComponent
        let track = LocalTrack(url: targetUrl, title: title, artist: "Local Audio")
        playlist.append(track)
        if playlist.count == 1 {
            currentIndex = 0
        }
    }

    private func copyToLocalImportsIfPossible(sourceUrl: URL) -> URL? {
        let fm = FileManager.default
        guard let docs = fm.urls(for: .documentDirectory, in: .userDomainMask).first else {
            return nil
        }
        let importsDir = docs.appendingPathComponent("Imports", isDirectory: true)
        do {
            try fm.createDirectory(at: importsDir, withIntermediateDirectories: true)
            let destUrl = importsDir.appendingPathComponent(sourceUrl.lastPathComponent)
            if fm.fileExists(atPath: destUrl.path) {
                return destUrl
            }
            try fm.copyItem(at: sourceUrl, to: destUrl)
            return destUrl
        } catch {
            return nil
        }
    }

    public func removeTrack(at index: IndexSet) {
        playlist.remove(atOffsets: index)
        if playlist.isEmpty {
            currentIndex = 0
            isPlaying = false
        } else if currentIndex >= playlist.count {
            currentIndex = max(0, playlist.count - 1)
        }
    }

    private func setupRemoteTransportControls() {
        let commandCenter = MPRemoteCommandCenter.shared()
        _ = commandCenter.playCommand.addTarget { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self = self else { return }
                self.isPlaying = true
                AudioDspEngine.shared.resumeTrack()
            }
            return .success
        }
        _ = commandCenter.pauseCommand.addTarget { [weak self] _ in
            Task { @MainActor [weak self] in
                self?.isPlaying = false
                AudioDspEngine.shared.pauseTrack()
            }
            return .success
        }
        _ = commandCenter.nextTrackCommand.addTarget { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self = self, !self.playlist.isEmpty else { return }
                self.currentIndex = (self.currentIndex + 1) % self.playlist.count
                let track = self.playlist[self.currentIndex]
                self.isPlaying = true
                AudioDspEngine.shared.playTrack(url: track.url)
            }
            return .success
        }
        _ = commandCenter.previousTrackCommand.addTarget { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self = self, !self.playlist.isEmpty else { return }
                self.currentIndex = (self.currentIndex - 1 + self.playlist.count) % self.playlist.count
                let track = self.playlist[self.currentIndex]
                self.isPlaying = true
                AudioDspEngine.shared.playTrack(url: track.url)
            }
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
