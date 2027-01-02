// Made-up jobs records for the jobs area's tests, each decoded from a small
// JSON object through the link's own decoder, so a record a test makes is one
// the service could send. A test names only the fields it cares about.

import Foundation
import LinkRecords
import TestKit
import Words

@testable import Core

/// Builders of made-up jobs records.
enum JobsMadeUp {
    /// A job that is on, runs every day at 2:15 PM in London, and is next due
    /// at the time given.
    static func job(_ id: String, _ fields: [String: Json] = [:]) -> Job {
        record(jobBase, fields.merging(["id": .string(id)]) { given, _ in given })
    }

    /// An occurrence of a job, due at the time given.
    static func occurrence(
        _ job: String, due: String, state: String, run: String? = nil, late: Bool = false,
        reason: String? = nil, tries: Int = 1, rehearsal: Bool = false, session: String? = nil
    ) -> Occurrence {
        record(
            occurrenceBase,
            [
                "key": .string("\(job)@\(due)"), "due_at": .string(due), "claimed_at": .string(due),
                "state": .string(state), "run": run.map(Json.string) ?? .null, "late": .bool(late),
                "reason": reason.map(Json.string) ?? .null, "tries": .int(tries),
                "session": session.map(Json.string) ?? .null,
                "job": .object([
                    "job": .string(job), "kept_here": .bool(false), "rehearsal": .bool(rehearsal),
                ]),
            ])
    }

    /// A run that ended with a check's verdict.
    static func run(
        _ id: String, outcome: String, strength: String = "verifies",
        check: String = "made-up-check", detail: String? = nil
    ) -> Run {
        MadeUp.run(
            id, session: "ses_\(id)",
            with: [
                "detail": detail.map(jobsMarked) ?? .null,
                "state": .string("ended"), "reason": .string("done"),
                "verdict": .object([
                    "outcome": .string(outcome), "strength": .string(strength),
                    "measured": .string("clean"), "check": .string(check),
                    "check_hash": .string("made-up-hash"), "read_outside": .bool(false),
                    "evidence": .array([]),
                ]),
            ])
    }

    /// A run that ended and said how its job went, in a headline.
    static func ended(
        _ id: String, _ ending: String, _ headline: String, seen: Bool = false,
        userMust: String? = nil
    ) -> Run {
        MadeUp.run(
            id, session: "ses_\(id)",
            with: [
                "state": .string("ended"), "reason": .string("done"), "seen": .bool(seen),
                "job_ending": .object([
                    "ending": .string(ending), "headline": jobsMarked(headline),
                    "user_must": userMust.map(jobsMarked) ?? .null,
                ]),
            ])
    }

    /// One thing that needs the owner, about a job.
    static func attention(_ id: String, kind: String, job: String) -> AttentionEntry {
        record(
            attentionBase, ["id": .string(id), "kind": .string(kind), "job": .string(job)])
    }

    /// An account that needs the owner and holds up a job.
    static func heldUp(_ kind: String, account: String, job: String) -> AttentionEntry {
        record(
            attentionBase,
            [
                "id": .string("att_\(account)"), "kind": .string(kind),
                "connector": .string("made-up"), "account": .string(account),
                "holds_up": .array([
                    .object([
                        "since": .string("2026-12-09T13:00:00Z"),
                        "job": .object([
                            "job": .string(job), "kept_here": .bool(false),
                            "rehearsal": .bool(false),
                        ]),
                    ])
                ]),
            ])
    }

    /// A session at work on a job's run.
    static func working(_ job: String, step: Int) -> Working {
        record(
            #"{"session": "ses_working", "since": "2026-12-09T14:15:00Z"}"#,
            [
                "step": .int(step),
                "job": .object([
                    "job": .string(job), "kept_here": .bool(false), "rehearsal": .bool(false),
                ]),
            ])
    }

