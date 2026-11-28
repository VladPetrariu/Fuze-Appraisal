import SwiftUI

/// Colour roles for verdicts and checks. Green, amber and red appear nowhere else in the app.
enum Tone {
    case good, warning, bad, neutral

    var text: Color {
        switch self {
        case .good: Theme.goodText
        case .warning: Theme.warningText
        case .bad: Theme.badText
        case .neutral: Theme.textPrimary
        }
    }

    var background: Color {
        switch self {
        case .good: Theme.goodBackground
        case .warning: Theme.warningBackground
        case .bad: Theme.badBackground
        case .neutral: Theme.fill
        }
    }
}

extension Verdict {
    var label: String {
        switch self {
        case .great: "Great deal"
        case .fair: "Fair price"
        case .high: "High"
        case .overpriced: "Overpriced"
        case .suspiciouslyLow: "Suspiciously low: check for a scam"
        }
    }

    var symbol: String {
        switch self {
        case .great, .fair: "checkmark"
        case .high, .overpriced: "arrow.up"
        case .suspiciouslyLow: "exclamationmark.triangle"
        }
    }

    var tone: Tone {
        switch self {
        case .great, .fair: .good
        case .high: .warning
        case .overpriced, .suspiciouslyLow: .bad
        }
    }
}

extension CheckState {
    var symbol: String {
        switch self {
        case .passed: "checkmark"
        case .warning: "exclamationmark.triangle"
        case .failed: "xmark"
        }
    }

    var tone: Tone {
        switch self {
        case .passed: .good
        case .warning: .warning
        case .failed: .bad
        }
    }
}

/// A word and an icon on a tint. Never colour alone.
struct Chip: View {
    let text: String
    let symbol: String
    let tone: Tone
    var large = false

    var body: some View {
        HStack(spacing: large ? 5 : 4) {
            Image(systemName: symbol).font(.system(size: large ? 12 : 10, weight: .bold))
            Text(text).font(large ? .subheadline.weight(.semibold) : .footnote.weight(.semibold))
        }
        .foregroundStyle(tone.text)
        .padding(.leading, large ? 9 : 7)
        .padding(.trailing, large ? 11 : 9)
        .padding(.vertical, large ? 4 : 2)
        .background(tone.background, in: Capsule())
        .accessibilityElement(children: .combine)
    }
}

struct VerdictChip: View {
    let verdict: Verdict
    var large = false

    var body: some View {
        Chip(text: verdict.label, symbol: verdict.symbol, tone: verdict.tone, large: large)
    }
}
