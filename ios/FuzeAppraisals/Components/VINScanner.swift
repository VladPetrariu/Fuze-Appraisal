import AVFoundation
import SwiftUI
import VisionKit

/// The live camera on the VIN step: VisionKit's DataScannerViewController reading text.
///
/// It hands back a VIN only when the text it reads holds exactly one 17-character VIN whose check
/// digit passes, and the same VIN came back in two reads in a row. Licence plates, stickers and a
/// VIN with one wrong character never get through.
struct VINScanner: UIViewControllerRepresentable {
    /// Scans while true. The VIN step pauses it once it has a valid VIN and while the typing alert is up.
    var isScanning: Bool
    /// Only text inside this rectangle, in the scanner's own coordinates, is read. Nil reads everything.
    var regionOfInterest: CGRect?
    let onVIN: (String) -> Void
    /// The camera stopped: the device can't scan, or camera access is off.
    let onUnavailable: () -> Void

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeUIViewController(context: Context) -> DataScannerViewController {
        let scanner = DataScannerViewController(
            recognizedDataTypes: [.text()],
            qualityLevel: .accurate,
            recognizesMultipleItems: true,
            isGuidanceEnabled: false,
            isHighlightingEnabled: true
        )
        scanner.delegate = context.coordinator
        return scanner
    }

    func updateUIViewController(_ scanner: DataScannerViewController, context: Context) {
        context.coordinator.parent = self
        if scanner.regionOfInterest != regionOfInterest {
            scanner.regionOfInterest = regionOfInterest
        }
        context.coordinator.setScanning(isScanning, on: scanner)
    }

    static func dismantleUIViewController(_ scanner: DataScannerViewController, coordinator: Coordinator) {
        scanner.stopScanning()
    }

    @MainActor
    final class Coordinator: NSObject, DataScannerViewControllerDelegate {
        var parent: VINScanner
        /// The VIN from the last read that had one. A second read of the same VIN accepts it.
        private var lastRead: String?

        init(_ parent: VINScanner) {
            self.parent = parent
        }

        func setScanning(_ wanted: Bool, on scanner: DataScannerViewController) {
            if wanted, !scanner.isScanning {
                lastRead = nil
                do {
                    try scanner.startScanning()
                } catch {
                    reportUnavailable()
                }
            } else if !wanted, scanner.isScanning {
                scanner.stopScanning()
            }
        }

        func dataScanner(_ dataScanner: DataScannerViewController, didAdd addedItems: [RecognizedItem], allItems: [RecognizedItem]) {
            read(addedItems, from: dataScanner)
        }

        func dataScanner(_ dataScanner: DataScannerViewController, didUpdate updatedItems: [RecognizedItem], allItems: [RecognizedItem]) {
            read(updatedItems, from: dataScanner)
        }

        func dataScanner(_ dataScanner: DataScannerViewController, becameUnavailableWithError error: DataScannerViewController.ScanningUnavailable) {
            reportUnavailable()
        }

        private func read(_ items: [RecognizedItem], from scanner: DataScannerViewController) {
            guard scanner.isScanning else { return }
            var vins = Set<String>()
            for item in items {
                if case .text(let text) = item {
                    vins.formUnion(VINScanner.vins(in: text.transcript))
                }
            }
            // Other text on screen changed: not a read of the VIN.
            guard !vins.isEmpty else { return }
            // Two different VINs at once: don't guess, wait for a cleaner read.
            guard vins.count == 1, let vin = vins.first else {
                lastRead = nil
                return
            }
            guard vin == lastRead else {
                lastRead = vin
                return
            }
            scanner.stopScanning()
            lastRead = nil
            parent.onVIN(vin)
        }

        private func reportUnavailable() {
            let onUnavailable = parent.onUnavailable
            // Called from inside a view update at times, so the change waits for the next turn.
            DispatchQueue.main.async { onUnavailable() }
        }
    }
}

// MARK: - Camera access

extension VINScanner {
    enum Availability {
        case ready
        /// The device can't run the scanner (it needs an A12 chip or later). Settings can't fix this.
        case unsupported
        /// Camera access is off or restricted for the app. The person can turn it on in Settings.
        case blocked
    }

    /// Whether the scanner can run, asking for camera access first if the app hasn't asked yet.
    @MainActor
    static func availability() async -> Availability {
        guard DataScannerViewController.isSupported else { return .unsupported }
        if AVCaptureDevice.authorizationStatus(for: .video) == .notDetermined {
            _ = await AVCaptureDevice.requestAccess(for: .video)
        }
        return DataScannerViewController.isAvailable ? .ready : .blocked
    }

    /// Why a scanner that was running stopped.
    @MainActor
    static var problem: Availability {
        DataScannerViewController.isSupported ? .blocked : .unsupported
    }
}

// MARK: - Finding a VIN in text

extension VINScanner {
    /// Digits and every letter except I, O and Q, which VINs never use.
    private static let vinCharacters = Set("ABCDEFGHJKLMNPRSTUVWXYZ0123456789")

    /// Every VIN with a valid check digit in a piece of recognised text.
    ///
    /// A word of exactly 17 characters is the clearest read, so those come first. Inside one, an
    /// I, O or Q can only be a misread 1, 0 or 0, and the check digit still has to pass after the
    /// swap. When no word qualifies, the text is normalized (uppercase, no spaces or dashes, so a VIN
    /// read with a gap in it still counts), cut wherever a character can't be in a VIN, and every
    /// 17-character stretch of what's left is tried. The label "VIN" is dropped first, since a VIN
    /// never contains it and the camera often reads it stuck to the number.
    static func vins(in transcript: String) -> Set<String> {
        let text = transcript.uppercased().replacingOccurrences(of: "VIN", with: " ")
        let words = text
            .split { !$0.isLetter && !$0.isNumber && $0 != "-" }
            .map { word in String(word.filter { $0 != "-" }.map(undoMisread)) }
        let whole = Set(words.filter { $0.count == 17 && VINValidator.isValid($0) })
        if !whole.isEmpty { return whole }

        var found = Set<String>()
        let runs = VINValidator.normalized(text).split { !vinCharacters.contains($0) }
        for run in runs where run.count >= 17 {
            let characters = Array(run)
            for start in 0...(characters.count - 17) {
                let candidate = String(characters[start..<(start + 17)])
                if VINValidator.isValid(candidate) {
                    found.insert(candidate)
                }
            }
        }
        return found
    }

    private static func undoMisread(_ character: Character) -> Character {
        switch character {
        case "I": return "1"
        case "O", "Q": return "0"
        default: return character
        }
    }
}
