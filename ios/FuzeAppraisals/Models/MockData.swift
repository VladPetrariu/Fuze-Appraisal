import Foundation

/// Canned answers for Sample data mode (`MockAppraisalService`), the sample checks on Home and the
/// unit tests. Live server mode never uses them.
///
/// The prices are samples. The complaint and recall counts are real NHTSA figures, checked on
/// November 27, 2026: 2014 Focus (2,661 complaints, 1,597 powertrain, 12 recalls), 2016 Civic
/// (1,084, steering 447, 5 recalls), 2015 Outback (510, visibility and wipers 130, 5 recalls),
/// 2015 F-150 (no complaint records found, 14 recalls). The VINs are made up, with valid check digits.
enum MockData {
    static let demoVIN = "1FADP3F26EL999999"

    static let focusListing = ListingDetails(
        year: 2014, make: "Ford", model: "Focus", trim: "SE",
        kilometres: 128_000, askingPrice: 8_400, seller: "Private", location: "Kelowna, BC"
    )

    static let civicListing = ListingDetails(
        year: 2016, make: "Honda", model: "Civic", trim: "LX",
        kilometres: 96_000, askingPrice: 15_200, seller: "Private", location: "Kelowna, BC"
    )

    static let outbackListing = ListingDetails(
        year: 2015, make: "Subaru", model: "Outback", trim: "2.5i",
        kilometres: 152_000, askingPrice: 21_500, seller: "Dealer", location: "West Kelowna, BC"
    )

    static let standardChecks = [
        StandardCheck(symbol: "circle.circle", title: "Tires", detail: "Even wear across each tire, and plenty of tread."),
        StandardCheck(symbol: "magnifyingglass", title: "Rust", detail: "Wheel arches, rocker panels and under the doors."),
        StandardCheck(symbol: "drop", title: "Fluids", detail: "Clean oil on the dipstick, no drips underneath."),
        StandardCheck(symbol: "gauge.with.needle", title: "Warning lights", detail: "All lights go out once the engine is running."),
    ]

    static let focusPrecheck = Precheck(
        range: PriceRange(p10: 6_800, p25: 7_600, p50: 8_100, p75: 8_700, p90: 9_400),
        comparableCount: 1_240,
        pastAds: [
            PastAd(title: "2014 Focus SE", kilometres: 121_000, price: 8_050),
            PastAd(title: "2015 Focus SE", kilometres: 140_000, price: 7_400),
            PastAd(title: "2013 Focus Titanium", kilometres: 115_000, price: 8_300),
        ],
        complaints: ComplaintSummary(total: 2_661, topArea: "powertrain", topAreaCount: 1_597),
        recalls: 12,
        testDrive: [
            "Pull away gently from a stop. Does it shudder or hesitate?",
            "Drive in stop-and-go traffic for a few minutes.",
        ],
        questions: ["Has the transmission or clutch been repaired?", "Any accidents?", "Do you have service records?"],
        standardChecks: standardChecks
    )

    static let focusSTPrecheck = Precheck(
        range: PriceRange(p10: 8_900, p25: 10_400, p50: 12_300, p75: 14_200, p90: 15_800),
        comparableCount: 6,
        pastAds: [
            PastAd(title: "2014 Focus ST", kilometres: 88_000, price: 13_200),
            PastAd(title: "2013 Focus ST", kilometres: 120_000, price: 10_900),
        ],
        complaints: focusPrecheck.complaints,
        recalls: 12,
        testDrive: focusPrecheck.testDrive,
        questions: focusPrecheck.questions,
        standardChecks: standardChecks
    )

    static let civicPrecheck = Precheck(
        range: PriceRange(p10: 13_000, p25: 13_900, p50: 14_800, p75: 16_100, p90: 17_500),
        comparableCount: 2_310,
        pastAds: [
            PastAd(title: "2016 Civic LX", kilometres: 92_000, price: 14_600),
            PastAd(title: "2017 Civic LX", kilometres: 110_000, price: 15_300),
            PastAd(title: "2015 Civic EX", kilometres: 99_000, price: 14_100),
        ],
        complaints: ComplaintSummary(total: 1_084, topArea: "steering", topAreaCount: 447),
        recalls: 5,
        testDrive: [
            "Turn the wheel all the way each way while parked. Any clicks or stiffness?",
            "Check that the air conditioning blows cold.",
        ],
        questions: ["Has the steering been repaired?", "Any accidents?", "Do you have service records?"],
        standardChecks: standardChecks
    )

