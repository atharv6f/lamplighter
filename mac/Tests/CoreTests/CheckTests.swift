// A check in the app: what its card says and what a pressed word asks, its row in
// the chat and in the list on the page of jobs, and its presses.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:16 PM in London.
private let now = Time(text: "2026-12-09T14:16:00Z")!.date

/// A record's words as they are drawn.
private func shown(_ text: RecordText) -> String { jobsLineText(JobsLine([.record(text)])) }

private func shown(_ part: CheckSentencePart) -> String {
    switch part {
    case .plain(let words): shown(words)
    case .word(let word): "[" + shown(word.text) + "]"
    }
}

private func word(_ part: CheckSentencePart?) -> CheckWord? {
    if case .word(let word)? = part { word } else { nil }
}

/// The title of the card that asks about the draft.
private func cardTitle(_ draft: JobDraft) throws -> String? {
    let written = try JSONDecoder().decode(Json.self, from: JSONEncoder().encode(draft))
    let question = MadeUp.question("q1", session: "s1", with: ["proposes_job": written])
    guard case .setsUp(let line) = question.cardHeading(count: 1) else { return nil }
    return jobsLineText(line)
}

// The card.

@Test func theCardSaysTheCheckInOneSentenceThatBreaksOnlyBetweenWords() throws {
    let plan = try #require(checkPlan(ChecksMadeUp.draft()))
    let pieces = plan.sentence.map { $0.map(shown).joined() }
    #expect(
        pieces == [
            "Reads", "email", "from", "[Rosa]", "and", "[the office]", "until", "[January 30].",
            "Tells", "you", "about", "[the lease],", "[right away].",
        ])
    #expect(plan.yes == "Start")
    #expect(try cardTitle(ChecksMadeUp.draft()) == "Start the check The lease?")
    #expect(plan.rows.map { shown($0.label) } == ["repairs", "At night"])
    #expect(plan.rows.map { shown($0.value) } == ["[at 6 PM]", "[nothing]"])
    #expect(plan.lastMonth == "It would have told you 5 times")
    #expect(checkPlan(JobsMadeUp.draft("d", job: "news", checkDrafted: false)) == nil)
}

@Test func aPressedWordAsksInTheOwnersOwnWords() throws {
    let plan = try #require(checkPlan(ChecksMadeUp.draft()))
    let rosa = try #require(word(plan.sentence[3].first))
    #expect(rosa.address.map(shown) == "rosa@example.com")
    #expect(rosa.message(asking: " Rosa and Jo ") == "Instead of Rosa: Rosa and Jo")
    #expect(rosa.message(asking: "  ") == nil && rosa.message(asking: "Rosa") == nil)
    // The words alone would not say which time it is.
    #expect(
        word(plan.rows[0].value)?.message(asking: "at 8 PM")
            == "For repairs, instead of at 6 PM: at 8 PM")
    #expect(
        word(plan.rows[1].value)?.message(asking: "only what is due")
            == "At night, instead of nothing: only what is due")
}

@Test func wordsWithACharacterThatCantBeSeenAreNotPressed() {
    let hidden = MarkedText(
        text: "Ro\u{200B}sa", source: .harness,
        unseen: [Unseen(start: 2, end: 3, name: "ZERO WIDTH SPACE")], cut: false)
    #expect(CheckWord(WatchPiece(text: hidden, field: .looksAt)) == nil)
}

@Test func aChangeSaysWhatItDoesToTheCheck() throws {
    let changes: [([String: Json], [String: Json], String, String)] = [
        ([:], [:], "Update the check The lease?", "Update"),
        ([:], ["enabled": .bool(false)], "Pause the check The lease?", "Pause"),
        (["enabled": .bool(false)], [:], "Turn on the check The lease?", "Turn on"),
        ([:], ["ended_at": .string("2026-12-09T14:00:00Z")], "End the check The lease?", "End it"),
    ]
    for (before, after, title, yes) in changes {
        let draft = ChecksMadeUp.draft(before: before, after)
        #expect(try cardTitle(draft) == title)
        #expect(checkPlan(draft)?.yes.text == yes)
    }
}

@Test func howOftenItWouldHaveToldIsSaidInWords() {
    #expect(
        [0, 1, 2, 3].map { CheckWords.wouldHaveTold($0).text } == [
            "It would have told you nothing", "It would have told you once",
            "It would have told you twice", "It would have told you 3 times",
        ])
}

@MainActor @Test func theYesToACheckWaitsForItsWholeSentence() {
    let client = ActRig().link.client
    let body = JobsCardBody(draft: ChecksMadeUp.draft(), client: client)
    #expect(body.isWhole)
    // The card says these by its sentence and its lines, so it lists them no more.
    #expect(body.argumentsItShows.isSuperset(of: ["email", "tells", "at_night", "until"]))
    let cut = WatchPiece(
        text: MarkedText(text: "Reads email from ", source: .harness, unseen: [], cut: true))
    let part = WatchWords(sentence: [cut], rows: [], lastMonth: nil)
    let draft = JobsMadeUp.draft("d", job: "the-lease", checkDrafted: false, watch: part)
    #expect(!JobsCardBody(draft: draft, client: client).isWhole)
}

// The list on the page of jobs.

@MainActor private func page(_ jobs: [Job], store: Store = Store()) -> JobsPage? {
    let state = jobsListState(
        list: .loaded(
            JobListReturns(jobs: jobs, drafts: [], rev: Rev(rawValue: "made-up"), atPos: 1)),
        newest: .loaded(JobNewestReturns(occurrences: [], runs: [], atPos: 1)), left: [],
        store: store, now: now, zone: london)
    if case .loaded(let page) = state { return page }
    return nil
}

