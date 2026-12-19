// The trial app's fixture stepper and window sizes: the launch argument that
// names a folder, the fixtures found in it in name order, stepping on and
// back round the ends, and the sizes its menu offers.

import Foundation
import TestKit
import Testing

@Test func theFixturesArgumentNamesAFolderToStepThrough() {
    #expect(
        trialLaunch(["/made-up/Trial", "--fixtures", "/made-up/Fixtures"])
            == .fixtures(folder: "/made-up/Fixtures"))
    #expect(trialLaunch(["/made-up/Trial", "--fixtures"]) == .trialCopy)
    // One fixture still wins over a folder, as before the folder existed.
    #expect(
        trialLaunch(["/made-up/Trial", "--fixtures", "/made-up/F", "--fixture", "/made-up/a.json"])
            == .fixture(path: "/made-up/a.json"))
}

@Test func aFolderGivesItsFixturesInNameOrderWithTheFoldersInside() throws {
    let folder = FileManager.default.temporaryDirectory
        .appendingPathComponent("stepper-\(UUID().uuidString)", isDirectory: true)
    defer { try? FileManager.default.removeItem(at: folder) }
    let states = folder.appendingPathComponent("states", isDirectory: true)
    try FileManager.default.createDirectory(at: states, withIntermediateDirectories: true)
    for file in ["screens-Main.json", "notes.txt", "states/loading.json", "Chat.json"] {
        try Data("{}".utf8).write(to: folder.appendingPathComponent(file))
    }
    #expect(
        fixtureFiles(inFolder: folder.path).map { fixtureName(path: $0) }
            == ["Chat", "screens-Main", "loading"])
    #expect(fixtureFiles(inFolder: folder.appendingPathComponent("none").path).isEmpty)
}

@Test func stepsGoRoundBothEnds() throws {
    var stepper = try #require(FixtureStepper(files: ["/f/A.json", "/f/B.json", "/f/C.json"]))
    #expect(stepper.name == "A")
    stepper.next()
    #expect(stepper.name == "B")
    stepper.next()
    stepper.next()
    #expect(stepper.name == "A")
    stepper.previous()
    #expect(stepper.name == "C")
    stepper.show(1)
    #expect(stepper.current == "/f/B.json")
    stepper.show(7)
    #expect(stepper.name == "B")
    #expect(FixtureStepper(files: []) == nil)
}

@Test func theMenusSizesRunFromBelowTheLeastToALargeDisplay() {
    #expect(trialWindowSizes.count == 8)
    #expect(trialWindowSizes.contains { $0.width == 1000 && $0.height == 640 })
    #expect(trialWindowSizes.contains { $0.width == 1440 && $0.height == 900 })
    #expect(trialWindowSizes[1].title == "1000 × 640: the least size")
    #expect(Set(trialWindowSizes.map(\.title)).count == trialWindowSizes.count)
}
