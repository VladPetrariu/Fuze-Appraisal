import Foundation
import Observation

/// Every check on this phone, newest first. Saved as JSON in the app's documents folder;
/// nothing here leaves the device.
@Observable
final class CheckStore {
    private(set) var checks: [CarCheck] = []

    private let fileURL: URL

    init(fileName: String = "checks.json") {
        fileURL = URL.documentsDirectory.appending(path: fileName)
        if let data = try? Data(contentsOf: fileURL),
           let saved = try? JSONDecoder().decode([CarCheck].self, from: data) {
            checks = saved
        } else {
            checks = MockData.sampleChecks
        }
    }

    /// Adds the check, or replaces it if it's already saved.
    func save(_ check: CarCheck) {
        if let index = checks.firstIndex(where: { $0.id == check.id }) {
            checks[index] = check
        } else {
            checks.insert(check, at: 0)
        }
        persist()
    }

    func loadSamples() {
        checks = MockData.sampleChecks
        persist()
    }

    func removeAll() {
        checks = []
        persist()
    }

    private func persist() {
        do {
            try JSONEncoder().encode(checks).write(to: fileURL, options: .atomic)
        } catch {
            assertionFailure("Couldn't save checks: \(error)")
        }
    }
}
