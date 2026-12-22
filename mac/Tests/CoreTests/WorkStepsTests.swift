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
    _ steps: [StepItem], endings: [ItemId: QuestionEnding] = [:], atWork: Bool = false
) -> WorkRow? {
    workRow(steps, endings: endings, atWork: atWork)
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
        (.refused, "Editing a.txt (refused)"), (.skipped, "Editing a.txt (did not run)"),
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
    #expect(lines(row([step("a", "ran_command", .failed, asked: "ls")])) == ["Running ls (failed)"])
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
            "Read 2 files", "2 edits refused", "Read 3.txt", "Star message (2 times)", "?",
        ])
    #expect(work?.groups[0].steps.map { said($0.line) } == ["Read 1.txt", "Read 2.txt"])
    #expect(work?.holds(ItemId(rawValue: "b")) == true)
    #expect(work?.holds(ItemId(rawValue: "z")) == false)
}

@Test func aStepTheOwnerWasAskedAboutSaysTheAnswerOnALineOfItsOwn() {
    let endings: [(QuestionEnding, StepState, String)] = [
        (.yes, .done, "Ran ls (you said yes)"), (.no, .refused, "Running ls (you said no)"),
        (.unexpected, .refused, "Running ls (you said no)"),
        (.expired, .refused, "Running ls (no answer in time)"),
        (.setAside, .refused, "Running ls (set aside for your message)"),
        (.runEnded, .skipped, "Running ls (not answered)"),
        // A yes does not hide that the step then failed.
        (.yes, .failed, "Running ls (failed)"),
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

@Test func workThatIsOverFoldsToWhatItCameTo() {
    let work = row([
        step("a", "searched_files", asked: "invoice"), step("b", "read_file"),
        step("c", "ran_command"), step("d", "read_file"), step("e", "used_tool"),
        step("f", "edited_file", .failed), step("g", "edited_file"), step("h", "wrote_file"),
    ])
    #expect(work?.folded == work?.groups.count)
    #expect(
        work?.summary
            == "Searched files, read 2 files, ran 1 command, made 1 tool call, 2 more steps, 1 edit failed"
    )
    // One line is its own summary, so it is not folded.
    #expect(row([step("a", "read_file"), step("b", "read_file")])?.folded == 0)
}

@Test func aRunAtWorkKeepsItsNewestLinesInView() {
    let labels = ["read_file", "edited_file"]
    let steps = (0..<9).map { step("s\($0)", labels[$0 % 2]) }
    let work = row(steps, atWork: true)
    #expect(work?.groups.count == 9)
    #expect(work?.folded == 3)
    #expect(work?.summary == "Read 2 files, edited 1 file")
    #expect(row(Array(steps.prefix(6)), atWork: true)?.folded == 0)
}

@Test func aFlaggedTextAndReadOnlyAreSaidWithoutOpeningAnything() {
    let work = row([
        step("a", "read_file"), step("b", "read_web_page", flagged: true),
        step("c", "edited_file", .refused, rule: "mode_read_only"),
    ])
    #expect(work?.notes == [.flagged(ItemId(rawValue: "b")), .readOnly])
    #expect(row([step("a", "edited_file", .refused)])?.notes == [])
}
