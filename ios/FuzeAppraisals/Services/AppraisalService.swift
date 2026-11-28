import Foundation

/// The three calls the backend answers: read the listing screenshot, price the listing and list
/// what to check, then grade the photos and write the report.
///
/// The prototype uses `MockAppraisalService`. Wiring the FastAPI backend means writing one more
/// type that conforms to this protocol; no screen changes.
protocol AppraisalService {
    /// POST /v1/listing/read
    func readListing(screenshot: Data) async throws -> ListingDetails
    /// POST /v1/precheck
    func precheck(for listing: ListingDetails) async throws -> Precheck
    /// POST /v1/appraisal. `photos` is `PhotoStore.allData(checkID:)`: one JPEG per walk-around
    /// shot in `WalkAroundShot.all` order, empty `Data()` for a skipped shot.
    func appraise(_ check: CarCheck, photos: [Data]) async throws -> Report
}

/// Canned answers with realistic waits, so the flow feels like the real thing.
struct MockAppraisalService: AppraisalService {
    /// Prototype switch (Account sheet): makes the next report show an odometer red flag.
    var simulateRedFlag = false
    var simulatedError: AppraisalError? = nil

    func readListing(screenshot: Data) async throws -> ListingDetails {
        try await Task.sleep(for: .seconds(1.2))
        if let simulatedError { throw simulatedError }
        return MockData.focusListing
    }

    func precheck(for listing: ListingDetails) async throws -> Precheck {
        try await Task.sleep(for: .seconds(0.8))
        if let simulatedError { throw simulatedError }
        return MockData.precheck(for: listing)
    }

    /// Ignores the photos: the sample report is the same either way.
    func appraise(_ check: CarCheck, photos: [Data]) async throws -> Report {
        try await Task.sleep(for: .seconds(3.6))
        if let simulatedError { throw simulatedError }
        return simulateRedFlag ? MockData.reportWithRedFlag(for: check) : MockData.report(for: check)
    }
}
