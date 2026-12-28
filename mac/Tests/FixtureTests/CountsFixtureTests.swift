// The counts of what needs the owner, on every fixture: the menu bar's panel
// says how many rows the side menu lists. A panel that counts differently
// sends the owner to look for something that is not there.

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

@Test func theFixturesAreFound() {
    // A path gone wrong would find none, and every check below would pass.
    #expect(everyFixture.count > 100)
}

@MainActor @Test(arguments: everyFixture)
func thePanelCountsWhatTheSideMenuLists(path: String) throws {
    let frame = try Fixture(contentsOf: URL(fileURLWithPath: path)).pictureFrame()
    let store = frame.source.store
    let count = needsYouRows(store, now: frame.now()).count
    let now = frame.now()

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
        now: now, lamp: frame.lamp, live: frame.live,
        route: frame.navigation.current,
        showsDeveloper: false, opens: { _ in true })
    #expect(side.needsYou.count == count)
}
