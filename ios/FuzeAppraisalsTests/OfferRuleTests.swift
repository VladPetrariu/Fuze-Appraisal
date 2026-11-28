import Testing
@testable import FuzeAppraisals

struct OfferRuleTests {
    private var focusCheck: CarCheck {
        CarCheck(listing: MockData.focusListing, precheck: MockData.focusPrecheck)
    }

    @Test
    func offerUsesLowerQuartileAndReportShowsPrivateRange() {
        let report = MockData.report(for: focusCheck)
        #expect(report.offer == 7_600)
        #expect(report.privateLow == 7_600)
        #expect(report.privateHigh == 8_700)
    }

    @Test
    func offerDoesNotExceedAskingPrice() {
        var check = focusCheck
        check.listing.askingPrice = 7_000
        #expect(MockData.report(for: check).offer == 7_000)
    }

    @Test
    func odometerRedFlagRemovesOfferAndLeadsInspectionGuide() {
        let report = MockData.reportWithRedFlag(for: focusCheck)
        #expect(report.offer == nil)
        #expect(report.redFlag != nil)
        #expect(report.inspectionGuide?.first?.title == "Ask about the odometer before anything else")
    }

    @Test(arguments: [0, 8])
    func inspectionGuideCapsStepsAndPrioritizesPhotoFindings(photosTaken: Int) throws {
        var check = focusCheck
        check.photosTaken = photosTaken
        let guide = try #require(MockData.report(for: check).inspectionGuide)
        #expect(guide.count <= 5)
        if photosTaken == 8 {
            #expect(guide.first?.source == .photos)
        }
    }
}
