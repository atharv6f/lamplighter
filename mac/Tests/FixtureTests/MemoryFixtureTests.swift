// The held facts' fixtures drawn into their state, as the gallery draws
// them: one that came after outside text, and one put forward with no quote
// of the owner's words, which names its chat and warns of no outside text.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let screensFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

@MainActor private func heldPage(_ screen: String) throws -> MemoryHeldPage? {
    let frame = try Fixture(
        contentsOf: screensFolder.appendingPathComponent(screen + ".json")
    ).pictureFrame()
    let state = memoryFactState(
        frame.source.loader.state(
            Calls.memoryGet, MemoryGetParams(memory: MemoryId(rawValue: "mem_made_up_1"))),
        sessions: frame.source.store.sessions, now: frame.now(), zone: frame.zone)
    guard case .held(let page) = state else { return nil }
    return page
}

@MainActor @Test func eachHeldFactsPictureSaysWhyItIsHeld() throws {
    let outside = try #require(try heldPage("MemoryHeld"))
    #expect(outside.cameAfterOutside)
    #expect(outside.source != nil)
    let inferred = try #require(try heldPage("MemoryHeld.inferred"))
    #expect(!inferred.cameAfterOutside)
    #expect(inferred.lead == MemoryWords.heldWithoutQuoteLead)
    #expect(inferred.chat?.session == SessionId(rawValue: "ses_made_up_6"))
}
