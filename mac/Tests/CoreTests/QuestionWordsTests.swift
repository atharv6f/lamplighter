// The ask card's words: the answers name the action, and say nothing of how the
// owner confirms, whatever the level.

import Core
import Foundation
import LinkRecords
import Testing
import TestKit

private let madeUpText: Json = .object([
    "source": .string("harness"), "text": .string("made-up text"), "cut": .bool(false),
    "unseen": .array([]),
])

private let madeUpJob =
    (try? JSONDecoder().decode(
        Json.self,
        from: Data(
            #"""
            {"changed": ["made-up text"], "check_text": {"cut": false, "source": "harness", "text": "made-up text", "unseen": []}, "draft": "made-up text", "draft_hash": "made-up Hash", "first_look_script": {"cut": false, "source": "harness", "text": "made-up text", "unseen": []}, "job": {"base": "made-up text", "brief": {"cut": false, "source": "harness", "text": "made-up text", "unseen": []}, "catch_up_hours": 7, "check": "made-up text", "connector_tools": ["made-up text"], "days": ["sun"], "enabled": true, "every_minutes": 7, "first_look": {"addresses": ["made-up text"], "script": {"cut": false, "source": "harness", "text": "made-up text", "unseen": []}}, "id": "made-up-job", "job_hash": "made-up Hash", "limits": {"cost": 7, "seconds": 7, "steps": 7}, "mode": "auto", "next_due": "2026-12-09T22:15:04Z", "once": "made-up text", "kept_here": true, "read_outside": true, "reply_place": "phone", "repo": "made-up text", "telling": "news_or_problem", "times": ["made-up text"], "wait_hours": 7, "zone": "made-up text"}, "level": "strong", "made_at": "2026-12-09T22:15:04Z", "planted": [{"caught": true, "name": "made-up text", "wrong": true}]}
            """#.utf8))) ?? .null

private func answers(_ fields: [String: Json]) -> [String] {
    let words = askWords(for: MadeUp.question("q1", session: "s1", with: fields))
    return [words.yes.text, words.no.text]
}

@Test func eachKindOfQuestionIsAnsweredWithItsAction() {
    #expect(answers(["action_class": .string("read")]) == ["Allow", "Don't allow"])
    #expect(answers(["change": madeUpText]) == ["Push", "Don't push"])
    #expect(answers(["proposes_job": madeUpJob]) == ["Create", "Cancel"])
    #expect(answers(["label": .string("proposed_skill")]) == ["Create", "Cancel"])
    #expect(answers(["label": .string("changed_skill")]) == ["Update", "Don't update"])
    #expect(answers(["label": .string("sent_email")]) == ["Send", "Don't send"])
    #expect(answers(["label": .string("saved_email_draft")]) == ["Save draft", "Don't save"])
    #expect(answers(["label": .string("added_event")]) == ["Add", "Don't add"])
    #expect(answers(["action_class": .string("external_message")]) == ["Post", "Don't post"])
    // One that names who it is to is sent, whatever app it is made in.
    let to: Json = .object([
        "name": .string("to"),
        "value": .object([
            "source": .string("model"), "text": .string("sam@example.org"), "cut": .bool(false),
            "unseen": .array([]),
        ]),
    ])
    let sent: [String: Json] = [
        "action_class": .string("external_message"), "arguments": .array([to]),
    ]
    #expect(answers(sent) == ["Send", "Don't send"])
}

@Test func theLevelChangesNoWord() {
    for label in ["sent_email", "proposed_skill", "changed_skill", "made_up"] {
        let fields: [String: Json] = ["label": .string(label)]
        let strong = fields.merging(["level": .string("strong")]) { $1 }
        #expect(answers(strong) == answers(fields), "\(label)")
    }
}

@MainActor @Test func whatDeletesForGoodIsAnsweredWithDelete() {
    let fields: [String: Json] = ["label": .string("ran_command"), "deletes": .bool(true)]
    #expect(answers(fields) == ["Delete", "Cancel"])
    let question = MadeUp.question("q1", session: "s1", with: fields)
    let rig = ActRig()
    #expect(rig.card(question).heading == .asks("Delete permanently?", target: nil))
}

@Test func aFoldersYesSaysHowMuchItOpens() {
    func yes(_ access: String) -> [String] {
        answers(["opens": .object(["path": .string("/made-up"), "access": .string(access)])])
    }
    #expect(yes("read") == ["Allow", "Don't allow"])
    #expect(yes("change") == ["Read and write", "Don't allow"])
}

@Test func theReasonIsGivenInTheAppsOwnWordsForTheRulesAChatMeetsMost() {
    #expect(QuestionWords.askedBecause(rule: "mode_ask") == "This chat is set to Ask")
    #expect(
        QuestionWords.askedBecause(rule: "standing_change") == "It stays in effect after this chat")
    #expect(QuestionWords.askedBecause(rule: "outside_text") == nil)
}