    /// A draft of a job, with its check drafted or not.
    static func draft(
        _ id: String, job: String, checkDrafted: Bool, jobFields: [String: Json] = [:],
        planted: [(wrong: Bool, caught: Bool)] = [], replaces: String? = nil,
        fromChat: String? = nil, changed: [String] = [], before: [String: Json]? = nil,
        sendsOut: Bool = false, page: String? = nil, watch: WatchWords? = nil
    ) -> JobDraft {
        let check: Json =
            checkDrafted
            ? .object([
                "source": .string("model"), "text": .string("made-up check"), "cut": .bool(false),
                "unseen": .array([]),
            ]) : .null
        return record(
            draftBase,
            [
                "draft": .string(id), "check_text": check, "sends_out": .bool(sendsOut),
                "changed": .array(changed.map(Json.string)), "watch": watch.map(encoded) ?? .null,
                "replaces": replaces.map(Json.string) ?? .null,
                "page": page.map(Json.string) ?? .null,
                "from_chat": fromChat.map(Json.string) ?? .null,
                "job": encoded(Self.job(job, jobFields)),
                "before": before.map { encoded(Self.job(job, $0)) } ?? .null,
                "planted": .array(
                    planted.enumerated().map { index, planted in
                        .object([
                            "name": .string("Made-up case \(index)"), "wrong": .bool(planted.wrong),
                            "caught": .bool(planted.caught),
                        ])
                    }),
            ])
    }

    /// A try of a failed run: its attempt, its check's verdict with one line
    /// of evidence, and what it cost.
    static func attempt(
        _ id: String, attempt: Int, started: String, outcome: String, found: String,
        cost: Int?, movedUp: Bool = false, changes: Int = 0
    ) -> Run {
        MadeUp.run(
            id, session: "ses_failed",
            with: [
                "trigger": .string(attempt == 1 ? "job" : "repair"), "attempt": .int(attempt),
                "started_at": .string(started), "state": .string("ended"),
                "reason": .string("done"), "changes": .int(changes),
                "verdict": .object([
                    "outcome": .string(outcome), "strength": .string("verifies"),
                    "measured": .string("clean"), "check": .string("made-up-check"),
                    "check_hash": .string("made-up-hash"), "read_outside": .bool(false),
                    "evidence": .array([
                        .object([
                            "evidence_kind": .string("made_up"), "text": jobsMarked(found),
                        ])
                    ]),
                ]),
                "totals": .object([
                    "steps": .int(3), "tool_calls": .int(2), "tokens_in": .int(100),
                    "tokens_out": .int(20), "cost": cost.map(Json.int) ?? .null,
                    "cost_at_least": .int(cost ?? 0), "models": .array([]),
                    "moved_up": .bool(movedUp), "skills": .array([]),
                ]),
            ])
    }

    /// A check with its planted cases, each named, planted wrong or right,
    /// and caught or not.
    static func check(
        _ id: String, strength: String = "necessary_only", measured: String = "missed",
        planted: [(name: String, wrong: Bool, caught: Bool)] = []
    ) -> Check {
        let object: Json = .object([
            "id": .string(id), "check_hash": .string("made-up-hash-\(planted.count)"),
            "text": jobsMarked("def check(run): return 'made-up'"),
            "strength": .string(strength), "measured": .string(measured),
            "planted": .array(
                planted.map {
                    .object([
                        "name": .string($0.name), "wrong": .bool($0.wrong),
                        "caught": .bool($0.caught),
                    ])
                }),
            "jobs": .array([.string("bills-reminder")]),
        ])
        return decoded(Check.self, from: encode(object))
    }

    /// A reply in a failed run's chat.
    static func reply(_ text: String, run: String) -> Item {
        let object: Json = .object([
            "kind": .string("reply"), "id": .string("item_\(run)"), "run": .string(run),
            "at": .string("2026-12-09T09:04:00Z"), "reply_kind": .string("reply"),
            "text": jobsMarked(text), "held": .bool(false), "maybe_repeat": .bool(false),
        ])
        return decoded(Item.self, from: encode(object))
    }

