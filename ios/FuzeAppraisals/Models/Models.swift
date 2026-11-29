import Foundation

/// Where a check is in the flow. Steps 1 to 6 show in the progress bar.
enum CheckStep: Int, Codable, Comparable {
    case listing = 1, details, price, whatToCheck, vin, walkAround, checking, report

    static func < (lhs: CheckStep, rhs: CheckStep) -> Bool { lhs.rawValue < rhs.rawValue }

    var previous: CheckStep? { CheckStep(rawValue: rawValue - 1) }
}

/// What the ad says, read from the screenshot or typed in.
struct ListingDetails: Codable, Equatable {
    var year: Int?
    var make = ""
    var model = ""
    var trim = ""
    var kilometres: Int?
    var askingPrice: Int?
    var seller = "Private"
    var location = ""

    /// "2014 Ford Focus SE"
    var title: String {
        [year.map(String.init) ?? "", make, model, trim].filter { !$0.isEmpty }.joined(separator: " ")
    }

    /// "2014 Focus"
    var shortTitle: String {
        [year.map(String.init) ?? "", model].filter { !$0.isEmpty }.joined(separator: " ")
    }

    var isComplete: Bool {
        year != nil && !make.isEmpty && !model.isEmpty && kilometres != nil && askingPrice != nil
    }

    var isTruck: Bool {
        let name = model.lowercased()
        return ["f-150", "f150", "silverado", "sierra", "ram", "tacoma", "tundra"].contains { name.contains($0) }
    }
}

/// The predicted private-sale price spread for this car, in today's Canadian dollars.
struct PriceRange: Codable, Equatable {
    var p10: Int
    var p25: Int
    var p50: Int
    var p75: Int
    var p90: Int
}

/// Where the asking price sits in the predicted range.
enum Verdict: String, Codable {
    case great, fair, high, overpriced, suspiciouslyLow

    init(asking: Int, range: PriceRange) {
        switch asking {
        case ..<range.p10: self = .suspiciouslyLow
        case ..<range.p25: self = .great
        case ...range.p75: self = .fair
        case ...range.p90: self = .high
        default: self = .overpriced
        }
    }
}

/// An old ad for a similar car. The ads are gone; their prices still tell you something.
struct PastAd: Codable, Equatable, Identifiable {
    var id = UUID()
    var title: String
    var kilometres: Int
    var price: Int
}

struct ComplaintSummary: Codable, Equatable {
    var total: Int
    var topArea: String
    var topAreaCount: Int
}

struct StandardCheck: Codable, Equatable, Identifiable {
    var id: String { title }
    var symbol: String
    var title: String
    var detail: String
}

/// Everything known before the viewing: the price and what to watch for.
struct Precheck: Codable, Equatable {
    var range: PriceRange
    var comparableCount: Int
    var pastAds: [PastAd]
    /// Nil when NHTSA has no complaint records for this model, which can mean missing records.
    var complaints: ComplaintSummary?
    var recalls: Int
    var testDrive: [String]
    var questions: [String]
    var standardChecks: [StandardCheck]

    /// Too few past ads for a tight range.
    var isThin: Bool { comparableCount < 20 }

    func verdict(for asking: Int) -> Verdict { Verdict(asking: asking, range: range) }
}

enum CheckState: String, Codable { case passed, warning, failed }

struct CheckItem: Codable, Equatable, Identifiable {
    var id = UUID()
    var state: CheckState
    var title: String
    var detail = ""
}

/// Something checkable that doesn't add up, such as an odometer photo that disagrees with the ad.
struct RedFlag: Codable, Equatable {
    var title: String
    var detail: String
    /// The odometer photo's reading and the private-sale range repriced at it. Nil when the red
    /// flag has no photo reading, such as a VIN that doesn't match the ad.
    var photoKilometres: Int?
    var repricedLow: Int?
    var repricedHigh: Int?
}

/// One thing to check in person, and why it's on the list.
struct InspectionStep: Codable, Equatable, Identifiable {
    enum Source: String, Codable {
        /// What owners of this model complain about.
        case model
        /// Something the walk-around photos showed.
        case photos
        /// Recall records.
        case recall
        /// Worth doing on any used car.
        case standard
    }

    var id = UUID()
    var source: Source
    var title: String
    var detail: String
    var reason: String
}

/// The verdict at the end of a check.
struct Report: Codable, Equatable {
    /// Nil when a red flag means the buyer should hold their offer.
    var offer: Int?
    var privateLow: Int
    var privateHigh: Int
    var tradeInLow: Int
    var tradeInHigh: Int
    var condition: String
    var checks: [CheckItem]
    var similarCars: [String]
    var redFlag: RedFlag?
    /// What to check in person, most important first: anything the photos showed, then this
    /// model's known problems, recalls and standard checks. Optional so older saved reports load.
    var inspectionGuide: [InspectionStep]?

    /// False when there were no photos to grade (the backend then sends "Not graded").
    var isGraded: Bool { condition != "Not graded" }

    /// Where the report's numbers come from, under the report and on the PDF.
    static let sourcesNote = "Prices from similar past private-sale ads. Complaints and recalls from NHTSA and Transport Canada. An estimate, not a mechanical inspection."
}

/// One car someone is looking at, from the listing to the report.
struct CarCheck: Codable, Equatable, Identifiable {
    var id = UUID()
    var createdAt = Date()
    var listing = ListingDetails()
    var step: CheckStep = .listing
    var precheck: Precheck?
    var vin: String?
    var photosTaken = 0
    var report: Report?

    var isDone: Bool { report != nil }
}

/// One guided photo on the walk-around.
struct WalkAroundShot {
    enum Guide { case wide, circle }

    let name: String
    let tip: String
    let guide: Guide

    static let all: [WalkAroundShot] = [
        WalkAroundShot(name: "Front", tip: "Step back so the whole front fits.", guide: .wide),
        WalkAroundShot(name: "Back", tip: "Get both tail lights in the frame.", guide: .wide),
        WalkAroundShot(name: "Front left tire", tip: "Look for wear on the inside edge.", guide: .circle),
        WalkAroundShot(name: "Left side", tip: "Look along the panels for ripples.", guide: .wide),
        WalkAroundShot(name: "Right side", tip: "Check the gaps between panels.", guide: .wide),
        WalkAroundShot(name: "Dashboard", tip: "Engine running, so the odometer and warning lights show.", guide: .wide),
        WalkAroundShot(name: "Engine bay", tip: "Look for leaks and fresh grime.", guide: .wide),
        WalkAroundShot(name: "Interior", tip: "Seats, roof lining and pedals.", guide: .wide),
    ]
}
