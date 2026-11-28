import Foundation

/// Checks a VIN the way the standard defines it: 17 characters, no I, O or Q, and a check digit
/// in position 9 that must match a weighted sum of the other characters.
enum VINValidator {
    private static let weights = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]

    private static let letterValues: [Character: Int] = [
        "A": 1, "B": 2, "C": 3, "D": 4, "E": 5, "F": 6, "G": 7, "H": 8,
        "J": 1, "K": 2, "L": 3, "M": 4, "N": 5, "P": 7, "R": 9,
        "S": 2, "T": 3, "U": 4, "V": 5, "W": 6, "X": 7, "Y": 8, "Z": 9,
    ]

    /// Position 10 cycles through these every 30 years.
    private static let yearCodes = Array("ABCDEFGHJKLMNPRSTVWXY123456789")

    /// The first three characters name the maker. A short list covers the demo cars;
    /// the backend decodes every VIN through NHTSA vPIC.
    private static let makers: [String: String] = [
        "1FA": "Ford", "1FM": "Ford", "1FT": "Ford", "2FA": "Ford", "2FM": "Ford", "3FA": "Ford",
        "1HG": "Honda", "2HG": "Honda", "5FN": "Honda", "5J6": "Honda", "19X": "Honda",
        "4S3": "Subaru", "4S4": "Subaru", "JF1": "Subaru", "JF2": "Subaru",
        "2T1": "Toyota", "2T3": "Toyota", "4T1": "Toyota", "JTD": "Toyota", "JTM": "Toyota",
        "5YJ": "Tesla", "7SA": "Tesla",
        "1G1": "Chevrolet", "2G1": "Chevrolet", "3GN": "Chevrolet",
        "JM1": "Mazda", "JM3": "Mazda",
        "KMH": "Hyundai", "5NP": "Hyundai",
        "3VW": "Volkswagen", "WVW": "Volkswagen",
    ]

    static func normalized(_ raw: String) -> String {
        raw.uppercased().filter { !$0.isWhitespace && $0 != "-" }
    }

    /// The check digit a VIN should have, or nil if it can't be computed.
    static func checkDigit(for vin: String) -> Character? {
        let characters = Array(normalized(vin))
        guard characters.count == 17 else { return nil }
        var sum = 0
        for (index, character) in characters.enumerated() {
            guard let value = character.wholeNumberValue ?? letterValues[character] else { return nil }
            sum += value * weights[index]
        }
        let remainder = sum % 11
        return remainder == 10 ? "X" : Character(String(remainder))
    }

    static func isValid(_ vin: String) -> Bool {
        let characters = Array(normalized(vin))
        guard characters.count == 17, !characters.contains(where: { "IOQ".contains($0) }) else { return false }
        return checkDigit(for: vin) == characters[8]
    }

    /// Model year from position 10. Position 7 is a letter for 2010 and later, a digit before.
    static func modelYear(_ vin: String) -> Int? {
        let characters = Array(normalized(vin))
        guard characters.count == 17, let index = yearCodes.firstIndex(of: characters[9]) else { return nil }
        return (characters[6].isNumber ? 1980 : 2010) + index
    }

    static func make(_ vin: String) -> String? {
        let characters = normalized(vin)
        guard characters.count >= 3 else { return nil }
        return makers[String(characters.prefix(3))]
    }
}
