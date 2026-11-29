import Foundation

/// Replays bundled appraisal responses without a network connection.
struct RecordedAppraisalService: AppraisalService {
    func readListing(screenshot: Data) async throws -> ListingDetails {
        try await Task.sleep(for: .seconds(0.6))
        return try load("listing")
    }

    func precheck(for listing: ListingDetails) async throws -> Precheck {
        try await Task.sleep(for: .seconds(0.5))
        return try load("precheck")
    }

    func appraise(_ check: CarCheck, photos _: [Data]) async throws -> Report {
        try await Task.sleep(for: .seconds(2.5))
        return try load("report")
    }

    private func load<Value: Decodable>(_ name: String) throws -> Value {
        let bundle = Bundle.main
        let url = bundle.url(forResource: name, withExtension: "json")
            ?? bundle.url(forResource: name, withExtension: "json", subdirectory: "DemoData")
        let demoError = AppraisalError.server(
            message: "The demo data is missing or broken. Ask the lead to record it again."
        )
        guard let url else { throw demoError }

        do {
            let decoder = JSONDecoder()
            decoder.dateDecodingStrategy = .iso8601
            return try decoder.decode(Value.self, from: Data(contentsOf: url))
        } catch {
            throw demoError
        }
    }
}
