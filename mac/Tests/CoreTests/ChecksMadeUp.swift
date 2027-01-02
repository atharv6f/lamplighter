// Made-up checks for the tests: jobs that only look and tell, each in a chat.

import LinkRecords
import TestKit

@testable import Core

/// Builders of made-up checks.
enum ChecksMadeUp {
    /// The chat they live in.
    static let chat = SessionId(rawValue: "s2")

    /// A check that is on, with what it found, the newest first, and whether each
    /// needs the owner.
    static func check(
        _ id: String, found: [(id: String, needsOwner: Bool)] = [], over: String? = nil,
        says: String? = nil, _ fields: [String: Json] = [:]
    ) -> Job {
        let findings = found.map { finding in
            Json.object([
                "id": .string(finding.id), "headline": jobsMarked("Rosa wrote (\(finding.id))"),
                "words": jobsMarked("Rosa sent the made-up lease."),
                "needs_owner": .bool(finding.needsOwner), "due_at": .string("2026-12-09T14:00:00Z"),
            ])
        }
        var watch: [String: Json] = ["kind": .string("email"), "found": .array(findings)]
        watch["over"] = over.map(Json.string)
        var made: [String: Json] = ["watch": .object(watch), "from_chat": .string(chat.rawValue)]
        if let says {
            made["standing"] = .object([
                "headline": jobsMarked(says), "next": .array([]), "kept_here": .bool(false),
                "due_at": .string("2026-12-09T14:05:00Z"), "session": .string("ses_look"),
            ])
        }
        return JobsMadeUp.job(id, made.merging(fields) { $1 })
    }

    /// A draft of a check, or of a change to one, with its card's words.
    static func draft(before: [String: Json]? = nil, _ fields: [String: Json] = [:]) -> JobDraft {
        JobsMadeUp.draft(
            "draft_1", job: "the-lease", checkDrafted: false, jobFields: fields, before: before,
            watch: words)
    }

    /// "Reads email from Rosa and the office until January 30. Tells you about the
    /// lease, right away." With a time of its own for repairs, and for the night.
    static let words = WatchWords(
        sentence: [
            piece("Reads email from "), piece("Rosa", .looksAt, address: "rosa@example.com"),
            piece(" and "), piece("the office", .looksAt), piece(" until "),
            piece("January 30", .until), piece(". Tells you about "), piece("the lease", .tells),
            piece(", "), piece("right away", .when), piece("."),
        ],
        rows: [
            WatchRow(label: piece("repairs", .tells), value: piece("at 6 PM", .when)),
            WatchRow(label: piece("At night"), value: piece("nothing", .atNight)),
        ], lastMonth: 5)

    static func piece(_ text: String, _ field: WatchField? = nil, address: String? = nil)
        -> WatchPiece
    {
        WatchPiece(
            text: MarkedText(text: text, source: .harness, unseen: [], cut: false), field: field,
            address: address)
    }
}
