// The lines of a run's work in a chat: what each step's line says, which
// steps share a line, what folds and what it folds to, and what is said
// without opening anything.

import LinkRecords
import Testing
import Words

@testable import Core

private func words(_ text: String, _ source: TextSource = .model) -> MarkedText {
    MarkedText(text: text, source: source, unseen: [], cut: false)
}

private func step(
    _ id: String, _ label: String, tool: String = "made_up_tool", _ state: StepState = .done,
    target: String? = nil, asked: String? = nil, rule: String = "made-up", flagged: Bool = false
) -> StepItem {
    StepItem(
        id: ItemId(rawValue: id), run: RunId(rawValue: "r1"),
        at: Time(text: "2026-12-09T14:15:04Z")!, step: 1, tool: tool, label: label,
        target: target.map { words($0) }, askedFor: asked.map { words($0) }, actionClass: .read,
        outward: false, decision: .allow, rule: rule, ruleReason: words("Made up", .harness),
        state: state, readOutside: false, flagged: flagged)
}

private func row(
    _ steps: [StepItem], endings: [ItemId: QuestionEnding] = [:],
    thought: [ItemId: Double] = [:], atWork: Bool = false
) -> WorkRow? {
    workRow(steps, endings: endings, thought: thought, atWork: atWork)
}

/// A line as it reads, for a target or a tool's name drawn as they are.
private func said(_ line: StepLine) -> String {
    let lead =
        switch line.lead {
        case .words(let words): words.text
        case .tool(let tool): tool == RecordText("Star message") ? "Star message" : "?"
        }
    return [lead, line.target?.text, line.aside.map { "(" + $0.text + ")" }]
        .compactMap { $0 }.joined(separator: " ")
}

private func lines(_ row: WorkRow?) -> [String] { row?.groups.map { said($0.line) } ?? [] }

@Test func whatAChatDoesWithArtifactsReadsAsASentence() {
    let work = row([
        step("a", "asked_how_to_make", tool: "make_artifact"),
        step("b", "made_page", tool: "make_artifact", asked: "Rent or buy"),
        step("c", "read_artifact", tool: "read_artifact"),
        step("d", "changed_document", tool: "change_artifact", target: "artifacts"),
        step("e", "searched_artifacts", tool: "find_artifacts", asked: "rent"),
        step("f", "made_sheet", tool: "make_artifact", .running, asked: "Trip"),
    ])
    #expect(
        lines(work) == [
            "Got ready to make it", "Made Rent or buy", "Read what was made earlier",
            "Changed a document", "Looked for rent", "Making Trip",
        ])
    for tool in ["make_artifact", "read_artifact", "change_artifact", "find_artifacts"] {
        #expect(ToolNames.ownWords(tool) != nil)
    }
    for label in artifactPhrases.keys { #expect(WorkingTheme(label: label) != nil) }
}

@Test func aStepInAnAccountNeverShowsItsToolsOwnNameOrIds() {
    let work = row([
        step(
            "a", "searched_mail", tool: "gmail__search_threads", target: "gmail__search_threads",
            asked: "from Sam, dinner"),
        step("b", "read_email", tool: "gmail__get_thread", target: "gmail__get_thread"),
        step("c", "starred_email", tool: "gmail__star", target: "gmail__star/made-up-id"),
        step(
            "d", "added_event", tool: "calendar__add_event", .running,
            target: "calendar__add_event", asked: "Dinner with Sam"),
    ])
    #expect(
        lines(work) == [
            "Searched Gmail for from Sam, dinner", "Read 1 email", "Starred 1 email",
            "Adding to Calendar: Dinner with Sam",
        ])
}

@Test func aStepsLineSaysWhatItAskedForOrTouched() {
    let work = row([
        step("a", "searched_files", target: "notes", asked: "invoice"),
        step("b", "read_file", target: "april.txt"),
        step("c", "searched_files"),
        step("d", "used_tool", tool: "mail__star_message", target: "made-up-mail"),
        step("e", "ran_command", asked: "ls notes"),
        step("f", "looked_into", asked: "Which is due?"),
        step("g", "pressed_on_page", target: "press:made-up.example", asked: "Submit"),
    ])
    #expect(
        lines(work) == [
            "Searched for invoice", "Read april.txt", "Searched files",
            "Star message made-up-mail", "Ran ls notes", "Looked into: Which is due?",
            "Pressed Submit",
        ])
    #expect(
        work?.groups.map(\.kind) == [.search, .read, .search, .other, .run, .search, .web])
    #expect(row([]) == nil)
}

