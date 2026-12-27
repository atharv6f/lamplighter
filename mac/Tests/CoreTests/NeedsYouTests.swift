// What needs the owner: which things are listed, in what order, one row for
// each chat, job or account under its own name, what each says it needs, and
// "Later", which puts one off until nine the next morning.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// 2:15 PM on Wednesday, December 9, 2026, in London.
private let now = Date(timeIntervalSince1970: 1_796_825_704)

private func marked(_ words: String) -> Json {
    .object([
        "text": .string(words), "source": .string("model"), "unseen": .array([]),
        "cut": .bool(false),
    ])
}

/// An entry of the kind given, waiting since the hour given on that day.
private func entry(
    _ id: String, _ kind: AttentionKind, since hour: Int = 9, _ fields: [String: Json] = [:]
) -> AttentionEntry {
    MadeUp.attention(
        id,
        with: [
            "kind": .string(kind.rawValue),
            "since": .string("2026-12-09T\(hour < 10 ? "0" : "")\(hour):00:00Z"),
        ].merging(fields) { $1 })
}

private let inTrip: [String: Json] = ["session": .string("trip")]
private let ofNotes: [String: Json] = ["job": .string("morning-notes")]
private let trip = NeedsYouPlace.chat(SessionId(rawValue: "trip"))
private let notes = NeedsYouPlace.job(JobId(rawValue: "morning-notes"))

@MainActor private func store(
    _ entries: [AttentionEntry], sessions: [Session] = [], questions: [Question] = []
) -> Store {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 1, questions: questions, attention: entries))
    let named = MadeUp.session("trip", with: ["name": .string("Trip")])
    store.sessions = Dictionary(uniqueKeysWithValues: ([named] + sessions).map { ($0.id, $0) })
    return store
}

@MainActor private func rows(_ entries: [AttentionEntry]) -> [String] {
    needsYouRows(store(entries), now: now).map(\.entry.id)
}

@MainActor @Test func whatWaitsLongestComesFirstAndWhatRunsLeftComesAfterNewestFirst() {
    #expect(
        rows([
            entry("failed", .failedRun, since: 8, ofNotes),
            entry("left", .yoursToDo, since: 11, ["job": .string("rent")]),
            entry("asks", .question, since: 12, inTrip),
            entry("account", .connectorHeldBack, since: 10, ["connector": .string("gmail")]),
        ]) == ["account", "asks", "left", "failed"])
}

@MainActor @Test func whatStopsNothingIsNotListed() {
    #expect(
        rows([
            entry("run", .uncheckedRun, inTrip), entry("skill", .candidateReady),
            entry("fact", .heldFact),
            // It ends next week, and all still works.
            entry(
                "sign-in", .signInEnding,
                ["connector": .string("gmail"), "due": .string("2026-12-16T09:00:00Z")]),
        ]).isEmpty)
}

@MainActor @Test func aSignInIsListedOnceItEndedOrHoldsWorkUp() {
    #expect(
        rows([
            entry(
                "ended", .signInEnding,
                ["connector": .string("gmail"), "due": .string("2026-12-09T14:00:00Z")]),
            entry(
                "holds", .signInEnding, since: 10,
                [
                    "connector": .string("slack"), "due": .string("2026-12-16T09:00:00Z"),
                    "holds_up": .array([
                        .object([
                            "session": .string("trip"), "since": .string("2026-12-09T08:00:00Z"),
                        ])
                    ]),
                ]),
            // With no end said, it may have ended already.
            entry("no-end", .signInEnding, since: 11, ["connector": .string("notion")]),
        ]) == ["ended", "holds", "no-end"])
}

@MainActor @Test func aKindThisAppDoesNotKnowIsListedWithTheServicesWords() {
    let unknown = entry(
        "new", AttentionKind(rawValue: "made_up_kind"), ["line": marked("Something new waits")])
    let row = needsYouRows(store([unknown]), now: now).first
    #expect(row?.place == .status)
    #expect(row?.name == .named(RecordText("Lamplighter")))
    guard case .marked(let words)? = row?.need else {
        Issue.record("The row does not say the service's words")
        return
    }
    #expect(words.text == "Something new waits")
}

@MainActor @Test func severalThingsOfOneChatAreOneRowThatSaysTheFirst() {
    let listed = rows([
        entry("second", .choice, since: 10, inTrip), entry("first", .question, since: 9, inTrip),
        entry("job", .failedRun, ofNotes),
    ])
    #expect(listed == ["first", "job"])
}

