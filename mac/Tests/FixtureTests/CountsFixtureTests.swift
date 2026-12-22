// The counts of what needs the owner, on every fixture: Home's line, the
// menu bar's panel, the side menu's Activity count and lit places, and the
// Activity page's Needs you all count the same entries, the service's list
// of what needs the owner. A page that counts differently sends the owner
// to look for something that is not there.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let fixturesFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures")

/// Every fixture's file, as the trial app's stepper finds them.
private let everyFixture = fixtureFiles(inFolder: fixturesFolder.path)

/// How Home's line begins for a count: "Eight things need you".
private func homeHead(_ count: Int) -> String {
    let small = [
        "Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
        "Eleven", "Twelve",
    ]
    let number = count <= 12 ? small[count] : countWords(count).text
    return number + (count == 1 ? " thing needs you" : " things need you")
}

private func firstWords(_ pieces: [NeedsYouPiece]?) -> String? {
    guard case .words(let words) = pieces?.first else { return nil }
    return words.text
}

@Test func theFixturesAreFound() {
    // A path gone wrong would find none, and every check below would pass.
    #expect(everyFixture.count > 100)
}

@MainActor @Test(arguments: everyFixture)
func everyPageCountsWhatNeedsTheOwnerAlike(path: String) throws {
    let frame = try Fixture(contentsOf: URL(fileURLWithPath: path)).pictureFrame()
    let store = frame.source.store
    let count = store.attention.count
    let now = frame.now()

    let home = homeState(state: frame.state, store: store, now: now, zone: frame.zone)
    if let head = firstWords(home.needsYou) {
        #expect(head.hasPrefix(homeHead(count)), "Home says \(head) of \(count)")
    }

    let panel = panelState(store, state: frame.state, now: now, zone: frame.zone)
    #expect(panel.needsYouCount == count)
    #expect(panel.needsYou.count == min(count, 2))
    #expect((panel.more == nil) == (count <= 2))
    if let more = panel.more {
        #expect(more.text == "and " + countWords(count - 2).text + " more")
    }

    let side = sideMenuState(
        from: SideMenuSources(
            main: store, chats: store,
            chatsRead: frame.source.loader.list(Calls.sessionList, SessionListParams())),
        lamp: frame.lamp, live: frame.live, route: frame.navigation.current,
        showsDeveloper: false, opens: { _ in true })
    let activity = activityNeedsYouWithoutJobs(store).needsYou.count
    #expect(side.needsYou == activity)
    // What is not counted on Activity lights its own place's dot.
    #expect(side.waitingAt.isEmpty == (activity == count))
}
