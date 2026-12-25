// The held facts' fixtures drawn into their state, as the gallery draws
// them: one that came after outside text, and one put forward with no quote
// of the owner's words, which names its chat and warns of no outside text. And
// the list's: by subject, by date, and with a fact open in its place.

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

@MainActor private func listFrame(_ file: String) throws -> ShellFrame {
    try Fixture(contentsOf: screensFolder.appendingPathComponent(file + ".json")).pictureFrame()
}

@MainActor private func headings(_ frame: ShellFrame, by order: MemoryOrder) -> [MemoryHeading] {
    let state = memoryState(
        frame.source.loader.list(Calls.memoryList, MemoryPage.list), by: order,
        store: frame.source.store, now: frame.now(),
        zone: frame.zone)
    guard case .groups(let groups, more: .end) = state.list else { return [] }
    return groups.map(\.heading)
}

private func folder(_ id: String, _ name: String) -> MemoryHeading {
    .folder(FolderId(rawValue: id), RecordText(name))
}

@MainActor @Test func theListsPicturesShowBothOrders() throws {
    let bySubject = try listFrame("Memory")
    #expect(!bySubject.services.switches.value(of: .memoryByDate))
    #expect(
        headings(bySubject, by: .subject) == [
            .words("You"), .words("How you like things"), folder("fld_made_up_2", "Home"),
            folder("fld_made_up_1", "Larkspur"), .words("Your work"), .words("Where things are"),
        ])
    let byDate = try listFrame("Memory.byDate")
    #expect(byDate.services.switches.value(of: .memoryByDate))
    #expect(
        headings(byDate, by: .date) == [
            .words("Today"), .words("Past week"), .words("Earlier in December"),
            .words("November"), .words("August"),
        ])
}

@MainActor @Test func theOpenFactsPictureHoldsItsRead() throws {
    let frame = try listFrame("Memory.open")
    let read = frame.source.loader.state(
        Calls.memoryGet, MemoryGetParams(memory: MemoryId(rawValue: "mem_made_up_3")))
    let state = memoryFactState(
        read, sessions: frame.source.store.sessions, now: frame.now(), zone: frame.zone)
    guard case .fact(let page) = state else {
        Issue.record("The open fact is in use")
        return
    }
    #expect(page.chat != nil)
    #expect(page.lastUse != nil)
}
