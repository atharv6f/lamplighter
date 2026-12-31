// An answer's details panel and one step's panel, from the store and the
// reads they hold: every change and count from the record, and each step
// opening the call it made. What it took is in ChatUseTests.swift.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing
import Words

private let chat = SessionId(rawValue: "s1")
private let run = RunId(rawValue: "r1")

private func json(_ text: String) throws -> Json {
    try JSONDecoder().decode(Json.self, from: Data(text.utf8))
}

/// A run that ended done, with these totals and these fields.
private func endedRun(totals: String, fields: String = "") -> String {
    runJSON(
        fields: endedDone + #", "ended_at": "2026-12-09T22:15:45Z", "totals": "# + totals + fields)
}

private func totals(steps: Int = 3, models: String = #"["local"]"#, cost: String = "null")
    -> String
{
    #"""
    {"steps": \#(steps), "tool_calls": 3, "tokens_in": 100, "tokens_out": 10, "cost": \#(cost),
     "cost_at_least": \#(cost == "null" ? "0" : cost), "models": \#(models),
     "moved_up": false, "skills": []}
    """#
}

/// The panel at its place, with the store holding the chat's items and runs
/// and these reads answered.
@MainActor private func panel(
    _ place: ChatPanelPlace, items: [String], runs: [String], answers: [HeldAnswer] = [],
    capabilities: [String] = ["link", "sessions", "run_record", "usage"]
) async throws -> ChatPanel {
    let rig = LoaderRig(capabilities: capabilities)
    _ = await rig.connect()
    rig.store.applyRead(SessionGetReturns(session: try chatRecord(sessionJSON()), atPos: 100))
    _ = rig.store.openTimeline(of: chat)
    rig.store.applyNewestPage(
        SessionTimelineReturns(
            items: try items.map { try chatRecord($0) }, runs: try runs.map { try chatRecord($0) },
            earlier: nil, atPos: 100), of: chat)
    rig.loader.holdAnswers(answers)
    return chatPanel(place, session: chat, loader: rig.loader)
}

private func held(_ method: String, _ result: String) throws -> HeldAnswer {
    HeldAnswer(method: method, params: [:], answer: .result(try json(result)))
}

private func details(_ panel: ChatPanel) -> ChatDetails? {
    guard case .details(let details) = panel else { return nil }
    return details
}

private let invoiceSteps = [
    stepJSON("st1", step: 1, label: "searched_files", target: "work/invoices", size: 12),
    stepJSON("st2", step: 2, label: "read_file", target: "a.txt"),
    stepJSON("st3", step: 2, label: "read_file", target: "b.txt"),
    stepJSON(
        "st4", step: 3, label: "edited_file", target: "a.txt", actionClass: "reversible_write"),
]

@MainActor @Test(.timeLimit(.minutes(1))) func theTokensSayHowMuchTheModelHadAlready()
    async throws
{
    let cached = totals().replacingOccurrences(
        of: #""tokens_in": 100"#, with: #""tokens_in": 36700, "tokens_cached": 34400"#)
    let shown = details(
        try await panel(.details(run), items: [], runs: [endedRun(totals: cached)]))
    #expect(shown?.tokens?.input == "36,700")
    #expect(shown?.tokens?.fromCache == "94%")
    #expect(shown?.tokens?.output == "10")
    // A service that does not say how much was cached gives no part.
    let notSaid = details(
        try await panel(.details(run), items: [], runs: [endedRun(totals: totals())]))
    #expect(notSaid?.tokens != nil)
    #expect(notSaid?.tokens?.fromCache == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func phoenixIsOfferedOnlyWhereATraceCanOpen()
    async throws
{
    func port(_ tracePort: String, capabilities: [String]) async throws -> Int? {
        let settings = try held(
            "settings.get",
            #"""
            {"settings": {"default_mode": "auto", "default_thinking": "normal", "default_answers": "normal", "notices_to_phone": true,
                          "trace_port": \#(tracePort), "trace_viewer_up": false,
                          "day_follows_zone": false}, "rev": "v", "at_pos": 1}
            """#)
        return details(
            try await panel(
                .details(run), items: [], runs: [endedRun(totals: totals())],
                answers: [settings], capabilities: capabilities))?.tracePort
    }
    let developer = ["link", "sessions", "run_record", "developer"]
    #expect(try await port("6006", capabilities: developer) == 6006)
    // Traces are off, or the service cannot say where a trace is.
    #expect(try await port("null", capabilities: developer) == nil)
    #expect(try await port("6006", capabilities: ["link", "sessions", "run_record"]) == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatChangedNamesTheFirstThreeFromTheLedger()
    async throws
{
    func row(_ number: Int) -> String {
        let target = madeUpWords("f\(number).txt")
        return #"""
            {"effect": \#(number), "step": "st4", "tool": "edit_file",
             "action_class": "reversible_write", "target": \#(target),
             "state": "\#(number % 3 == 2 ? "undone" : "done")", "outward": false,
             "seen_by_others": false, "paths": 1}
            """#
    }
    let ledger = try held(
        "run.changes",
        #"{"changes": ["# + (1...9).map(row).joined(separator: ",") + #"], "at_pos": 1}"#)
    let runs = [endedRun(totals: totals())]
    let shown = details(try await panel(.details(run), items: [], runs: runs, answers: [ledger]))
    guard case .shown(let first, let more, let undone) = shown?.changes else {
        Issue.record("no changes shown: \(String(describing: shown?.changes))")
        return
    }
    // The step is not held here, so a change is named by its tool.
    #expect(first.map(\.line.lead) == Array(repeating: .words("Edit a file"), count: 3))
    #expect(first.map(\.line.target?.text) == ["f1.txt", "f2.txt", "f3.txt"])
    #expect(more == 6)
    // An undo put back three of the nine, the ledger's 2, 5 and 8.
    #expect(undone == "3 of 9 undone")
    #expect(shown?.canUndo == true)
    // While the ledger is read the part says so; a service that does not
    // offer the record names no change at all.
    let reading = details(try await panel(.details(run), items: [], runs: runs))
    #expect(reading?.changes == .reading)
    let notOffered = details(
        try await panel(
            .details(run), items: [], runs: runs, answers: [ledger],
            capabilities: ["link", "sessions"]))
    #expect(notOffered?.changes == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChangeIsSaidInTheWordsOfItsStep() async throws {
    let ledger = try held(
        "run.changes",
        #"""
        {"changes": [{"effect": 1, "step": "ev", "tool": "calendar__add_event",
         "action_class": "irreversible", "target": \#(madeUpWords("calendar__add_event")),
         "state": "done", "outward": true, "seen_by_others": false, "paths": 0}], "at_pos": 1}
        """#)
    let shown = details(
        try await panel(
            .details(run),
            items: [stepJSON("ev", step: 1, label: "added_event", actionClass: "irreversible")],
            runs: [endedRun(totals: totals())], answers: [ledger]))
    guard case .shown(let first, _, _)? = shown?.changes else {
        Issue.record("no changes shown")
        return
    }
    #expect(first.map(\.line.lead) == [.words("Added 1 event")])
    #expect(first.map(\.kind) == [.calendar])
    #expect(first.map(\.step.rawValue) == ["ev"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRunWithNothingLeftToPutBackOffersNoUndo()
    async throws
{
    let putBack = endedDone.replacingOccurrences(
        of: #""can_undo": true"#, with: #""can_undo": false"#)
    let runs = [runJSON(fields: putBack + #", "ended_at": "2026-12-09T22:15:45Z""#)]
    let shown = details(try await panel(.details(run), items: [], runs: runs))
    #expect(shown?.canUndo == false)
}

/// `run.step`'s answer for a step of these items.
private func stepAnswer(_ step: String, summary: Bool = false) throws -> HeldAnswer {
    let ended = step.replacingOccurrences(
        of: #""at": "2026-12-09T22:15:10Z","#,
        with: #""at": "2026-12-09T22:15:10Z", "ended_at": "2026-12-09T22:15:10Z","#)
    return try held(
        "run.step",
        #"""
        {"step": \#(ended), "arguments": [{"name": "path", "value": \#(madeUpWords("work"))}],
         "result": \#(madeUpWords("12 files.")), "result_failed": false,
         "model_words": \#(madeUpWords("First the invoices.", source: "model")),
         "words_are_summary": \#(summary), "at_pos": 1}
        """#)
}

private func stepPanel(_ panel: ChatPanel) -> ChatStepPanel? {
    guard case .step(let step) = panel else { return nil }
    return step
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStepInFullSaysWhenItRanAndOpensTheNextCall()
    async throws
{
    let runs = [endedRun(totals: totals(steps: 4))]
    let first = stepPanel(
        try await panel(
            .step(run, ItemId(rawValue: "st1")), items: invoiceSteps, runs: runs,
            answers: [try stepAnswer(invoiceSteps[0])]))
    #expect(first?.title == "Step 1 of 4")
    #expect(first?.what == .words("Searched files"))
    #expect(first?.when == "At 2:15 PM, took under 0.1 s")
    #expect(first?.asked == .words("Not needed"))
    #expect(first?.arguments.map(\.name) == [RecordText("path", look: .mono)])
    #expect(first?.modelWordsTitle == "Model's note")
    #expect(first?.next?.item == ItemId(rawValue: "st2"))
    #expect(first?.next?.words == "Step 2")
    // Within one model call the next is the next call; the last has none.
    let second = stepPanel(
        try await panel(
            .step(run, ItemId(rawValue: "st2")), items: invoiceSteps, runs: runs,
            answers: [try stepAnswer(invoiceSteps[1], summary: true)]))
    #expect(second?.next?.item == ItemId(rawValue: "st3"))
    #expect(second?.next?.words == "Next call")
    #expect(second?.modelWordsTitle == "Thinking, summarized")
    let last = stepPanel(
        try await panel(
            .step(run, ItemId(rawValue: "st4")), items: invoiceSteps, runs: runs,
            answers: [try stepAnswer(invoiceSteps[3])]))
    #expect(last?.next == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStepNotYetReadIsReadingAndARefusalShows()
    async throws
{
    let runs = [endedRun(totals: totals())]
    let place = ChatPanelPlace.step(run, ItemId(rawValue: "st1"))
    #expect(try await panel(place, items: invoiceSteps, runs: runs) == .reading)
    let words: MarkedText = try chatRecord(madeUpWords("No such step."))
    let refusal = ErrorData(kind: .invalidInput, effect: .none, reason: "made_up", message: words)
    let refused = HeldAnswer(method: "run.step", params: [:], answer: .refused(refusal))
    #expect(
        try await panel(place, items: invoiceSteps, runs: runs, answers: [refused])
            == .failed(.refused(refusal)))
}

@MainActor @Test func movingBetweenPanelsLeavesOnePageAndClosingShowsTheChat() {
    let navigation = Navigation(top: .jobs)
    navigation.open(.runDetails(chat, run))
    navigation.openChatPanel(.runStep(chat, run, ItemId(rawValue: "st1")))
    navigation.openChatPanel(.runStep(chat, run, ItemId(rawValue: "st2")))
    #expect(navigation.trail == [.jobs, .runStep(chat, run, ItemId(rawValue: "st2"))])
    // Closed, the chat stands where its panel was, so "Back" leads to the
    // page the run was opened from.
    navigation.closeChatPanel(of: chat)
    #expect(navigation.trail == [.jobs, .chat(chat)])
    navigation.openChatPanel(.runDetails(chat, run))
    navigation.closeChatPanel(of: chat)
    #expect(navigation.trail == [.jobs, .chat(chat)])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRunAtWorkIsNotYetJudged() async throws {
    let working = runJSON(
        fields: #""state": "working", "differs": false, "changes": 0, "can_undo": false"#)
    let shown = details(try await panel(.details(run), items: invoiceSteps, runs: [working]))
    #expect(shown != nil)
    #expect(shown?.result == nil)
}
