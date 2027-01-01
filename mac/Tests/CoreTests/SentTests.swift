// "Sent and changed": each day's rows with who said yes, what a row says when
// it was undone or when nobody can say whether it went, one thing's own page,
// and an Undo that carries out only a plan with that one thing in it.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing
import Words

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// 2:16:04 PM on Wednesday, December 9, 2026, in London.
private let now = Date(timeIntervalSince1970: 1_796_825_764)

private func change(_ effect: Int, at: String, _ fields: [String: Json] = [:]) throws
    -> SentChange
{
    let base: [String: Json] = [
        "effect": .int(effect), "session": .string("s1"), "run": .string("r1"),
        "step": .string("step\(effect)"), "at": .string(at), "tool": .string("gmail__send_email"),
        "label": .string("sent_email"), "yes": .string("touch"), "changed": .bool(false),
        "state": .string("done"), "can_undo": .bool(false),
        "to": words("mira@fenwick.example"), "about": words("Two times"),
    ]
    let data = try JSONEncoder().encode(base.merging(fields) { _, given in given })
    return try JSONDecoder().decode(SentChange.self, from: data)
}

private func words(_ text: String) -> Json {
    .object([
        "text": .string(text), "source": .string("model"), "unseen": .array([]),
        "cut": .bool(false),
    ])
}

/// The words of a line, as they read.
private func read(_ pieces: [MemoryPiece]) -> String {
    pieces.map { piece in
        switch piece {
        case .words(let words): return words.text
        case .record(let record):
            return record.drawnPieces.map { piece in
                if case .shown(let shown) = piece { return shown }
                return "?"
            }.joined()
        case .chat: return "chat"
        }
    }.joined()
}

private func list(_ pages: [[SentChange]], more: MorePages = .end) -> SentState {
    sentState(
        PagedList(
            pages: pages.map { SentListReturns(changes: $0, next: nil, atPos: 1) }, more: more),
        now: now, zone: london)
}

@Test func theRowsStandUnderTheirDaysWithWhoSaidYes() throws {
    let state = list(
        [
            [
                try change(
                    5, at: "2026-12-09T09:05:00Z",
                    [
                        "label": .string("added_event"), "about": words("Call with Halden"),
                        "yes": .string("not_asked"), "can_undo": .bool(true),
                        "job": .object([
                            "job": .string("job-search"), "private": .bool(false),
                            "rehearsal": .bool(false),
                        ]),
                    ]),
                try change(4, at: "2026-12-08T10:14:00Z"),
            ],
            [
                try change(
                    3, at: "2026-12-08T09:00:00Z",
                    ["label": .string("saved_email_draft"), "yes": .string("not_asked")]),
                try change(2, at: "2026-12-06T18:42:00Z", ["yes": .string("press")]),
                try change(1, at: "2026-11-20T18:42:00Z"),
            ],
        ], more: .ready)
    #expect(state.days.map(\.name) == ["Today", "Yesterday", "Sunday", "November 20"])
    #expect(state.days[1].rows.map(\.id.rawValue) == [4, 3], "a day goes on over two pages")
    #expect(state.more == .ready)
    let rows = state.days.flatMap(\.rows)
    #expect(
        rows.prefix(4).map { read($0.title) } == [
            "Put “Call with Halden” in your calendar", "Emailed mira@fenwick.example",
            "Saved a draft: Two times", "Emailed mira@fenwick.example",
        ])
    #expect(
        rows.prefix(4).map { read($0.how) } == [
            "On its own, for Job search, 9:05 AM",
            "You said yes with Touch ID, 10:14 AM", "You asked for it, 9:00 AM",
            "You said yes, 6:42 PM",
        ])
    #expect(rows.map(\.canUndo) == [true, false, false, false, false])
}

