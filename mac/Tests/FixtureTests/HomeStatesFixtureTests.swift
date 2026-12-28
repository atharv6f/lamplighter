// The home's other states as their fixtures hold them: the model on this Mac
// down beside the paid model and alone, the local model alone and answering,
// and safe mode, each with the band the shell draws over it.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

@MainActor private func frame(_ screen: String) throws -> ShellFrame {
    try Fixture(contentsOf: screens.appendingPathComponent(screen + ".json")).pictureFrame()
}

@MainActor private func bands(_ frame: ShellFrame) -> [ShellBand] {
    shellBands(
        state: frame.state, source: frame.shell, store: frame.source.store,
        modelDown: frame.source.loader.modelDown)
}

private let downSince = Time(Date(timeIntervalSince1970: 1_796_824_320))

@MainActor @Test func modelDownHasTheModelsBandAndThePaidModelGoesOn() throws {
    let down = try frame("ModelDown")
    let model = ModelDown(since: downSince, work: .privateWaits(restOn: .paid))
    #expect(down.source.loader.modelDown == model)
    #expect(bands(down) == [.modelDown(model)])
    let alone = try frame("ModelDownLocal")
    #expect(alone.source.loader.modelDown == ModelDown(since: downSince, work: .stops))
}

@MainActor @Test func mainLocalAndSafeModeHaveTheirOwnBands() throws {
    let local = try frame("MainLocal")
    #expect(local.source.loader.onlyThisMac)
    #expect(bands(local).isEmpty)
    let safe = try frame("SafeMode")
    #expect(safe.state == .safeMode)
    #expect(
        bands(safe)
            == [
                .safeMode(
                    SafeModeFacts(
                        since: Time(Date(timeIntervalSince1970: 1_796_824_920)), keptMessages: 3))
            ])
}
