// What the app says of how a run came out: nothing under a plain answer and
// under changes that all happened, and a plain fact in every other case.

import LinkRecords
import Testing

@testable import Core

/// A run that ended, with what its check said, or with no verdict at all.
private func ended(
    _ reason: String = "done", outcome: String? = "pass", check: String = "claims",
    strength: String = "necessary_only", changes: Int = 0, differs: Bool = false,
    evidence: String? = nil
) throws -> Run {
    let seen = evidence.map {
        #"{"evidence_kind": "note", "text": \#(madeUpWords($0)), "ref": null}"#
    }
    let verdict =
        outcome.map {
            #"""
            {"outcome": "\#($0)", "strength": "\#(strength)", "measured": "clean",
             "check": "\#(check)", "check_hash": "h", "read_outside": false,
             "evidence": [\#(seen ?? "")]}
            """#
        } ?? "null"
    return try chatRecord(
        runJSON(
            fields: #"""
                "state": "ended", "reason": "\#(reason)", "differs": \#(differs),
                "changes": \#(changes), "can_undo": false, "verdict": \#(verdict)
                """#))
}

@Test func aPlainAnswerAndChangesThatAllHappenedSayNothing() throws {
    #expect(runResult(try ended()) == nil)
    #expect(runResult(try ended(changes: 3)) == nil)
    // A run from before runs were checked claims nothing either.
    #expect(runResult(try ended(outcome: nil)) == nil)
}

@Test func onlyARunThatEndedHasAResult() throws {
    for state in ["working", "asking"] {
        let open: Run = try chatRecord(
            runJSON(
                fields: #""state": "\#(state)", "differs": false, "changes": 0, "can_undo": false"#)
        )
        #expect(runResult(open) == nil)
    }
}

@Test func aPassOfTheRunsOwnCheckSaysWhichKindItWas() throws {
    let verified = runResult(
        try ended(check: "bills", strength: "verifies", evidence: "Found 12 of 12."))
    #expect(verified?.look == .pass)
    #expect(verified?.words == "Verified")
    guard case .evidence(let evidence)? = verified?.reason else {
        Issue.record("no evidence")
        return
    }
    #expect(evidence.text == "Found 12 of 12.")
    let weak = runResult(try ended(check: "bills"))
    #expect(weak?.look == .light)
    #expect(weak?.words == "Passed its check")
    #expect(
        weak?.reason
            == .words("This check rules out plain mistakes. It does not show the work is right."))
    #expect(runResult(try ended(check: "tests:made-up-repo"))?.words == "Tests passed")
}

@Test(arguments: [
    ("claims", "A change failed", "A change may not have happened"),
    ("tests:made-up-repo", "Tests failed", "Tests did not finish"),
    ("bills", "Failed its check", "Its check could not tell"),
]) func aFailAndAnUnknownNameWhatWentWrong(check: String, failed: String, unknown: String) throws {
    let fail = runResult(try ended(outcome: "fail", check: check, evidence: "Made-up evidence."))
    #expect(fail?.look == .fail)
    #expect(fail?.words.text == failed)
    #expect(fail?.reason != nil)
    let doubt = runResult(try ended(outcome: "unknown", check: check))
    #expect(doubt?.look == .doubt)
    #expect(doubt?.words.text == unknown)
}

@Test func aReplyThatClaimsAChangeTheRecordDoesNotHoldIsSaid() throws {
    let nothing = runResult(try ended(differs: true))
    #expect(nothing?.look == .doubt)
    #expect(nothing?.words == "Nothing was changed")
    #expect(
        nothing?.reason
            == .words(
                "The reply says it changed something, but Lamplighter's record of this run holds no change."
            ))
    let some = runResult(try ended(changes: 9, differs: true))
    #expect(some?.words == "The reply and the record differ")
}

@Test func aRunCutShortSaysHowItEndedAndNothingOfItsCheck() throws {
    let endings = try ["cancelled", "limit", "failed", "made_up_reason"].map {
        runResult(try ended($0, outcome: "unknown"))
    }
    #expect(
        endings.map { $0?.words.text } == [
            "Stopped", "Stopped at a limit", "Did not finish", "Not known how it ended",
        ])
    #expect(endings.map { $0?.look } == [.unknown, .unknown, .fail, .unknown])
}
