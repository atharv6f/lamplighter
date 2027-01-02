// Made-up records for the activity tests, each written as the contract writes
// it and read through the link's own decoder, so a test's record is one the
// service could send. Only the fields a test cares about are named; the rest
// are filled in.

import Foundation
import LinkRecords

/// Builders of the activity tests' made-up records.
enum MadeUpWork {
    static let harnessText =
        #"{"source": "harness", "text": "made-up line", "cut": false, "unseen": []}"#

    static func jobName(_ job: String, keptHere isKept: Bool = false) -> String {
        #"{"job": "\#(job)", "kept_here": \#(isKept), "rehearsal": false}"#
    }

    /// A job, `fields` first so they win over the filled-in ones.
    static func job(_ id: String, fields: String = "") -> String {
        #"""
        {\#(fields) "id": "\#(id)", "job_hash": "made-up", "brief": \#(harnessText),
         "times": ["15:00"], "days": null, "every_minutes": null, "once": null,
         "zone": "Europe/London", "reply_place": "mac", "kept_here": false,
         "read_outside": false, "catch_up_hours": 12, "wait_hours": 12,
         "limits": {"steps": 20, "seconds": 300, "cost": 0}, "enabled": true,
         "check": "made-up", "first_look": null, "connector_tools": [], "repo": null,
         "base": null, "mode": "auto", "telling": "always", "next_due": null}
        """#
    }

    /// `job.get`'s answer for a job.
    static func jobGet(_ job: String) -> String {
        #"{"job": \#(job), "upcoming": [], "if_resumed": null, "at_pos": 1}"#
    }

    static func due(_ job: String, at time: String, skipped: Bool = false) -> String {
        #"{"job": \#(jobName(job)), "at": "\#(time)", "skipped": \#(skipped)}"#
    }

    static func working(_ session: String, job: String?, step: Int, since: String) -> String {
        let named = job.map { jobName($0) } ?? "null"
        return
            #"{"session": "\#(session)", "step": \#(step), "since": "\#(since)", "job": \#(named)}"#
    }

    static func entry(
        _ id: String, kind: String, since: String = "2026-12-09T09:00:00Z",
        fields: String = ""
    ) -> String {
        #"{"id": "\#(id)", "kind": "\#(kind)", "since": "\#(since)", "line": \#(harnessText)\#(fields)}"#
    }

    static func run(
        _ id: String, session: String, outcome: String?, strength: String = "verifies",
        check: String = "made-up", fields: String = ""
    ) -> String {
        let verdict =
            outcome.map {
                #"{"outcome": "\#($0)", "strength": "\#(strength)", "measured": "clean", "check": "\#(check)", "check_hash": "made-up", "read_outside": false, "evidence": []}"#
            } ?? "null"
        // The fields given come first: of two fields with one name, the
        // decoder keeps the first.
        return #"""
            {\#(fields) "id": "\#(id)", "session": "\#(session)", "trigger": "job", "attempt": 1,
             "state": "ended", "started_at": "2026-12-09T08:59:00Z",
             "ended_at": "2026-12-09T09:00:00Z", "verdict": \#(verdict), "differs": false,
             "kept_here": false, "mode": "auto", "config": "made-up", "answers": "normal", "code_revision": "made-up",
             "changes": 0, "can_undo": false, "second_look": [], "seen": false}
            """#
    }

    /// A due time; `fields` first so they win over the filled-in ones.
    static func occurrence(
        _ key: String, job: String, due: String, state: String, reason: String?,
        fields: String = ""
    ) -> String {
        let why = reason.map { #""\#($0)""# } ?? "null"
        return #"""
            {\#(fields) "key": "\#(key)", "job": \#(jobName(job)), "due_at": "\#(due)",
             "state": "\#(state)", "reason": \#(why), "late": false, "tries": 0,
             "claimed_at": "\#(due)"}
            """#
    }

    static func board(
        upNext: [String] = [], running: [String] = [], needsYou: [String] = [],
        done: [String] = [], didNotRun: [String] = []
    ) -> ActivityBoardReturns {
        let joined = { (records: [String]) in "[" + records.joined(separator: ",") + "]" }
        return decoded(
            #"""
            {"up_next": \#(joined(upNext)), "running": \#(joined(running)),
             "needs_you": \#(joined(needsYou)), "done": \#(joined(done)),
             "did_not_run": \#(joined(didNotRun)), "at_pos": 1}
            """#)
    }

    static func question(
        _ id: String, session: String, job: String?, label: String = "used_tool",
        target: String = "null", arguments: String = "[]"
    ) -> Question {
        let named = job.map { jobName($0) } ?? "null"
        return decoded(
            #"""
            {"kind": "question", "id": "\#(id)", "session": "\#(session)", "run": "made-up",
             "step": "made-up", "at": "2026-12-09T14:00:00Z",
             "expires_at": "2026-12-09T21:00:00Z", "level": "press", "accepts": [],
             "summary": \#(harnessText), "tool": "made-up", "label": "\#(label)",
             "target": \#(target), "action_class": "read",
             "arguments": \#(arguments), "can_undo": false, "outward": false, "rule": "made-up",
             "rule_reason": \#(harnessText), "shown": "made-up", "asked_on": "mac",
             "job": \#(named)}
            """#)
    }

    static func session(
        _ id: String, kind: String = "chat", name: String?, folder: String? = nil
    ) -> Session {
        let named = name.map { #""\#($0)""# } ?? "null"
        let filed = folder.map { #""\#($0)""# } ?? "null"
        return decoded(
            #"""
            {"id": "\#(id)", "session_kind": "\#(kind)", "name": \#(named), "began_on": "mac", "thinking": "normal", "answers": "normal",
             "reply_place": "mac", "kept_here": false, "read_outside": false, "mode": "auto",
             "folder": \#(filed),
             "started_at": "2026-12-09T09:00:00Z", "last_at": "2026-12-09T09:00:00Z",
             "state": "idle"}
            """#)
    }

    static func decoded<Record: Decodable>(_ json: String) -> Record {
        do {
            return try JSONDecoder().decode(Record.self, from: Data(json.utf8))
        } catch {
            preconditionFailure("A made-up activity record did not decode: \(error)")
        }
    }
}
