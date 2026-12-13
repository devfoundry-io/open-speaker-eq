import SwiftUI
import UIKit

public struct Theme {
    public static let bgDeep = Color(hex: "090D16")
    public static let cardBg = Color(hex: "111827")
    public static let controlBg = Color(hex: "1A2333")
    public static let borderColor = Color(hex: "243044")
    public static let accentCian = Color(hex: "38BDF8")
    public static let accentGreen = Color(hex: "22C55E")
    public static let warningAmber = Color(hex: "F59E0B")
    public static let errorRed = Color(hex: "EF4444")
    public static let textPrimary = Color(hex: "F8FAFC")
    public static let textSecondary = Color(hex: "94A3B8")

    @MainActor
    public static func triggerHaptic(_ style: UIImpactFeedbackGenerator.FeedbackStyle = .medium) {
        let generator = UIImpactFeedbackGenerator(style: style)
        generator.impactOccurred()
    }

    @MainActor
    public static func triggerSelectionHaptic() {
        let generator = UISelectionFeedbackGenerator()
        generator.selectionChanged()
    }
}

public extension Color {
    init(hex: String) {
        let scanner = Scanner(string: hex)
        _ = scanner.scanString("#")
        var rgbValue: UInt64 = 0
        scanner.scanHexInt64(&rgbValue)
        let r = Double((rgbValue & 0xFF0000) >> 16) / 255.0
        let g = Double((rgbValue & 0x00FF00) >> 8) / 255.0
        let b = Double(rgbValue & 0x0000FF) / 255.0
        self.init(red: r, green: g, blue: b)
    }
}
