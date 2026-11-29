import Foundation

/// Canadian formats: $8,400 and 128,000 km.
enum Format {
    private static let currency: NumberFormatter = {
        let formatter = NumberFormatter()
        formatter.numberStyle = .currency
        formatter.locale = Locale(identifier: "en_CA")
        formatter.currencyCode = "CAD"
        formatter.minimumFractionDigits = 0
        formatter.maximumFractionDigits = 0
        return formatter
    }()

    private static let decimal: NumberFormatter = {
        let formatter = NumberFormatter()
        formatter.numberStyle = .decimal
        formatter.locale = Locale(identifier: "en_CA")
        return formatter
    }()

    static func dollars(_ value: Int) -> String {
        currency.string(from: NSNumber(value: value)) ?? "$\(value)"
    }

    static func number(_ value: Int) -> String {
        decimal.string(from: NSNumber(value: value)) ?? "\(value)"
    }

    static func km(_ value: Int) -> String {
        "\(number(value)) km"
    }

    static func range(_ low: Int, _ high: Int) -> String {
        "\(dollars(low)) to \(dollars(high))"
    }

    /// "1 recall", "12 recalls", "1,240 past ads". `plural` defaults to the singular plus "s".
    static func count(_ value: Int, _ singular: String, plural: String? = nil) -> String {
        "\(number(value)) \(value == 1 ? singular : (plural ?? singular + "s"))"
    }

    /// Rounds to the nearest hundred dollars.
    static func hundreds(_ value: Double) -> Int {
        Int((value / 100).rounded()) * 100
    }
}
