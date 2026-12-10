import SwiftUI

public struct EqualizerView: View {
    @EnvironmentObject var appState: AppState
    @State private var showingCalibrationSheet = false
    @State private var searchText = ""

    public var body: some View {
        NavigationView {
            ZStack {
                Theme.bgDeep.ignoresSafeArea()

                ScrollView {
                    VStack(spacing: 16) {
                        // Device Class Switcher [ Bocinas | Audífonos ]
                        HStack(spacing: 8) {
                            Button(action: {
                                appState.deviceClassView = "speaker"
                                appState.hpCategoryFilter = "all"
                                Theme.triggerSelectionHaptic()
                            }) {
                                HStack {
                                    Image(systemName: "speaker.wave.2.fill")
                                    Text("Bocinas")
                                }
                                .font(.system(size: 14, weight: .bold))
                                .frame(maxWidth: .infinity)
                                .padding(.vertical, 10)
                                .background(appState.deviceClassView == "speaker" ? Theme.accentCian : Theme.controlBg)
                                .foregroundColor(appState.deviceClassView == "speaker" ? Theme.bgDeep : Theme.textPrimary)
                                .cornerRadius(10)
                            }

                            Button(action: {
                                appState.deviceClassView = "headphone"
                                Theme.triggerSelectionHaptic()
                            }) {
                                HStack {
                                    Image(systemName: "headphones")
                                    Text("Audífonos")
                                }
                                .font(.system(size: 14, weight: .bold))
                                .frame(maxWidth: .infinity)
                                .padding(.vertical, 10)
                                .background(appState.deviceClassView == "headphone" ? Theme.accentCian : Theme.controlBg)
                                .foregroundColor(appState.deviceClassView == "headphone" ? Theme.bgDeep : Theme.textPrimary)
                                .cornerRadius(10)
                            }
                        }
                        .padding(.horizontal)

                        // Headphone category filter chips if headphone view
                        if appState.deviceClassView == "headphone" {
                            ScrollView(.horizontal, showsIndicators: false) {
                                HStack(spacing: 8) {
                                    ForEach([("all", "Todos"), ("over_ear_closed", "Over-Ear"), ("iem_wired", "IEM"), ("tws_in_ear", "TWS"), ("gaming_headset", "Gaming"), ("open_ear_bone", "Open-Ear")], id: \.0) { catId, catName in
                                        Button(action: {
                                            appState.hpCategoryFilter = catId
                                            Theme.triggerSelectionHaptic()
                                        }) {
                                            Text(catName)
                                                .font(.system(size: 12, weight: .medium))
                                                .padding(.horizontal, 12)
                                                .padding(.vertical, 6)
                                                .background(appState.hpCategoryFilter == catId ? Theme.accentCian.opacity(0.2) : Theme.controlBg)
                                                .foregroundColor(appState.hpCategoryFilter == catId ? Theme.accentCian : Theme.textSecondary)
                                                .cornerRadius(16)
                                                .overlay(
                                                    RoundedRectangle(cornerRadius: 16)
                                                        .stroke(appState.hpCategoryFilter == catId ? Theme.accentCian : Theme.borderColor, lineWidth: 1)
                                                )
                                        }
                                    }
                                }
                                .padding(.horizontal)
                            }
                        }

                        // Speaker / Headphone Selector Picker
                        VStack(alignment: .leading, spacing: 6) {
                            Text(appState.deviceClassView == "headphone" ? "Tu audífono" : "Tu bocina")
                                .font(.system(size: 12, weight: .semibold))
                                .foregroundColor(Theme.textSecondary)

                            Picker("Modelo", selection: $appState.selectedSpeakerId) {
                                ForEach(SpeakerCatalog.shared.search(query: searchText, deviceClass: appState.deviceClassView, category: appState.hpCategoryFilter)) { spk in
                                    Text(spk.modelName).tag(spk.id)
                                }
                            }
                            .pickerStyle(.menu)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(10)
                            .background(Theme.controlBg)
                            .cornerRadius(10)
                            .overlay(RoundedRectangle(cornerRadius: 10).stroke(Theme.borderColor, lineWidth: 1))
                        }
                        .padding(.horizontal)

                        // Status Banner & A/B/C Bypass & Pre-gain
                        HStack(spacing: 12) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(appState.bypassed ? "A/B: Sonido Original" : "EQ Activo")
                                    .font(.system(size: 14, weight: .bold))
                                    .foregroundColor(appState.bypassed ? Theme.warningAmber : Theme.accentGreen)
                                Text("Pre-Gain: \(appState.currentDspResult.preGainDb, specifier: "%.1f") dB · HPF \(appState.currentDspResult.hpfHz) Hz")
                                    .font(.system(size: 11, design: .monospaced))
                                    .foregroundColor(Theme.textSecondary)
                            }

                            Spacer()

                            Button(action: {
                                appState.bypassed.toggle()
                                Theme.triggerHaptic(.medium)
                            }) {
                                Text(appState.bypassed ? "A/B: ORIGINAL" : "A/B: EQ")
                                    .font(.system(size: 12, weight: .bold))
                                    .padding(.horizontal, 14)
                                    .padding(.vertical, 8)
                                    .background(appState.bypassed ? Theme.warningAmber : Theme.controlBg)
                                    .foregroundColor(appState.bypassed ? Theme.bgDeep : Theme.textPrimary)
                                    .cornerRadius(8)
                            }
                        }
                        .padding(12)
                        .background(Theme.cardBg)
                        .cornerRadius(12)
                        .overlay(RoundedRectangle(cornerRadius: 12).stroke(Theme.borderColor, lineWidth: 1))
                        .padding(.horizontal)

                        // Analytical Curve Canvas
                        EqCurveCanvasView(appState: appState)
                            .padding(.horizontal)

                        // Presets / Scenes
                        VStack(alignment: .leading, spacing: 8) {
                            Text("Escenas y Perfiles")
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundColor(Theme.textSecondary)
                            .padding(.horizontal)

                            ScrollView(.horizontal, showsIndicators: false) {
                                HStack(spacing: 8) {
                                    let presets = appState.deviceClassView == "headphone" ? EqCalculator.headphonePresets : EqCalculator.speakerPresets
                                    ForEach(Array(presets.keys.sorted()), id: \.self) { presetId in
                                        Button(action: {
                                            appState.presetId = presetId
                                            Theme.triggerSelectionHaptic()
                                        }) {
                                            VStack(alignment: .leading, spacing: 4) {
                                                Text(presetId.capitalized.replacingOccurrences(of: "_", with: " "))
                                                    .font(.system(size: 12, weight: .bold))
                                                    .foregroundColor(appState.presetId == presetId ? Theme.bgDeep : Theme.textPrimary)
                                            }
                                            .padding(.horizontal, 14)
                                            .padding(.vertical, 10)
                                            .background(appState.presetId == presetId ? Theme.accentCian : Theme.controlBg)
                                            .cornerRadius(10)
                                        }
                                    }
                                }
                                .padding(.horizontal)
                            }
                        }

                        // 10 ISO Bands Sliders
                        VStack(alignment: .leading, spacing: 10) {
                            HStack {
                                Text("Ecualizador de 10 Bandas ISO")
                                    .font(.system(size: 12, weight: .semibold))
                                    .foregroundColor(Theme.textSecondary)
                                Spacer()
                                Button("Restablecer") {
                                    appState.resetEq()
                                    Theme.triggerHaptic(.light)
                                }
                                .font(.system(size: 11, weight: .bold))
                                .foregroundColor(Theme.accentCian)
                            }
                            .padding(.horizontal)

                            HStack(spacing: 8) {
                                ForEach(0..<10, id: \.self) { idx in
                                    VStack(spacing: 6) {
                                        Text("\(appState.userOffsetsDb[idx], specifier: "+%.1f;-%.1f;0.0")")
                                            .font(.system(size: 9, design: .monospaced))
                                            .foregroundColor(Theme.accentCian)

                                        // Vertical slider simulation or VStack slider
                                        ZStack {
                                            Capsule()
                                                .fill(Theme.controlBg)
                                                .frame(width: 6, height: 120)

                                            Slider(
                                                value: Binding(
                                                    get: { appState.userOffsetsDb[idx] },
                                                    set: { val in
                                                        let rounded = EqCalculator.roundToHalf(val)
                                                        if abs(rounded) < 0.2 {
                                                            appState.userOffsetsDb[idx] = 0.0
                                                            Theme.triggerSelectionHaptic()
                                                        } else {
                                                            appState.userOffsetsDb[idx] = rounded
                                                        }
                                                    }
                                                ),
                                                in: -12...12,
                                                step: 0.5
                                            )
                                            .rotationEffect(.degrees(-90))
                                            .frame(width: 120, height: 24)
                                        }

                                        Text(EqCalculator.isoBandsHz[idx] >= 1000 ? "\(Int(EqCalculator.isoBandsHz[idx]/1000))k" : "\(Int(EqCalculator.isoBandsHz[idx]))")
                                            .font(.system(size: 9, design: .monospaced))
                                            .foregroundColor(Theme.textSecondary)
                                    }
                                    .frame(maxWidth: .infinity)
                                }
                            }
                            .padding(12)
                            .background(Theme.cardBg)
                            .cornerRadius(12)
                            .overlay(RoundedRectangle(cornerRadius: 12).stroke(Theme.borderColor, lineWidth: 1))
                            .padding(.horizontal)
                        }

                        // Effects (Bass Boost, Vocal Clarity, Safe Loudness)
                        VStack(spacing: 12) {
                            SliderRow(title: "Refuerzo de Graves Seguros", value: $appState.bassBoostPct, range: 0...100, unit: "%")
                            SliderRow(title: "Claridad de Voces / Diálogo", value: $appState.vocalClarityPct, range: 0...100, unit: "%")
                            SliderRow(title: "Loudness Compensado", value: $appState.safeLoudnessPct, range: 0...100, unit: "%")
                            SliderRow(title: "Volumen de Pestaña / Master", value: $appState.tabVolumePct, range: 0...150, unit: "%")
                        }
                        .padding(14)
                        .background(Theme.cardBg)
                        .cornerRadius(12)
                        .overlay(RoundedRectangle(cornerRadius: 12).stroke(Theme.borderColor, lineWidth: 1))
                        .padding(.horizontal)

                        Spacer(minLength: 30)
                    }
                }
            }
            .navigationTitle("OpenSpeaker EQ")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: sobretudoPlacement()) {
                    Button(action: { showingCalibrationSheet = true }) {
                        Image(systemName: "wand.and.stars")
                            .foregroundColor(Theme.accentCian)
                    }
                }
            }
            .sheet(isPresented: $showingCalibrationSheet) {
                CalibrationSheetView()
            }
        }
    }

    private func sobretudoPlacement() -> ToolbarItemPlacement {
        return .topBarTrailing
    }
}

struct SliderRow: View {
    let title: String
    @Binding var value: Double
    let range: ClosedRange<Double>
    let unit: String

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(title)
                    .font(.system(size: 12, weight: .medium))
                    .foregroundColor(Theme.textPrimary)
                Spacer()
                Text("\(Int(value))\(unit)")
                    .font(.system(size: 12, design: .monospaced, weight: .bold))
                    .foregroundColor(Theme.accentCian)
            }
            Slider(value: $value, in: range, step: 1)
                .accentColor(Theme.accentCian)
        }
    }
}
