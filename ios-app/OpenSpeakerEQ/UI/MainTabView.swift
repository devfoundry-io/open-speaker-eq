import SwiftUI

public struct MainTabView: View {
    @EnvironmentObject var appState: AppState

    public init() {}

    public var body: some View {
        TabView(selection: $appState.activeTab) {
            EqualizerView()
                .tabItem {
                    Label("Ecualizador", systemImage: "slider.vertical.3")
                }
                .tag(0)

            PlayerView()
                .tabItem {
                    Label("Reproductor", systemImage: "play.circle.fill")
                }
                .tag(1)

            AcousticToolsView(appState: appState)
                .tabItem {
                    Label("Acústica", systemImage: "waveform.and.mic")
                }
                .tag(2)

            ExportProfilesView(appState: appState)
                .tabItem {
                    Label("Perfiles", systemImage: "square.and.arrow.up")
                }
                .tag(3)
        }
        .tint(Theme.accentCian)
    }
}
