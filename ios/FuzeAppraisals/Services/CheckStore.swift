import Foundation
import Observation

/// Every check on this phone, newest first. Saved as JSON in the app's documents folder;
/// nothing here leaves the device.
@Observable
final class CheckStore {
    private(set) var checks: [CarCheck] = []

    private let fileURL: URL
    private let deletePhotos: (UUID) -> Void

    convenience init(fileName: String = "checks.json") {
        self.init(fileURL: URL.documentsDirectory.appending(path: fileName))
    }

    init(fileURL: URL, deletePhotos: @escaping (UUID) -> Void = PhotoStore.deleteAll(checkID:)) {
        self.fileURL = fileURL
        self.deletePhotos = deletePhotos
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

    /// Removes exactly the requested check after its new list is saved.
    func delete(id: UUID) throws {
        guard checks.contains(where: { $0.id == id }) else { return }
        let remaining = checks.filter { $0.id != id }
        try persist(remaining)
        checks = remaining
        deletePhotos(id)
    }

    func loadSamples() {
        checks = MockData.sampleChecks
        persist()
    }

    func removeAll() throws {
        let removed = checks
        try persist([])
        checks = []
        for check in removed {
            deletePhotos(check.id)
        }
    }

    private func persist() {
        do {
            try persist(checks)
        } catch {
            assertionFailure("Couldn't save checks: \(error)")
        }
    }

    private func persist(_ checks: [CarCheck]) throws {
        try JSONEncoder().encode(checks).write(to: fileURL, options: .atomic)
    }
}
