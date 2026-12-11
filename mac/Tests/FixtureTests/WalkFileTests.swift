// Every walk file in `Walks/` reads, and has a step, so a thread's live walk
// fails here rather than on the owner's Mac.

import Foundation
import TestKit
import Testing

private let walksFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Walks")

private func walkFiles() -> [String] {
    let names = try? FileManager.default.contentsOfDirectory(atPath: walksFolder.path)
    return (names ?? []).filter { $0.hasSuffix(".json") }.sorted()
}

@Test func thereIsAWalk() {
    #expect(!walkFiles().isEmpty)
}

@Test(arguments: walkFiles()) func everyWalkFileReadsAndHasAStep(_ file: String) throws {
    let walk = try Walk(contentsOf: walksFolder.appendingPathComponent(file))
    #expect(!walk.steps.isEmpty)
}
