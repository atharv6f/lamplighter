// The challenge card's fixture, played by the scripted link as the UI test
// plays it: starting a chat is answered with a challenge whose lines come
// whole on the card, a press before the card's second sends nothing, and the
// confirming press starts the chat and opens it.

import Core
import Foundation
import TestKit
import Testing

private let challengeCard = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/states/challenge_card.json")

@MainActor @Test(.timeLimit(.minutes(1))) func theChallengeCardsFixtureAsksThenStartsTheChat()
    async throws
{
    let fixture = try Fixture(contentsOf: challengeCard)
    let clock = HandClock(startingAt: fixture.now.date)
    let shell = TrialShell(fixture: fixture, clock: clock)
    await shell.open(socket: "/made-up/fixture.sock")
    let start = HomeStart(acts: shell.acts, navigation: shell.navigation)
    start.draft = "Plan the made-up trip to the coast"
    await start.send(sendOut: false)
    guard let card = start.control?.card else {
        Issue.record("The start was not answered with a challenge")
        return
    }
    #expect(
        card.lines.map(\.text) == [
            "Start a chat with this first message:", "Plan the made-up trip to the coast",
        ])
    // A press before the card's second sends nothing.
    await start.confirm()
    #expect(shell.navigation.current == .home)
    card.armed.appeared()
    // Time goes on in small steps until the card is armed. Other timers,
    // such as the challenge's own, may start waiting first, so one step of
    // the full second could pass before the card's wait began.
    while !card.armed.isArmed, !Task.isCancelled {
        clock.advance(by: Limits.armedAfterSeconds / 10)
        await Task.yield()
    }
    await start.confirm()
    guard case .chat(let session) = shell.navigation.current else {
        Issue.record("The new chat did not open: \(shell.navigation.current)")
        return
    }
    #expect(session.rawValue == "ses_made_up_new")
}
