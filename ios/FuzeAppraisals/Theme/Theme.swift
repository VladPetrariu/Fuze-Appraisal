import SwiftUI
import UIKit

/// Design tokens for direction B, "Ledger". Every colour, font and size the screens use lives
/// here, so restyling the app means changing this file, not the screens. The values match the
/// style guide on the design canvas (see notes/design-handoff.md).
enum Theme {
    // MARK: - Colour

    static let accentFill = Color.adaptive(light: 0x5B3FD6, dark: 0x6A4FE8)
    static let accentText = Color.adaptive(light: 0x5B3FD6, dark: 0xA898FF)
    static let accentSoft = Color.adaptive(light: 0x5B3FD6, lightAlpha: 0.22, dark: 0x6A4FE8, darkAlpha: 0.45)
    static let background = Color.adaptive(light: 0xFFFFFF, dark: 0x0B0B0D)
    static let surfaceSubtle = Color.adaptive(light: 0xF7F7F9, dark: 0x1A1A1F)
    static let fill = Color.adaptive(light: 0xF1F1F4, dark: 0x1C1C21)
    static let textPrimary = Color.adaptive(light: 0x111114, dark: 0xF4F4F6)
    static let textSecondary = Color.adaptive(light: 0x5E5E66, dark: 0xA3A3AD)
    static let separator = Color.adaptive(light: 0xE7E7EC, dark: 0x26262C)
    static let rowSeparator = Color.adaptive(light: 0xEEEEF2, dark: 0x1F1F25)
    static let track = Color.adaptive(light: 0xE2E2E8, dark: 0x2C2C33)
    static let ghostOutline = Color.adaptive(light: 0xC9C9D1, dark: 0x3A3A42)
    static let toast = Color.adaptive(light: 0x111114, dark: 0x2C2C33)

    /// Behind the camera on the VIN and walk-around steps, in both modes.
    static let camera = Color(hex: 0x16161A)
    static let cameraPanel = Color(hex: 0x33333B)
    static let onCamera = Color(hex: 0xF4F4F6)

    // Verdicts and checks only. Always paired with a word and an icon.
    static let goodText = Color.adaptive(light: 0x12703F, dark: 0x6FD49B)
    static let goodBackground = Color.adaptive(light: 0xE3F4EA, dark: 0x12301F)
    static let warningText = Color.adaptive(light: 0x8A5300, dark: 0xF2B54A)
    static let warningBackground = Color.adaptive(light: 0xFBF0DC, dark: 0x33240A)
    static let badText = Color.adaptive(light: 0xB42318, dark: 0xFF8A80)
    static let badBackground = Color.adaptive(light: 0xFDE7E5, dark: 0x3A1414)
    static let badBorder = Color.adaptive(light: 0xF3C4BF, dark: 0x5A1F1F)

    // MARK: - Layout

    static let margin: CGFloat = 20
    static let buttonHeight: CGFloat = 54
    static let buttonRadius: CGFloat = 14
    static let ghostRadius: CGFloat = 10
    static let thumbRadius: CGFloat = 12
    static let sheetRadius: CGFloat = 28

    // MARK: - Type

    static let bigNumber = serif(68, relativeTo: .largeTitle)
    static let largeTitle = serif(38, relativeTo: .largeTitle)
    static let stepTitle = serif(32, relativeTo: .title1)
    static let sheetTitle = serif(28, relativeTo: .title1)
    static let sectionTitle = serif(21, relativeTo: .title3)

    /// New York, the serif built into iOS, at a base size that grows with Dynamic Type.
    static func serif(_ size: CGFloat, relativeTo style: UIFont.TextStyle = .body) -> Font {
        let system = UIFont.systemFont(ofSize: size, weight: .semibold)
        let descriptor = system.fontDescriptor.withDesign(.serif) ?? system.fontDescriptor
        let scaled = UIFontMetrics(forTextStyle: style).scaledFont(for: UIFont(descriptor: descriptor, size: size))
        return Font(scaled as CTFont)
    }
}

extension Color {
    init(hex: UInt32, opacity: Double = 1) {
        self.init(
            .sRGB,
            red: Double((hex >> 16) & 0xFF) / 255,
            green: Double((hex >> 8) & 0xFF) / 255,
            blue: Double(hex & 0xFF) / 255,
            opacity: opacity
        )
    }

    /// A colour that switches with light and dark mode.
    static func adaptive(light: UInt32, lightAlpha: CGFloat = 1, dark: UInt32, darkAlpha: CGFloat = 1) -> Color {
        Color(uiColor: UIColor { traits in
            traits.userInterfaceStyle == .dark
                ? UIColor(hex: dark, alpha: darkAlpha)
                : UIColor(hex: light, alpha: lightAlpha)
        })
    }
}

extension UIColor {
    convenience init(hex: UInt32, alpha: CGFloat = 1) {
        self.init(
            red: CGFloat((hex >> 16) & 0xFF) / 255,
            green: CGFloat((hex >> 8) & 0xFF) / 255,
            blue: CGFloat(hex & 0xFF) / 255,
            alpha: alpha
        )
    }
}
