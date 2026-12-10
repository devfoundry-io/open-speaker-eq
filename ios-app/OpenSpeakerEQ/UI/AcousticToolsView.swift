import SwiftUI

public struct AcousticToolsView: View {
    @ObservedObject var appState: AppState
    @State private var selectedSignal: TestSignalType = .pinkNoise
    @State private var sineFreq: Double = 1000.0
    @State private var isTestPlaying: Bool = false

    public var body: some View {
        NavigationView {
            ZStack {
                Theme.bgDeep.ignoresSafeArea()

                ScrollView {
                    VStack(spacing: 20) {
                        // Test Signal Generator Card
                        VStack(alignment: .leading, spacing: 14) {
                            Text("Generador de Pruebas Acústicas")
                                .font(.system(size: 14, weight: .bold))
                                .foregroundColor(Theme.textPrimary)

                            Picker("Señal", selection: $selectedSignal) {
                                ForEach(TestSignalType.allCases) { sig in
                                    Text(sig.rawValue).tag(sig)
                                }
                            }
                            .pickerStyle(.segmented)
                            .onChange(of: selectedSignal) { newValue in
                                AudioDspEngine.shared.toggleTestSignal(type: newValue, frequency: sineFreq, enabled: isTestPlaying)
                            }

                            if selectedSignal == .sineTone {
                                VStack(alignment: .leading, spacing: 4) {
                                    HStack {
                                        Text("Frecuencia: \(Int(sineFreq)) Hz")
                                            .font(.system(size: 12, weight: .medium))
                                            .foregroundColor(Theme.textSecondary)
                                        Spacer()
                                    }
                                    Slider(value: $sineFreq, in: 40...4000, step: 10)
                                        .accentColor(Theme.accentCian)
                                        .onChange(of: sineFreq) { val in
                                            if isTestPlaying {
                                                AudioDspEngine.shared.toggleTestSignal(type: .sineTone, frequency: val, enabled: true)
                                            }
                                        }

                                    Button(action: {
                                        // Add notch at current sine frequency
                                        let notch = NotchFilter(fc: sineFreq, gainDb: -4.0, q: 6.0)
                                        appState.notchFilters.append(notch)
                                        Theme.triggerHaptic(.medium)
                                    }) {
                                        Text("Marcar Resonancia (-4 dB, Q=6)")
                                            .font(.system(size: 12, weight: .bold))
                                            .frame(maxWidth: .infinity)
                                            .padding(.vertical, 8)
                                            .background(Theme.controlBg)
                                            .foregroundColor(Theme.accentCian)
                                            .cornerRadius(8)
                                    }
                                    .padding(.top, 4)
                                }
                            }

                            Button(action: {
                                isTestPlaying.toggle()
                                AudioDspEngine.shared.toggleTestSignal(type: selectedSignal, frequency: sineFreq, enabled: isTestPlaying)
                                Theme.triggerHaptic(.medium)
                            }) {
                                HStack {
                                    Image(systemName: isTestPlaying ? "stop.fill" : "play.fill")
                                    Text(isTestPlaying ? "Detener Generador" : "Reproducir Señal de Prueba")
                                }
                                .font(.system(size: 14, weight: .bold))
                                .frame(maxWidth: .infinity)
                                .padding(.vertical, 12)
                                .background(isTestPlaying ? Theme.errorRed : Theme.accentCian)
                                .foregroundColor(isTestPlaying ? Theme.textPrimary : Theme.bgDeep)
                                .cornerRadius(10)
                            }
                        }
                        .padding(16)
                        .background(Theme.cardBg)
                        .cornerRadius(16)
                        .overlay(RoundedRectangle(cornerRadius: 16).stroke(Theme.borderColor, lineWidth: 1))
                        .padding(.horizontal)

                        // Sibilance & Notch active list
                        VStack(alignment: .leading, spacing: 12) {
                            Text("Filtros Notch y Sibilancia")
                                .font(.system(size: 14, weight: .bold))
                                .foregroundColor(Theme.textPrimary)

                            Toggle("Guarda Anti-Sibilancia (7 kHz)", isOn: $appState.sibilanceGuardEnabled)
                                .font(.system(size: 13, weight: .medium))
                                .accentColor(Theme.accentCian)

                            if !appState.notchFilters.isEmpty {
                                ForEach(Array(appState.notchFilters.enumerated()), id: \.element.id) { idx, notch in
                                    HStack {
                                        Text("Notch #\(idx + 1): \(Int(notch.fc)) Hz (\(Int(notch.gainDb)) dB)")
                                            .font(.system(size: 12, design: .monospaced))
                                            .foregroundColor(Theme.textSecondary)
                                        Spacer()
                                        Button("Eliminar") {
                                            appState.notchFilters.remove(at: idx)
                                            Theme.triggerHaptic(.light)
                                        }
                                        .font(.system(size: 11, weight: .bold))
                                        .foregroundColor(Theme.errorRed)
                                    }
                                    .padding(8)
                                    .background(Theme.controlBg)
                                    .cornerRadius(8)
                                }
                            } else {
                                Text("No hay filtros Notch activos. Usa el generador senoidal para detectar resonancias.")
                                    .font(.system(size: 12))
                                    .foregroundColor(Theme.textSecondary)
                            }
                        }
                        .padding(16)
                        .background(Theme.cardBg)
                        .cornerRadius(16)
                        .overlay(RoundedRectangle(cornerRadius: 16).stroke(Theme.borderColor, lineWidth: 1))
                        .padding(.horizontal)

                        // Safari Extension Guidance Card
                        VStack(alignment: .leading, spacing: 10) {
                            HStack {
                                Image(systemName: "safari")
                                    .font(.system(size: 20))
                                    .foregroundColor(Theme.accentCian)
                                Text("Extensión de Safari para iOS")
                                    .font(.system(size: 14, weight: .bold))
                                    .foregroundColor(Theme.textPrimary)
                            }

                            Text("Para ecualizar YouTube, SoundCloud y cualquier web con audio en Safari:\n1. Ve a Ajustes de iOS > Safari > Extensiones.\n2. Activa OpenSpeaker EQ.\n3. Otorga permisos de ejecución en todas las webs.")
                                .font(.system(size: 12))
                                .foregroundColor(Theme.textSecondary)
                                .lineSpacing(4)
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
            .navigationTitle("Acústica y Herramientas")
            .navigationBarTitleDisplayMode(.inline)
        }
    }
}
