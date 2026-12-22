// What the app says of how a run came out: nothing under a plain answer and
// under changes that all happened, and a plain fact in every other case.

import LinkRecords
import Testing

@testable import Core

/// A run that ended, with what its check said, or with no verdict at all.
private func ended(
    _ reason: String = "done", outcome: String? = "pass", check: String = "claims",
    strength: String = "necessary_only", changes: Int = 0, differs: Bool = false,
    evidence: String? = nil, tests: String = "null"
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
                "changes": \#(changes), "can_undo": false, "verdict": \#(verdict),
                "tests": \#(tests)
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
    #expect(weak?.words == "Check passed")
    #expect(
        weak?.reason
            == .words("This check rules out plain mistakes. It does not show the work is right."))
    #expect(runResult(try ended(check: "tests:made-up-repo"))?.words == "Tests passed")
}

@Test(arguments: [
    ("claims", "Change failed", "Change not confirmed"),
    ("tests:made-up-repo", "Tests failed", "Tests did not finish"),
    ("bills", "Check failed", "Check inconclusive"),
]) func aFailAndAnUnknownNameWhatWentWrong(check: String, failed: String, unknown: String) throws {
    let fail = runResult(try ended(outcome: "fail", check: check, evidence: "Made-up evidence."))
    #expect(fail?.look == .fail)
    #expect(fail?.words.text == failed)
    #expect(fail?.reason != nil)
    let doubt = runResult(try ended(outcome: "unknown", check: check))
    #expect(doubt?.look == .doubt)
    #expect(doubt?.words.text == unknown)
}

/// What the tests a run ran itself said, as the service sends it.
private func ran(_ outcome: String, said: String? = nil) -> String {
    #"{"outcome": "\#(outcome)", "said": \#(said.map { madeUpWords($0) } ?? "null")}"#
}

@Test(arguments: [
    ("pass", VerdictLook.pass, "Tests passed"), ("fail", .fail, "Tests failed"),
    ("unknown", .doubt, "Tests did not finish"),
]) func aCodingChatsOwnTestsAreSaid(outcome: String, look: VerdictLook, words: String) throws {
    let result = runResult(try ended(changes: 2, tests: ran(outcome)))
    #expect(result?.look == look)
    #expect(result?.words.text == words)
    #expect(result?.reason == nil)
    let missed = "Changed lines no test ran: made-up/search.py 41-44."
    let told = runResult(try ended(changes: 2, tests: ran(outcome, said: missed)))
    guard case .evidence(let said)? = told?.reason else {
        Issue.record("no sentence")
        return
    }
    #expect(said.text == missed)
}

@Test func testsAreWeighedAgainstTheRunsOwnCheck() throws {
    let passed = { (tests: String) in
        runResult(try ended(check: "bills", strength: "verifies", changes: 2, tests: tests))
    }
    #expect(try passed(ran("pass"))?.words == "Verified")
    #expect(try passed(ran("fail"))?.words == "Tests failed")
    // A change that failed is said before what the tests made of the rest.
    let failed = runResult(try ended(outcome: "fail", changes: 2, tests: ran("pass")))
    #expect(failed?.words == "Change failed")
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
            "Stopped", "Limit reached", "Did not finish", "Unknown result",
        ])
    #expect(endings.map { $0?.look } == [.unknown, .unknown, .fail, .unknown])
}
