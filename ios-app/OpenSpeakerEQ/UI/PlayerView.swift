import SwiftUI
import UniformTypeIdentifiers

public struct PlayerView: View {
    @ObservedObject private var library = LocalLibraryManager.shared
    @State private var showingFileImporter = false

    public init() {}

    private var supportedAudioTypes: [UTType] {
        var types: [UTType] = [.audio, .mp3, .wav, .mpeg4Audio, .aiff]
        if let flac = UTType(filenameExtension: "flac") { types.append(flac) }
        if let aac = UTType(filenameExtension: "aac") { types.append(aac) }
        return types
    }

    public var body: some View {
        NavigationView {
            ZStack {
                Theme.bgDeep.ignoresSafeArea()

                VStack(spacing: 24) {
                    ZStack {
                        RoundedRectangle(cornerRadius: 24)
                            .fill(Theme.cardBg)
                            .frame(width: 220, height: 220)
                            .overlay(RoundedRectangle(cornerRadius: 24).stroke(Theme.borderColor, lineWidth: 1))

                        Image(systemName: "waveform.circle.fill")
                            .font(.system(size: 80))
                            .foregroundColor(Theme.accentCian)
                    }
                    .padding(.top, 20)

                    VStack(spacing: 6) {
                        Text(currentTrackTitle)
                            .font(.system(size: 18, weight: .bold))
                            .foregroundColor(Theme.textPrimary)
                            .multilineTextAlignment(.center)
                            .padding(.horizontal)

                        Text("OpenSpeaker EQ Hi-Fi Engine")
                            .font(.system(size: 12))
                            .foregroundColor(Theme.textSecondary)
                    }

                    HStack(spacing: 36) {
                        Button(action: {
                            if library.currentIndex > 0 {
                                library.currentIndex -= 1
                                playCurrentTrack()
                            }
                        }) {
                            Image(systemName: "backward.fill")
                                .font(.system(size: 24))
                                .foregroundColor(Theme.textPrimary)
                        }

                        Button(action: {
                            library.isPlaying.toggle()
                            if library.isPlaying {
                                playCurrentTrack()
                            } else {
                                AudioDspEngine.shared.pauseTrack()
                            }
                        }) {
                            Image(systemName: library.isPlaying ? "pause.circle.fill" : "play.circle.fill")
                                .font(.system(size: 64))
                                .foregroundColor(Theme.accentCian)
                        }

                        Button(action: {
                            if library.currentIndex + 1 < library.playlist.count {
                                library.currentIndex += 1
                                playCurrentTrack()
                            }
                        }) {
                            Image(systemName: "forward.fill")
                                .font(.system(size: 24))
                                .foregroundColor(Theme.textPrimary)
                        }
                    }

                    Button(action: { showingFileImporter = true }) {
                        HStack {
                            Image(systemName: "folder.badge.plus")
                            Text("Importar Archivos de Audio")
                        }
                        .font(.system(size: 14, weight: .bold))
                        .padding(.horizontal, 20)
                        .padding(.vertical, 12)
                        .background(Theme.controlBg)
                        .foregroundColor(Theme.accentCian)
                        .cornerRadius(12)
                        .overlay(RoundedRectangle(cornerRadius: 12).stroke(Theme.borderColor, lineWidth: 1))
                    }

                    VStack(alignment: .leading, spacing: 8) {
                        Text("Cola de Reproducción")
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundColor(Theme.textSecondary)
                            .padding(.horizontal)

                        List {
                            ForEach(Array(library.playlist.enumerated()), id: \.element.id) { idx, track in
                                HStack {
                                    Image(systemName: idx == library.currentIndex && library.isPlaying ? "speaker.wave.3.fill" : "music.note")
                                        .foregroundColor(idx == library.currentIndex ? Theme.accentCian : Theme.textSecondary)
                                    Text(track.title)
                                        .font(.system(size: 13, weight: .medium))
                                        .foregroundColor(Theme.textPrimary)
                                    Spacer()
                                }
                                .contentShape(Rectangle())
                                .onTapGesture {
                                    library.currentIndex = idx
                                    playCurrentTrack()
                                }
                                .listRowBackground(Theme.cardBg)
                            }
                            .onDelete(perform: library.removeTrack)
                        }
                        .scrollContentBackground(.hidden)
                        .cornerRadius(12)
                        .padding(.horizontal)
                    }

                    Spacer()
                }
            }
            .navigationTitle("Reproductor Local")
            .navigationBarTitleDisplayMode(.inline)
            .fileImporter(
                isPresented: $showingFileImporter,
                allowedContentTypes: supportedAudioTypes,
                allowsMultipleSelection: true
            ) { result in
                switch result {
                case .success(let urls):
                    for url in urls {
                        library.addTrack(url: url)
                    }
                case .failure(let error):
                    print("Error importando archivo: \(error)")
                }
            }
        }
    }

    private var currentTrackTitle: String {
        guard !library.playlist.isEmpty, library.currentIndex < library.playlist.count else {
            return "Ningún archivo seleccionado"
        }
        return library.playlist[library.currentIndex].title
    }

    private func playCurrentTrack() {
        guard !library.playlist.isEmpty, library.currentIndex < library.playlist.count else {
            library.isPlaying = false
            return
        }
        let track = library.playlist[library.currentIndex]
        library.isPlaying = true
        AudioDspEngine.shared.playTrack(url: track.url)
    }
}
