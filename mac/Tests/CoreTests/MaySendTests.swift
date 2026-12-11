// Each row of the table of states for controls that send an act.

import Core
import LinkRecords
import Testing

private let composer = Calls.sessionSend.row
private let rename = Calls.sessionRename.row
private let answer = Calls.questionAnswer.row

private func offering(_ capabilities: [String]) -> LinkFacts {
    LinkFacts(
        hello: LinkHelloReturns(
            protocol: 1, minor: 0, role: LinkRole(rawValue: "service"), capabilities: capabilities,
            limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
            owner: OwnerFacts(phonePaired: false), proofs: [], codeRevision: "made-up"))
}

private let sessions = offering(["link", "sessions", "manage_sessions"])

private let since = Time(text: "2026-12-11T08:00:00Z")!

@Test func withNoLinkEveryControlIsDisabledWithTheStatesWords() {
    let states: [WatcherState] = [
        .starting, .connecting, .reconnecting, .catchingUp, .notSetUp(.neverRan),
        .cannotTalk(.noAnswers), .notKnown(ServiceState(rawValue: "made_up")),
    ]
    for state in states {
        for act in [composer, rename, answer] {
            #expect(
                state.maySend(act, offered: sessions) == .disabled(state), "\(state) \(act.name)")
            #expect(state.maySend(act, offered: nil) == .disabled(state), "\(state) \(act.name)")
        }
    }
}

@Test func notRunningKeepsTheComposerDisabledAndLeavesOutTheRest() {
    let state = WatcherState.notRunning(since: since)
    #expect(state.maySend(composer, offered: sessions) == .disabled(state))
    #expect(state.maySend(Calls.sessionStart.row, offered: sessions) == .disabled(state))
    #expect(state.maySend(rename, offered: sessions) == .leftOut)
    #expect(state.maySend(answer, offered: sessions) == .leftOut)
}

@Test func whileReadingOnlyWhatTheServiceRefusesNowIsDisabled() {
    #expect(WatcherState.reading.maySend(composer, offered: sessions) == .yes)
    #expect(WatcherState.reading.maySend(rename, offered: sessions) == .yes)
    #expect(WatcherState.reading.maySend(answer, offered: sessions) == .disabled(.reading))
}

@Test func inSafeModeEachActGoesByItsSafeModeValue() {
    #expect(WatcherState.safeMode.maySend(rename, offered: sessions) == .yes)
    #expect(WatcherState.safeMode.maySend(composer, offered: sessions) == .kept)
    #expect(WatcherState.safeMode.maySend(answer, offered: sessions) == .disabled(.safeMode))
}

@Test func servingEnablesEveryAct() {
    for act in [composer, rename, answer] {
        #expect(WatcherState.serving.maySend(act, offered: sessions) == .yes, "\(act.name)")
    }
}

@Test func anActWhoseCapabilityIsNotListedIsNotDrawnInAnyState() {
    let linkOnly = offering(["link"])
    let states: [WatcherState] = [.serving, .reading, .safeMode, .reconnecting, .starting]
    for state in states {
        #expect(state.maySend(rename, offered: linkOnly) == .leftOut, "\(state)")
    }
}

@Test func onlyAnEnabledControlSends() {
    #expect(MaySend.yes.sends)
    #expect(MaySend.kept.sends)
    #expect(!MaySend.disabled(.reconnecting).sends)
    #expect(!MaySend.leftOut.sends)
}

@Test func theActsSafeModeKeepsAreTheComposers() {
    let kept = Calls.all.filter { $0.safeMode == "kept" }.map(\.name)
    #expect(Set(kept) == ["session.start", "session.send"])
}
