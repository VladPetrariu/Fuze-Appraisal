import CoreGraphics
import Foundation
import Testing
#if canImport(UIKit)
import UIKit
#endif
@testable import FuzeAppraisals

struct ThumbnailTests {
    // MARK: - Cutting the car out of a listing screenshot

    @Test
    func cropsASquareAroundTheSalientObject() {
        // A wide car photo near the top of a portrait screenshot: as wide as the photo, centred on it.
        let crop = ListingThumbnail.squareCrop(
            around: CGRect(x: 100, y: 300, width: 800, height: 500),
            in: CGSize(width: 1000, height: 2000)
        )
        #expect(crop == CGRect(x: 100, y: 150, width: 800, height: 800))
    }

    @Test
    func keepsTheCropInsideThePictureAndAtLeastAThirdOfItsShortSide() {
        // A small object in the top right corner.
        let crop = ListingThumbnail.squareCrop(
            around: CGRect(x: 900, y: 0, width: 100, height: 100),
            in: CGSize(width: 1000, height: 1000)
        )
        #expect(crop == CGRect(x: 666, y: 0, width: 333, height: 333))
    }

    @Test
    func fallsBackToWhereAListingPhotoUsuallyIs() {
        // 80% of the width, centred 28% of the way down an iPhone screenshot.
        let crop = ListingThumbnail.squareCrop(around: nil, in: CGSize(width: 1179, height: 2556))
        #expect(crop == CGRect(x: 117, y: 244, width: 943, height: 943))
    }

    @Test
    func searchesOnlyTheTopOfAPortraitScreenshot() {
        #expect(ListingThumbnail.searchArea(for: CGSize(width: 1179, height: 2556)) == CGRect(x: 0, y: 0.45, width: 1, height: 0.55))
        #expect(ListingThumbnail.searchArea(for: CGSize(width: 1000, height: 750)) == CGRect(x: 0, y: 0, width: 1, height: 1))
    }

    @Test
    func convertsAVisionBoxInsideItsSearchAreaToPixels() {
        // Vision gives the box within the search area (here the top half), origin at the bottom left.
        let rect = ListingThumbnail.pixelRect(
            CGRect(x: 0.25, y: 0.5, width: 0.5, height: 0.5),
            in: CGRect(x: 0, y: 0.5, width: 1, height: 0.5),
            size: CGSize(width: 1000, height: 2000)
        )
        #expect(rect == CGRect(x: 250, y: 0, width: 500, height: 500))
    }

    @Test
    func fallsBackToTheMiddleOfALandscapePicture() {
        let crop = ListingThumbnail.squareCrop(around: nil, in: CGSize(width: 1000, height: 750))
        #expect(crop == CGRect(x: 125, y: 0, width: 750, height: 750))
    }

    #if canImport(UIKit)
    @Test
    func makesASquareThumbnailFromAScreenshot() throws {
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let screenshot = UIGraphicsImageRenderer(size: CGSize(width: 390, height: 844), format: format).image { context in
            UIColor.white.setFill()
            context.fill(CGRect(x: 0, y: 0, width: 390, height: 844))
            UIColor.darkGray.setFill()
            context.fill(CGRect(x: 0, y: 90, width: 390, height: 300))
        }
        let thumbnail = try #require(ListingThumbnail.make(from: screenshot))
        #expect(thumbnail.size.width * thumbnail.scale == ListingThumbnail.side)
        #expect(thumbnail.size.height * thumbnail.scale == ListingThumbnail.side)
    }
    #endif

    // MARK: - Sample checks

    @Test
    func matchesEachSampleCheckToItsBundledPhoto() {
        let names = MockData.sampleChecks.map(MockData.sampleImageName(for:))
        #expect(names == ["SampleFocus", "SampleCivic", "SampleOutback"])
    }

    @Test
    func givesNoSamplePhotoToAnotherCarOfTheSameModel() {
        var check = CarCheck()
        check.listing = MockData.civicListing
        check.listing.kilometres = 120_000
        #expect(MockData.sampleImageName(for: check) == nil)
    }

    #if canImport(UIKit)
    @Test
    func bundlesAPhotoForEverySampleCheck() throws {
        for check in MockData.sampleChecks {
            let name = try #require(MockData.sampleImageName(for: check))
            #expect(UIImage(named: name) != nil)
        }
    }
    #endif
}
