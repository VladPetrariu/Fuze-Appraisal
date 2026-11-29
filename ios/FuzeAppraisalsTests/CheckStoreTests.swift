import Foundation
import Testing
#if canImport(UIKit)
import UIKit
#endif
@testable import FuzeAppraisals

struct CheckStoreTests {
    @Test
    func deletesOnlyTheRequestedCheckAndPreservesOrderAfterReload() throws {
        try withTestDirectory { directory in
            let file = directory.appending(path: "checks.json")
            let checks = [CarCheck(), CarCheck(), CarCheck()]
            try JSONEncoder().encode(checks).write(to: file)
            var cleanedIDs: [UUID] = []
            let store = CheckStore(fileURL: file, deletePhotos: { cleanedIDs.append($0) })

            try store.delete(id: checks[1].id)

            #expect(cleanedIDs == [checks[1].id])

            #expect(store.checks == [checks[0], checks[2]])
            #expect(CheckStore(fileURL: file).checks == store.checks)
        }
    }

    @Test
    func deletingTheLastCheckPersistsAnEmptyArray() throws {
        try withTestDirectory { directory in
            let file = directory.appending(path: "checks.json")
            let check = CarCheck()
            try JSONEncoder().encode([check]).write(to: file)
            let store = CheckStore(fileURL: file)

            try store.delete(id: check.id)

            #expect(store.checks.isEmpty)
            #expect(CheckStore(fileURL: file).checks.isEmpty)
            #expect(try JSONDecoder().decode([CarCheck].self, from: Data(contentsOf: file)).isEmpty)
        }
    }

    @Test
    func deletingAnUnknownOrAlreadyDeletedIDLeavesTheFileUnchanged() throws {
        try withTestDirectory { directory in
            let file = directory.appending(path: "checks.json")
            let check = CarCheck()
            let other = CarCheck()
            try JSONEncoder().encode([check, other]).write(to: file)
            var cleanedIDs: [UUID] = []
            let store = CheckStore(fileURL: file, deletePhotos: { cleanedIDs.append($0) })

            let before = try Data(contentsOf: file)
            try store.delete(id: UUID())
            #expect(try Data(contentsOf: file) == before)
            try store.delete(id: check.id)
            let after = try Data(contentsOf: file)
            try store.delete(id: check.id)

            #expect(try Data(contentsOf: file) == after)
            #expect(store.checks == [other])
            #expect(cleanedIDs == [check.id])
        }
    }

    @Test
    func failedWriteLeavesChecksInMemoryAndAllowsRetry() throws {
        try withTestDirectory { directory in
            let unavailableDirectory = directory.appending(path: "checks")
            let file = unavailableDirectory.appending(path: "checks.json")
            var cleanedIDs: [UUID] = []
            let store = CheckStore(fileURL: file, deletePhotos: { cleanedIDs.append($0) })
            let before = store.checks
            let check = try #require(before.first)

            #expect(throws: (any Error).self) {
                try store.delete(id: check.id)
            }
            #expect(throws: (any Error).self) {
                try store.removeAll()
            }
            #expect(store.checks == before)
            #expect(cleanedIDs.isEmpty)
            #expect(!FileManager.default.fileExists(atPath: file.path))

            try FileManager.default.createDirectory(at: unavailableDirectory, withIntermediateDirectories: false)
            try store.delete(id: check.id)
            #expect(CheckStore(fileURL: file).checks == Array(before.dropFirst()))
            #expect(cleanedIDs == [check.id])
        }
    }

    @Test
    func bulkDeletionCleansOnlySavedCheckIDsAfterPersisting() throws {
        try withTestDirectory { directory in
            let file = directory.appending(path: "checks.json")
            let checks = [CarCheck(), CarCheck()]
            try JSONEncoder().encode(checks).write(to: file)
            var cleanedIDs: [UUID] = []
            let store = CheckStore(fileURL: file) { id in
                #expect(CheckStore(fileURL: file).checks.isEmpty)
                cleanedIDs.append(id)
            }

            try store.removeAll()

            #expect(store.checks.isEmpty)
            #expect(cleanedIDs == checks.map(\.id))
        }
    }

    #if canImport(UIKit)
    @Test
    @MainActor
    func removingChecksCleansRealPhotoFoldersAndPreservesUnrelatedFolders() throws {
        let target = CarCheck()
        let other = CarCheck()
        let unrelated = CarCheck()
        let withoutPhotos = CarCheck()
        let documentPhotos = URL.documentsDirectory.appending(path: "Photos")
        func folder(_ check: CarCheck) -> URL {
            documentPhotos.appending(path: check.id.uuidString)
        }
        defer {
            for check in [target, other, unrelated] {
                PhotoStore.deleteAll(checkID: check.id)
            }
        }
        let image = UIGraphicsImageRenderer(size: CGSize(width: 8, height: 8)).image { _ in }
        for check in [target, other, unrelated] {
            try PhotoStore.save(image, checkID: check.id, index: 0)
            #expect(PhotoStore.image(checkID: check.id, index: 0) != nil)
        }

        try withTestDirectory { directory in
            let file = directory.appending(path: "checks.json")
            try JSONEncoder().encode([target, other, withoutPhotos]).write(to: file)
            let store = CheckStore(fileURL: file)

            try store.delete(id: target.id)
            #expect(!FileManager.default.fileExists(atPath: folder(target).path))
            #expect(PhotoStore.hasPhoto(checkID: other.id, index: 0))
            #expect(PhotoStore.hasPhoto(checkID: unrelated.id, index: 0))

            try store.removeAll()
            #expect(!FileManager.default.fileExists(atPath: folder(other).path))
            #expect(PhotoStore.hasPhoto(checkID: unrelated.id, index: 0))
            #expect(CheckStore(fileURL: file).checks.isEmpty)
        }
    }
    #endif

    private func withTestDirectory(_ body: (URL) throws -> Void) throws {
        let manager = FileManager.default
        let directory = manager.temporaryDirectory.appending(path: UUID().uuidString)
        try manager.createDirectory(at: directory, withIntermediateDirectories: false)
        defer { try? manager.removeItem(at: directory) }
        try body(directory)
    }
}
