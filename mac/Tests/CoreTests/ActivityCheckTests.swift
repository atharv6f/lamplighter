// How a run's check went, in the activity pages' words, and times said near to
// the owner's now.

import Foundation
import LinkRecords
import Testing

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// 2:16:04 PM on Wednesday, December 9, 2026, in London.
private let now = Date(timeIntervalSince1970: 1_796_825_764)

@Test func onlyAPassIsSaidAsDone() {
    func check(_ outcome: String, strength: String = "verifies", seen: Bool = false) -> String {
        let run: Run = ActivityMadeUp.decoded(
            ActivityMadeUp.run(
                "run_a", session: "s", outcome: outcome, strength: strength,
                fields: #""seen": \#(seen),"#))
        let (mark, words) = activityCheck(run)
        return "\(mark): \(words.text)"
    }
    #expect(check("pass") == "pass: Verified")
    #expect(check("pass", strength: "necessary_only") == "light: Check passed")
    #expect(check("fail") == "fail: Failed")
    #expect(check("unknown") == "unknown: Not checked")
    #expect(check("unknown", seen: true) == "unknown: Not checked. Seen by you")
}

@Test func aPassOfTheBuiltInCheckSaysWhatTheRunDid() {
    func words(_ fields: String) -> String {
        let run: Run = ActivityMadeUp.decoded(
            ActivityMadeUp.run(
                "run_a", session: "s", outcome: "pass", strength: "necessary_only",
                check: "claims", fields: fields))
        return activityCheck(run).1.text
    }
    #expect(words("") == "Answered")
    #expect(words(#""changes": 3,"#) == "3 changes")
    #expect(words(#""job": {"job": "bills", "private": false, "rehearsal": false},"#) == "Ran")
}

@Test func aMomentIsSaidNearToday() {
    let at = { (text: String) in Time(text: text)?.date ?? .distantPast }
    #expect(activityMoment(at("2026-12-09T09:00:00Z"), now: now, in: london) == "9:00 AM")
    #expect(activityMoment(at("2026-12-08T21:00:00Z"), now: now, in: london) == "Tue 9:00 PM")
    #expect(activityMoment(at("2026-12-03T10:00:00Z"), now: now, in: london) == "Thu 10:00 AM")
    #expect(activityMoment(at("2026-12-15T10:00:00Z"), now: now, in: london) == "Tue 10:00 AM")
    #expect(activityMoment(at("2026-12-02T10:00:00Z"), now: now, in: london) == "Dec 2, 10:00 AM")
    #expect(activityMoment(at("2026-11-20T21:00:00Z"), now: now, in: london) == "Nov 20, 9:00 PM")
    #expect(activityDueInSentence(at("2026-12-09T15:00:00Z"), now: now, in: london) == "at 3:00 PM")
    #expect(
        activityDueInSentence(at("2026-12-10T02:00:00Z"), now: now, in: london)
            == "tomorrow at 2:00 AM")
    #expect(
        activityDueInSentence(at("2026-12-12T02:00:00Z"), now: now, in: london) == "Sat at 2:00 AM")
}
