// The ask card's words: picked from the question's fields, with the canvas's
// sentences and answers where it draws them, and the answers in the order
// of the level.

import Core
import Foundation
import LinkRecords
import Testing
import TestKit

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
private let madeUpText: Json = .object([
    "source": .string("harness"), "text": .string("made-up text"), "cut": .bool(false),
    "unseen": .array([]),
])

private let madeUpJob =
    (try? JSONDecoder().decode(
        Json.self,
        from: Data(
            #"""
            {"changed": ["made-up text"], "check_text": {"cut": false, "source": "harness", "text": "made-up text", "unseen": []}, "draft": "made-up text", "draft_hash": "made-up Hash", "first_look_script": {"cut": false, "source": "harness", "text": "made-up text", "unseen": []}, "job": {"base": "made-up text", "brief": {"cut": false, "source": "harness", "text": "made-up text", "unseen": []}, "catch_up_hours": 7, "check": "made-up text", "connector_tools": ["made-up text"], "days": ["sun"], "enabled": true, "every_minutes": 7, "first_look": {"addresses": ["made-up text"], "script": {"cut": false, "source": "harness", "text": "made-up text", "unseen": []}}, "id": "made-up-job", "job_hash": "made-up Hash", "limits": {"cost": 7, "seconds": 7, "steps": 7}, "mode": "auto", "next_due": "2026-12-09T22:15:04Z", "once": "made-up text", "private": true, "read_outside": true, "reply_place": "phone", "repo": "made-up text", "telling": "news_or_problem", "times": ["made-up text"], "wait_hours": 7, "zone": "made-up text"}, "level": "strong", "made_at": "2026-12-09T22:15:04Z", "planted": [{"caught": true, "name": "made-up text", "wrong": true}]}
            """#.utf8))) ?? .null

private func asked(_ fields: [String: Json]) -> Question {
    MadeUp.question(
        "q1", session: "s1",
        with: fields.merging(["expires_at": .string("2026-12-09T14:41:00Z")]) { given, _ in given })
}

/// An hour before the made-up questions close.
private let askedOn = Date(timeIntervalSince1970: 1796_823_660)

@Test func aQuestionOpenForDaysSaysWhichDayItCloses() {
    let question = asked(["action_class": .string("read")])
    let daysBefore = askedOn.addingTimeInterval(-3 * 86_400)
    #expect(
        askWords(for: question, now: daysBefore, in: london).sentence.text
            .hasSuffix("No answer by Wed 2:41 PM means no."))
}

@Test func anOutwardReadAsksForOnePress() {
    let words = askWords(
        for: asked(["action_class": .string("read"), "outward": .bool(true)]), now: askedOn,
        in: london)
    #expect(
        words.sentence.text
            == "A read that sends something off this Mac: the other side sees what is asked for."
            + " Nothing on your Mac changes, so one press is enough. No answer by 2:41 PM means no."
    )
    #expect(words.yes.text == "Allow once")
    #expect(words.no.text == "Don't allow")
}

@Test func aPushThatCannotBeUndoneNeedsTheStrongerConfirmation() {
    let words = askWords(
        for: asked([
            "action_class": .string("irreversible"), "outward": .bool(true),
            "level": .string("strong"),
            "why_strong": .string("cannot_undo"), "change": madeUpText,
        ]), now: askedOn, in: london)
    #expect(
        words.sentence.text
            == "A push cannot be undone, so this yes needs the stronger confirmation. No answer"
            + " by 2:41 PM means no.")
    #expect(words.yes.text == "Push, with Touch ID")
    #expect(words.no.text == "Don't push")
}

@Test func eachKindOfQuestionHasTheCanvasAnswers() {
    let strong: [String: Json] = [
        "level": .string("strong"), "why_strong": .string("standing_change"),
    ]
    let job = askWords(
        for: asked(strong.merging(["proposes_job": madeUpJob]) { $1 }), now: askedOn, in: london)
    let skill = askWords(
        for: asked(strong.merging(["label": .string("proposed_skill")]) { $1 }), now: askedOn,
        in: london)
    let post = askWords(
        for: asked([
            "action_class": .string("external_message"), "level": .string("strong"),
            "why_strong": .string("cannot_undo"),
        ]), now: askedOn, in: london)
    let write = askWords(
        for: asked(["action_class": .string("reversible_write")]), now: askedOn, in: london)
    #expect([job.yes.text, job.no.text] == ["Keep it going, with Touch ID", "Don't"])
    #expect([skill.yes.text, skill.no.text] == ["Make it, with Touch ID", "Don't"])
    #expect([post.yes.text, post.no.text] == ["Post, with Touch ID", "Don't post"])
    #expect([write.yes.text, write.no.text] == ["Allow once", "Don't allow"])
    #expect(job.sentence.text.hasPrefix("A job runs without you"))
    #expect(job.sentence.text.contains("You can pause or delete it at any time."))
    #expect(skill.sentence.text.hasPrefix("A skill Lamplighter wrote outlasts this chat"))
    #expect(post.sentence.text.hasPrefix("A post cannot be unsent"))
}

@Test func aStrongQuestionOfNoKnownKindAllowsWithTouchID() {
    let words = askWords(
        for: asked([
            "action_class": .string("compensable"), "level": .string("strong"),
            "why_strong": .string("adds_power"),
        ]),
        now: askedOn, in: london)
    #expect(words.yes.text == "Allow, with Touch ID")
    #expect(
        words.sentence.text
            == "This changes what Lamplighter may do from now on, so this yes needs the stronger"
            + " confirmation. No answer by 2:41 PM means no.")
}

@Test func aNewSkillSaysHowToBeRidOfIt() {
    let words = askWords(
        for: asked([
            "label": .string("proposed_skill"), "action_class": .string("irreversible"),
            "can_undo": .bool(false),
        ]), now: askedOn, in: london)
    #expect([words.yes.text, words.no.text] == ["Make it", "Don't"])
    #expect(
        words.sentence.text
            == "You can turn it off or delete it at any time, so one press is enough."
            + " No answer by 2:41 PM means no.")
}

@Test func aChangeOfASkillSaysWhereTheOldTextIs() {
    let skill: [String: Json] = [
        "label": .string("changed_skill"), "action_class": .string("irreversible"),
        "can_undo": .bool(false),
    ]
    let press = askWords(for: asked(skill), now: askedOn, in: london)
    #expect([press.yes.text, press.no.text] == ["Change", "Don't"])
    #expect(
        press.sentence.text
            == "The skill's page keeps the old text, so one press is enough."
            + " No answer by 2:41 PM means no.")
    let read = askWords(
        for: asked(
            skill.merging([
                "level": .string("strong"), "why_strong": .string("outside_text"),
            ]) { $1 }), now: askedOn, in: london)
    #expect(read.yes.text == "Change, with Touch ID")
    #expect(read.sentence.text.hasPrefix("Lamplighter read text from outside before it asked"))
}

@Test func aFolderSaysHowMuchItsYesOpens() {
    func words(_ access: String, why: String = "standing_change") -> AskWords {
        askWords(
            for: asked([
                "label": .string("asked_for_folder"), "action_class": .string("irreversible"),
                "level": .string("strong"), "why_strong": .string(why),
                "opens": .object(["path": .string("/made-up"), "access": .string(access)]),
            ]),
            now: askedOn, in: london)
    }
    #expect(words("read").yes.text == "Read only, with Touch ID")
    #expect(words("change").yes.text == "Read and change, with Touch ID")
    #expect(words("change").no.text == "Not now")
    #expect(
        words("change", why: "outside_text").sentence.text
            .contains("The folder stays open in later chats and jobs."))
    #expect(
        words("change").sentence.text
            == "It stays open in later chats and jobs, so this yes needs the stronger"
            + " confirmation. Hidden files in it stay closed. You can close it again in"
            + " Settings."
            + " No answer by 2:41 PM means no.")
}

@Test func aPressSaysWhetherAnUndoCanPutItBack() {
    let undone = askWords(
        for: asked(["action_class": .string("reversible_write"), "can_undo": .bool(true)]),
        now: askedOn, in: london)
    let kept = askWords(
        for: asked(["action_class": .string("compensable"), "can_undo": .bool(false)]),
        now: askedOn, in: london)
    #expect(
        undone.sentence.text
            == "An undo can put it back, so one press is enough. No answer by 2:41 PM means no.")
    #expect(
        kept.sentence.text
            == "It cannot be undone. One press is enough for it. No answer by 2:41 PM means no.")
}

@Test func outsideTextAndAMissingReasonHaveTheirOwnWords() {
    let outside = askWords(
        for: asked([
            "action_class": .string("read"), "level": .string("strong"),
            "why_strong": .string("outside_text"),
        ]),
        now: askedOn, in: london)
    let none = askWords(
        for: asked(["action_class": .string("compensable"), "level": .string("strong")]),
        now: askedOn, in: london
    )
    #expect(
        outside.sentence.text
            == "A read that stays on this Mac. Lamplighter read text from outside before it asked,"
            + " so this yes needs the stronger confirmation. No answer by 2:41 PM means no.")
    #expect(
        none.sentence.text
            == "This yes needs the stronger confirmation. No answer by 2:41 PM means no.")
}

@Test func anOutwardActOfNoNamedKindSaysItLeavesThisMac() {
    let words = askWords(
        for: asked([
            "action_class": .string("reversible_write"), "outward": .bool(true),
            "can_undo": .bool(true),
        ]), now: askedOn, in: london)
    #expect(
        words.sentence.text
            == "It sends something off this Mac. An undo can put it back, so one press is enough."
            + " No answer by 2:41 PM means no.")
}

@Test func theRulesAChatMeetsMostAreGivenInTheAppsOwnWords() {
    #expect(QuestionWords.askedBecause(rule: "mode_ask") == "Asked because this chat's mode is Ask")
    #expect(
        QuestionWords.askedBecause(rule: "standing_change")
            == "Asked because a job, skill or open folder outlasts this chat")
    #expect(QuestionWords.askedBecause(rule: "outside_text") == nil)
}