@MainActor @Test func eachRowStandsUnderItsOwnName() {
    let gmail = entry(
        "c", .connectorHeldBack,
        ["connector": .string("gmail"), "account": .string("Gmail: Work")])
    let named = needsYouRows(
        store([entry("a", .question, inTrip), entry("b", .failedRun, ofNotes), gmail]), now: now)
    #expect(named.map(\.place) == [trip, .account("gmail"), notes])
    #expect(
        named.map(\.name) == [
            .named(RecordText("Trip")), .named(RecordText("Gmail: Work")),
            .named(RecordText("Morning notes")),
        ])
    #expect(
        named.map(\.need) == [
            .words("Has a question"), .words("Look at what changed"), .words("A run failed"),
        ])
}

@MainActor @Test func aHelpersQuestionIsItsChatsAndAJobSessionsIsTheJobs() {
    let helper = MadeUp.session(
        "helper", with: ["session_kind": .string("helper"), "parent": .string("trip")])
    let run = MadeUp.session(
        "run",
        with: [
            "session_kind": .string("job"),
            "job": .object([
                "job": .string("morning-notes"), "private": .bool(false),
                "rehearsal": .bool(false),
            ]),
        ])
    let held = store(
        [
            entry("h", .question, since: 8, ["session": .string("helper")]),
            entry("j", .choice, since: 9, ["session": .string("run")]),
        ], sessions: [helper, run])
    #expect(needsYouRows(held, now: now).map(\.place) == [trip, notes])
}

@MainActor @Test func whatARunLeftSaysWhatToDoAndWhatGoesWrongOtherwise() {
    let left = entry(
        "left", .yoursToDo,
        ofNotes.merging([
            "said": marked("Pay the rent"), "otherwise": marked("A late fee from Friday"),
            "run": .string("r1"),
        ]) { $1 })
    let held = store([left])
    guard let card = needsYouCard(left, store: held),
        case .marked(let title) = card.title, case .marked(let why)? = card.why
    else {
        Issue.record("No card")
        return
    }
    #expect(title.text == "Pay the rent")
    #expect(why.text == "A late fee from Friday")
    #expect(card.done == RunId(rawValue: "r1"))
    #expect(card.again == nil)
}

@MainActor @Test func aFailedAnswerCanBeRunAgainFromItsChatAndAJobFromItsPage() {
    let run: [String: Json] = ["run": .string("r1")]
    let chat = entry("chat", .failedRun, inTrip.merging(run) { $1 })
    let job = entry("job", .failedRun, ofNotes.merging(run) { $1 })
    let held = store([chat, job])
    #expect(needsYouCard(chat, store: held)?.again == RunId(rawValue: "r1"))
    #expect(needsYouCard(job, store: held)?.again == nil)
    #expect(needsYouCard(job, store: held)?.done == RunId(rawValue: "r1"))
    // These have cards of their own.
    #expect(needsYouCard(entry("q", .question, inTrip), store: held) == nil)
    #expect(needsYouCard(entry("c", .choice, inTrip), store: held) == nil)
}

private func app(_ server: String? = nil) -> Json {
    .object(
        ["service": .string("slack"), "title": .string("Slack")]
            .merging(server.map { ["server": .string($0)] } ?? [:]) { $1 })
}

@MainActor @Test func anAppThatIsNeededNamesItAndHasACardOfItsOwn() {
    let chat = entry("chat", .connect, inTrip.merging(["app": app()]) { $1 })
    let job = entry("job", .connect, since: 10, ofNotes.merging(["app": app("slack")]) { $1 })
    let held = store([chat, job])
    let listed = needsYouRows(held, now: now)
    #expect(listed.map(\.place) == [trip, notes])
    let slack = MemoryPiece.record(RecordText("Slack"))
    #expect(
        listed.map(\.need) == [
            .pieces([.words("Connect "), slack, .words("?")]),
            .pieces([.words("Let this job use "), slack, .words("?")]),
        ])
    #expect(needsYouCard(chat, store: held) == nil && needsYouCard(job, store: held) == nil)
    // With no app said, the service's own line is all there is to show.
    #expect(needsYouCard(entry("bare", .connect, ofNotes), store: held) != nil)
}

@Test func whatAChatAsksIsNotWhatItsJobNeeds() {
    let chat = SessionId(rawValue: "trip")
    #expect(asksInAChat(entry("a", .choice, inTrip), chat))
    #expect(asksInAChat(entry("b", .connect, inTrip), chat))
    #expect(!asksInAChat(entry("c", .connect, inTrip.merging(ofNotes) { $1 }), chat))
    #expect(!asksInAChat(entry("d", .question, inTrip), chat))
    #expect(!asksInAChat(entry("e", .connect, inTrip), SessionId(rawValue: "other")))
}

