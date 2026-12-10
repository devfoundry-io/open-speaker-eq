import SwiftUI

public struct EqCurveCanvasView: View {
    @ObservedObject var appState: AppState

    public var body: some View {
        Canvas { context, size in
            let rect = CGRect(origin: .zero, size: size)
            let bgPath = Path(rect)
            context.fill(bgPath, with: .color(Theme.bgDeep))

            let result = appState.currentDspResult
            let padLeft: CGFloat = 28
            let padRight: CGFloat = 12
            let padTop: CGFloat = 12
            let padBottom: CGFloat = 20
            let plotW = size.width - padLeft - padRight
            let plotH = size.height - padTop - padBottom

            // Draw grid lines (-12dB, 0dB, +12dB)
            [-12.0, 0.0, 12.0].forEach { db in
                let y = padTop + ((15.0 - max(-15.0, min(15.0, db))) / 30.0) * plotH
                var path = Path()
                path.move(to: CGPoint(x: padLeft, y: y))
                path.addLine(to: CGPoint(x: size.width - padRight, y: y))
                context.stroke(path, with: .color(db == 0 ? Theme.borderColor : Theme.controlBg), lineWidth: db == 0 ? 1.5 : 1.0)

                // Label
                let text = Text("\(db > 0 ? "+" : "")\(Int(db))")
                    .font(.system(size: 9, design: .monospaced))
                    .foregroundColor(Theme.textSecondary)
                context.draw(text, at: CGPoint(x: padLeft - 14, y: y))
            }

            // Draw curve connecting final gains
            let minHz: Double = 20
            let maxHz: Double = 20000
            let freqToX: (Double) -> CGFloat = { f in
                return padLeft + CGFloat((log10(f / minHz) / log10(maxHz / minHz))) * plotW
            }
            let dbToY: (Double) -> CGFloat = { db in
                return padTop + CGFloat(((15.0 - max(-15.0, min(15.0, db))) / 30.0)) * plotH
            }

            var curvePath = Path()
            for (idx, f) in result.bandsHz.enumerated() {
                let x = freqToX(f)
                let y = dbToY(result.finalGains[idx])
                if idx == 0 {
                    curvePath.move(to: CGPoint(x: x, y: y))
                } else {
                    curvePath.addLine(to: CGPoint(x: x, y: y))
                }
            }

            context.stroke(curvePath, with: .color(appState.bypassed ? Theme.textSecondary : Theme.accentCian), lineWidth: 2.5)

            // Draw points
            for (idx, f) in result.bandsHz.enumerated() {
                let x = freqToX(f)
                let y = dbToY(result.finalGains[idx])
                let dotRect = CGRect(x: x - 3.5, y: y - 3.5, width: 7, height: 7)
                context.fill(Path(ellipseIn: dotRect), with: .color(appState.bypassed ? Theme.textSecondary : Theme.accentCian))
            }
        }
        .frame(height: 160)
        .background(Theme.cardBg)
        .cornerRadius(12)
        .overlay(
            RoundedRectangle(cornerRadius: 12)
                .stroke(Theme.borderColor, lineWidth: 1)
        )
    }
}
