import Foundation
import UIKit

/// The walk-around photos, kept on the phone only: one JPEG per shot at
/// `Documents/Photos/<check id>/<shot index>.jpg`, where the index is the shot's place in
/// `WalkAroundShot.all`. A skipped shot has no file. The same folder holds `listing.jpg`, the
/// square thumbnail cut from the ad's screenshot (`ListingThumbnail`).
///
/// Every function is safe to call off the main thread.
enum PhotoStore {
    /// A saved photo's longest side, in pixels. Smaller photos are never scaled up.
    static let maxLongEdge: CGFloat = 1600
    static let jpegQuality: CGFloat = 0.7

    /// Scales the photo so its long edge is at most 1600 px, encodes it as a JPEG at quality 0.7
    /// and writes it to `Documents/Photos/<checkID>/<index>.jpg`, replacing any photo already
    /// there and creating the folder.
    static func save(_ image: UIImage, checkID: UUID, index: Int) throws {
        guard WalkAroundShot.all.indices.contains(index) else { throw CocoaError(.fileWriteInvalidFileName) }
        guard let data = jpeg(from: image) else { throw CocoaError(.fileWriteUnknown) }
        try FileManager.default.createDirectory(at: folder(checkID), withIntermediateDirectories: true)
        try data.write(to: fileURL(checkID: checkID, index: index), options: .atomic)
    }

    /// The saved photo for one shot, or nil when that shot was skipped or not taken yet.
    static func image(checkID: UUID, index: Int) -> UIImage? {
        UIImage(contentsOfFile: fileURL(checkID: checkID, index: index).path())
    }

    /// Whether a photo is saved for this shot.
    static func hasPhoto(checkID: UUID, index: Int) -> Bool {
        FileManager.default.fileExists(atPath: fileURL(checkID: checkID, index: index).path())
    }

    /// Writes the thumbnail cut from the ad's screenshot to `Documents/Photos/<checkID>/listing.jpg`,
    /// replacing any thumbnail already there and creating the folder.
    static func saveListingThumbnail(_ image: UIImage, checkID: UUID) throws {
        guard let data = image.jpegData(compressionQuality: jpegQuality) else { throw CocoaError(.fileWriteUnknown) }
        try FileManager.default.createDirectory(at: folder(checkID), withIntermediateDirectories: true)
        try data.write(to: listingThumbnailURL(checkID), options: .atomic)
    }

    /// The thumbnail cut from the ad's screenshot, or nil when the check has none.
    static func listingThumbnail(checkID: UUID) -> UIImage? {
        UIImage(contentsOfFile: listingThumbnailURL(checkID).path())
    }

    /// The JPEG bytes of every shot, always one entry per shot in `WalkAroundShot.all` order. A
    /// skipped shot is empty `Data()`, so positions never shift.
    static func allData(checkID: UUID) -> [Data] {
        WalkAroundShot.all.indices.map { index in
            (try? Data(contentsOf: fileURL(checkID: checkID, index: index))) ?? Data()
        }
    }

    /// Removes the check's photo folder and everything in it.
    static func deleteAll(checkID: UUID) {
        try? FileManager.default.removeItem(at: folder(checkID))
    }

    // MARK: - Files

    private static func folder(_ checkID: UUID) -> URL {
        URL.documentsDirectory.appending(path: "Photos", directoryHint: .isDirectory)
            .appending(path: checkID.uuidString, directoryHint: .isDirectory)
    }

    private static func fileURL(checkID: UUID, index: Int) -> URL {
        folder(checkID).appending(path: "\(index).jpg", directoryHint: .notDirectory)
    }

    private static func listingThumbnailURL(_ checkID: UUID) -> URL {
        folder(checkID).appending(path: "listing.jpg", directoryHint: .notDirectory)
    }

    /// The image as an upright JPEG with its long edge at most `maxLongEdge` pixels.
    private static func jpeg(from image: UIImage) -> Data? {
        let pixels = CGSize(width: image.size.width * image.scale, height: image.size.height * image.scale)
        let longEdge = max(pixels.width, pixels.height)
        guard longEdge > 0 else { return nil }
        let factor = min(1, maxLongEdge / longEdge)
        if factor == 1, image.imageOrientation == .up, image.cgImage != nil {
            return image.jpegData(compressionQuality: jpegQuality)
        }
        let size = CGSize(width: max(1, (pixels.width * factor).rounded()), height: max(1, (pixels.height * factor).rounded()))
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        format.opaque = true
        let resized = UIGraphicsImageRenderer(size: size, format: format).image { _ in
            image.draw(in: CGRect(origin: .zero, size: size))
        }
        return resized.jpegData(compressionQuality: jpegQuality)
    }
}
