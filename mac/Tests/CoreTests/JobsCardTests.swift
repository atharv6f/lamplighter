// What the card of a job that is about to be set up says, and the form's review:
// a sentence on what it does, and a line for each thing that matters.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")

private func shown(_ lines: [JobsCardLine]) -> [String] {
    lines.map { line in
        let value =
            switch line.value {
            case .marked(let text): text.text
            case .line(let line): plain(line)
            }
        return line.name.text + ": " + value
    }
}

private func card(_ draft: JobDraft) -> [String] {
    shown(jobsCardOf(draft, zone: london).lines)
}

private func plain(_ line: JobsLine) -> String {
    line.pieces.map { piece in
        switch piece {
        case .words(let words): words.text
        case .record(let text):
            text.drawnPieces.map { piece in
                if case .shown(let characters) = piece { return characters }
                return "?"
            }.joined()
        }
    }.joined()
}

@Test func aDraftSaysWhatItDoesWhenAndHowItsCheckDidAndNothingThatIsAsUsual() {
    let draft = JobsMadeUp.draft(
        "draft_1", job: "garden-water", checkDrafted: true,
        jobFields: [
            "days": .array([.string("sun")]), "times": .array([.string("18:00")]),
            "kept_here": .bool(true),
        ],
        planted: [
            (wrong: true, caught: true), (wrong: true, caught: true), (wrong: true, caught: false),
            (wrong: false, caught: true),
        ])
    #expect(
        card(draft) == [
            "When: Sundays at 6:00 PM",
            "Check: It caught 2 of 3 planted wrong answers and passed 1 of 1 right ones.",
        ])
}

@Test func aCodingJobNamesItsRepository() {
    let repo: [String: Json] = ["repo": .string("made-up/shed"), "base": .string("main")]
    let new = JobsMadeUp.draft(
        "draft_1", job: "tidy-tests", checkDrafted: false, jobFields: repo)
    #expect(card(new).contains("Works in: made-up/shed, from main"))
    let changed = JobsMadeUp.draft(
        "draft_2", job: "tidy-tests", checkDrafted: false, jobFields: repo,
        changed: ["repo", "base"], before: [:])
    #expect(
        card(changed) == [
            "Works in: No repository", "Becomes: made-up/shed, from main",
        ])
}

@Test func theCardNamesThePageAJobIsToKeepUpToDate() {
    let new = JobsMadeUp.draft("draft_1", job: "log", checkDrafted: false, page: "Training log")
    #expect(shown(jobsCardLines(new, zone: london)).contains("Keeps up to date: Training log"))
    let given = JobsMadeUp.draft(
        "draft_2", job: "log", checkDrafted: false, changed: ["keeps"], before: [:],
        page: "Training log")
    #expect(card(given) == ["Keeps up to date: Training log"])
    let keeps: [String: Json] = ["keeps": .string("a-00000000000a")]
    let taken = JobsMadeUp.draft(
        "draft_3", job: "log", checkDrafted: false, changed: ["keeps"], before: keeps)
    #expect(card(taken) == ["Keeps up to date: Nothing"])
    // Another change of a job that keeps one says nothing of it.
    let paused = JobsMadeUp.draft(
        "draft_4", job: "log", checkDrafted: false,
        jobFields: keeps.merging(["repo": .string("made-up/shed")]) { $1 }, changed: ["repo"],
        before: keeps)
    #expect(!card(paused).contains { $0.hasPrefix("Keeps") })
}

private func place(_ name: String, _ to: String, most: Int = 1) -> Json {
    .object([
        "tool": .string("slack__send_message"), "to": .string(to), "name": .string(name),
        "most": .int(most),
    ])
}

@Test func aPlaceAJobSendsToByItselfIsSaidWithItsIdAndThatNothingIsShownFirst() {
    let sends: [String: Json] = [
        "sends": .array([place("#book-club", "C0123ABC"), place("#garden", "C777", most: 3)])
    ]
    let one = "#book-club (C0123ABC) in Slack, at most 1 message each time. You won't see it first."
    let three = "#garden (C777) in Slack, at most 3 messages each time. You won't see them first."
    let new = JobsMadeUp.draft(
        "draft_1", job: "book-club", checkDrafted: true, jobFields: sends)
    let lines = card(new)
    #expect(lines.contains("Sends to: \(one)") && lines.contains("Sends to: \(three)"))
    let mira = "mira@example.com"
    let email = JobsMadeUp.draft(
        "draft_1", job: "book-club", checkDrafted: true,
        jobFields: ["sends": .array([place(mira, mira)])])
    #expect(
        shown(jobsCardLines(email, zone: london)).contains(
            "Sends to: \(mira) with Slack, at most 1 message each time. You won't see it first."))
    let more = JobsMadeUp.draft(
        "draft_2", job: "book-club", checkDrafted: false, jobFields: sends, changed: ["sends"],
        before: [:])
    #expect(
        card(more) == [
            "Sends to: Nowhere without asking", "Becomes: \(one)", "Becomes: \(three)",
        ])
    let none = JobsMadeUp.draft(
        "draft_3", job: "book-club", checkDrafted: false, changed: ["sends"], before: sends)
    #expect(
        card(none) == [
            "Sends to: \(one)", "Sends to: \(three)", "Becomes: Nowhere without asking",
        ])
    // Another change may change what those people are told, so the card says it too.
    let same = JobsMadeUp.draft(
        "draft_4", job: "book-club", checkDrafted: false, jobFields: sends, changed: ["skill"],
        before: sends)
    #expect(
        card(same).suffix(2) == [
            "Sends to: \(one)", "Sends to: \(three)",
        ])
}