@Test func aRowSaysWhenItWasUndoneAndWhenNobodyCanSayWhetherItWent() throws {
    let rows = list([
        [
            try change(
                2, at: "2026-12-09T09:05:00Z",
                ["can_undo": .bool(true), "undone_at": .string("2026-12-09T09:30:00Z")]),
            try change(1, at: "2026-12-09T09:00:00Z", ["state": .string("unknown")]),
        ]
    ]).days.flatMap(\.rows)
    #expect(rows[0].note == "Undone, 9:30 AM")
    #expect(!rows[0].canUndo, "it is back already")
    #expect(rows[1].note == "It may not have gone out. Look in Sent in Gmail.")
}

@Test func oneThingsPageTellsHowItWentAndWhatWasAskedFirst() throws {
    let sent = try change(
        1, at: "2026-12-09T10:14:30Z",
        [
            "asked_at": .string("2026-12-09T10:13:00Z"),
            "yes_at": .string("2026-12-09T10:14:00Z"), "changed": .bool(true),
        ])
    let page = sentOneState(sent, step: nil, accounts: .notAsked, now: now, zone: london)
    #expect(page.when == "Today at 10:14 AM")
    #expect(
        page.story.map(\.words) == [
            "Lamplighter asked you.", "You changed it and said yes with Touch ID.", "It went out.",
        ])
    #expect(page.noWayBack == "An email can't be taken back.")
    #expect(page.arguments.isEmpty && page.askedFirst.isEmpty)
    let unsure = sentOneState(
        try change(1, at: "2026-12-09T10:14:30Z", ["state": .string("unknown")]), step: nil,
        accounts: .notAsked, now: now, zone: london)
    #expect(unsure.story.map(\.words) == ["It is not known whether it went."])
    let event = sentOneState(
        try change(1, at: "2026-12-09T10:14:30Z", ["label": .string("added_event")]), step: nil,
        accounts: .notAsked, now: now, zone: london)
    #expect(event.story.map(\.words) == ["It was done."], "it reached nobody")
}

