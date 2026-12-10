import SwiftUI

public struct ExportProfilesView: View {
    @ObservedObject var appState: AppState
    @State private var exportText: String = ""
    @State private var selectedFormat: ExportFormat = .apo
    @State private var showingShareSheet = false

    enum ExportFormat: String, CaseIterable, Identifiable {
        case apo = "Equalizer APO (.txt)"
        case easyEffects = "EasyEffects (.json)"
        var id: String { rawValue }
    }

    public var body: some View {
        NavigationView {
            ZStack {
                Theme.bgDeep.ignoresSafeArea()

                ScrollView {
                    VStack(spacing: 20) {
                        // Format Picker
                        Picker("Formato", selection: $selectedFormat) {
                            ForEach(ExportFormat.allCases) { fmt in
                                Text(fmt.rawValue).tag(fmt)
                            }
                        }
                        .pickerStyle(.segmented)
                        .padding(.horizontal)
                        .onChange(of: selectedFormat) { _ in
                            generateExportContent()
                        }

                        // Code / Text Display
                        VStack(alignment: .leading, spacing: 8) {
                            Text("Configuración Generada")
                                .font(.system(size: 12, weight: .semibold))
                                .foregroundColor(Theme.textSecondary)

                            TextEditor(text: $exportText)
                                .font(.system(size: 11, design: .monospaced))
                                .foregroundColor(Theme.textPrimary)
                                .frame(height: 180)
                                .padding(8)
                                .background(Theme.controlBg)
                                .cornerRadius(8)
                                .overlay(RoundedRectangle(cornerRadius: 8).stroke(Theme.borderColor, lineWidth: 1))
                        }
                        .padding(16)
                        .background(Theme.cardBg)
                        .cornerRadius(16)
                        .overlay(RoundedRectangle(cornerRadius: 16).stroke(Theme.borderColor, lineWidth: 1))
                        .padding(.horizontal)

                        // QR Code Transfer Card
                        VStack(spacing: 12) {
                            Text("Transferir a PC o Android via QR")
                                .font(.system(size: 14, weight: .bold))
                                .foregroundColor(Theme.textPrimary)

                            if let qrImage = ProfileExporter.generateQRCode(from: exportText) {
                                Image(uiImage: qrImage)
                                    .interpolation(.none)
                                    .resizable()
                                    .scaledToFit()
                                    .frame(width: 180, height: 180)
                                    .padding(12)
                                    .background(Color.white)
                                    .cornerRadius(12)
                            }

                            Text("Escanea este código QR con la PWA o la app de Windows para importar instantáneamente el perfil.")
                                .font(.system(size: 11))
                                .foregroundColor(Theme.textSecondary)
                                .multilineTextAlignment(.center)
                                .padding(.horizontal)
                        }
                        .padding(16)
                        .background(Theme.cardBg)
                        .cornerRadius(16)
                        .overlay(RoundedRectangle(cornerRadius: 16).stroke(Theme.borderColor, lineWidth: 1))
                        .padding(.horizontal)

                        Spacer(minLength: 30)
                    }
                }
            }
            .navigationTitle("Exportar y Perfiles")
            .navigationBarTitleDisplayMode(.inline)
            .onAppear {
                generateExportContent()
            }
        }
    }

    private func generateExportContent() {
        let spk = appState.activeSpeaker
        let result = appState.currentDspResult
        switch selectedFormat {
        case .apo:
            exportText = ProfileExporter.exportEqualizerApo(speaker: spk, result: result)
        case .easyEffects:
            exportText = ProfileExporter.exportEasyEffectsJson(speaker: spk, result: result)
        }
    }
}