private func said(_ row: CheckListRow) -> String { jobsLineText(row.line) }

@MainActor @Test func checksHaveRowsAndNoCards() throws {
    let shown = try #require(
        page([
            JobsMadeUp.job("news"),
            ChecksMadeUp.check("new"),
            ChecksMadeUp.check("told", found: [("f2", false), ("f1", true)]),
            ChecksMadeUp.check("looked", found: [("f1", false)], says: "No free times yet"),
            ChecksMadeUp.check(
                "off", found: [("f1", false)], ["enabled": .bool(false), "next_due": .null]),
        ]))
    #expect(shown.cards.map(\.id.rawValue) == ["news"] && shown.finished.isEmpty)
    #expect(
        shown.checks.map(said) == [
            "Nothing yet", "Rosa wrote (f2)", "No free times yet", "Paused",
        ])
    #expect(shown.checks.allSatisfy { $0.chat == ChecksMadeUp.chat && !$0.needsYou })
    #expect(!shown.isEmpty)
}

@MainActor @Test func aCheckWhoseChatNeedsTheOwnerComesFirstWithWhatItFound() throws {
    let store = Store()
    store.applySnapshot(
        MadeUp.snapshot(
            head: 10,
            attention: [
                MadeUp.attention("a1", with: ["kind": .string("choice"), "session": .string("s2")])
            ]))
    store.applyRead(
        SessionGetReturns(
            session: try chatRecord(
                sessionJSON().replacingOccurrences(of: #""s1""#, with: #""s2""#)), atPos: 10))
    let other: [String: Json] = ["from_chat": .string("s9")]
    let shown = try #require(
        page(
            [
                ChecksMadeUp.check("quiet", found: [("f0", true)], other),
                ChecksMadeUp.check("asks", found: [("f1", true)], says: "Nothing new"),
            ], store: store))
    #expect(shown.checks.map(\.id.rawValue) == ["asks", "quiet"])
    #expect(shown.checks.map(\.needsYou) == [true, false])
    #expect(said(shown.checks[0]) == "Rosa wrote (f1)")
}

@MainActor @Test func aCheckThatEndedIsAmongTheFinishedAndOpensItsChat() throws {
    let ended = ChecksMadeUp.check(
        "lease", ["ended_at": .string("2026-12-09T14:00:00Z"), "next_due": .null])
    let shown = try #require(page([ended]))
    #expect(shown.checks.isEmpty && shown.finished.map(\.isCheck) == [true])
    #expect(shown.finished.map(\.opens) == [.chat(ChecksMadeUp.chat)])
    // A link to its page from before lands on the way to that chat.
    let state = jobState(
        job: .loaded(JobGetReturns(job: ended, upcoming: [], atPos: 1)), runs: .loading,
        accounts: [], sessions: [:], now: now, zone: london)
    #expect(state == .check(RecordText("Lease"), chat: ChecksMadeUp.chat))
}

@Test func deletingAChatSaysThatItsChecksStop() {
    let ended: [String: Json] = ["ended_at": .string("2026-12-09T14:00:00Z")]
    let words = { (jobs: [Job], chats: [String]) in
        checksStop(
            with: chats.map { SessionId(rawValue: $0) },
            in: .loaded(
                JobListReturns(jobs: jobs, drafts: [], rev: Rev(rawValue: "made-up"), atPos: 1)),
            now: now, zone: london)?.text
    }
    let check = ChecksMadeUp.check("a")
    #expect(words([check], ["s2"]) == "Its check stops too.")
    #expect(words([check, ChecksMadeUp.check("b")], ["s2"]) == "Its checks stop too.")
    #expect(words([check], ["s1", "s2"]) == "A check in them stops too.")
    #expect(
        words([check, ChecksMadeUp.check("b")], ["s1", "s2"]) == "The checks in them stop too.")
    #expect(words([check], ["s1"]) == nil)
    #expect(words([ChecksMadeUp.check("a", ended)], ["s2"]) == nil)
    // A job set up in the chat goes on without it.
    #expect(words([JobsMadeUp.job("news", ["from_chat": .string("s2")])], ["s2"]) == nil)
}

// Its presses.

@MainActor private func sent(
    _ press: @escaping @MainActor (CheckActs) async -> Void
) async -> [String: Json] {
    let rig = ActRig(capabilities: ["link", "jobs"])
    let farEnd = await rig.link.connect()
    let acts = CheckActs(job: JobId(rawValue: "lease"), acts: rig.runner)
    #expect(acts.takesPress)
    async let pressed: Void = press(acts)
    let line = await sentCall(farEnd)
    // One at a time.
    #expect(!acts.takesPress)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("not_open", kind: .conflict, effect: .none)))
    await pressed
    #expect(acts.takesPress)
    return line
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachPressSendsItsOneAct() async {
    #expect(await sent { await $0.turn(on: false) }["method"] == .string("job.pause"))
    #expect(await sent { await $0.turn(on: true) }["method"] == .string("job.watch_again"))
    #expect(await sent { await $0.over.end() }["method"] == .string("job.end"))
    let kept = await sent { await $0.over.keepGoing(past: "the lease is signed") }
    #expect(kept["method"] == .string("job.keep_on"))
    // The reader takes none.
    #expect(!CheckActs(job: JobId(rawValue: "lease"), acts: nil).takesPress)
}