@Test func aStepThatDidNotPlainlyHappenIsNeverSaidAsDone() {
    let states: [(StepState, String)] = [
        (.running, "Editing a.txt"), (.failed, "Editing a.txt (failed)"),
        (.refused, "Didn't edit a.txt (blocked)"), (.skipped, "Didn't edit a.txt"),
        (.unknown, "Editing a.txt (may not have happened)"),
        (StepState(rawValue: "made_up_state"), "Editing a.txt (may not have happened)"),
        (.undone, "Edited a.txt (undone)"),
    ]
    for (state, line) in states {
        let work = row([step("a", "edited_file", state, target: "a.txt")])
        #expect(lines(work) == [line], "\(state)")
        #expect(work?.groups[0].line.atWork == (state == .running))
    }
    // What it asked for follows the same words.
    #expect(lines(row([step("a", "ran_command", .failed, asked: "ls")])) == ["Ran ls (failed)"])
}

@Test func undoingAStepLeavesItsLineAndTheCount() {
    let undone: [(Set<Int>, String)] = [
        ([], "Made 3 writes"), ([1], "Made 3 writes (1 undone)"),
        ([0, 2], "Made 3 writes (2 undone)"), ([0, 1, 2], "Made 3 writes (undone)"),
    ]
    for (which, line) in undone {
        let work = row(
            (0..<3).map {
                step("\($0)", "wrote_file", which.contains($0) ? .undone : .done, target: "a.txt")
            })
        #expect(lines(work) == [line])
        #expect(work?.summary == WorkSummary(completed: "Completed 1 step", all: true))
        // Opened, the line says which ones.
        #expect(
            work?.groups[0].steps.map { said($0.line) }
                == (0..<3).map { "Wrote a.txt" + (which.contains($0) ? " (undone)" : "") })
    }
    // One that failed did not happen, so it stays apart.
    let failed = row([step("a", "wrote_file", .undone), step("b", "wrote_file", .failed)])
    #expect(failed?.groups.count == 2)
    // A tool with no words here keeps its count beside what was undone.
    let starred = [StepState.done, .undone].enumerated().map {
        step("\($0.offset)", "used_tool", tool: "mail__star_message", $0.element)
    }
    #expect(lines(row(starred)) == ["Star message (2 times, 1 undone)"])
}

@Test func aToolWithNoWordsHereSaysHowItWentAfterItsName() {
    for (state, line) in [
        (StepState.refused, "Star message (blocked)"), (.skipped, "Star message (didn't run)"),
    ] {
        let work = row([step("a", "used_tool", tool: "mail__star_message", state)])
        #expect(lines(work) == [line])
    }
}

@Test func whatItAskedTheOwnerOrLeftForThemIsSaidInWords() {
    let work = row([
        step("a", "asked_you", tool: "ask_you", target: "you", asked: "Which Sam?"),
        step("b", "handed_over", tool: "hand_over", target: "you", asked: "Pay for the ticket"),
        step("c", "asked_you", tool: "ask_you", .refused, target: "you", asked: "Which day?"),
        step("d", "asked_you", tool: "ask_you", target: "you"),
    ])
    #expect(
        lines(work) == [
            "Asked you: Which Sam?", "Left for you: Pay for the ticket",
            "Didn't ask you: Which day? (blocked)", "Asked you",
        ])
    #expect(work?.groups.map(\.kind) == [.question, .question, .question, .question])
}

@Test func theRestOfALongOutputIsNotNamedByItsCode() {
    let read = step("a", "read_output", tool: "read_output", target: "12c0a245-1bc77e24-28955")
    #expect(lines(row([read])) == ["Read more of an output"])
}

@Test func aCommandThatFailedIsSaidAsRunSinceItRan() {
    #expect(
        lines(row([step("a", "ran_command", .failed, target: "ls notes")]))
            == ["Ran ls notes (failed)"])
    #expect(lines(row([step("a", "ran_tests", .failed)])) == ["Ran the tests (failed)"])
    // One that was blocked never ran.
    #expect(
        lines(row([step("a", "ran_command", .refused, asked: "ls")])) == ["Didn't run ls (blocked)"]
    )
}

