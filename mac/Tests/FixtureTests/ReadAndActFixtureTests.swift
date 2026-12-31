// The states left that need a read or a press in flight, played by the
// scripted link as the trial app plays them: the chats loading and the chats
// that could not be read, a start the service refused, and a start with no
// answer. The empty folder needs neither, so its store alone shows it.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let statesFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/states")

private func fixture(_ name: String) throws -> Fixture {
    try Fixture(contentsOf: statesFolder.appendingPathComponent(name + ".json"))
}

/// The side menu of a frame, as the window builds it.
@MainActor private func sideMenu(_ frame: ShellFrame) -> SideMenuState {
    sideMenuState(
        from: SideMenuSources(
            main: frame.main.store, chats: frame.source.store,
            chatsRead: frame.source.loader.list(Calls.sessionList, SessionListParams())),
        now: frame.now(), lamp: frame.lamp, live: frame.live,
        route: frame.navigation.current,
        showsDeveloper: false, opens: { _ in true })
}

/// A trial shell on the fixture, linked, with its base reads sent. A read
/// the fixture never answers keeps them going, so they are not waited for.
@MainActor private func linkedShell(_ name: String, clock: HandClock) async throws -> TrialShell {
    let shell = TrialShell(fixture: try fixture(name), clock: clock)
    Task { await shell.open(socket: "/made-up/fixture.sock") }
    while shell.source.store.facts == nil, !Task.isCancelled {
        await Task.yield()
    }
    return shell
}

@MainActor private func until(_ condition: () -> Bool) async {
    while !condition(), !Task.isCancelled {
        await Task.yield()
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func chatsWhoseReadIsOnItsWayAreNotSaidToBeNone()
    async throws
{
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let shell = try await linkedShell("loading", clock: clock)
    await until { sideMenu(shell.frame).chatsRead == .loading }
    #expect(sideMenu(shell.frame).chats.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func chatsThatCouldNotBeReadSaySoAndReadAgain()
    async throws
{
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let shell = try await linkedShell("read_failed", clock: clock)
    await until { sideMenu(shell.frame).chatsRead == .failed }
    let failed = shell.source.loader.list(Calls.sessionList, SessionListParams())
    guard case .failed(.refused(let refusal)) = failed else {
        Issue.record("The read did not fail with the fixture's refusal: \(failed)")
        return
    }
    #expect(refusal.reason == "not_ready")
    // The owner's "Try again" sends it again; the fixture refuses again.
    await shell.source.loader.tryAgain(Calls.sessionList, SessionListParams())
    #expect(sideMenu(shell.frame).chatsRead == .failed)
}

@MainActor @Test func anOpenFolderWithNoChatsIsAnEmptyListOfItsOwn() throws {
    let frame = try fixture("empty_list").pictureFrame()
    let menu = sideMenu(frame)
    let garden = menu.folders.first { $0.id.rawValue == "fld_made_up_3" }
    #expect(garden?.isOpen == true)
    #expect(garden?.chats == [])
    #expect(menu.chatsRead == .held)
    #expect(!menu.chats.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedStartKeepsTheDraftUnderTheServicesWords()
    async throws
{
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let shell = try await linkedShell("act_refused", clock: clock)
    await until { shell.source.store.caughtUp }
    let start = HomeStart(acts: shell.acts, navigation: shell.navigation)
    start.draft = "Plan the made-up trip to the coast"
    await start.send(sendOut: false)
    guard let control = start.control else { return }
    let after = actAfter(control.state, canTryAgain: control.canTryAgain, proofNotPossible: false)
    #expect(after?.message?.text == "A fixed rule stops new chats on this made-up copy.")
    #expect(after?.offers == [])
    #expect(start.draft == "Plan the made-up trip to the coast")
    #expect(shell.navigation.current == .home)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStartWithNoAnswerIsNotConfirmedWithTwoPresses()
    async throws
{
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let shell = try await linkedShell("act_not_confirmed", clock: clock)
    await until { shell.source.store.caughtUp }
    let start = HomeStart(acts: shell.acts, navigation: shell.navigation)
    start.draft = "Plan the made-up trip to the coast"
    guard let control = start.control else { return }
    let sending = Task { await start.send(sendOut: false) }
    // At once, the words say the message is on its way.
    await until { control.state == .sending }
    #expect(
        startAfter(control.state, canTryAgain: control.canTryAgain, proofNotPossible: false)?.lead
            == StartWords.sending)
    // The hand clock moves a second at a time until the call's 30 seconds
    // are up, whenever the link starts to wait for them.
    var waited = 0.0
    while control.state != .notConfirmed, !Task.isCancelled {
        await Task.yield()
        clock.advance(by: 1)
        waited += 1
    }
    await sending.value
    #expect(waited >= Limits.callAnswerSeconds)
    let after = startAfter(
        control.state, canTryAgain: control.canTryAgain, proofNotPossible: false)
    #expect(after?.lead == StartWords.notConfirmed)
    #expect(after?.offers == [.tryAgain, .seeWhatWasSaved])
    #expect(shell.navigation.current == .home)
}
