// The line under a run at work: the live text as the model writes it, the
// emoji words for the kind of work, and the time worked.

import Core
import LinkRecords
import TestKit
import Testing
import Words

private func modelText(_ text: String) -> MarkedText {
    MarkedText(text: text, source: TextSource(rawValue: "model"), unseen: [], cut: false)
}

private func written(_ text: String, step: Int = 2, run: String = "r1") -> Signal {
    .writing(
        WritingSignal(
            session: SessionId(rawValue: "s1"), run: RunId(rawValue: run), step: step,
            text: modelText(text)))
}

private let working = runJSON(
    fields: #""state": "working", "differs": false, "changes": 0, "can_undo": false"#)

/// The run at work, once a model has answered, at this cost so far.
private func working(costAtLeast cost: Int) -> String {
    runJSON(
        fields: #"""
            "state": "working", "differs": false, "changes": 0, "can_undo": false,
            "totals": {"steps": 2, "tool_calls": 1, "tokens_in": 900, "tokens_out": 40,
                       "cost": null, "cost_at_least": \#(cost), "models": ["made-up"],
                       "moved_up": false, "skills": []}
            """#)
}

/// The line under the run at work, as the chat's rows hold it.
@MainActor private func workingLine(_ store: Store) -> WorkingNow? {
    guard case .working(let working) = shownRows(store).last else { return nil }
    return working
}

@MainActor @Test func eachWritingSignalReplacesTheSessionsTextAndCall() throws {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 5))
    store.applySignal(written("", step: 1))
    let live = try #require(store.writing.text(of: SessionId(rawValue: "s1")))
    store.applySignal(written("Made", step: 2))
    store.applySignal(written("Made up", step: 2))
    // The view holds one text object, which takes each new text in place.
    #expect(store.writing.text(of: SessionId(rawValue: "s1")) === live)
    #expect(live.text == modelText("Made up"))
    let call = try #require(store.writing.calls[SessionId(rawValue: "s1")])
    #expect(call.run == RunId(rawValue: "r1") && call.step == 2)
    #expect(store.writing.calls.count == 1)
}

@MainActor @Test func theLineSaysWhatThePaidModelsHaveCostSoFar() throws {
    func spent(_ run: String) throws -> Money? {
        let store = try chatStore(
            session: sessionJSON(state: "working"),
            items: [messageJSON("m1", "Tidy the made-up notes")], runs: [run])
        return try #require(workingLine(store)).spent
    }
    #expect(try spent(working(costAtLeast: 420_000)) == 420_000)
    // The model on this Mac costs nothing, and neither does a run whose
    // model has not answered yet.
    #expect(try spent(working(costAtLeast: 0)) == nil)
    #expect(try spent(working) == nil)
}

@MainActor @Test func aStartOverForgetsWhatWasBeingWritten() {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 5))
    store.applySignal(written("Made up"))
    store.applySnapshot(MadeUp.snapshot(head: 6, startOver: true))
    #expect(store.writing.calls.isEmpty)
    #expect(store.writing.text(of: SessionId(rawValue: "s1")) == nil)
}

@MainActor @Test func aRunAtWorkShowsItsLiveTextUntilAStepOfThatCallIsSaved() throws {
    let message = messageJSON("m1", "Tidy the made-up notes")
    let first = stepJSON("t1", step: 1, label: "read_file")
    let store = try chatStore(
        session: sessionJSON(state: "working"), items: [message, first], runs: [working])
    // No signal yet: the line shows, with no text above it.
    var line = try #require(workingLine(store))
    #expect(!line.showsText)
    #expect(line.since.text == "2026-12-09T22:15:04Z")
    // The theme follows the newest step.
    #expect(line.theme == .reading)
    store.applySignal(written("Made up", step: 2))
    line = try #require(workingLine(store))
    #expect(line.showsText)
    // A step of call 2 is saved: the text gives way to it.
    let second = try chatStore(
        session: sessionJSON(state: "working"),
        items: [message, first, stepJSON("t2", step: 2, label: "edited_file", state: "running")],
        runs: [working])
    second.applySignal(written("Made up", step: 2))
    // While that step is at work, its own line says so and no other does.
    #expect(workingLine(second) == nil)
    let done = try chatStore(
        session: sessionJSON(state: "working"),
        items: [message, first, stepJSON("t2", step: 2, label: "edited_file")], runs: [working])
    done.applySignal(written("Made up", step: 2))
    line = try #require(workingLine(done))
    #expect(!line.showsText)
    #expect(line.theme == .editing)
}

@MainActor @Test func theLiveTextOfAnotherRunOrARunThatRepliedIsNotShown() throws {
    let message = messageJSON("m1", "Tidy the made-up notes")
    let store = try chatStore(
        session: sessionJSON(state: "working"), items: [message], runs: [working])
    store.applySignal(written("Made up", run: "r0"))
    #expect(try #require(workingLine(store)).showsText == false)
    let replied = try chatStore(
        session: sessionJSON(state: "working"), items: [message, replyJSON("a1")],
        runs: [working])
    replied.applySignal(written("Made up"))
    #expect(try #require(workingLine(replied)).showsText == false)
}

@MainActor @Test func theLineOfARunAtWorkReadsAsItsNextStepUntilItWrites() throws {
    let message = messageJSON("m1", "Tidy the made-up notes")
    let started = try chatStore(
        session: sessionJSON(state: "working"), items: [message], runs: [working])
    #expect(ties(shownRows(started)) == [.apart, .apart])
    let store = try chatStore(
        session: sessionJSON(state: "working"),
        items: [message, stepJSON("t1", step: 1, label: "read_file")], runs: [working])
    #expect(ties(shownRows(store)) == [.apart, .apart, .nextStep])
    store.applySignal(written("Made up", step: 2))
    // The words being written are the answer's, not a step.
    #expect(ties(shownRows(store)) == [.apart, .apart, .sameAnswer])
}

@MainActor @Test func aRunThatAsksOrEndedHasNoWorkingLine() throws {
    let message = messageJSON("m1", "Tidy the made-up notes")
    let asking = try chatStore(
        session: sessionJSON(state: "asking"), items: [message],
        runs: [
            runJSON(
                fields: #""state": "asking", "differs": false, "changes": 0, "can_undo": false"#)
        ])
    asking.applySignal(written("Made up"))
    #expect(shownRows(asking).map(\.id) == ["message:m1"])
    let ended = try chatStore(
        session: sessionJSON(), items: [message, replyJSON("a1")],
        runs: [runJSON(fields: endedDone)])
    #expect(shownRows(ended).map(\.id) == ["message:m1", "reply:a1", "run:r1"])
}

@Test func theThemeIsTheStepsWhenKnownElseTheSessions() {
    #expect(WorkingTheme(label: "searched_files") == .searching)
    #expect(WorkingTheme(label: "wrote_file") == .editing)
    #expect(WorkingTheme(label: "searched_web") == .searching)
    #expect(WorkingTheme(label: "researched_web") == .browsing)
    #expect(WorkingTheme(label: "made_up_label") == nil)
}

@Test func theSameMomentGivesTheSameLineAndTheNextSlotADifferentOne() {
    for theme in WorkingTheme.allCases {
        let lines = WorkingWords.lines(theme)
        #expect(lines.count >= 12, "\(theme) has too few lines")
        #expect(Set(lines).count == lines.count, "\(theme) repeats a line")
        var shown: [AppWords] = []
        for second in stride(from: 0, to: 400, by: WorkingWords.secondsPerLine) {
            let line = WorkingWords.line(theme, run: "made-up-run", second: second)
            #expect(line == WorkingWords.line(theme, run: "made-up-run", second: second + 1))
            #expect(lines.contains(line))
            shown.append(line)
        }
        #expect(zip(shown, shown.dropFirst()).allSatisfy { $0 != $1 })
        // A hundred slots go through most of the list: the pick moves about.
        #expect(Set(shown).count >= lines.count / 2)
    }
}

@Test func theTimeWorkedIsInSecondsThenMinutesThenHours() {
    #expect(WorkingWords.elapsed(seconds: -3) == "0s")
    #expect(WorkingWords.elapsed(seconds: 8) == "8s")
    #expect(WorkingWords.elapsed(seconds: 125) == "2m 05s")
    #expect(WorkingWords.elapsed(seconds: 3_780) == "1h 03m")
}

@MainActor @Test func aChatThatWaitsForItsModelSaysNothingWorks() throws {
    let store = try chatStore(
        session: sessionJSON(state: "working"), items: [messageJSON("m1", "Hello")],
        runs: [working])
    let waits = try #require(shownChat(store, waitsForModel: true))
    #expect(waits.rows.count == 1)
    #expect(waits.composer.prompt == "Add to this while it waits")
    // It can still be stopped.
    #expect(waits.composer.stops == RunId(rawValue: "r1"))
    let works = try #require(shownChat(store))
    #expect(works.rows.count == 2)
    #expect(works.composer.prompt == "Add to this while it works")
}

@MainActor @Test func theTimeBesideTheLineCountsFromWhenTheRunHadAModel() throws {
    let after = runJSON(
        fields: #""model_chosen_at": "2026-12-09T22:19:04Z", "state": "working", "#
            + #""differs": false, "changes": 0, "can_undo": false"#)
    let store = try chatStore(
        session: sessionJSON(state: "working"), items: [messageJSON("m1", "Hello")],
        runs: [after])
    #expect(try #require(workingLine(store)).since.text == "2026-12-09T22:19:04Z")
}
