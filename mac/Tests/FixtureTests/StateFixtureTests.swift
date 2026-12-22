// The states nobody drew, from their fixtures: a service that lists only
// the link shuts the home route, which it does not offer, a dropped link and
// a stream catching up keep what was held under their bands with nothing to
// send, a state not known says its value, and a service the app cannot talk
// to gives its own words and its revision.

import Core
import Foundation
import TestKit
import Testing

private let statesFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/states")

@MainActor private func frame(_ name: String) throws -> ShellFrame {
    try Fixture(contentsOf: statesFolder.appendingPathComponent(name + ".json")).pictureFrame()
}

@MainActor private func bands(_ frame: ShellFrame) -> [ShellBand] {
    shellBands(state: frame.state, source: frame.shell, store: frame.source.store)
}

@MainActor private func home(_ frame: ShellFrame) -> HomeState {
    homeState(state: frame.state, store: frame.source.store, now: frame.now(), zone: frame.zone)
}

@MainActor @Test func aServiceListingOnlyTheLinkDoesNotOfferHome() throws {
    let needsNewer = try frame("needs_newer")
    let offered = Set(needsNewer.source.store.facts?.hello.capabilities ?? [])
    let home = RouteLines(routes: HomeRoutes.lines, parts: [])
    #expect(gate(.home, lines: home, offered: offered, built: [.home]) == .needsNewer)
    #expect(whyShut(.home, lines: home, built: [.home]) == .notOfferedHere)
    #expect(needsNewer.lamp.line == "Running, $0.40 today")
}

@MainActor @Test func aDroppedLinkAndCatchingUpKeepWhatWasHeldWithNothingToSend() throws {
    let reconnecting = try frame("reconnecting")
    #expect(bands(reconnecting) == [.reconnecting])
    #expect(home(reconnecting).needsYou == nil)
    #expect(!home(reconnecting).composer.sends)
    let catchingUp = try frame("catching_up")
    #expect(bands(catchingUp) == [.catchingUp])
    #expect(!home(catchingUp).composer.sends)
}

@MainActor @Test func aStateNotKnownSaysItsValueAndSendsNothing() throws {
    let unknown = try frame("state_not_known")
    guard case .notKnown(let value) = bands(unknown).first, bands(unknown).count == 1 else {
        Issue.record("no band for the state not known")
        return
    }
    #expect(value.rawValue == "made_up_state")
    #expect(!home(unknown).composer.sends)
    #expect(unknown.lamp.line == "Lamplighter is in a state this app does not know")
}

@MainActor @Test func aServiceTheAppCannotTalkToGivesItsWordsAndRevision() throws {
    let cannotTalk = try frame("cannot_talk")
    guard case .cannotTalk(.versionNotSpoken(let words)) = cannotTalk.state else {
        Issue.record("not the state of a version not spoken")
        return
    }
    #expect(words.text.hasPrefix("This Lamplighter speaks version 2"))
    #expect(cannotTalk.main.store.facts?.hello.codeRevision == "made-up")
    #expect(cannotTalk.lamp.line == "This app cannot talk to this Lamplighter")
    #expect(bands(cannotTalk).isEmpty)
}