@Test func stepsOfOneKindInARowShareALineAndOpenToEach() {
    let work = row([
        step("a", "read_file", target: "1.txt"), step("b", "read_file", target: "2.txt"),
        step("c", "edited_file", .refused), step("d", "edited_file", .refused),
        step("e", "read_file", target: "3.txt"),
        step("f", "used_tool", tool: "mail__star_message"),
        step("g", "used_tool", tool: "mail__star_message"),
        step("h", "used_tool", tool: "mail__send"),
    ])
    #expect(
        lines(work) == [
            "Read 2 files", "2 edits blocked", "Read 3.txt", "Star message (2 times)", "?",
        ])
    #expect(work?.groups[0].steps.map { said($0.line) } == ["Read 1.txt", "Read 2.txt"])
    #expect(work?.holds(ItemId(rawValue: "b")) == true)
    #expect(work?.holds(ItemId(rawValue: "z")) == false)
}

@Test func aStepTheOwnerWasAskedAboutSaysTheAnswerOnALineOfItsOwn() {
    let endings: [(QuestionEnding, StepState, String)] = [
        (.yes, .done, "Ran ls (you allowed it)"),
        (.no, .refused, "Didn't run ls (you didn't allow it)"),
        (.unexpected, .refused, "Didn't run ls (you didn't allow it)"),
        (.expired, .refused, "Didn't run ls (timed out)"),
        (.setAside, .refused, "Didn't run ls (set aside for your message)"),
        (.runEnded, .skipped, "Didn't run ls (not answered)"),
        // A yes does not hide that the step then failed, or that it came so
        // late that nothing ran on it.
        (.yes, .failed, "Ran ls (failed)"), (.yes, .skipped, "Didn't run ls"),
    ]
    for (ending, state, line) in endings {
        let work = row(
            [step("a", "ran_command", state, asked: "ls"), step("b", "ran_command", state)],
            endings: [ItemId(rawValue: "a"): ending])
        #expect(lines(work).first == line, "\(ending)")
        #expect(work?.groups.count == 2)
    }
}

@Test func aStepThatWaitsOnTheOwnerIsLeftToItsCard() {
    #expect(row([step("a", "ran_command", .asking)]) == nil)
    #expect(
        lines(row([step("a", "read_file"), step("b", "ran_command", .asking)], atWork: true))
            == ["Read 1 file"])
}

@Test func workThatIsOverFoldsToHowMuchWasCompleted() {
    let work = row([
        step("a", "searched_files", asked: "invoice"), step("b", "read_file"),
        step("c", "ran_command"), step("d", "read_file"), step("e", "used_tool"),
        step("f", "edited_file", .failed), step("g", "edited_file"), step("h", "wrote_file"),
    ])
    #expect(work?.folded == work?.groups.count)
    #expect(work?.summary.completed == "Completed 7 of 8 steps")
    #expect(work?.summary.all == false)
    let one = row([step("a", "read_file")])
    #expect(one?.folded == 1)
    #expect(one?.summary.completed == "Completed 1 step")
}

@Test func aRunAtWorkKeepsItsNewestLinesInView() {
    let labels = ["read_file", "edited_file"]
    let steps = (0..<9).map { step("s\($0)", labels[$0 % 2]) }
    let work = row(steps, atWork: true)
    #expect(work?.groups.count == 9)
    #expect(work?.folded == 3)
    #expect(work?.summary.completed == "Completed 3 steps")
    #expect(row(Array(steps.prefix(6)), atWork: true)?.folded == 0)
    let one = row(Array(steps.prefix(7)), atWork: true)
    #expect(one?.summary.completed == "Completed 1 step")
}

@Test func theCountIsOfTheLinesThatOpenUnderIt() {
    let work = row([
        step("a", "read_file"), step("b", "read_file"), step("c", "ran_command"),
    ])
    #expect(work?.groups.count == 2)
    #expect(work?.summary.completed == "Completed 2 steps")
    #expect(work?.summary.all == true)
}

@Test func aStepStillAtWorkStaysInView() {
    let labels = ["read_file", "edited_file"]
    func steps(_ count: Int, _ name: String) -> [StepItem] {
        (0..<count).map { step("\(name)\($0)", labels[$0 % 2]) }
    }
    let running = step("r", "ran_command", .running)
    #expect(row(steps(2, "a") + [running] + steps(8, "b"), atWork: true)?.folded == 2)
}