    static let outbackPrecheck = Precheck(
        range: PriceRange(p10: 14_000, p25: 15_000, p50: 16_200, p75: 17_500, p90: 19_000),
        comparableCount: 980,
        pastAds: [
            PastAd(title: "2015 Outback 2.5i", kilometres: 160_000, price: 15_900),
            PastAd(title: "2014 Outback 2.5i", kilometres: 148_000, price: 15_200),
        ],
        complaints: ComplaintSummary(total: 510, topArea: "visibility and wipers", topAreaCount: 130),
        recalls: 5,
        testDrive: [
            "Run the wipers and look for cracks in the windshield.",
            "Try every window and the rear camera.",
        ],
        questions: ["Has the windshield been replaced?", "Any accidents?", "Do you have service records?"],
        standardChecks: standardChecks
    )

    static let f150Precheck = Precheck(
        range: PriceRange(p10: 15_500, p25: 17_800, p50: 19_200, p75: 21_000, p90: 23_500),
        comparableCount: 860,
        pastAds: [
            PastAd(title: "2015 F-150 XLT", kilometres: 171_000, price: 18_900),
            PastAd(title: "2016 F-150 XLT", kilometres: 150_000, price: 21_400),
        ],
        complaints: nil,
        recalls: 14,
        testDrive: [],
        questions: ["Any accidents?", "Do you have service records?"],
        standardChecks: standardChecks
    )

    /// Picks the canned answer that best fits what the ad says.
    static func precheck(for listing: ListingDetails) -> Precheck {
        if listing.model.lowercased().contains("f-150") || listing.model.lowercased().contains("f150") {
            return f150Precheck
        }
        if listing.trim.uppercased() == "ST" { return focusSTPrecheck }
        switch listing.make.lowercased() {
        case "honda": return civicPrecheck
        case "subaru": return outbackPrecheck
        default: return focusPrecheck
        }
    }

    /// A sample report shaped like the backend's. The VIN check digit is real: it uses the VIN from
    /// step 5. The sample trade-in range is a fixed share of the sample range (78% of P25 to 77% of
    /// P75); Live server reports get theirs from the backend.
    static func report(for check: CarCheck) -> Report {
        let precheck = check.precheck ?? focusPrecheck
        let asking = check.listing.askingPrice ?? precheck.range.p50
        let kilometres = check.listing.kilometres ?? 0
        let vinIsValid = check.vin.map(VINValidator.isValid) ?? false

        var checks = [
            vinIsValid
                ? CheckItem(state: .passed, title: "VIN matches the ad", detail: "Check digit is valid")
                : CheckItem(state: .failed, title: "VIN doesn't add up", detail: "Scan it again before you go further"),
            CheckItem(state: .passed, title: "Odometer matches the ad", detail: "Photo reads \(Format.km(kilometres + 140))"),
        ]
        if precheck.recalls > 0 {
            checks.append(CheckItem(state: .warning, title: "\(Format.count(precheck.recalls, "recall")) on this model", detail: "Ask for proof the work was done"))
        }

        return Report(
            offer: min(precheck.range.p25, asking),
            privateLow: precheck.range.p25,
            privateHigh: precheck.range.p75,
            tradeInLow: Format.hundreds(Double(precheck.range.p25) * 0.78),
            tradeInHigh: Format.hundreds(Double(precheck.range.p75) * 0.77),
            condition: "Good",
            checks: checks,
            similarCars: similarCars(for: check.listing),
            redFlag: nil,
            inspectionGuide: inspectionGuide(for: check)
        )
    }

    /// The same report when the odometer photo disagrees with the ad.
    static func reportWithRedFlag(for check: CarCheck) -> Report {
        var report = report(for: check)
        let adKilometres = check.listing.kilometres ?? 128_000
        let photoKilometres = adKilometres + 20_200
        report.offer = nil
        report.redFlag = RedFlag(
            title: "Odometer doesn't match the ad",
            detail: "The photo reads \(Format.km(photoKilometres)). The ad says \(Format.km(adKilometres)).",
            photoKilometres: photoKilometres,
            repricedLow: Format.hundreds(Double(report.privateLow) * 0.92),
            repricedHigh: Format.hundreds(Double(report.privateHigh) * 0.92)
        )
        report.checks.removeAll { $0.title.hasPrefix("Odometer") }
        report.checks.insert(
            CheckItem(state: .failed, title: "Odometer doesn't match", detail: "\(Format.km(photoKilometres - adKilometres)) more than the ad"),
            at: 0
        )
        report.inspectionGuide = inspectionGuide(for: check, odometerFlag: report.redFlag)
        return report
    }

