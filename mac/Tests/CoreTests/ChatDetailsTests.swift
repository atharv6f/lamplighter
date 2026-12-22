// A run's details panel and one step's panel, from the store and the reads
// they hold: every count from the record, a cost with no price never shown
// as $0.00, and each step opening the call it made.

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

private let localModel = #"""
    {"models": [{"name": "local", "on_this_mac": true, "priced": false, "up": true},
                {"name": "made-up-paid", "on_this_mac": false, "priced": true}],
     "choice": "this_mac_only", "routes": {}, "moved_up": 0, "rev": "v", "at_pos": 1}
    """#

/// The panel at its place, with the store holding the chat's items and runs
/// and these reads answered.
@MainActor private func panel(
    _ place: ChatPanelPlace, items: [String], runs: [String], answers: [HeldAnswer] = [],
    capabilities: [String] = ["link", "sessions", "run_record"]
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

private func fact(_ details: ChatDetails?, _ name: AppWords) -> [ChatFactValue]? {
    details?.facts.first { $0.name == name }?.value
}

private let invoiceSteps = [
    stepJSON("st1", step: 1, label: "searched_files", target: "work/invoices", size: 12),
    stepJSON("st2", step: 2, label: "read_file", target: "a.txt"),
    stepJSON("st3", step: 2, label: "read_file", target: "b.txt"),
    stepJSON(
        "st4", step: 3, label: "edited_file", target: "a.txt", actionClass: "reversible_write"),
]

@MainActor @Test(.timeLimit(.minutes(1))) func theDetailsListEachModelCallAndTheReplyLast()
    async throws
{
    let modelList = try held("model.list", localModel)
    let shown = details(
        try await panel(
            .details(run), items: invoiceSteps + [replyJSON("rp1")],
            runs: [endedRun(totals: totals(steps: 4))], answers: [modelList]))
    guard case .listed(let rows) = shown?.steps else {
        Issue.record("the steps are not listed")
        return
    }
    #expect(rows.map(\.number) == [1, 2, 3, 4])
    #expect(
        rows.map(\.what) == [
            .words("Searched files"), .words("Read 2 files"), .words("Edited 1 file"),
            .words("Wrote the reply"),
        ])
    #expect(rows.map(\.size) == ["12 found", nil, nil, nil])
    // A row opens the first call its model call made; the reply has none.
    #expect(rows.map(\.opens?.rawValue) == ["st1", "st2", "st4", nil])
    #expect(fact(shown, "Model") == [ChatFactValue.words("On this Mac")])
    #expect(fact(shown, "Mode") == [ChatFactValue.words("Auto")])
    #expect(fact(shown, "Took") == [ChatFactValue.words("41 seconds, 4 steps")])
    #expect(
        fact(shown, "Cost") == [ChatFactValue.words("Nothing. The model on this Mac has no price")])
    #expect(fact(shown, "Left this Mac") == [ChatFactValue.words("Nothing")])
    #expect(fact(shown, "Version") == [.record(RecordText("made-up-revi", look: .mono))])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCostWithNoPriceBesideAPricedOneIsAtLeastThePriced()
    async throws
{
    let modelList = try held("model.list", localModel)
    let both = #"["local", "made-up-paid"]"#
    let partly = totals(models: both).replacingOccurrences(
        of: #""cost_at_least": 0"#, with: #""cost_at_least": 400000"#)
    let shown = details(
        try await panel(
            .details(run), items: invoiceSteps, runs: [endedRun(totals: partly)],
            answers: [modelList]))
    #expect(
        fact(shown, "Cost") == [
            ChatFactValue.words("At least $0.40. The model on this Mac has no price")
        ])
    #expect(
        fact(shown, "Model") == [
            ChatFactValue.words("On this Mac"), .record(RecordText("made-up-paid")),
        ])
    #expect(fact(shown, "Left this Mac") == [ChatFactValue.words("Its calls to a paid model")])
    let priced = details(
        try await panel(
            .details(run), items: [], runs: [endedRun(totals: totals(cost: "1200000"))],
            answers: [modelList]))
    #expect(fact(priced, "Cost") == [ChatFactValue.words("$1.20")])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStepThatMaySendCountsAsLeavingThisMac()
    async throws
{
    func outward(_ id: String, state: String) -> String {
        stepJSON(id, step: 1, label: "read_web_page", state: state)
            .replacingOccurrences(of: #""outward": false"#, with: #""outward": true"#)
    }
    let shown = details(
        try await panel(
            .details(run),
            items: [
                outward("o1", state: "done"), outward("o2", state: "failed"),
                outward("o3", state: "refused"), outward("o4", state: "skipped"),
            ],
            runs: [endedRun(totals: totals())], answers: [try held("model.list", localModel)]))
    // A failed call may have sent before it failed; a refused or skipped
    // one never ran.
    #expect(fact(shown, "Left this Mac") == [ChatFactValue.words("2 steps that send off this Mac")])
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
    #expect(first.map(\.text) == ["f1.txt", "f2.txt", "f3.txt"])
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

@MainActor @Test(.timeLimit(.minutes(1))) func aRunWithNothingLeftToPutBackOffersNoUndo()
    async throws
{
    let putBack = endedDone.replacingOccurrences(
        of: #""can_undo": true"#, with: #""can_undo": false"#)
    let runs = [runJSON(fields: putBack + #", "ended_at": "2026-12-09T22:15:45Z""#)]
    let shown = details(try await panel(.details(run), items: [], runs: runs))
    #expect(shown?.canUndo == false)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theResultSaysWhatItsCheckIsWorth() async throws {
    func worth(_ verdict: String) async throws -> [AppWords]? {
        let fields = endedDone.replacingOccurrences(
            of:
                #""verdict": {"outcome": "pass", "strength": "necessary_only", "measured": "clean","#,
            with: verdict)
        let ran = runJSON(fields: fields + #", "ended_at": "2026-12-09T22:15:45Z""#)
        return details(try await panel(.details(run), items: [], runs: [ran]))?.worth
    }
    let claims =
        #""verdict": {"outcome": "pass", "strength": "necessary_only", "measured": "clean","#
    #expect(try await worth(claims) == [necessaryOnly])
    let verifies = #""verdict": {"outcome": "pass", "strength": "verifies", "measured": "missed","#
    #expect(
        try await worth(verifies)
            == [
                "This check tested the work itself.",
                "When it was tested, this check missed a planted mistake.",
            ])
    let untested =
        #""verdict": {"outcome": "pass", "strength": "necessary_only", "measured": "none","#
    #expect(
        try await worth(untested)
            == [
                necessaryOnly,
                "This check has not been tested on planted mistakes.",
            ])
    let failed = #""verdict": {"outcome": "fail", "strength": "verifies", "measured": "clean","#
    #expect(try await worth(failed) == [])
    let unknown = #""verdict": {"outcome": "unknown", "strength": "verifies", "measured": "clean","#
    #expect(try await worth(unknown) == ["No check judged this run."])
}

/// The words for a check that only looks for what is plainly wrong.
private let necessaryOnly: AppWords =
    "This check looks only for what is plainly wrong. The work may still be wrong."

@MainActor @Test(.timeLimit(.minutes(1))) func aRunWhoseItemsAreNotHeldIsCountedFromItsTotals()
    async throws
{
    let shown = details(
        try await panel(.details(run), items: [], runs: [endedRun(totals: totals(steps: 4))]))
    #expect(shown?.steps == .counted("4 steps, 3 tool calls"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedOrFailedCallIsNeverNamedAsDone()
    async throws
{
    let shown = details(
        try await panel(
            .details(run),
            items: [
                stepJSON("w1", step: 1, label: "wrote_file", state: "refused"),
                stepJSON("e1", step: 2, label: "edited_file", state: "failed"),
                stepJSON("e2", step: 2, label: "edited_file"),
                replyJSON("rp1"),
            ],
            runs: [endedRun(totals: totals(steps: 3))]))
    guard case .listed(let rows) = shown?.steps else {
        Issue.record("the steps are not listed")
        return
    }
    #expect(
        rows.map(\.what) == [
            .words("1 write refused"), .words("1 of 2 edits did not happen"),
            .words("Wrote the reply"),
        ])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNoticeInTheReplysPlaceIsNoStep() async throws {
    // No model answered: Lamplighter wrote the notice, and no step was made.
    let shown = details(
        try await panel(
            .details(run), items: [replyJSON("n1", kind: "notice")],
            runs: [endedRun(totals: totals(steps: 0))]))
    #expect(shown?.steps == .counted("0 steps, 3 tool calls"))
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
    #expect(first?.when == "At 14:15. It took under a second.")
    #expect(first?.asked == .words("No."))
    #expect(first?.arguments.map(\.name) == [RecordText("path", look: .mono)])
    #expect(first?.modelWordsAre == "its own words, not checked")
    #expect(first?.next?.item == ItemId(rawValue: "st2"))
    #expect(first?.next?.words == "Step 2")
    // Within one model call the next is the next call; the last has none.
    let second = stepPanel(
        try await panel(
            .step(run, ItemId(rawValue: "st2")), items: invoiceSteps, runs: runs,
            answers: [try stepAnswer(invoiceSteps[1], summary: true)]))
    #expect(second?.next?.item == ItemId(rawValue: "st3"))
    #expect(second?.next?.words == "Next call")
    #expect(second?.modelWordsAre == "a summary of its thinking, not checked")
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
    let navigation = Navigation(top: .activity)
    navigation.open(.runDetails(chat, run))
    navigation.openChatPanel(.runStep(chat, run, ItemId(rawValue: "st1")))
    navigation.openChatPanel(.runStep(chat, run, ItemId(rawValue: "st2")))
    #expect(navigation.trail == [.activity, .runStep(chat, run, ItemId(rawValue: "st2"))])
    // Closed, the chat stands where its panel was, so "Back" leads to the
    // page the run was opened from.
    navigation.closeChatPanel(of: chat)
    #expect(navigation.trail == [.activity, .chat(chat)])
    navigation.openChatPanel(.runDetails(chat, run))
    navigation.closeChatPanel(of: chat)
    #expect(navigation.trail == [.activity, .chat(chat)])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRunAtWorkIsNotYetJudged() async throws {
    let working = runJSON(
        fields: #""state": "working", "differs": false, "changes": 0, "can_undo": false"#)
    let shown = details(try await panel(.details(run), items: invoiceSteps, runs: [working]))
    #expect(shown?.look == .atWork)
    #expect(shown?.verdict == "Working, not checked yet")
    #expect(shown?.worth == [])
}
