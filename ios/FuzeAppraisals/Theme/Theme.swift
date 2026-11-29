import SwiftUI
import UIKit

/// Design tokens. Every colour, font and size the screens use lives here, so restyling the app
/// means changing this file, not the screens.
///
/// The look follows AllTrails' system in Fuze's colours: one bold sans for titles and big
/// numbers, a violet-tinted near-black pill for the main action (pale lavender in dark mode),
/// soft grey circles and boxes, and violet only for progress and highlights.
enum Theme {
    // MARK: - Colour

    /// Highlights: step progress, the offer marker, the complaint bar and the system tint.
    static let accentFill = Color.adaptive(light: 0x5B3FD6, dark: 0x6A4FE8)
    static let accentText = Color.adaptive(light: 0x5B3FD6, dark: 0xA898FF)
    static let accentSoft = Color.adaptive(light: 0x5B3FD6, lightAlpha: 0.22, dark: 0x6A4FE8, darkAlpha: 0.45)
    /// The main button and the text on it.
    static let action = Color.adaptive(light: 0x1C1730, dark: 0xE7E1FF)
    static let onAction = Color.adaptive(light: 0xFFFFFF, dark: 0x17122B)
    static let background = Color.adaptive(light: 0xFFFFFF, dark: 0x0D0C11)
    static let surfaceSubtle = Color.adaptive(light: 0xF4F4F6, dark: 0x17161D)
    static let fill = Color.adaptive(light: 0xEFEEF2, dark: 0x232229)
    static let textPrimary = Color.adaptive(light: 0x15131C, dark: 0xF5F4F8)
    static let textSecondary = Color.adaptive(light: 0x64626D, dark: 0xA7A5B1)
    static let separator = Color.adaptive(light: 0xE7E6EB, dark: 0x29282F)
    static let rowSeparator = Color.adaptive(light: 0xEFEEF2, dark: 0x201F26)
    static let track = Color.adaptive(light: 0xE6E5EB, dark: 0x2E2D35)
    static let ghostOutline = Color.adaptive(light: 0xC9C8D1, dark: 0x3A3942)
    static let toast = Color.adaptive(light: 0x1C1730, dark: 0x2E2D35)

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
    /// Boxes that sit on the page: notes, the red flag.
    static let cardRadius: CGFloat = 16
    static let ghostRadius: CGFloat = 12
    static let thumbRadius: CGFloat = 14
    static let sheetRadius: CGFloat = 28

    // MARK: - Type

    static let bigNumber = display(68, relativeTo: .largeTitle)
    static let largeTitle = display(38, relativeTo: .largeTitle)
    static let stepTitle = display(32, relativeTo: .title1)
    static let sheetTitle = display(28, relativeTo: .title1)
    static let sectionTitle = display(21, relativeTo: .title3)

    /// Bold SF Pro for titles and big numbers, at a base size that grows with Dynamic Type.
    static func display(_ size: CGFloat, weight: UIFont.Weight = .bold, relativeTo style: UIFont.TextStyle = .body) -> Font {
        let font = UIFont.systemFont(ofSize: size, weight: weight)
        let scaled = UIFontMetrics(forTextStyle: style).scaledFont(for: font)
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
