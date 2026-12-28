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
    {"models": [{"name": "local", "on_this_mac": true, "priced": false, "thinking": [], "up": true},
                {"name": "made-up-paid", "on_this_mac": false, "priced": true, "thinking": []}],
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

/// The figures at the top as they read: "41 s Duration".
private func figures(_ details: ChatDetails?) -> [String] {
    details?.figures.map { $0.value.text + " " + $0.name.text } ?? []
}

/// A step that began and ended at these seconds of the run's first minute.
private func timed(_ step: String, from start: String, to end: String) -> String {
    step.replacingOccurrences(
        of: #""at": "2026-12-09T22:15:10Z""#,
        with: #""at": "2026-12-09T22:15:\#(start)Z", "ended_at": "2026-12-09T22:15:\#(end)Z""#)
}

private func timeline(_ details: ChatDetails?) -> [TimelineRow] {
    guard case .shown(let rows)? = details?.timeline else {
        Issue.record("no timeline: \(String(describing: details?.timeline))")
        return []
    }
    return rows
}

private let invoiceSteps = [
    stepJSON("st1", step: 1, label: "searched_files", target: "work/invoices", size: 12),
    stepJSON("st2", step: 2, label: "read_file", target: "a.txt"),
    stepJSON("st3", step: 2, label: "read_file", target: "b.txt"),
    stepJSON(
        "st4", step: 3, label: "edited_file", target: "a.txt", actionClass: "reversible_write"),
]

@MainActor @Test(.timeLimit(.minutes(1))) func theTimelineSharesTheRunBetweenTheModelAndItsTools()
    async throws
{
    let shown = details(
        try await panel(
            .details(run),
            items: [
                timed(invoiceSteps[0], from: "08.000", to: "08.400"),
                timed(invoiceSteps[1], from: "20.000", to: "21.000"),
                timed(invoiceSteps[2], from: "20.000", to: "22.000"),
                replyJSON("rp1").replacingOccurrences(of: "22:16:04Z", with: "22:15:40Z"),
            ], runs: [endedRun(totals: totals(steps: 3))]))
    let rows = timeline(shown)
    #expect(
        rows.map(\.name) == [
            .words("Thinking"), .words("Searched files"), .words("Thinking"),
            .words("Read 2 files"), .words("Response"), .words("Checked the result"),
        ])
    #expect(rows.map(\.took) == ["4 s", "0.4 s", "12 s", "2 s", "18 s", "5 s"])
    #expect(rows.map(\.worker)[1] == .tool(.search))
    // A tool's row opens its first call; the model's own have none.
    #expect(rows.map(\.opens?.rawValue) == [nil, "st1", nil, "st2", nil, nil])
    // In Phoenix each row opens the call it stands for. The response is the
    // run's last model call, and the check is seen on the run itself.
    #expect(
        rows.map(\.trace) == [
            .modelCall(1), .toolCall(ItemId(rawValue: "st1")), .modelCall(2),
            .toolCall(ItemId(rawValue: "st2")), .modelCall(3), .run,
        ])
    // The run took 41 seconds from its start, four before the first call.
    #expect(rows[0].start == 0)
    #expect(abs(rows[1].start - 4.0 / 41) < 0.001)
    #expect(abs(rows[4].length - 18.0 / 41) < 0.001)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theWaitForAModelToDownloadIsNoPartOfTheRunsTime()
    async throws
{
    let waited = endedRun(totals: totals(steps: 1)).replacingOccurrences(
        of: #""started_at": "2026-12-09T22:15:04Z""#,
        with: #""started_at": "2026-12-09T21:15:04Z", "model_chosen_at": "2026-12-09T22:15:05Z""#)
    let shown = details(
        try await panel(
            .details(run), items: [timed(invoiceSteps[0], from: "08.000", to: "08.400")],
            runs: [waited], answers: [held("model.list", localModel)]))
    #expect(timeline(shown).first?.took == "3 s")
    #expect(figures(shown).first == "40 s Duration")
}

@MainActor @Test(.timeLimit(.minutes(1))) func differentToolsOfOneModelCallHaveRowsOfTheirOwn()
    async throws
{
    let shown = details(
        try await panel(
            .details(run),
            items: [
                stepJSON("a", step: 1, label: "read_file"),
                stepJSON("b", step: 1, label: "read_file"),
                stepJSON("c", step: 1, label: "ran_command"),
            ], runs: [endedRun(totals: totals())]))
    #expect(
        timeline(shown).filter { $0.opens != nil }.map(\.name) == [
            .words("Read 2 files"), .words("Ran 1 command"),
        ])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aQuestionsWaitIsSaidBesideItsStep() async throws {
    let asked = timed(invoiceSteps[3], from: "08.000", to: "38.000")
        .replacingOccurrences(of: #""decision": "allow""#, with: #""decision": "ask""#)
    let shown = details(
        try await panel(.details(run), items: [asked], runs: [endedRun(totals: totals())]))
    #expect(timeline(shown).map(\.waitedForYou) == [false, true, false])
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

@MainActor @Test(.timeLimit(.minutes(1))) func theFiguresAreTheOnesTheRecordHas() async throws {
    let modelList = try held("model.list", localModel)
    let cached = totals().replacingOccurrences(
        of: #""tokens_in": 100"#, with: #""tokens_in": 36700, "tokens_cached": 34400"#)
    let here = details(
        try await panel(
            .details(run), items: invoiceSteps, runs: [endedRun(totals: cached)],
            answers: [modelList]))
    // The model on this Mac costs nothing for each use.
    #expect(figures(here) == ["41 s Duration", "94% Cache hit rate"])
    #expect(here?.tokens?.input == "36,700")
    #expect(here?.tokens?.cache?.cached == "34,400")
    #expect(here?.tokens?.cache?.cachedPercent == "94%")
    #expect(here?.tokens?.output == "10")
    // A service that does not say how much was cached gives no rate.
    let paid = details(
        try await panel(
            .details(run), items: [],
            runs: [endedRun(totals: totals(models: #"["made-up-paid"]"#, cost: "1200000"))],
            answers: [modelList]))
    #expect(figures(paid) == ["41 s Duration", "$1.20 Cost"])
    #expect(paid?.tokens?.cache == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSumThatLeavesACallOutSaysSo() async throws {
    func partly(_ models: String) -> String {
        totals(models: models).replacingOccurrences(
            of: #""cost_at_least": 0"#, with: #""cost_at_least": 400000"#)
    }
    let modelList = try held("model.list", localModel)
    // The model on this Mac has no price because it costs nothing, so the
    // sum of the paid calls is the whole cost.
    let both = details(
        try await panel(
            .details(run), items: [],
            runs: [endedRun(totals: partly(#"["local", "made-up-paid"]"#))], answers: [modelList]))
    #expect(figures(both) == ["41 s Duration", "$0.40 Cost"])
    let unpriced = details(
        try await panel(
            .details(run), items: [],
            runs: [endedRun(totals: partly(#"["made-up-paid", "no-longer-listed"]"#))],
            answers: [modelList]))
    #expect(figures(unpriced) == ["41 s Duration", "$0.40 Cost, at least"])
    // A model that is no longer in the settings is not said to be here.
    #expect(unpriced?.models.map(\.onThisMac) == [false, false])
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachModelIsNamedWithWhereItRuns() async throws {
    let modelList = try held(
        "model.list",
        localModel.replacingOccurrences(
            of: #""name": "local""#,
            with: #""name": "local", "label": "Made-up 35B", "shown_as": "Work""#))
    let both = totals(models: #"["local", "made-up-paid"]"#)
    let shown = details(
        try await panel(
            .details(run), items: invoiceSteps, runs: [endedRun(totals: both)],
            answers: [modelList]))
    #expect(shown?.models.map(\.name) == [RecordText("Made-up 35B"), RecordText("made-up-paid")])
    #expect(shown?.models.map(\.onThisMac) == [true, false])
    // Until the settings are read, where a model runs is not known.
    let notYet = details(
        try await panel(.details(run), items: invoiceSteps, runs: [endedRun(totals: both)]))
    #expect(notYet?.models == [])
}

@MainActor @Test(.timeLimit(.minutes(1))) func theSourcesAreTheFilesAndPagesItReadEachOnce()
    async throws
{
    let shown = details(
        try await panel(
            .details(run),
            items: [
                stepJSON("a", step: 1, label: "read_file", target: "a.txt"),
                stepJSON("b", step: 1, label: "read_file", target: "a.txt"),
                stepJSON("c", step: 1, label: "read_file", state: "failed", target: "gone.txt"),
                stepJSON("d", step: 1, label: "read_web_page", target: "made-up.example/one"),
                stepJSON("e", step: 1, label: "read_file", target: "b.txt"),
                stepJSON("f", step: 1, label: "read_file", target: "c.txt"),
                stepJSON("g", step: 1, label: "searched_files", target: "work"),
            ], runs: [endedRun(totals: totals())]))
    #expect(shown?.sources?.first.map(\.name.text) == ["a.txt", "made-up.example/one", "b.txt"])
    #expect(shown?.sources?.first.map(\.kind) == [.read, .web, .read])
    #expect(shown?.sources?.more == 1)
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

@MainActor @Test(.timeLimit(.minutes(1))) func aRunWhoseItemsAreNotHeldIsCountedFromItsTotals()
    async throws
{
    let shown = details(
        try await panel(.details(run), items: [], runs: [endedRun(totals: totals(steps: 4))]))
    #expect(shown?.timeline == .counted("4 steps, 3 tool calls"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRunAtWorkShowsItsTimeUpToItsLastEndedStep()
    async throws
{
    let working = runJSON(
        fields: #""state": "working", "differs": false, "changes": 0, "can_undo": false"#)
    let first = timed(
        stepJSON("s1", step: 1, label: "searched_files"), from: "06", to: "08")
    let running = stepJSON("s2", step: 2, label: "edited_file", state: "running")
    let shown = details(
        try await panel(.details(run), items: [first, running], runs: [working]))
    #expect(
        timeline(shown).map(\.name) == [
            .words("Thinking"), .words("Searched files"),
        ])
    // Nothing has ended yet, and the service has no counts before the end.
    let begun = details(try await panel(.details(run), items: [running], runs: [working]))
    #expect(begun != nil && begun?.timeline == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedOrFailedCallIsNeverNamedAsDone()
    async throws
{
    let shown = details(
        try await panel(
            .details(run),
            items: [
                stepJSON("w1", step: 1, label: "wrote_file", state: "refused"),
                stepJSON(
                    "e1", step: 2, label: "edited_file", state: "failed",
                    actionClass: "reversible_write"),
                stepJSON(
                    "e2", step: 2, label: "edited_file", actionClass: "reversible_write"),
                replyJSON("rp1"),
            ],
            runs: [endedRun(totals: totals(steps: 3))]))
    #expect(
        timeline(shown).filter { $0.opens != nil }.map(\.name) == [
            .words("1 write blocked"), .words("1 of 2 edits didn't happen"),
        ])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFailedReadIsNoChangeThatDidntHappen()
    async throws
{
    let shown = details(
        try await panel(
            .details(run),
            items: [
                stepJSON("a1", step: 1, label: "made_up_label", state: "failed"),
                stepJSON("f1", step: 2, label: "read_file", state: "failed"),
                stepJSON("f2", step: 2, label: "read_file"),
                stepJSON("f3", step: 2, label: "read_file"),
                stepJSON("s1", step: 3, label: "searched_files", state: "failed"),
                stepJSON("s2", step: 3, label: "searched_files", state: "failed"),
                stepJSON(
                    "m1", step: 4, label: "edited_file", state: "failed",
                    actionClass: "reversible_write"),
                replyJSON("rp1"),
            ],
            runs: [endedRun(totals: totals(steps: 5))]))
    let calls = timeline(shown).filter { $0.opens != nil }
    #expect(
        calls.map(\.name) == [
            .tool(RecordText("Made up tool")), .words("1 of 3 reads failed"),
            .words("2 searches failed"), .words("1 of 1 edit didn't happen"),
        ])
    // One failed read is named, with the same quiet word as in the chat.
    #expect(calls.map(\.aside) == ["failed", nil, nil, nil])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNoticeInTheReplysPlaceIsNoStep() async throws {
    // No model answered: Lamplighter wrote the notice, and no step was made.
    let shown = details(
        try await panel(
            .details(run), items: [replyJSON("n1", kind: "notice")],
            runs: [endedRun(totals: totals(steps: 0))]))
    #expect(shown?.timeline == .counted("0 steps, 3 tool calls"))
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