@Test func aNewCheckForTheSameWordsSaysHowItDidInPlaceOfTheOld() {
    func lines(brief: String, before: String) -> [String] {
        card(
            JobsMadeUp.draft(
                "draft_1", job: "garden-water", checkDrafted: true,
                jobFields: ["check": .string("drafted-2")],
                planted: [(wrong: true, caught: true)], changed: ["check"],
                before: ["check": .string(before), "brief": jobsMarked(brief)])
        ).suffix(2)
    }
    let caught = "Becomes: It caught 1 of 1 planted wrong answers."
    let same = "Made-up words of a job."
    #expect(lines(brief: same, before: "drafted-1") == ["Check: Its old one", caught])
    #expect(lines(brief: same, before: "claims") == ["Check: None", caught])
    let old = lines(brief: "Older.", before: "drafted-1")
    #expect(old == ["Check: Made for the old words", caught])
}

@Test func whatAJobMayUseWhereItLooksFirstAndWhatIsUnusualAreListed() {
    let draft = JobsMadeUp.draft(
        "draft_1", job: "release-watch", checkDrafted: true,
        jobFields: [
            "reply_place": .string("phone"), "catch_up_hours": .int(1),
            "mode": .string("read_only"), "model": .string("other"),
            "until": .object(["words": .string("the parcel has arrived")]),
            "connector_tools": .array([.string("gmail.search"), .string("gmail.read")]),
            "first_look": .object([
                "addresses": .array([.string("example.org"), .string("example.net")])
            ]),
        ])
    #expect(
        shown(jobsCardOf(draft, models: [ModelsMadeUp.other], zone: london).lines) == [
            "When: Every day at 2:15 PM, when a page has changed, up to 1 hour late",
            "Until: the parcel has arrived",
            "May use: gmail.search and gmail.read",
            "Looks first at: example.org and example.net",
            "Model: Made-Up Other 4B",
            "Replies to: Your phone",
            "Mode: Read only",
            "Check: Drafted with the job. Not tried on planted answers yet",
        ])
}

@Test func aCheckNotDraftedYetSaysSo() {
    let draft = JobsMadeUp.draft("draft_1", job: "inbox-digest", checkDrafted: false)
    #expect(jobsCardCheck(draft) == "Being drafted")
    // A chat's proposal gets no check later, so it is not said to wait for one.
    let proposed = JobsMadeUp.draft(
        "draft_1", job: "inbox-digest", checkDrafted: false, fromChat: "made-up-session")
    #expect(jobsCardCheck(proposed) == "None")
}

private func told(_ text: String) -> MarkedText {
    MarkedText(text: text, source: .model, unseen: [], cut: false)
}

private func proposed(brief: String, before: String? = nil) -> JobsCard {
    jobsCardOf(
        JobsMadeUp.draft(
            "draft_1", job: "made-up", checkDrafted: false,
            jobFields: ["brief": jobsMarked(brief)], changed: before == nil ? [] : ["brief"],
            before: before.map { ["brief": jobsMarked($0)] }),
        zone: london)
}

@Test func aLongBriefStandsOnTheCardByItsFirstSentence() {
    let brief = "Tell me what changed in example.org's notes. Read them first.\n- Skip fixes."
    let long = proposed(brief: brief)
    #expect(long.lead?.text == "Tell me what changed in example.org's notes.")
    #expect(long.brief?.text == brief && long.hasMore)
    // One that is short is all there, so nothing is behind a press.
    let short = proposed(brief: "Tell me what changed.")
    #expect(short.lead?.text == "Tell me what changed." && !short.hasMore)
    #expect(jobBriefLead(told("# Morning news\nRead them."))?.text == "Morning news")
    #expect(
        jobBriefLead(told("E.g. look at the news. Then stop."))?.text == "E.g. look at the news.")
}

@Test func aFirstSentenceWithNoEndIsCutAtAWord() {
    let lead = jobBriefLead(told(String(repeating: "water ", count: 60)))?.text ?? ""
    #expect(lead.hasSuffix("water…") && lead.count <= 201)
}