@Test func aStepWithNoEndIsNotCompleted() {
    let work = row([step("a", "read_file"), step("b", "ran_command", .running)])
    #expect(work?.summary.completed == "Completed 1 of 2 steps")
}

@Test func aFlaggedTextAndReadOnlyAreSaidWithoutOpeningAnything() {
    let work = row([
        step("a", "read_file"), step("b", "read_web_page", flagged: true),
        step("c", "edited_file", .refused, rule: "mode_read_only"),
    ])
    #expect(work?.notes == [.flagged(ItemId(rawValue: "b")), .readOnly])
    #expect(row([step("a", "edited_file", .refused)])?.notes == [])
}

/// A step of a model call that ran between these seconds after 10:15 PM, or that
/// still runs. The made-up run started at 22:15:04.
private func timed(_ id: String, call: Int, from start: String, to end: String?) throws -> Item {
    let ended = end.map { #", "ended_at": "2026-12-09T22:15:\#($0)Z""# } ?? ""
    return try chatRecord(
        stepJSON(id, step: call, label: "read_file").replacingOccurrences(
            of: #""at": "2026-12-09T22:15:10Z""#,
            with: #""at": "2026-12-09T22:15:\#(start)Z""# + ended))
}

@Test func aThoughtIsTheTimeBeforeTheFirstStepOfAModelCall() throws {
    let run: Run = try chatRecord(runJSON(fields: endedDone))
    let items = [
        try timed("a", call: 1, from: "07", to: "08"),
        // In the same model call, so no thought came before it.
        try timed("b", call: 1, from: "12", to: "20"),
        // Beside the one before, and over sooner.
        try timed("b2", call: 1, from: "13", to: "14"),
        try timed("c", call: 2, from: "28", to: "29"),
        // Too short to say.
        try timed("d", call: 3, from: "29.5", to: nil),
    ]
    #expect(
        thoughtBefore(items, runs: [run.id: run])
            == [ItemId(rawValue: "a"): 3, ItemId(rawValue: "c"): 8])
    // The wait for a model to download was not thinking.
    let waited: Run = try chatRecord(
        runJSON(fields: endedDone + #", "model_chosen_at": "2026-12-09T22:15:05Z""#))
    #expect(thoughtBefore(items, runs: [run.id: waited])[ItemId(rawValue: "a")] == 2)
    // With the start of the run, or its earlier steps, not held here, how
    // long the first of these took is not known.
    #expect(thoughtBefore(items, runs: [:]) == [ItemId(rawValue: "c"): 8])
    #expect(thoughtBefore(Array(items.dropFirst(3)), runs: [run.id: run]) == [:])
    // A restart in between was not thinking.
    let restart: Item = try chatRecord(
        #"""
        {"kind": "marker", "id": "m1", "run": "r1", "at": "2026-12-09T22:15:22Z",
         "marker": "resumed", "line": \#(madeUpWords("Made up."))}
        """#)
    var restarted = items
    restarted.insert(restart, at: 3)
    #expect(
        thoughtBefore(restarted, runs: [run.id: run]) == [ItemId(rawValue: "a"): 3])
}

@Test func aCallThatWroteBeforeItsStepHasNoThoughtOnTheStep() throws {
    let run: Run = try chatRecord(runJSON(fields: endedDone))
    let items = [
        try chatRecord(replyJSON("y1")),
        try timed("a", call: 1, from: "10", to: "11"),
        try timed("b", call: 1, from: "10", to: "12"),
        // The next call wrote nothing first.
        try timed("c", call: 2, from: "20", to: nil),
    ]
    #expect(thoughtBefore(items, runs: [run.id: run]) == [ItemId(rawValue: "c"): 8])
}

@Test func aThoughtStandsAboveTheStepItLedTo() {
    let steps = [
        step("a", "searched_files"), step("b", "read_file", target: "1.txt"),
        step("c", "read_file", target: "2.txt"),
    ]
    let ids = steps.map(\.id)
    let work = row(steps, thought: [ids[0]: 3.2, ids[2]: 8])
    // One between steps that share a line does not part them.
    #expect(lines(work) == ["Searched files", "Read 2 files"])
    #expect(
        work?.groups.map(\.thought) == [Thought(words: "Thought for 3.2 s", step: ids[0]), nil])
    #expect(work?.summary.completed == "Completed 2 steps")
}
