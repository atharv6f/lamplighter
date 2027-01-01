// A question's heading: the app's question for a label it knows, with the
// call's target after it when there is one, and one question with the tool's name
// for a label it does not know or for no label at all.

import Core
import LinkRecords
import TestKit
import Testing

private func question(
    label: String?, target: String?, arguments: [(String, String)] = [("path", "a.txt")]
) -> Question {
    let marked = { (text: String, source: String) -> Json in
        .object([
            "text": .string(text), "source": .string(source), "unseen": .array([]),
            "cut": .bool(false),
        ])
    }
    return MadeUp.question(
        "q1", session: "s1",
        with: [
            "label": label.map { .string($0) } ?? .null,
            "target": target.map { marked($0, "model") } ?? .null,
            "summary": marked("write_file asks for your yes.\n  path: a.txt", "harness"),
            "arguments": .array(
                arguments.map { .object(["name": .string($0.0), "value": marked($0.1, "model")]) }
            ),
        ])
}

@Test func aKnownLabelAsksInTheAppsWordsWithItsTarget() {
    let heading = question(label: "wrote_file", target: "app-test-note.txt").heading
    let target = MarkedText(text: "app-test-note.txt", source: .model, unseen: [], cut: false)
    #expect(heading == .asks("Save file?", target: target))
}

@Test func aKnownLabelWithNoTargetAsksInTheAppsWordsAlone() {
    #expect(
        question(label: "ran_command", target: nil).heading
            == .asks("Run command?", target: nil))
}

@Test func eachKnownLabelHasItsQuestion() {
    let asked = [
        "wrote_file", "edited_file", "read_file", "searched_files", "read_web_page",
        "searched_web", "researched_web", "ran_command",
    ].map { question(label: $0, target: nil).heading }
    #expect(
        asked
            == [
                "Save file?", "Edit file?", "Read file?", "Search files?",
                "Open web page?", "Search the web?",
                "Research on the web?", "Run command?",
            ].map { QuestionHeading.asks($0, target: nil) })
}

@Test(arguments: [false, true])
func aChangeToItsOwnPagesIsAskedInTheServicesSentence(cut: Bool) {
    let line: Json = .object([
        "text": .string("Gmail asks before it sends."), "source": .string("harness"),
        "unseen": .array([]), "cut": .bool(cut),
    ])
    let asked = MadeUp.question(
        "q1", session: "s1",
        with: [
            "label": .string("changed_lamplighter"),
            "own_change": .object([
                "line": line, "was": .string("Gmail sends by itself."),
                "page": .string("connections"), "id": .string("gmail"),
            ]),
            "arguments": .array([.object(["name": .string("do"), "value": line])]),
        ])
    let target = MarkedText(
        text: "Gmail asks before it sends.", source: .harness, unseen: [], cut: cut)
    #expect(asked.heading == .asks("Make this change?", target: target))
    #expect(asked.changes.map(\.was) == ["Gmail sends by itself."])
    // The call's own words are there to read when the sentence is not whole.
    #expect(asked.changes.map(\.arguments.count) == [cut ? 1 : 0])
}

@Test func aPressOnAPageIsNamedByThePartItPresses() {
    // The target names only the page, which the box shows with the rest.
    let press = question(
        label: "pressed_on_page", target: "press:https://made-up.example/form",
        arguments: [
            ("element", "Submit order"), ("page", "https://made-up.example/form"),
            ("ref", "e44"),
        ])
    let element = MarkedText(text: "Submit order", source: .model, unseen: [], cut: false)
    #expect(press.heading == .asks("Press on page?", target: element))
    #expect(
        question(label: "pressed_on_page", target: nil, arguments: []).heading
            == .asks("Press on page?", target: nil))
}

@Test func aJobToRunAndANewSkillAreNamedByTheirOwnNames() {
    let named = { (text: String) in
        MarkedText(text: text, source: .model, unseen: [], cut: false)
    }
    let job = question(
        label: "ran_job", target: "job:garden-notes", arguments: [("job", "garden-notes")])
    #expect(job.heading == .asks("Run job?", target: named("garden-notes")))
    let skill = question(
        label: "proposed_skill", target: "skill:trip-plan",
        arguments: [("description", "Plan a trip."), ("name", "trip-plan")])
    #expect(
        skill.heading
            == .setsUp(
                JobsLine("Create the skill ") + JobsLine([.record(RecordText("trip-plan"))]) + "?"))
    let changed = question(
        label: "changed_skill", target: "skill:trip-plan",
        arguments: [("new", "Go by train."), ("skill", "trip-plan")])
    #expect(
        changed.heading
            == .setsUp(JobsLine("Update ") + JobsLine([.record(RecordText("trip-plan"))]) + "?"))
}

@MainActor @Test func aCallWithNoQuestionOfItsOwnIsNamedByItsTool() {
    let tool = MarkedText(text: "Made up tool", source: .harness, unseen: [], cut: false)
    // A service older than the label sends none.
    for label in ["used_tool", nil] {
        let asked = question(label: label, target: "made-up")
        #expect(asked.heading == .asks("Allow this action?", target: tool))
        #expect(ActRig().card(asked).heading == .asks("Allow this action?", target: nil))
    }
}

@Test func aPostAndAPushLeaveOutTheirCodes() {
    let asked = [
        "pushed_branch", "sent_slack_message", "saved_slack_draft", "added_notion_page",
    ].map { question(label: $0, target: "slack__send_message/C0MADEUP").heading }
    #expect(
        asked
            == ["Push changes?", "Post message?", "Save draft?", "Create page?"]
            .map { QuestionHeading.asks($0, target: nil) })
}

@MainActor @Test func theCardsTitleLeavesOutWhatItsBodyShows() {
    let rig = ActRig()
    let save = question(label: "wrote_file", target: "a.txt")
    #expect(rig.card(save).heading == .asks("Save file?", target: nil))
    // With no arguments, nothing else on the card says what it is about.
    let bare = question(label: "wrote_file", target: "a.txt", arguments: [])
    #expect(rig.card(bare).heading == bare.heading)
    // The body of a new skill has all but its name.
    let skill = question(
        label: "proposed_skill", target: "skill:trip-plan", arguments: [("name", "trip-plan")])
    #expect(rig.card(skill).heading == skill.heading)
}

@Test func aPushNamesTheRepositoryItGoesTo() {
    let heading = { (target: String) in question(label: "pushed_branch", target: target).heading }
    let named = QuestionHeading.setsUp(
        JobsLine("Push changes to ") + JobsLine([.record(RecordText("site-tools"))]) + "?")
    #expect(heading("https://github.com/made-up/site-tools.git lamplighter/ws1") == named)
    #expect(heading("git@github.com:made-up/site-tools lamplighter/ws1") == named)
    #expect(heading("somewhere") == .asks("Push changes?", target: nil))
}
