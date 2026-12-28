// A question's heading: the app's question for a label it knows, with the
// call's target after it when there is one, and the harness's title for a
// label it does not know or for no label at all.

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
    #expect(heading == .asks("Save this file?", target: target))
}

@Test func aKnownLabelWithNoTargetAsksInTheAppsWordsAlone() {
    #expect(
        question(label: "ran_command", target: nil).heading
            == .asks("Run this command?", target: nil))
}

@Test func eachKnownLabelHasItsQuestion() {
    let asked = [
        "wrote_file", "edited_file", "read_file", "searched_files", "read_web_page",
        "searched_web", "researched_web", "ran_command",
    ].map { question(label: $0, target: nil).heading }
    #expect(
        asked
            == [
                "Save this file?", "Change this file?", "Read this file?", "Search these files?",
                "Read this web page?", "Search the web for this?",
                "Research this on the web?", "Run this command?",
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
    #expect(press.heading == .asks("Press this on the page?", target: element))
    #expect(
        question(label: "pressed_on_page", target: nil, arguments: []).heading
            == .asks("Press this on the page?", target: nil))
}

@Test func aJobToRunAndANewSkillAreNamedByTheirOwnNames() {
    let named = { (text: String) in
        MarkedText(text: text, source: .model, unseen: [], cut: false)
    }
    let job = question(
        label: "ran_job", target: "job:garden-notes", arguments: [("job", "garden-notes")])
    #expect(job.heading == .asks("Run this job now?", target: named("garden-notes")))
    let skill = question(
        label: "proposed_skill", target: "skill:trip-plan",
        arguments: [("description", "Plan a trip."), ("name", "trip-plan")])
    #expect(skill.heading == .asks("Keep this new skill?", target: named("trip-plan")))
    let changed = question(
        label: "changed_skill", target: "skill:trip-plan",
        arguments: [("new", "Go by train."), ("skill", "trip-plan")])
    #expect(
        changed.heading == .asks("Change this skill from now on?", target: named("trip-plan")))
}

@Test func anUnknownLabelKeepsTheHarnesssTitle() {
    let unknown = question(label: "used_tool", target: "made-up")
    #expect(unknown.heading == .harness(unknown.title))
    #expect(unknown.title.text == "write_file asks for your yes.")
}

@Test func aQuestionWithNoLabelKeepsTheHarnesssTitle() {
    // A service older than the label sends none, though the call names a
    // file the app has words for.
    let unlabelled = question(label: nil, target: "made-up")
    #expect(unlabelled.heading == .harness(unlabelled.title))
}
