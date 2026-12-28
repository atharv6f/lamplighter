// The home page in the service's state: the composer's words and whether it
// sends in "Starting", "Reading", serving and "Not running".

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

/// 2:16 PM in London, in December.
private let afternoon = Date(timeIntervalSince1970: 1_796_825_760)

@MainActor private func store(_ capabilities: [String] = ["link", "sessions"]) -> Store {
    let store = Store()
    store.facts = LinkFacts(hello: MadeUp.hello(capabilities))
    return store
}

@MainActor @Test func whileStartingTheComposerWaits() {
    let home = homeState(state: .starting, store: store())
    #expect(home.prompt == "Waiting for Lamplighter to start")
    #expect(home.composer == .disabled(.starting))
}

@MainActor @Test func whileReadingAMessageCanStillBeSent() {
    let home = homeState(state: .reading, store: store())
    #expect(home.prompt == "Ask for anything")
    #expect(home.composer == .yes)
}

@MainActor @Test func whileServingTheComposerSendsAndWithoutSessionsItIsLeftOut() {
    let serving = homeState(state: .serving, store: store())
    #expect(serving.composer == .yes)
    let bare = homeState(
        state: .serving, store: store(["link"]))
    #expect(bare.composer == .leftOut)
}

@MainActor @Test func notRunningTheComposerAsksForTheServiceToStart() {
    let since = Time(afternoon)
    let home = homeState(
        state: .notRunning(since: since), store: store())
    #expect(home.prompt == "Start Lamplighter to send a message")
    #expect(home.composer == .disabled(.notRunning(since: since)))
}

@MainActor @Test func inSafeModeTheHomeSaysAMessageIsKeptForLater() {
    let home = homeState(state: .safeMode, store: store())
    #expect(home.prompt == "Messages are kept until Lamplighter works again")
    #expect(home.sentNow?.text.hasPrefix("A message you send now is kept for later.") == true)
    #expect(home.composer == .kept)
}

@MainActor @Test func withTheOnlyModelDownTheHomeSaysTheRunEndsAtOnce() {
    let since = Time(afternoon)
    let only = homeState(
        state: .serving, store: store(),
        modelDown: ModelDown(since: since, work: .stops))
    #expect(
        only.sentNow
            == "A message you send now is saved. Its run ends at once and says why, and nothing is sent anywhere else."
    )
    #expect(only.prompt == "Ask for anything")
    let onlyPrivate = homeState(
        state: .serving, store: store(),
        modelDown: ModelDown(since: since, work: .onlyPrivateRuns))
    #expect(onlyPrivate.sentNow == only.sentNow)
    // With the paid model doing the rest, the home says nothing more: the
    // areas say what waits.
    let other = homeState(
        state: .serving, store: store(),
        modelDown: ModelDown(since: since, work: .privateWaits(restOn: .paid)))
    #expect(other.sentNow == nil)
    #expect(
        homeState(state: .serving, store: store()).sentNow == nil)
}