    /// A sample inspection guide in the backend's order: anything the photos showed first, then
    /// this model's most complained-about area, recalls and standard checks. At most five steps.
    /// The tire finding stands in for real photo grading.
    static func inspectionGuide(for check: CarCheck, odometerFlag: RedFlag? = nil) -> [InspectionStep] {
        let precheck = check.precheck ?? focusPrecheck
        var steps: [InspectionStep] = []

        if let flag = odometerFlag {
            steps.append(InspectionStep(
                source: .photos,
                title: "Ask about the odometer before anything else",
                detail: "Ask for service records that show the kilometres over time. If they don't line up, walk away.",
                reason: flag.detail
            ))
        }
        if check.photosTaken > 0 {
            steps.append(InspectionStep(
                source: .photos,
                title: "Look closely at the front left tire",
                detail: "Your photo shows wear on the inside edge. Check the other three, and ask when the alignment was last done.",
                reason: "From your walk-around photos."
            ))
        }
        if let complaints = precheck.complaints {
            let test = modelTest(for: complaints.topArea, fallback: precheck.testDrive)
            steps.append(InspectionStep(
                source: .model,
                title: test.title,
                detail: test.detail,
                reason: "\(Format.number(complaints.topAreaCount)) of \(Format.number(complaints.total)) owner complaints about the \(check.listing.shortTitle) are about the \(complaints.topArea)."
            ))
        } else {
            for standard in precheck.standardChecks.filter({ $0.title != "Tires" }).prefix(2) {
                steps.append(InspectionStep(
                    source: .standard,
                    title: standard.title,
                    detail: standard.detail,
                    reason: "No complaint records were found for this model, which can mean missing records."
                ))
            }
        }
        if precheck.recalls > 0 {
            steps.append(InspectionStep(
                source: .recall,
                title: "Ask for proof of the recall work",
                detail: "Ask for the dealer receipts, or look the VIN up on the maker's recall page.",
                reason: "\(Format.count(precheck.recalls, "recall")) \(precheck.recalls == 1 ? "covers" : "cover") this model in NHTSA's records."
            ))
        }
        steps.append(InspectionStep(
            source: .standard,
            title: "Start it from cold",
            detail: "Ask the seller not to warm it up before you arrive. Listen for rattles at start-up and watch the warning lights.",
            reason: "A standard check for any used car."
        ))
        steps.append(InspectionStep(
            source: .standard,
            title: "Look underneath and check the fluids",
            detail: "Look for drips where it was parked, and clean oil on the dipstick.",
            reason: "A standard check for any used car."
        ))
        return Array(steps.prefix(5))
    }

    /// A test-drive check written for the area owners complain about most.
    private static func modelTest(for area: String, fallback: [String]) -> (title: String, detail: String) {
        switch area {
        case "powertrain":
            return ("Test the transmission", "Pull away gently from a stop several times, then drive in stop-and-go traffic. Feel for shudder or hesitation.")
        case "steering":
            return ("Test the steering", "Turn the wheel all the way each way while parked, then on a slow drive. Listen for clicks and feel for stiffness.")
        case "visibility and wipers":
            return ("Check the windshield and wipers", "Run the wipers at every speed and look along the windshield for cracks.")
        default:
            return ("Test what owners complain about", fallback.joined(separator: " "))
        }
    }

    static func similarCars(for listing: ListingDetails) -> [String] {
        if listing.isTruck { return ["2015 Ram 1500 SLT", "2014 Chevrolet Silverado LT"] }
        switch listing.make.lowercased() {
        case "honda": return ["2016 Mazda3 GS", "2017 Toyota Corolla LE", "2016 Hyundai Elantra GL"]
        case "subaru": return ["2015 Toyota RAV4 LE", "2016 Mazda CX-5 GS", "2015 Honda CR-V LX"]
        default: return ["2013 Mazda3 GS", "2013 Hyundai Elantra GL", "2012 Honda Civic LX"]
        }
    }

    /// Three sample checks, shown on Home on first launch and from Account → Show the sample checks.
    static var sampleChecks: [CarCheck] {
        let now = Date()
        let focus = CarCheck(
            createdAt: now, listing: focusListing, step: .vin, precheck: focusPrecheck
        )

        var civic = CarCheck(
            createdAt: now.addingTimeInterval(-3 * 86_400),
            listing: civicListing,
            step: .report, precheck: civicPrecheck, vin: "2HGFC2F50GH999999", photosTaken: 8
        )
        civic.report = report(for: civic)

        var outback = CarCheck(
            createdAt: now.addingTimeInterval(-6 * 86_400),
            listing: outbackListing,
            step: .report, precheck: outbackPrecheck, vin: "4S4BSAAC4F3999999", photosTaken: 8
        )
        outback.report = report(for: outback)

        return [focus, civic, outback]
    }

    /// The bundled photo of a sample check's car: SampleFocus, SampleCivic or SampleOutback in the
    /// asset catalog. Matched on the listing, not the check's id (new each time the samples load),
    /// so samples saved by an earlier build find their photos too.
    static func sampleImageName(for check: CarCheck) -> String? {
        let samples = [(focusListing, "SampleFocus"), (civicListing, "SampleCivic"), (outbackListing, "SampleOutback")]
        let listing = check.listing
        return samples.first { sample, _ in
            sample.year == listing.year && sample.make == listing.make && sample.model == listing.model
                && sample.kilometres == listing.kilometres && sample.askingPrice == listing.askingPrice
        }?.1
    }
}
