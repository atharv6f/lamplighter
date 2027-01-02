// A chat's rows from its timeline: the owner's messages at each moment, the
// replies, the steps of a run at work, the line under a run that ended with
// its words from the action ledger, and the controls under the newest run
// that did not end well.

@testable import Core
import Foundation
import LinkRecords
import TestKit
import Testing

/// A record made from the contract's JSON, as the service would send it.
func chatRecord<Record: Decodable>(_ json: String) throws -> Record {
    try JSONDecoder().decode(Record.self, from: Data(json.utf8))
}

/// The service's words, as a field of a record writes them.
func madeUpWords(_ text: String, source: String = "harness") -> String {
    #"{"text": "\#(text)", "source": "\#(source)", "unseen": [], "cut": false}"#
}

func messageJSON(
    _ id: String, _ text: String, run: String? = "r1", kept: Bool = false, takenBack: Bool = false,
    images: [MessageImage]? = nil, files: [MessageFile]? = nil, links: [MessageLink]? = nil,
    replaces: String? = nil
) -> String {
    let replacesField = replaces.map { #", "replaces": "\#($0)""# } ?? ""
    let runField = run.map { #""\#($0)""# } ?? "null"
    let imagesField = images.map { #", "images": \#(encodedJSON($0))"# } ?? ""
    let filesField = files.map { #", "files": \#(encodedJSON($0))"# } ?? ""
    let linksField = links.map { #", "links": \#(encodedJSON($0))"# } ?? ""
    return #"""
        {"kind": "message", "id": "\#(id)", "at": "2026-12-09T22:15:04Z",
         "text": \#(madeUpWords(text, source: "you")), "sent_from": "mac", "run": \#(runField),
         "kept": \#(kept), "taken_back": \#(takenBack)\#(imagesField)\#(filesField)\#(linksField)\#(replacesField)}
        """#
}

func replyJSON(_ id: String, run: String = "r1", kind: String = "reply", outId: String? = nil)
    -> String
{
    let outField = outId.map { #""\#($0)""# } ?? "null"
    return #"""
        {"kind": "reply", "id": "\#(id)", "run": "\#(run)", "at": "2026-12-09T22:16:04Z",
         "reply_kind": "\#(kind)", "text": \#(madeUpWords("made-up reply", source: "model")),
         "held": false, "out_id": \#(outField), "maybe_repeat": false}
        """#
}

func stepJSON(
    _ id: String, step: Int, label: String, state: String = "done", target: String? = nil,
    size: Int? = nil, actionClass: String = "read", run: String = "r1",
    tool: String = "made_up_tool", asked: String? = nil,
    artifact: String? = nil, decision: String = "allow"
) -> String {
    let askedField = asked.map { #""asked_for": \#(madeUpWords($0, source: "model")),"# } ?? ""
    let artifactField = artifact.map { #""artifact": "\#($0)","# } ?? ""
    let targetField = target.map { madeUpWords($0, source: "model") } ?? "null"
    let sizeField = size.map { "\($0)" } ?? "null"
    return #"""
        {"kind": "step", "id": "\#(id)", "run": "\#(run)", "at": "2026-12-09T22:15:10Z",
         "step": \#(step), "tool": "\#(tool)", "label": "\#(label)", "target": \#(targetField),
         \#(askedField) \#(artifactField) "size": \#(sizeField), "action_class": "\#(actionClass)", "outward": false,
         "decision": "\#(decision)", "rule": "made-up-rule",
         "rule_reason": \#(madeUpWords("A made-up rule allows it.")), "state": "\#(state)",
         "read_outside": false, "flagged": false}
        """#
}

func runJSON(
    _ id: String = "r1", isKept: Bool = false, trigger: String = "message", fields: String
) -> String {
    #"""
    {"id": "\#(id)", "session": "s1", "trigger": "\#(trigger)", "attempt": 1,
     "started_at": "2026-12-09T22:15:04Z", "kept_here": \#(isKept), "mode": "auto",
     "config": "made-up-config", "answers": "normal", "code_revision": "made-up-revision", "second_look": [],
     "seen": false, \#(fields)}
    """#
}

let endedDone = #"""
    "state": "ended", "reason": "done", "differs": false, "changes": 9, "can_undo": true,
    "verdict": {"outcome": "pass", "strength": "necessary_only", "measured": "none",
                "check": "claims", "check_hash": "h", "read_outside": false,
                "evidence": []}
    """#

func sessionJSON(
    isKept: Bool = false, state: String = "idle", run: String? = "r1"
) -> String {
    let runField = run.map { #""\#($0)""# } ?? "null"
    return #"""
        {"id": "s1", "session_kind": "chat", "began_on": "mac", "thinking": "normal", "answers": "normal", "reply_place": "mac",
         "kept_here": \#(isKept), "read_outside": false, "mode": "auto",
         "started_at": "2026-12-09T22:15:04Z", "last_at": "2026-12-09T22:15:04Z",
         "state": "\#(state)", "run": \#(runField)}
        """#
}

/// A store holding the chat `s1`, its timeline of these items, and these
/// runs.
@MainActor func chatStore(
    session: String, items: [String], runs: [String], status: Status = MadeUp.status()
) throws -> Store {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 100, status: status))
    store.applyRead(SessionGetReturns(session: try chatRecord(session), atPos: 100))
    _ = store.openTimeline(of: SessionId(rawValue: "s1"))
    store.applyNewestPage(
        SessionTimelineReturns(
            items: try items.map { try chatRecord($0) }, runs: try runs.map { try chatRecord($0) },
            earlier: nil, atPos: 100), of: SessionId(rawValue: "s1"))
    return store
}

/// The chat's rows, as its page draws them.
@MainActor func shownRows(_ store: Store, sends: [MessageRow] = [], leftAlone: Set<RunId> = [])
    -> [ChatRow]
{
    shownChat(store, sends: sends, leftAlone: leftAlone)?.rows ?? []
}

/// The chat as its page draws it, once it is read.
@MainActor func shownChat(
    _ store: Store, sends: [MessageRow] = [], leftAlone: Set<RunId> = [],
    waitsForModel: Bool = false
) -> ChatState? {
    let inputs = ChatInputs(
        session: SessionId(rawValue: "s1"), sessionRead: .loaded(InTheStore()),
        timelineRead: .loaded(InTheStore()), sends: sends, leftAlone: leftAlone,
        waitsForModel: waitsForModel)
    guard case .shown(let state) = chatPage(inputs, store: store) else { return nil }
    return state
}

/// The run's line among the rows.
func runLineOf(_ rows: [ChatRow]) -> RunLine? {
    for row in rows {
        if case .runLine(let line) = row { return line }
    }
    return nil
}

@MainActor @Test func aRunThatEndedIsItsMessageItsReplyAndOneLineFromTheLedger() throws {
    let store = try chatStore(
        session: sessionJSON(),
        items: [
            messageJSON("m1", "Fix the made-up invoices"),
            stepJSON("t1", step: 1, label: "searched_files"),
            stepJSON("t2", step: 2, label: "edited_file", actionClass: "reversible_write"),
            replyJSON("y1"),
        ],
        runs: [runJSON(fields: endedDone)])
    let rows = shownRows(store)
    #expect(rows.map(\.id) == ["message:m1", "work:t1", "reply:y1", "run:r1"])
    let line = try #require(runLineOf(rows))
    // A pass of a check that only looked at whether each change happened
    // is said by the count of changes and by nothing else.
    #expect(line.result == nil)
    // The count is the ledger's, the run's own, and never the steps held.
    #expect(line.changed == RunChanges(kind: .edit, words: "Made 9 edits", undone: nil))
}

@MainActor
@Test(arguments: [
    (["made-up.txt", "made-up.txt"], "1 file edited"), (["a.txt", "b.txt"], "2 files edited"),
    (["a.txt", nil], "Made 2 edits"),
])
func aRunsCardCountsTheFilesItEditedAndNotTheEdits(files: [String?], said: String) throws {
    let edits = files.enumerated().map { index, file in
        stepJSON(
            "t\(index)", step: index + 1, label: "edited_file", target: file,
            actionClass: "reversible_write")
    }
    let store = try chatStore(
        session: sessionJSON(), items: edits + [replyJSON("y1")],
        runs: [
            runJSON(
                fields: endedDone.replacingOccurrences(of: #""changes": 9"#, with: #""changes": 2"#)
            )
        ])
    #expect(try #require(runLineOf(shownRows(store))).changed?.words.text == said)
}

@MainActor @Test func theFirstOutsideTextOfAChatPartsNoRunsSteps() throws {
    let read = #"""
        {"kind": "marker", "id": "k1", "run": "r1", "at": "2026-12-09T22:15:11Z",
         "marker": "read_outside", "line": \#(madeUpWords("This session read outside text."))}
        """#
    let store = try chatStore(
        session: sessionJSON(),
        items: [
            messageJSON("m1", "Which made-up ferry is first?"),
            stepJSON("t1", step: 1, label: "searched_web"), read,
            stepJSON("t2", step: 2, label: "read_web_page"), replyJSON("y1"),
        ],
        runs: [runJSON(fields: endedDone)])
    let rows = shownRows(store)
    #expect(rows.map(\.id) == ["message:m1", "work:t1", "reply:y1", "run:r1"])
    guard case .work(let work) = rows[1] else { return }
    #expect(work.summary.completed == "Completed 2 steps")
}

@MainActor @Test func aRunThatDidSeveralKindsOfThingNamesEachItDid() throws {
    let store = try chatStore(
        session: sessionJSON(),
        items: [
            messageJSON("m1", "Add the made-up dinner and write the note"),
            stepJSON("t1", step: 1, label: "checked_calendar"),
            stepJSON("t2", step: 2, label: "added_event", actionClass: "irreversible"),
            stepJSON("t3", step: 3, label: "saved_email_draft", actionClass: "irreversible"),
            // Refused, so it is in no count.
            stepJSON(
                "t4", step: 4, label: "sent_slack_message", state: "refused",
                actionClass: "irreversible"),
            replyJSON("y1"),
        ],
        runs: [
            runJSON(
                fields: endedDone.replacingOccurrences(of: #""changes": 9"#, with: #""changes": 2"#)
            )
        ])
    let line = try #require(runLineOf(shownRows(store)))
    #expect(line.changed?.words == "1 event added, 1 draft saved")
}

@MainActor @Test func aRunSomeOfWhoseChangesWereUndoneSaysSoUntilNothingIsLeftToUndo() throws {
    let undone = #"""
        "state": "ended", "reason": "done", "differs": false, "changes": 2, "can_undo": false,
        "verdict": null
        """#
    let items = [
        messageJSON("m1", "Write two made-up notes"),
        stepJSON(
            "t1", step: 1, label: "wrote_file", state: "undone", target: "one.txt",
            actionClass: "reversible_write"),
        stepJSON(
            "t2", step: 1, label: "wrote_file", target: "two.txt",
            actionClass: "reversible_write"),
        replyJSON("y1"),
    ]
    let undoable = undone.replacingOccurrences(
        of: #""can_undo": false"#, with: #""can_undo": true"#)
    let some = try chatStore(
        session: sessionJSON(), items: items, runs: [runJSON(fields: undoable)])
    // The ledger's count still says what the run did; the steps an undo
    // put back say how much of it is gone.
    #expect(
        try #require(runLineOf(shownRows(some))).changed
            == RunChanges(kind: .edit, words: "2 files written", undone: "1 of 2 undone"))
    let none = try chatStore(
        session: sessionJSON(), items: items, runs: [runJSON(fields: undone)])
    #expect(try #require(runLineOf(shownRows(none))).changed == nil)
}

@MainActor @Test func theRunsLineCopiesTheRunsLastReplyAndNeverANotice() throws {
    let store = try chatStore(
        session: sessionJSON(run: "r3"),
        items: [
            messageJSON("m1", "First made-up ask", run: "r1"),
            replyJSON("y1", run: "r1"),
            messageJSON("m2", "Second made-up ask", run: "r2"),
            replyJSON("y2", run: "r2"),
            replyJSON("y3", run: "r2"),
            replyJSON("n1", run: "r2", kind: "notice"),
            messageJSON("m3", "Third made-up ask, with no reply", run: "r3"),
        ],
        runs: [
            runJSON("r1", fields: endedDone), runJSON("r2", fields: endedDone),
            runJSON("r3", fields: endedDone),
        ])
    let lines = shownRows(store).compactMap { row -> RunLine? in
        if case .runLine(let line) = row { return line }
        return nil
    }
    // The third run gave no reply, so its line copies none of the second's.
    #expect(lines.map { $0.reply?.id.rawValue } == ["y1", "y3", nil])
}

@MainActor @Test func aRunAtWorkListsItsStepsAndTheOneAtWork() throws {
    let store = try chatStore(
        session: sessionJSON(state: "working"),
        items: [
            messageJSON("m1", "Fix the made-up invoices"),
            stepJSON("t1", step: 1, label: "searched_files", target: "work/made-up", size: 12),
            stepJSON("t2", step: 2, label: "read_file"),
            stepJSON("t3", step: 2, label: "read_file"),
            stepJSON(
                "t4", step: 3, label: "edited_file", state: "running", target: "made-up.txt",
                actionClass: "reversible_write"),
        ],
        runs: [
            runJSON(
                fields: #""state": "working", "differs": false, "changes": 0, "can_undo": false"#)
        ])
    let rows = shownRows(store)
    #expect(rows.map(\.id) == ["message:m1", "work:t1"])
    guard case .work(let work) = rows[1] else { return }
    #expect(work.folded == 0)
    #expect(
        work.groups.map(\.line.lead) == [
            .words("Searched"), .words("Read 2 files"), .words("Editing"),
        ])
}

/// How close each row stands to the one above it.
func ties(_ rows: [ChatRow]) -> [RowTie] {
    zip(rows, [nil] + rows).map { row, above in row.tie(to: above) }
}

@MainActor @Test func theStepsTheReplyAndTheLineUnderItStandAsOneAnswer() throws {
    let ended = runJSON(
        fields:
            #""state": "ended", "reason": "done", "differs": false, "changes": 0, "can_undo": false"#
    )
    let store = try chatStore(
        session: sessionJSON(),
        items: [
            messageJSON("m1", "Read the made-up notes"),
            stepJSON("t1", step: 1, label: "read_file"), replyJSON("a1"),
            messageJSON("m2", "And now?", run: "r2"),
        ], runs: [ended])
    let rows = shownRows(store)
    #expect(rows.map(\.id) == ["message:m1", "work:t1", "reply:a1", "run:r1", "message:m2"])
    #expect(ties(rows) == [.apart, .apart, .sameAnswer, .sameAnswer, .apart])
}

@MainActor @Test func aMessageIsDrawnAtItsMomentFromItsRecord() throws {
    let store = try chatStore(
        session: sessionJSON(state: "waiting", run: nil),
        items: [
            messageJSON("m1", "First", run: nil, kept: true),
            messageJSON("m2", "Second", run: nil, takenBack: true),
            messageJSON("m3", "Third", run: nil),
        ], runs: [])
    let moments = shownRows(store).compactMap { row -> MessageMoment? in
        guard case .message(let message) = row else { return nil }
        return message.moment
    }
    // One taken back is gone from the chat.
    #expect(moments == [.kept, .waiting(.otherWork)])
}

@MainActor @Test func aStoppedRunOffersItsThreeControlsOnlyWhileItIsTheNewestAndNotLeft()
    throws
{
    let stopped = runJSON(
        fields: #"""
            "state": "ended", "reason": "cancelled", "differs": false, "changes": 14,
            "can_undo": true, "detail": \#(madeUpWords("Stopped at step 15."))
            """#)
    let items = [messageJSON("m1", "Star the made-up mails"), replyJSON("y1")]
    let store = try chatStore(session: sessionJSON(), items: items, runs: [stopped])
    let rows = shownRows(store)
    #expect(rows.map(\.id) == ["message:m1", "reply:y1", "notice:ended:r1", "run:r1"])
    guard case .notice(let notice) = rows[2] else { return }
    #expect(notice.ending == .stopped(RunId(rawValue: "r1"), undo: 14))
    #expect(notice.text.text == "Stopped at step 15.")
    // The notice says it stopped, so the line under it does not say it again.
    #expect(runLineOf(rows)?.result == nil)
    // Its choices offer the undo, so no card offers it again.
    #expect(runLineOf(rows)?.changed == nil)
    let left = shownRows(store, leftAlone: [RunId(rawValue: "r1")])
    guard case .notice(let leftNotice) = left[2] else { return }
    #expect(leftNotice.ending == nil)
    // Once the choices are gone, a card offers it.
    #expect(runLineOf(left)?.changed?.words == "14 changes")
    let working = try chatStore(
        session: sessionJSON(state: "working"), items: items, runs: [stopped])
    guard case .notice(let workingNotice) = shownRows(working)[2] else { return }
    #expect(workingNotice.ending == nil)
}

@MainActor @Test func aStoppedRunThatKeptItsWordsSaysSoOnceUnderThem() throws {
    let stopped = runJSON(
        fields: #"""
            "state": "ended", "reason": "cancelled", "differs": false, "changes": 0,
            "can_undo": false
            """#)
    // Its reply is the words it had written, and the service gives no notice.
    let store = try chatStore(
        session: sessionJSON(),
        items: [messageJSON("m1", "Star the made-up mails"), replyJSON("y1")], runs: [stopped])
    let rows = shownRows(store)
    guard case .notice(let notice) = rows[2] else {
        Issue.record("no line for the choices")
        return
    }
    #expect(notice.text.text == "Stopped" && notice.text.source == .harness)
    #expect(notice.ending == .stopped(RunId(rawValue: "r1"), undo: nil))
    #expect(runLineOf(rows)?.result == nil)
    // Once the owner left it, the run's line alone says so.
    let left = shownRows(store, leftAlone: [RunId(rawValue: "r1")])
    #expect(left.map(\.id) == ["message:m1", "reply:y1", "run:r1"])
    #expect(runLineOf(left)?.result?.words == "Stopped")
}

@MainActor @Test func aRunAtTheDaysCapOffersTheCapsControlsOnItsNotice() throws {
    let capped = runJSON(
        fields: #"""
            "state": "ended", "reason": "limit", "differs": false, "changes": 0,
            "can_undo": false,
            "limit": {"limit": "day_cap", "used": 5000000, "allowed": 5000000,
                      "resets_at": "2026-12-10T00:00:00Z"}
            """#)
    let store = try chatStore(
        session: sessionJSON(),
        items: [messageJSON("m1", "Plan the made-up trip"), replyJSON("y1", kind: "notice")],
        runs: [capped])
    let rows = shownRows(store)
    #expect(rows.map(\.id) == ["message:m1", "notice:y1", "run:r1"])
    guard case .notice(let notice) = rows[1] else { return }
    #expect(notice.ending == .capReached(RunId(rawValue: "r1")))
    #expect(runLineOf(rows)?.result?.words == "Limit reached")
    #expect(runLineOf(rows)?.changed == nil)
}

@MainActor @Test(arguments: ["chat", "job"])
func aRunsOwnLimitOffersToChangeItButNotInAJob(kind: String) throws {
    // A limit that does not start again by itself is the run's own. A job
    // may have one of its own, which Settings does not change.
    let limited = runJSON(
        fields: #"""
            "state": "ended", "reason": "limit", "differs": false, "changes": 0,
            "can_undo": false, "limit": {"limit": "steps", "used": 40, "allowed": 40}
            """#)
    let store = try chatStore(
        session: sessionJSON().replacing(
            #""session_kind": "chat""#, with: #""session_kind": "\#(kind)""#),
        items: [messageJSON("m1", "Plan the made-up trip"), replyJSON("y1", kind: "notice")],
        runs: [limited])
    guard case .notice(let notice) = shownRows(store)[1] else {
        Issue.record("no notice")
        return
    }
    #expect(notice.ending == (kind == "chat" ? .runLimitReached : nil))
}

@MainActor @Test func aFailedCheckShowsItsFirstEvidenceUnderTheLine() throws {
    let failed = runJSON(
        fields: #"""
            "state": "ended", "reason": "done", "differs": false, "changes": 34, "can_undo": true,
            "verdict": {"outcome": "fail", "strength": "verifies", "measured": "clean",
                        "check": "made-up-check", "check_hash": "h", "read_outside": false,
                        "evidence": [{"evidence_kind": "made_up", "text": \#(madeUpWords("Made-up evidence.")),
                                      "ref": null}]}
            """#)
    let items = [messageJSON("m1", "Edit the made-up files"), replyJSON("y1")]
    let store = try chatStore(session: sessionJSON(), items: items, runs: [failed])
    let rows = shownRows(store)
    #expect(rows.map(\.id) == ["message:m1", "reply:y1", "run:r1"])
    #expect(runLineOf(rows)?.result?.look == .fail)
    #expect(runLineOf(rows)?.result?.words == "Check failed")
    guard case .evidence(let evidence)? = runLineOf(rows)?.note else {
        Issue.record("no reason under the line")
        return
    }
    #expect(evidence.text == "Made-up evidence.")
}

@MainActor @Test func aReplyThatClaimsAChangeNobodySavedSaysWhyUnderTheLine() throws {
    let differs = runJSON(
        fields:
            #""state": "ended", "reason": "done", "differs": true, "changes": 0, "can_undo": false"#
    )
    let store = try chatStore(
        session: sessionJSON(), items: [messageJSON("m1", "Book it"), replyJSON("y1")],
        runs: [differs])
    #expect(runLineOf(shownRows(store))?.note == .words("The reply says something was changed"))
}

@MainActor @Test func aGoodResultIsLeftToTheDetails() throws {
    let passed = runJSON(
        fields: #"""
            "state": "ended", "reason": "done", "differs": false, "changes": 1, "can_undo": true,
            "verdict": {"outcome": "pass", "strength": "verifies", "measured": "clean",
                        "check": "made-up-check", "check_hash": "h", "read_outside": false,
                        "evidence": [{"evidence_kind": "made_up", "text": \#(madeUpWords("Made-up evidence.")),
                                      "ref": null}]}
            """#)
    let store = try chatStore(
        session: sessionJSON(), items: [messageJSON("m1", "Edit"), replyJSON("y1")],
        runs: [passed])
    let line = try #require(runLineOf(shownRows(store)))
    #expect(line.result == nil)
    #expect(line.note == nil)
    #expect(!line.saysMore)
    let run = try #require(store.runs[RunId(rawValue: "r1")])
    #expect(runResult(run)?.words == "Verified")
}

@MainActor @Test func aReplyThatDiffersFromTheLedgerSaysSoBesideTheCount() throws {
    let differs = runJSON(
        fields:
            #""state": "ended", "reason": "done", "differs": true, "changes": 9, "can_undo": true"#
    )
    let store = try chatStore(
        session: sessionJSON(), items: [messageJSON("m1", "Edit"), replyJSON("y1")],
        runs: [differs])
    let line = try #require(runLineOf(shownRows(store)))
    #expect(line.result?.words == "The reply and the record differ")
    #expect(line.changed?.words == "9 changes")
}

@MainActor @Test func whatTheOwnerReadsStandsBetweenTheStepsAroundIt() throws {
    let store = try chatStore(
        session: sessionJSON(state: "working"),
        items: [
            messageJSON("m1", "Rename the made-up files"),
            stepJSON("t1", step: 1, label: "read_file"),
            stepJSON("t2", step: 1, label: "read_file"),
            messageJSON("m2", "Only the ones for May"),
            stepJSON("t3", step: 2, label: "read_file"),
        ], runs: [runJSON(fields: atWork)])
    let rows = shownRows(store)
    #expect(
        rows.map(\.id) == ["message:m1", "work:t1", "message:m2", "work:t3", "working:r1"])
}

@MainActor @Test func theStepsOfTwoRunsAreTwoRows() throws {
    let store = try chatStore(
        session: sessionJSON(run: "r2"),
        items: [
            stepJSON("t1", step: 1, label: "read_file"),
            stepJSON("t2", step: 1, label: "read_file", run: "r2"),
        ],
        // The first run's record is not held, so no line stands between.
        runs: [runJSON("r2", fields: endedDone)])
    #expect(shownRows(store).map(\.id) == ["work:t1", "work:t2", "run:r2"])
}

@MainActor @Test func aQuestionThatEndedIsSaidOnItsStepsLine() throws {
    let store = try chatStore(
        session: sessionJSON(),
        items: [
            messageJSON("m1", "Read a made-up file"),
            stepJSON("t1", step: 1, label: "read_file"), endedQuestion, replyJSON("y1"),
        ], runs: [runJSON(fields: endedDone)])
    let rows = shownRows(store)
    #expect(rows.map(\.id) == ["message:m1", "work:t1", "reply:y1", "run:r1"])
    guard case .work(let work) = rows[1] else { return }
    #expect(work.groups.map(\.line.aside) == ["you allowed it"])
}

/// A question put for the step `t1`, to which the owner said yes.
private let endedQuestion = #"""
    {"kind": "question", "id": "q1", "session": "s1", "run": "r1", "step": "t1",
     "at": "2026-12-09T22:15:10Z", "expires_at": "2026-12-09T22:45:10Z", "level": "press",
     "accepts": [], "summary": {"text": "made_up_tool asks for your yes.\n  path: a.txt",
     "source": "harness", "unseen": [{"start": 31, "end": 32, "name": "LINE FEED"}],
     "cut": false}, "tool": "made_up_tool", "label": "used_tool", "action_class": "read",
     "arguments": [{"name": "path", "value": \#(madeUpWords("a.txt", source: "model"))}],
     "can_undo": false, "outward": false, "rule": "made-up",
     "rule_reason": \#(madeUpWords("made-up rule")), "shown": "made-up", "asked_on": "mac",
     "ending": "yes"}
    """#

private let atWork = #""state": "working", "differs": false, "changes": 0, "can_undo": false"#

@MainActor @Test func aReviewsFirstMessageIsHandedOnAndTheOwnersLaterOnesAreNot() throws {
    let review = sessionJSON().replacingOccurrences(
        of: #""session_kind": "chat""#, with: #""session_kind": "review""#)
    let items = [
        messageJSON("m1", "[Review pull request #42 of made-up-repo.]"),
        replyJSON("y1"),
        messageJSON("m2", "Draft the comments"),
    ]
    let rows = shownRows(
        try chatStore(session: review, items: items, runs: [runJSON(fields: endedDone)]))
    #expect(rows.map(\.id).prefix(2) == ["item:m1", "reply:y1"])
    #expect(rows.map(\.id).contains("message:m2"))
    // In a chat that is not a review, the first message is the owner's.
    let chat = shownRows(
        try chatStore(session: sessionJSON(), items: items, runs: [runJSON(fields: endedDone)]))
    #expect(chat.map(\.id).first == "message:m1")
}

@MainActor @Test func onlyWhatTheServiceSentCarriesItsOutboxRow() throws {
    let stopped = #"""
        "state": "ended", "reason": "cancelled", "differs": false, "changes": 0,
        "can_undo": false, "detail": \#(madeUpWords("Stopped at your ask.", source: "harness"))
        """#
    let store = try chatStore(
        session: sessionJSON(),
        items: [
            messageJSON("i1", "made-up ask"), replyJSON("i2", outId: "out-made-up-1"),
            replyJSON("i3", kind: "notice", outId: "out-made-up-2"), replyJSON("i4", run: "r2"),
        ],
        runs: [runJSON(fields: endedDone), runJSON("r2", fields: stopped)])
    let rows = shownRows(store)
    let sent = rows.compactMap { row in row.outId.map { (row.id, $0.rawValue) } }
    #expect(sent.map(\.0) == ["reply:i2", "notice:i3"])
    #expect(sent.map(\.1) == ["out-made-up-1", "out-made-up-2"])
    #expect(rows.contains { if case .notice = $0 { $0.id == "notice:ended:r2" } else { false } })
}

@MainActor @Test func anEndedQuestionsLineNamesItsTool() throws {
    let store = try chatStore(
        session: sessionJSON(), items: [messageJSON("m1", "Read a made-up file"), endedQuestion],
        runs: [runJSON(fields: endedDone)])
    let asked = shownRows(store).compactMap { if case .asked(let row) = $0 { row } else { nil } }
    #expect(
        asked.map(\.title) == [.asks("Allow this action?", target: madeUpTitle("Made up tool"))])
    #expect(asked.map(\.how) == ["Approved"])
}

private func madeUpTitle(_ text: String) -> MarkedText {
    MarkedText(text: text, source: .harness, unseen: [], cut: false)
}

@MainActor @Test func anEndedQuestionsLineAsksInTheAppsWordsWithItsTarget() throws {
    let question = #"""
        {"kind": "question", "id": "q1", "session": "s1", "run": "r1", "step": "t1",
         "at": "2026-12-09T22:15:10Z", "expires_at": "2026-12-09T22:45:10Z", "level": "press",
         "accepts": [], "summary": \#(madeUpWords("write_file asks for your yes.")),
         "tool": "write_file", "label": "wrote_file",
         "target": \#(madeUpWords("made-up-note.txt", source: "model")),
         "action_class": "reversible_write", "arguments": [], "can_undo": true,
         "outward": false, "rule": "made-up", "rule_reason": \#(madeUpWords("made-up rule")),
         "shown": "made-up", "asked_on": "mac", "ending": "yes"}
        """#
    let store = try chatStore(
        session: sessionJSON(), items: [messageJSON("m1", "Write a made-up note"), question],
        runs: [runJSON(fields: endedDone)])
    let asked = shownRows(store).compactMap { if case .asked(let row) = $0 { row } else { nil } }
    let target = MarkedText(text: "made-up-note.txt", source: .model, unseen: [], cut: false)
    #expect(asked.map(\.title) == [.asks("Save file?", target: target)])
}

@MainActor @Test func aPlainAnswerGetsNoWordOfItsCheck() throws {
    let unchanged = endedDone.replacingOccurrences(of: #""changes": 9"#, with: #""changes": 0"#)
    let items = [messageJSON("m1", "What skills do you have?"), replyJSON("y1")]
    let line = runLineOf(
        shownRows(
            try chatStore(
                session: sessionJSON(), items: items, runs: [runJSON(fields: unchanged)])))
    #expect(line != nil)
    #expect(line?.result == nil)
    #expect(line?.changed == nil)
}

@MainActor @Test func blockedStepsAreCountedOnceAboveTheReply() throws {
    let unchanged = endedDone.replacingOccurrences(of: #""changes": 9"#, with: #""changes": 0"#)
    // The owner said no to the first search. The rules blocked the second
    // with no question, and the service gives such a call the most careful
    // class, even one that only reads.
    let items = [
        stepJSON("t1", step: 1, label: "read_file"),
        stepJSON("t2", step: 2, label: "searched_web", state: "refused"),
        stepJSON(
            "t3", step: 3, label: "searched_web", state: "refused", actionClass: "irreversible"),
        replyJSON("y1"),
    ]
    let rows = shownRows(
        try chatStore(session: sessionJSON(), items: items, runs: [runJSON(fields: unchanged)]))
    guard case .work(let work)? = rows.first else {
        Issue.record("the steps have no row")
        return
    }
    #expect(work.summary.completed == "Completed 1 of 2 steps")
    #expect(runLineOf(rows)?.failed == nil)
    #expect(runLineOf(rows)?.changed == nil)
}

@MainActor
@Test(
    arguments: [
        // The service gives these the class of a read.
        (["changed_artifact"], ["failed"], "1 of 1 change didn't happen"),
        (["made_document"], ["failed"], "1 of 1 change didn't happen"),
        (
            ["changed_document", "changed_artifact"], ["done", "failed"],
            "1 of 2 changes didn't happen"
        ),
        (["remembered_fact"], ["failed"], "1 of 1 change didn't happen"),
        // The try that came through makes good the one before it.
        (["made_document", "made_document"], ["failed", "done"], nil),
        (
            ["changed_artifact", "remembered_fact", "changed_document"],
            ["failed", "failed", "done"], "1 of 2 changes didn't happen"
        ),
        (["changed_document"], ["done"], nil),
        (["read_artifact"], ["failed"], nil), (["asked_how_to_make"], ["failed"], nil),
    ] as [([String], [String], String?)])
func aFailedChangeToAnArtifactOrAFactIsSaidUnderTheAnswer(
    _ labels: [String], _ states: [String], _ said: String?
) throws {
    let unchanged = endedDone.replacingOccurrences(of: #""changes": 9"#, with: #""changes": 0"#)
    let steps = zip(labels, states).enumerated().map { place, step in
        stepJSON("t\(place)", step: place + 1, label: step.0, state: step.1)
    }
    let line = runLineOf(
        shownRows(
            try chatStore(
                session: sessionJSON(), items: steps + [replyJSON("y1")],
                runs: [runJSON(fields: unchanged)])))
    #expect(line != nil)
    #expect(line?.failed?.text == said)
}

/// The chat `s1` as its page shows it, in this state and with these fields.
@MainActor private func shownChat(state: String = "idle", _ fields: String = "") throws -> ChatState
{
    let session = sessionJSON(state: state).replacingOccurrences(
        of: #""id": "s1","#, with: #""id": "s1", \#(fields)"#)
    let store = try chatStore(session: session, items: [], runs: [])
    let inputs = ChatInputs(
        session: SessionId(rawValue: "s1"), sessionRead: .loaded(InTheStore()),
        timelineRead: .loaded(InTheStore()), sends: [], leftAlone: [])
    guard case .shown(let shown) = chatPage(inputs, store: store) else {
        throw ChatNotShown()
    }
    return shown
}

private struct ChatNotShown: Error {}

@MainActor
@Test(arguments: [
    (
        "Make a file lamps.txt with three lines about lamps",
        "Make a file lamps.txt with three lines…"
    ),
    // Forty characters to the end of a word, then one more word.
    (
        "Write a made-up story about a lighthouse keeper",
        "Write a made-up story about a lighthouse…"
    ),
    ("Plan my week", "Plan my week"),
])
func aChatsTitleIsAFewOfItsFirstWords(message: String, title: String) throws {
    let chat = try shownChat(#""first_words": \#(madeUpWords(message, source: "you")),"#)
    guard case .firstWords(let words) = chat.title else {
        Issue.record("the title is not the first words")
        return
    }
    #expect(words.text == title)
}

@MainActor @Test func aChatsTitleHasNoMarkOnASpace() throws {
    let chat = try shownChat(#""first_words": \#(narrowWords("you")),"#)
    let words = MarkedText(text: "4.0 h", source: .you, unseen: [], cut: false)
    #expect(chat.title == .firstWords(words))
}

@MainActor @Test func aNameTheOwnerGaveIsTheTitleWhole() throws {
    let name = "A made-up name that is longer than forty characters"
    #expect(try shownChat(#""name": "\#(name)","#).title == .named(RecordText(name)))
}

@MainActor @Test(arguments: ["working", "asking", "waiting"])
func nothingBesideTheTitleSaysWhatTheChatDoesNow(state: String) throws {
    #expect(try shownChat(state: state).note == nil)
}

@MainActor
@Test(arguments: [
    (nil, "2026-12-09T22:15:46Z", "42s"), (nil, "2026-12-09T22:17:09Z", "2m 05s"),
    // A wait for the model to download is no part of it, and it is never "0s".
    ("2026-12-09T22:15:46Z", "2026-12-09T22:15:46.2Z", "1s"),
])
func anAnswerSaysHowLongItTook(chosen: String?, ended: String, said: String) throws {
    let chosenField = chosen.map { #""model_chosen_at": "\#($0)", "# } ?? ""
    let store = try chatStore(
        session: sessionJSON(), items: [messageJSON("m1", "Tea?"), replyJSON("y1")],
        runs: [runJSON(fields: chosenField + #""ended_at": "\#(ended)", "# + endedDone)])
    #expect(runLineOf(shownRows(store))?.took?.text == said)
}
