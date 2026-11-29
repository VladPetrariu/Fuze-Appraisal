import UIKit

/// The picture a check shows on Home and in the report's header: the car photo cut from the
/// listing screenshot, else the front walk-around photo, else the bundled photo of a sample
/// check. Nil means the car symbol. Safe to call off the main thread.
enum CheckThumbnail {
    static func image(for check: CarCheck, side: CGFloat) -> UIImage? {
        let size = CGSize(width: side, height: side)
        if let listing = PhotoStore.listingThumbnail(checkID: check.id) {
            return listing.preparingThumbnail(of: size) ?? listing
        }
        if let front = PhotoStore.image(checkID: check.id, index: 0) {
            return front.preparingThumbnail(of: size)
        }
        if let name = MockData.sampleImageName(for: check), let sample = UIImage(named: name) {
            return sample.preparingThumbnail(of: size) ?? sample
        }
        return nil
    }
}
