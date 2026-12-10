import SwiftUI

@main
struct OpenSpeakerEQApp: App {
    @StateObject private var appState = AppState.shared

    var body: some Scene {
        WindowGroup {
            MainTabView()
                .preferredColorScheme(.dark)
                .environmentObject(appState)
        }
    }
}
