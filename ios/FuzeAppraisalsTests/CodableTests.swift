import Foundation
import Testing
@testable import FuzeAppraisals

struct CodableTests {
    @Test
    func reportRoundTripsThroughJSON() throws {
        let check = CarCheck(
            listing: MockData.focusListing,
            precheck: MockData.focusPrecheck,
            vin: MockData.demoVIN,
            photosTaken: 8
        )
        let report = MockData.report(for: check)
        let data = try JSONEncoder().encode(report)
        let decoded = try JSONDecoder().decode(Report.self, from: data)
        #expect(decoded == report)
    }

    @Test
    func checkItemRequiresID() {
        let data = Data(#"{"state":"passed","title":"VIN matches","detail":"Check digit is valid"}"#.utf8)
        do {
            _ = try JSONDecoder().decode(CheckItem.self, from: data)
            Issue.record("Expected decoding to fail because id is missing")
        } catch DecodingError.keyNotFound(let key, _) {
            #expect(key.stringValue == "id")
        } catch {
            Issue.record("Unexpected decoding error: \(error)")
        }
    }
}
