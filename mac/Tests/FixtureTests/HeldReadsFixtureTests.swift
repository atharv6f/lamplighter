// A picture holds its fixture's reads: a screen drawn from a read that fills
// no table of the store has the fixture's answer, with nothing sent.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let mainFixture = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens/Main.json")

/// The home's fixture with one more read in it, the way a screen's fixture
/// names the reads its page draws from.
private func fixture(withRead read: Json) throws -> Fixture {
    let data = try Data(contentsOf: mainFixture)
    guard case .object(var fields) = try JSONDecoder().decode(Json.self, from: data) else {
        throw CocoaError(.fileReadCorruptFile)
    }
    fields["reads"] = .array([read])
    return try JSONDecoder().decode(Fixture.self, from: JSONEncoder().encode(Json.object(fields)))
}

@MainActor @Test func aPictureHoldsItsFixturesReadsAsLoaded() throws {
    let answer = RunChangesReturns(changes: [], atPos: 1)
    let held: Json = .object([
        "method": .string("run.changes"),
        "params": .object(["run": .string("r1")]),
        "answer": .object([
            "result": try JSONDecoder().decode(Json.self, from: JSONEncoder().encode(answer))
        ]),
    ])
    let frame = try fixture(withRead: held).pictureFrame()
    let params = RunChangesParams(run: RunId(rawValue: "r1"))
    #expect(frame.source.loader.state(Calls.runChanges, params) == .loaded(answer))
}
