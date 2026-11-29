import UIKit
import Vision

/// Cuts a square picture of the car out of a listing screenshot, for the check's thumbnail.
///
/// Vision's objectness saliency finds the ad's photo, or the car in it, and the crop is a square
/// around that. On a portrait screenshot it only looks at the top 55%, where Marketplace and
/// Craigslist put the photo, so the title and price below can't win. When Vision finds nothing,
/// the crop sits where that photo usually is, or in the middle of any other picture.
enum ListingThumbnail {
    /// The saved thumbnail's side, in pixels: sharp at 120 points on a 3x screen.
    static let side: CGFloat = 360

    /// The square thumbnail, `side` pixels wide, or nil when the screenshot has no pixels.
    static func make(from screenshot: UIImage) -> UIImage? {
        guard let image = upright(screenshot) else { return nil }
        let crop = squareCrop(around: salientRect(in: image), in: CGSize(width: image.width, height: image.height))
        guard let cropped = image.cropping(to: crop) else { return nil }
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        format.opaque = true
        let size = CGSize(width: side, height: side)
        return UIGraphicsImageRenderer(size: size, format: format).image { _ in
            UIImage(cgImage: cropped).draw(in: CGRect(origin: .zero, size: size))
        }
    }

    /// The square to cut, in pixels from the top left, always inside the picture. Around `rect`
    /// when there is one: as wide as its long side, between a third of the picture's short side
    /// and all of it. Otherwise, on a portrait screenshot, 80% of its width centred 28% of the way
    /// down, where a listing's photo usually is; on anything else, the middle.
    static func squareCrop(around rect: CGRect?, in size: CGSize) -> CGRect {
        let shortSide = min(size.width, size.height)
        let side: CGFloat
        var origin: CGPoint
        if let rect, !rect.isEmpty {
            side = min(max(rect.width, rect.height, shortSide / 3), shortSide)
            origin = CGPoint(x: rect.midX - side / 2, y: rect.midY - side / 2)
        } else if isPortraitScreenshot(size) {
            side = shortSide * 0.8
            origin = CGPoint(x: (size.width - side) / 2, y: size.height * 0.28 - side / 2)
        } else {
            side = shortSide
            origin = CGPoint(x: (size.width - side) / 2, y: (size.height - side) / 2)
        }
        origin.x = min(max(origin.x, 0), size.width - side)
        origin.y = min(max(origin.y, 0), size.height - side)
        return CGRect(
            x: origin.x.rounded(.down), y: origin.y.rounded(.down),
            width: side.rounded(.down), height: side.rounded(.down)
        )
    }

    /// The largest object Vision's objectness saliency finds in `searchArea`, in pixels from the
    /// top left, or nil.
    static func salientRect(in image: CGImage) -> CGRect? {
        let size = CGSize(width: image.width, height: image.height)
        let area = searchArea(for: size)
        let request = VNGenerateObjectnessBasedSaliencyImageRequest()
        request.regionOfInterest = area
        guard (try? VNImageRequestHandler(cgImage: image, options: [:]).perform([request])) != nil,
              let objects = request.results?.first?.salientObjects,
              let largest = objects.max(by: { $0.boundingBox.width * $0.boundingBox.height < $1.boundingBox.width * $1.boundingBox.height })
        else { return nil }
        return pixelRect(largest.boundingBox, in: area, size: size)
    }

    /// Where Vision looks, as Vision writes rects (0 to 1, origin at the bottom left): the top 55%
    /// of a portrait screenshot, or the whole of any other picture.
    static func searchArea(for size: CGSize) -> CGRect {
        isPortraitScreenshot(size) ? CGRect(x: 0, y: 0.45, width: 1, height: 0.55) : CGRect(x: 0, y: 0, width: 1, height: 1)
    }

    /// A Vision box, given within `area` (which is how Vision reports results for a region of
    /// interest), in pixels from the top left of a picture of `size`.
    static func pixelRect(_ box: CGRect, in area: CGRect, size: CGSize) -> CGRect {
        let x = area.minX + box.minX * area.width
        let y = area.minY + box.minY * area.height
        let width = box.width * area.width
        let height = box.height * area.height
        return CGRect(x: x * size.width, y: (1 - y - height) * size.height, width: width * size.width, height: height * size.height)
    }

    private static func isPortraitScreenshot(_ size: CGSize) -> Bool { size.height > size.width * 1.2 }

    /// The screenshot's pixels the right way up.
    private static func upright(_ image: UIImage) -> CGImage? {
        if image.imageOrientation == .up, let cgImage = image.cgImage { return cgImage }
        let format = UIGraphicsImageRendererFormat()
        format.scale = image.scale
        return UIGraphicsImageRenderer(size: image.size, format: format).image { _ in image.draw(at: .zero) }.cgImage
    }
}
