// The memory page's fixtures drawn into their state, as the gallery draws them:
// by subject, by date, searched, with a fact open in its place, and opened at a
// fact that waits or is no longer in use.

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

@MainActor private func openFact(_ frame: ShellFrame, _ id: String) throws -> MemoryFactPage {
    let state = memoryFactState(
        frame.source.loader.state(
            Calls.memoryGet, MemoryGetParams(memory: MemoryId(rawValue: id))),
        sessions: frame.source.store.sessions, hasPaidModel: true, now: frame.now(),
        zone: frame.zone)
    guard case .fact(let page) = state else { throw NotAFact() }
    return page
}

private struct NotAFact: Error {}

@MainActor private func state(_ frame: ShellFrame, _ shown: MemoryShown) -> MemoryState {
    memoryState(
        frame.source.loader.list(Calls.memoryList, MemoryPage.list), shown,
        store: frame.source.store, now: frame.now(), zone: frame.zone)
}

@MainActor @Test func eachHeldFactsPictureHasItsCardAndWhereItCameFrom() throws {
    for (file, cameAfterOutside) in [("MemoryHeld", true), ("MemoryHeld.inferred", false)] {
        let frame = try listFrame(file)
        let card = try #require(state(frame, MemoryShown(by: .subject)).held.first)
        #expect(card.cameAfterOutside == cameAfterOutside)
        let open = try openFact(frame, card.id.rawValue)
        #expect(open.text == card.text)
        #expect((open.source != nil) == cameAfterOutside)
    }
}

@MainActor @Test func theForgottenFactsPictureHasItOutOfUse() throws {
    let frame = try listFrame("MemoryFact.forgotten")
    let id = MemoryId(rawValue: "mem_made_up_3")
    #expect(state(frame, MemoryShown(by: .subject, openedAt: id)).outOfUse == id)
    #expect(
        try openFact(frame, id.rawValue).inUse
            == .no("You forgot this fact. No chat sees it.", reason: nil))
}

@MainActor private func listFrame(_ file: String) throws -> ShellFrame {
    try Fixture(contentsOf: screensFolder.appendingPathComponent(file + ".json")).pictureFrame()
}

@MainActor private func headings(_ frame: ShellFrame, by order: MemoryOrder) -> [MemoryHeading] {
    guard case .groups(let groups, more: .end) = state(frame, MemoryShown(by: order)).list else {
        return []
    }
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
            .words("Today"), .words("Yesterday"), .words("Saturday"), .words("Friday"),
            .words("Thursday"), .words("December 2"), .words("December 1"),
            .words("November 30"), .words("November 28"), .words("November 21"),
            .words("November 3"), .words("August 20"),
        ])
}

@MainActor @Test func theOpenFactsPictureHoldsItsRead() throws {
    let open = try openFact(listFrame("Memory.open"), "mem_made_up_3")
    #expect(
        open.opens
            == .chatAround(
                SessionId(rawValue: "ses_made_up_12"), ItemId(rawValue: "itm_made_up_1")))
}

@MainActor @Test func theSearchedPictureHasTheFactsWithItsWord() throws {
    let frame = try listFrame("Memory.search")
    guard case .string(let typed) = frame.local["memory.search"],
        case .groups(let groups, _) = state(frame, MemoryShown(by: .subject, search: typed)).list
    else {
        Issue.record("The picture has a search and a list")
        return
    }
    #expect(groups.flatMap(\.rows).count == 2)
}
