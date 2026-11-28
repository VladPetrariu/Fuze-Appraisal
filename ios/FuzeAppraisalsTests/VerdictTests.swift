import Testing
@testable import FuzeAppraisals

struct VerdictTests {
    @Test(arguments: [
        (6_799, Verdict.suspiciouslyLow),
        (6_800, .great),
        (6_801, .great),
        (7_599, .great),
        (7_600, .fair),
        (7_601, .fair),
        (8_699, .fair),
        (8_700, .fair),
        (8_701, .high),
        (9_399, .high),
        (9_400, .high),
        (9_401, .overpriced),
    ])
    func classifiesPricesAroundThresholds(asking: Int, expected: Verdict) {
        let precheck = MockData.focusPrecheck
        #expect(Verdict(asking: asking, range: precheck.range) == expected)
        #expect(precheck.verdict(for: asking) == expected)
    }
}