@Test func aBriefWithCharactersNobodySeesStandsWhole() {
    let hidden = MarkedText(
        text: "Water it. Then\u{200B} more.", source: .model,
        unseen: [Unseen(start: 14, end: 15, name: "ZERO WIDTH SPACE")], cut: false)
    #expect(jobBriefLead(hidden) == nil)
    #expect(jobBriefChange(from: told("Water it."), to: hidden) == nil)
}

@Test func newWordsShowOnlyTheSentencesThatGoAndCome() {
    let change = proposed(
        brief: "Look at the garden list. Name each dry plant. Leave out the cactuses.",
        before: "Look at the garden list. Name each dry plant. Send it to me.")
    #expect(
        shown(change.lines) == ["Takes out: Send it to me.", "Adds: Leave out the cactuses."])
    #expect(change.lead == nil && change.brief != nil)
    let more = proposed(brief: "Name each dry plant. Be brief.", before: "Name each dry plant.")
    #expect(shown(more.lines) == ["Adds: Be brief."])
}

@Test func newWordsThatKeepNoSentenceStandWhole() {
    let change = proposed(
        brief: "Sum up my e-mail. Be short. Then look up each sender.",
        before: "Sum up my email. Be brief.")
    #expect(
        shown(change.lines) == [
            "Does: Sum up my email.",
            "Becomes: Sum up my e-mail. Be short. Then look up each sender.",
        ])
    #expect(change.brief == nil)
    // The end of one long sentence, and marks before a sentence, are seen too.
    let long = String(repeating: "water ", count: 60)
    let end = proposed(brief: long + "the roses", before: long + "the lawn")
    #expect(shown(end.lines).last == "Becomes: \(long)the roses")
    let marks = proposed(brief: "- Sum up my mail.", before: "Sum up my mail.")
    #expect(shown(marks.lines) == ["Does: Sum up my mail.", "Becomes: - Sum up my mail."])
    // So is a change of its lines alone.
    let lines = proposed(brief: "Sum up my mail.\nBe brief.", before: "Sum up my mail. Be brief.")
    #expect(lines.lines.count == 2)
}

@Test func aBriefInLinesStandsByItsFirstSentenceToo() {
    // The service names a line end among the characters a reader can't see.
    let lines = MarkedText(
        text: "Water it.\nThen look.", source: .model,
        unseen: [Unseen(start: 9, end: 10, name: "LINE FEED")], cut: false)
    #expect(jobBriefLead(lines)?.text == "Water it.")
    #expect(jobBriefChange(from: told("Water it."), to: lines)?.added?.text == "Then look.")
}

@Test func aFirstLineOfMarksAloneIsNoSentence() {
    #expect(jobBriefLead(told("---\nWater the roses. Then look."))?.text == "Water the roses.")
    #expect(jobBriefLead(told("---\n***")) == nil)
}

@Test func anotherModelIsSaidThoughBothGoByOneName() {
    let draft = JobsMadeUp.draft(
        "draft_1", job: "tea", checkDrafted: false, jobFields: ["model": .string("other")],
        changed: ["model"], before: ["model": .string("other-2")])
    let twin = Model(
        name: "other-2", label: "Made-Up Other 4B", onThisMac: true, priced: false, up: true,
        thinking: [])
    let card = jobsCardOf(draft, models: [ModelsMadeUp.other, twin], zone: london)
    #expect(shown(card.lines) == ["Model: Made-Up Other 4B", "Becomes: Made-Up Other 4B"])
}

@Test func aChangeSaysEachThingItMovesAndNothingElse() {
    let fields: [String: Json] = [
        "name": .string("Tea notes"), "model": .string("other"), "reply_place": .string("phone"),
        "mode": .string("read_only"), "telling": .string("news_or_problem"),
        "catch_up_hours": .int(6), "wait_hours": .int(1), "limits": .object(["steps": .int(10)]),
        "enabled": .bool(false),
    ]
    let draft = JobsMadeUp.draft(
        "draft_1", job: "tea", checkDrafted: false, jobFields: fields,
        changed: fields.keys.sorted(), before: [:])
    #expect(
        shown(jobsCardOf(draft, models: [ModelsMadeUp.other], zone: london).lines) == [
            "Name: Tea", "Becomes: Tea notes",
            "Model: The main model", "Becomes: Made-Up Other 4B",
            "Replies to: This Mac", "Becomes: Your phone",
            "Mode: Auto", "Becomes: Read only",
            "Tells you: After every run", "Becomes: Only news or a problem",
            "Late runs: Run up to 12 hours late", "Becomes: Run up to 6 hours late",
            "Waits for you: 12 hours", "Becomes: 1 hour",
            "Limits: 40 steps, 20 minutes, $1.00", "Becomes: 10 steps",
            "It is: On", "Becomes: Paused",
        ])
}
