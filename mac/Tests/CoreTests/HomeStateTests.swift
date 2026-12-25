// The home page in the service's state: the greeting by the owner's hour, the
// line of what needs the owner, said as the canvas says it, and the
// composer's words and whether it sends in "Starting", "Reading", serving and
// "Not running".

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// 2:16 PM in London, in December.
private let afternoon = Date(timeIntervalSince1970: 1_796_825_760)

private func entries(_ kinds: [String]) -> [AttentionEntry] {
    kinds.enumerated().map { MadeUp.attention("made-up-\($0.offset)", kind: $0.element) }
}

@Test func theGreetingFollowsTheOwnersHourNotTheMacs() {
    #expect(greeting(at: 0) == "Good morning")
    #expect(greeting(at: 11) == "Good morning")
    #expect(greeting(at: 12) == "Good afternoon")
    #expect(greeting(at: 17) == "Good afternoon")
    #expect(greeting(at: 18) == "Good evening")
    #expect(greeting(at: 23) == "Good evening")
    #expect(hourOfDay(afternoon, in: london) == 14)
    // The same moment is 11:16 PM in Tokyo.
    #expect(hourOfDay(afternoon, in: DrawingZone(ownerZone: "Asia/Tokyo", orThisMacs: "UTC")) == 23)
}

@Test func theLineSaysHowManyThingsNeedTheOwnerToday() {
    #expect(
        needsYouLine(5)
            == [.words("Five things need you today, in "), .place(.activity), .words(".")])
    #expect(needsYouLine(1)?.first == .words("One thing needs you today, in "))
    #expect(needsYouLine(13)?.first == .words("13 things need you today, in "))
}

@Test func nothingThatNeedsTheOwnerDrawsNoLine() {
    #expect(needsYouLine(0) == nil)
}

@MainActor @Test func whatCanWaitIsNotCountedAtHome() {
    let home = homeState(
        state: .serving, store: store(["question", "held_fact"]), now: afternoon, zone: london)
    #expect(home.needsYou == needsYouLine(1))
}

@MainActor private func store(_ kinds: [String], capabilities: [String] = ["link", "sessions"])
    -> Store
{
    let store = Store()
    store.attention = entries(kinds)
    store.facts = LinkFacts(hello: MadeUp.hello(capabilities))
    return store
}

@MainActor @Test func whileStartingNothingIsSaidAndTheComposerWaits() {
    let home = homeState(state: .starting, store: store(["question"]), now: afternoon, zone: london)
    #expect(home.greeting == "Good afternoon")
    #expect(home.needsYou == nil)
    #expect(home.prompt == "Waiting for Lamplighter to start")
    #expect(home.composer == .disabled(.starting))
}

@MainActor @Test func whileReadingTheLineIsSaidAndAMessageCanStillBeSent() {
    let home = homeState(state: .reading, store: store(["question"]), now: afternoon, zone: london)
    #expect(home.needsYou == needsYouLine(1))
    #expect(home.prompt == "What should I take care of?")
    #expect(home.composer == .yes)
}

@MainActor @Test func whileServingTheComposerSendsAndWithoutSessionsItIsLeftOut() {
    let serving = homeState(state: .serving, store: store([]), now: afternoon, zone: london)
    #expect(serving.needsYou == nil)
    #expect(serving.composer == .yes)
    let bare = homeState(
        state: .serving, store: store([], capabilities: ["link"]), now: afternoon, zone: london)
    #expect(bare.composer == .leftOut)
}

@MainActor @Test func notRunningTheComposerAsksForTheServiceToStart() {
    let since = Time(afternoon)
    let home = homeState(
        state: .notRunning(since: since), store: store(["question"]), now: afternoon, zone: london)
    #expect(home.needsYou == nil)
    #expect(home.prompt == "Start Lamplighter to send a message")
    #expect(home.composer == .disabled(.notRunning(since: since)))
}

@MainActor @Test func inSafeModeTheHomeSaysAMessageIsKeptForLater() {
    let home = homeState(state: .safeMode, store: store(["question"]), now: afternoon, zone: london)
    #expect(home.prompt == "Messages are kept until Lamplighter works again")
    #expect(home.sentNow?.text.hasPrefix("A message you send now is kept for later.") == true)
    #expect(home.composer == .kept)
}

@MainActor @Test func withTheOnlyModelDownTheHomeSaysTheRunEndsAtOnce() {
    let since = Time(afternoon)
    let only = homeState(
        state: .serving, store: store([]), now: afternoon, zone: london,
        modelDown: ModelDown(since: since, onlyModel: true))
    #expect(
        only.sentNow
            == "A message you send now is saved. Its run ends at once and says why, and nothing is sent anywhere else."
    )
    #expect(only.prompt == "What should I take care of?")
    // With the paid model doing the rest, the home says nothing more: the
    // areas say what waits.
    let other = homeState(
        state: .serving, store: store([]), now: afternoon, zone: london,
        modelDown: ModelDown(since: since, onlyModel: false))
    #expect(other.sentNow == nil)
    #expect(
        homeState(state: .serving, store: store([]), now: afternoon, zone: london).sentNow == nil)
}
