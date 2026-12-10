import SwiftUI

public struct CalibrationSheetView: View {
    @Environment(\.dismiss) var dismiss
    @EnvironmentObject var appState: AppState
    @State private var step: Int = 1

    public var body: some View {
        NavigationView {
            ZStack {
                Theme.bgDeep.ignoresSafeArea()

                VStack(spacing: 24) {
                    // Step Indicator
                    HStack(spacing: 8) {
                        ForEach(1...3, id: \.self) { s in
                            Circle()
                                .fill(s == step ? Theme.accentCian : Theme.controlBg)
                                .frame(width: 10, height: 10)
                        }
                    }
                    .padding(.top, 20)

                    if step == 1 {
                        VStack(spacing: 12) {
                            Image(systemName: "speaker.wave.3")
                                .font(.system(size: 50))
                                .foregroundColor(Theme.accentCian)
                            Text("Paso 1: Selecciona tu Dispositivo")
                                .font(.system(size: 18, weight: .bold))
                                .foregroundColor(Theme.textPrimary)
                            Text("Indícanos si estás usando una bocina integrada, barra de sonido, o tus audífonos (IEM, TWS, Over-Ear).")
                                .font(.system(size: 13))
                                .foregroundColor(Theme.textSecondary)
                                .multilineTextAlignment(.center)
                                .padding(.horizontal)
                        }
                    } else if step == 2 {
                        VStack(spacing: 12) {
                            Image(systemName: "waveform")
                                .font(.system(size: 50))
                                .foregroundColor(Theme.accentCian)
                            Text("Paso 2: Posición o Sello Acústico")
                                .font(.system(size: 18, weight: .bold))
                                .foregroundColor(Theme.textPrimary)
                            Text("Configura si tu bocina está contra la pared o si tus audífonos tienen sellado óptimo para compensar la respuesta en graves.")
                                .font(.system(size: 13))
                                .foregroundColor(Theme.textSecondary)
                                .multilineTextAlignment(.center)
                                .padding(.horizontal)
                        }
                    } else {
                        VStack(spacing: 12) {
                            Image(systemName: "checkmark.seal.fill")
                                .font(.system(size: 50))
                                .foregroundColor(Theme.accentGreen)
                            Text("Paso 3: ¡Listo para Disfrutar!")
                                .font(.system(size: 18, weight: .bold))
                                .foregroundColor(Theme.textPrimary)
                            Text("El motor DSP está configurado con protección anti-clipping y pre-ganancia optimizada.")
                                .font(.system(size: 13))
                                .foregroundColor(Theme.textSecondary)
                                .multilineTextAlignment(.center)
                                .padding(.horizontal)
                        }
                    }

                    Spacer()

                    // Action Button
                    Button(action: {
                        if step < 3 {
                            step += 1
                        } else {
                            dismiss()
                        }
                    }) {
                        Text(step < 3 ? "Siguiente" : "Finalizar Calibración")
                            .font(.system(size: 14, weight: .bold))
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 14)
                            .background(Theme.accentCian)
                            .foregroundColor(Theme.bgDeep)
                            .cornerRadius(12)
                    }
                    .padding(.horizontal, 20)
                    .padding(.bottom, 30)
                }
            }
            .navigationTitle("Asistente de Calibración")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Cerrar") { dismiss() }
                        .foregroundColor(Theme.textSecondary)
                }
            }
        }
    }
}