@Test func laterIsNineTheNextMorningByTheOwnersClock() {
    #expect(needsYouLater(now: now, zone: london).text == "2026-12-10T09:00:00.000Z")
    // It is already 11:15 PM in Tokyo, and nine there is midnight in London.
    let tokyo = DrawingZone(ownerZone: "Asia/Tokyo", orThisMacs: "UTC")
    #expect(needsYouLater(now: now, zone: tokyo).text == "2026-12-10T00:00:00.000Z")
}

@Test func aQuestionThatClosesBeforeItWouldBeBackIsNotPutOff() {
    let tonight: [String: Json] = ["due": .string("2026-12-09T20:00:00Z")]
    let friday: [String: Json] = ["due": .string("2026-12-11T20:00:00Z")]
    #expect(!canBePutOff(entry("a", .question, tonight), now: now, zone: london))
    #expect(canBePutOff(entry("b", .question, friday), now: now, zone: london))
    #expect(canBePutOff(entry("c", .question), now: now, zone: london))
    // Nothing closes the others: an account's day passes, and it still waits.
    #expect(canBePutOff(entry("d", .signInEnding, tonight), now: now, zone: london))
}

@MainActor @Test func whatWasPutOffIsGoneUntilItsTimeAndItsPageSaysWhen() {
    let until: [String: Json] = ["put_off_until": .string("2026-12-10T09:00:00Z")]
    let later = entry("later", .choice, inTrip.merging(until) { $1 })
    let held = store([later])
    #expect(needsYouRows(held, now: now).isEmpty)
    #expect(needsYouHere(trip, store: held, now: now) == .putOff(later))
    #expect(needsYouPutOff(trip, store: held, now: now))
    #expect(needsYouHere(notes, store: held, now: now) == nil)
    #expect(
        NeedsYouWords.comesUpAgain(
            Date(timeIntervalSince1970: 1_796_893_200), now: now, zone: london)
            == "This comes up again tomorrow at 9:00 AM. ")
    let morning = Date(timeIntervalSince1970: 1_796_893_200)
    #expect(needsYouRows(held, now: morning).map(\.place) == [trip])
    #expect(needsYouHere(trip, store: held, now: morning) == .waits(later))
    // Something else the chat needs comes before what was put off.
    let asks = entry("asks", .failedRun, inTrip)
    #expect(needsYouHere(trip, store: store([later, asks]), now: now) == .waits(asks))
}

@MainActor @Test func aQuestionPutOffHasNoCardUntilItsTime() {
    let question = MadeUp.question("q1", session: "trip")
    let until: [String: Json] = [
        "question": .string("q1"), "put_off_until": .string("2026-12-10T09:00:00Z"),
    ]
    let held = store(
        [entry("later", .question, inTrip.merging(until) { $1 })], questions: [question])
    let chat = SessionId(rawValue: "trip")
    #expect(questionsNeed(of: chat, store: held, now: now) == nil)
    let morning = Date(timeIntervalSince1970: 1_796_893_200)
    #expect(questionsNeed(of: chat, store: held, now: morning) == .question(question))
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachPressSendsItsOwnAct() async {
    let rig = ActRig(capabilities: ["link", "watch", "sessions"])
    let presses = NeedsYouPresses(acts: rig.runner)
    let farEnd = await rig.link.connect()
    // Each of them is answered with the place it was saved at, and no more.
    func sent(_ press: @escaping @MainActor () async -> Void) async -> [String: Json] {
        async let pressed: Void = press()
        let line = await sentCall(farEnd)
        await farEnd.write(resultLine(callNumber(line), AttentionPutOffReturns(atPos: 2)))
        await pressed
        return line
    }
    let asks = entry("made-up-entry", .question, inTrip)
    let later = await sent { await presses.putOff(asks, now: now, zone: london) }
    #expect(later["method"] == .string("attention.put_off"))
    #expect(params(later)["entry"] == .string("made-up-entry"))
    #expect(params(later)["until"] == .string("2026-12-10T09:00:00.000Z"))
    let back = await sent { await presses.bringBack(asks) }
    #expect(back["method"] == .string("attention.bring_back"))
    #expect(params(back)["entry"] == .string("made-up-entry"))
    let done = await sent { await presses.markDone(RunId(rawValue: "r1")) }
    #expect(done["method"] == .string("run.mark_seen"))
    #expect(params(done)["runs"] == .array([.string("r1")]))
}

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}