    /// One call of a run, with its label, what it touched and its size.
    static func step(
        _ id: String, run: String, label: String, tool: String = "made_up_tool",
        target: String? = nil, size: Int? = nil, state: String = "done"
    ) -> Item {
        let object: Json = .object([
            "kind": .string("step"), "id": .string(id), "run": .string(run),
            "at": .string("2026-12-09T14:15:30Z"), "ended_at": .null, "step": .int(1),
            "tool": .string(tool), "label": .string(label),
            "target": target.map(jobsMarked) ?? .null, "size": size.map(Json.int) ?? .null,
            "action_class": .string("read"), "outward": .bool(false), "decision": .string("allow"),
            "rule": .string("made-up-rule"), "rule_reason": jobsMarked("Made up."),
            "state": .string(state), "read_outside": .bool(false), "flagged": .bool(false),
            "helper": .null,
        ])
        return decoded(Item.self, from: encode(object))
    }

    /// The first page of a list of occurrences, with the runs given.
    static func page(_ occurrences: [Occurrence], runs: [Run] = []) -> JobRunsReturns {
        JobRunsReturns(
            occurrences: occurrences, runs: runs, next: nil, rev: Rev(rawValue: "made-up"), atPos: 1
        )
    }
}

private let markedText =
    #"{"source": "you", "text": "Made-up words of a job.", "cut": false, "unseen": []}"#

private let jobBase = """
    {"job_hash": "made-up-hash", "brief": \(markedText), "times": ["14:15"],
     "zone": "Europe/London", "reply_place": "mac", "kept_here": false, "read_outside": false,
     "catch_up_hours": 12, "wait_hours": 12,
     "limits": {"steps": 40, "seconds": 1200, "cost": 1000000}, "enabled": true,
     "check": "made-up-check", "connector_tools": [], "mode": "auto", "telling": "always",
     "next_due": "2026-12-10T14:15:00Z"}
    """

private let occurrenceBase = #"{"tries": 1}"#

private let attentionBase = """
    {"since": "2026-12-09T13:00:00Z", "line": \(markedText)}
    """

private let draftBase = """
    {"draft_hash": "made-up-draft-hash", "changed": [], "planted": [], "level": "strong",
     "made_at": "2026-12-09T14:00:00Z"}
    """

/// Made-up words the service wrote, as a marked text.
func jobsMarked(_ text: String) -> Json {
    .object([
        "source": .string("harness"), "text": .string(text), "cut": .bool(false),
        "unseen": .array([]),
    ])
}

/// The base object, written as JSON, with the fields given laid over it,
/// decoded as a record.
private func record<Record: Decodable>(_ base: String, _ fields: [String: Json]) -> Record {
    let object = decoded([String: Json].self, from: Data(base.utf8))
    return decoded(Record.self, from: encode(object.merging(fields) { _, given in given }))
}

private func encoded(_ value: some Encodable) -> Json {
    decoded(Json.self, from: encode(value))
}

private func encode(_ value: some Encodable) -> Data {
    do {
        return try JSONEncoder().encode(value)
    } catch {
        preconditionFailure("A made-up record did not encode")
    }
}

private func decoded<Value: Decodable>(_: Value.Type, from data: Data) -> Value {
    do {
        return try JSONDecoder().decode(Value.self, from: data)
    } catch {
        preconditionFailure("A made-up record did not decode")
    }
}

/// The line as one string, its record pieces as they are shown.
func jobsLineText(_ line: JobsLine) -> String {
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

/// The card of a draft whose texts are as they came.
func jobsCardOf(_ draft: JobDraft, models: [Model] = [], zone: DrawingZone) -> JobsCard {
    jobsCard(draft, text: { jobsCardText($0, of: draft) }, models: models, zone: zone)
}
