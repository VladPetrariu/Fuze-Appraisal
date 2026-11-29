import Testing
@testable import FuzeAppraisals

struct VINValidatorTests {
    @Test
    func focusVIN() {
        let vin = "1FADP3F26EL999999"
        #expect(MockData.demoVIN == vin)
        #expect(VINValidator.isValid(vin))
        #expect(VINValidator.checkDigit(for: vin) == "6")
        #expect(VINValidator.modelYear(vin) == 2014)
        #expect(VINValidator.make(vin) == "Ford")
    }

    @Test(arguments: [
        ("2HGFC2F50GH999999", 2016, "Honda"),
        ("4S4BSAAC4F3999999", 2015, "Subaru"),
    ])
    func recognizedMakeAndYear(vin: String, year: Int, make: String) {
        #expect(VINValidator.isValid(vin))
        #expect(VINValidator.modelYear(vin) == year)
        #expect(VINValidator.make(vin) == make)
    }

    @Test
    func xCheckDigitAndEarlierYearCycle() {
        let vin = "1M8GDM9AXKP042788"
        #expect(VINValidator.isValid(vin))
        #expect(VINValidator.checkDigit(for: vin) == "X")
        #expect(VINValidator.modelYear(vin) == 1989)
        #expect(VINValidator.make(vin) == nil)
    }

    @Test
    func rejectsIncorrectCheckDigit() {
        let vin = "1FADP3F27EL999999"
        #expect(!VINValidator.isValid(vin))
        #expect(VINValidator.checkDigit(for: vin) == "6")
    }

    @Test
    func rejectsProhibitedCharacter() {
        let vin = "1FADP3F26EL99999O"
        #expect(!VINValidator.isValid(vin))
        #expect(VINValidator.checkDigit(for: vin) == nil)
    }

    @Test
    func rejectsShortVIN() {
        let vin = "1FADP3F26EL99999"
        #expect(!VINValidator.isValid(vin))
        #expect(VINValidator.checkDigit(for: vin) == nil)
        #expect(VINValidator.modelYear(vin) == nil)
    }

    @Test
    func normalizesCaseWhitespaceAndHyphen() {
        let input = " 1fadp3f26-el999999 "
        #expect(VINValidator.normalized(input) == "1FADP3F26EL999999")
        #expect(VINValidator.isValid(input))
    }
}
