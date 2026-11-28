import Foundation
import Testing
@testable import FuzeAppraisals

struct CheckStoreTests {
    @Test
    func deletesOnlyTheRequestedCheckAndPreservesOrderAfterReload() throws {
        try withTestDirectory { directory in
            let file = directory.appending(path: "checks.json")
            let checks = [CarCheck(), CarCheck(), CarCheck()]
            try JSONEncoder().encode(checks).write(to: file)
            let store = CheckStore(fileURL: file)

            try store.delete(id: checks[1].id)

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
            let store = CheckStore(fileURL: file)

            let before = try Data(contentsOf: file)
            try store.delete(id: UUID())
            #expect(try Data(contentsOf: file) == before)
            try store.delete(id: check.id)
            let after = try Data(contentsOf: file)
            try store.delete(id: check.id)

            #expect(try Data(contentsOf: file) == after)
            #expect(store.checks == [other])
        }
    }

    @Test
    func failedWriteLeavesChecksInMemoryAndAllowsRetry() throws {
        try withTestDirectory { directory in
            let unavailableDirectory = directory.appending(path: "checks")
            let file = unavailableDirectory.appending(path: "checks.json")
            let store = CheckStore(fileURL: file)
            let before = store.checks
            let check = try #require(before.first)

            #expect(throws: (any Error).self) {
                try store.delete(id: check.id)
            }
            #expect(store.checks == before)
            #expect(!FileManager.default.fileExists(atPath: file.path))

            try FileManager.default.createDirectory(at: unavailableDirectory, withIntermediateDirectories: false)
            try store.delete(id: check.id)
            #expect(CheckStore(fileURL: file).checks == Array(before.dropFirst()))
        }
    }

    private func withTestDirectory(_ body: (URL) throws -> Void) throws {
        let manager = FileManager.default
        let directory = manager.temporaryDirectory.appending(path: UUID().uuidString)
        try manager.createDirectory(at: directory, withIntermediateDirectories: false)
        defer { try? manager.removeItem(at: directory) }
        try body(directory)
    }
}