/// `run.step`'s answer for a made-up email.
private func emailStep(_ arguments: [(name: String, text: Json)]) throws -> RunStepReturns {
    let sent: [Json] = arguments.map { name, text in
        .object([
            "name": .string(name),
            "value": .object([
                "text": text, "source": .string("model"), "unseen": .array([]), "cut": .bool(false),
            ]),
        ])
    }
    let written = String(decoding: try JSONEncoder().encode(Json.array(sent)), as: UTF8.self)
    return try chatRecord(
        #"""
        {"step": {"id": "i1", "run": "r1", "at": "2026-12-09T10:14:00Z", "step": 1,
          "tool": "send_message", "label": "sent_email", "action_class": "irreversible", "outward": true,
          "decision": "ask", "rule": "made-up", "rule_reason": \#(madeUpWords("Made up")),
          "state": "done", "read_outside": false, "flagged": false},
         "arguments": \#(written), "asked_arguments": \#(written), "result_failed": false,
         "words_are_summary": false, "at_pos": 1}
        """#)
}

@Test func theAddressesOfASentEmailStandOnLinesAndTheRestAsItWasSent() throws {
    let step = try emailStep([
        ("to", .string(#"["mira@fenwick.example","jo@fenwick.example"]"#)),
        ("attendees", .string(#"[{"email":"ann@fenwick.example","optional":true}]"#)),
        ("body", .string(#"["not","people"]"#)),
    ])
    let page = sentOneState(
        try change(1, at: "2026-12-09T10:14:30Z"), step: step, accounts: .notAsked, now: now,
        zone: london)
    let shown = [
        "mira@fenwick.example\njo@fenwick.example",
        #"[{"email":"ann@fenwick.example","optional":true}]"#, #"["not","people"]"#,
    ]
    #expect(page.arguments.map(\.value.text) == shown)
    #expect(page.askedFirst.map(\.value.text) == shown)
}

/// `undo.plan`'s answer.
private func plan(_ lines: [(effect: Int, heading: String, unsure: Bool)]) throws
    -> UndoPlanReturns
{
    let target = madeUpWords("Lunch")
    let written = lines.map {
        #"""
        {"effect": \#($0.effect), "tool": "t", "target": \#(target), "heading": "\#($0.heading)",
         "reason": \#(target), "paths": [], "makes_up": true, "unsure": \#($0.unsure)}
        """#
    }
    return try chatRecord(
        #"{"plan": {"session": "s1", "plan_hash": "h1", "lines": ["#
            + written.joined(separator: ",") + #"]}, "at_pos": 3}"#)
}

/// A row of a made-up event that can be undone.
private func eventRow() throws -> SentRow {
    list([
        [
            try change(
                7, at: "2026-12-09T09:05:00Z",
                ["label": .string("added_event"), "can_undo": .bool(true)])
        ]
    ]).days[0].rows[0]
}

@MainActor @Test(.timeLimit(.minutes(1))) func undoReadsThePlanOfTheOneThingAndCarriesItOut()
    async throws
{
    let rig = ActRig(capabilities: ["link", "sessions", "undo"])
    let farEnd = await rig.link.connect()
    let undo = SentUndo(loader: rig.link.loader, acts: rig.runner)
    let row = try eventRow()
    async let pressed: Void = undo.press(row.id, of: row.session)
    let read = await sentCall(farEnd)
    #expect(read["method"] == .string("undo.plan"))
    guard case .object(let asked) = read["params"] else {
        Issue.record("no params")
        return
    }
    #expect(asked["effect"] == .int(7))
    #expect(!undo.takesPress)
    await farEnd.write(resultLine(callNumber(read), try plan([(7, "will_undo", false)])))
    let apply = await sentCall(farEnd)
    #expect(apply["method"] == .string("undo.apply"))
    await farEnd.write(
        resultLine(
            callNumber(apply), UndoApplyReturns(undone: [EffectId(rawValue: 7)], left: [], atPos: 4)
        ))
    await pressed
    #expect(undo.putBack == [EffectId(rawValue: 7)])
    #expect(undo.left == nil)
    #expect(!undo.showsMore)
}

@MainActor @Test(.timeLimit(.minutes(1))) func undoLeavesAloneWhatHasNoPlainWayBackAnyMore()
    async throws
{
    let plans: [[(effect: Int, heading: String, unsure: Bool)]] = [
        [(7, "changed_since", false)], [(7, "will_undo", true)],
        [(7, "will_undo", false), (8, "will_undo", false)],
    ]
    for lines in plans {
        let rig = ActRig(capabilities: ["link", "sessions", "undo"])
        let farEnd = await rig.link.connect()
        let undo = SentUndo(loader: rig.link.loader, acts: rig.runner)
        let row = try eventRow()
        async let pressed: Void = undo.press(row.id, of: row.session)
        let read = await sentCall(farEnd)
        await farEnd.write(resultLine(callNumber(read), try plan(lines)))
        await pressed
        guard case .notNow(let reason) = undo.left else {
            Issue.record("it was not left alone: \(lines)")
            continue
        }
        #expect(reason?.text == "Lunch")
        #expect(undo.takesPress)
        #expect(await rig.link.nextIsOnlyARead(farEnd))
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func anUndoThatPutNothingBackSaysSo() async throws {
    let rig = ActRig(capabilities: ["link", "sessions", "undo"])
    let farEnd = await rig.link.connect()
    let undo = SentUndo(loader: rig.link.loader, acts: rig.runner)
    let row = try eventRow()
    async let pressed: Void = undo.press(row.id, of: row.session)
    let read = await sentCall(farEnd)
    let shown = try plan([(7, "will_undo", false)])
    await farEnd.write(resultLine(callNumber(read), shown))
    let apply = await sentCall(farEnd)
    await farEnd.write(
        resultLine(
            callNumber(apply), UndoApplyReturns(undone: [], left: shown.plan.lines, atPos: 4)))
    await pressed
    #expect(undo.putBack.isEmpty)
    #expect(undo.left != nil)
}
