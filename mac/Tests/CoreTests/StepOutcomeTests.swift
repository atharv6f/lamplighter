// How a short step's output is read, and the secret's holder.

@testable import Core
import LinkRecords
import Ports
import Testing

private func ran(_ text: String, _ ending: RunEnding = .exited(code: 0), cut: Bool = false)
    -> StepOutcome
{
    outcome(
        of: ShortRun(ending: ending, output: Array(text.utf8), outputCut: cut, errorByteCount: 0))
}

private func failure(_ reason: String, _ ending: RunEnding, message: String? = nil)
    -> StepOutcome
{
    .failed(StepFailure(reason: reason, message: message, ending: ending))
}

@Test func anOkResultGivesItsOtherFields() {
    #expect(
        ran(#"{"ok": true, "path": "/made-up", "size": 3}"#)
            == .done(["path": .string("/made-up"), "size": .int(3)]))
    // A line feed after the object is still one object.
    #expect(ran("{\"ok\": true}\n") == .done([:]))
}

@Test func aFailedResultGivesItsReasonAndMessage() {
    let exited = RunEnding.exited(code: 1)
    #expect(
        ran(#"{"ok": false, "reason": "not_found", "message": "Made up."}"#, exited)
            == failure("not_found", exited, message: "Made up."))
    #expect(ran(#"{"ok": false, "reason": "not_found"}"#, exited) == failure("not_found", exited))
    #expect(
        ran(#"{"ok": false, "reason": "not_found", "message": null}"#, exited)
            == failure("not_found", exited))
}

@Test func anythingButOneResultObjectIsBadOutput() {
    let exited = RunEnding.exited(code: 0)
    let bad = [
        "", "not json", "[]", "3", #"{"ok": true}{"ok": true}"#, #"{"running": true}"#,
        #"{"ok": "yes"}"#, #"{"ok": false}"#, #"{"ok": false, "reason": 3}"#,
        #"{"ok": false, "reason": "not_found", "message": 3}"#,
    ]
    for text in bad {
        #expect(ran(text, exited) == failure("bad_output", exited), "\(text)")
    }
    #expect(ran(#"{"ok": true}"#, cut: true) == failure("bad_output", exited))
}

@Test func okCountsOnlyFromAProgramThatExitedWithZero() {
    let cases: [RunEnding] = [.exited(code: 3), .signalled(9)]
    for ending in cases {
        #expect(ran(#"{"ok": true}"#, ending) == failure("bad_output", ending))
    }
    // With nothing written, the ending is kept for the app's own words.
    #expect(ran("", .exited(code: 2)) == failure("bad_output", .exited(code: 2)))
}

@Test func theRunsOwnEndingsComeFirst() {
    #expect(ran(#"{"ok": true}"#, .tookTooLong) == failure("took_too_long", .tookTooLong))
    #expect(ran("", .couldNotStart) == .notRun(.couldNotStart))
}

@Test func zerosAreWrittenOverEveryByte() {
    var bytes: [UInt8] = Array("made up".utf8)
    overwriteWithZeros(&bytes)
    #expect(bytes == Array(repeating: 0, count: 7))
}

@MainActor @Test func theHolderLendsItsBytesOnceThenHoldsNothing() async {
    let holder = SecretHolder(Array("made up".utf8))
    #expect(!holder.isEmpty)
    let lent = await holder.spend { $0 }
    #expect(lent == Array("made up".utf8))
    #expect(holder.isEmpty)
    #expect(holder.bytes.isEmpty)
}
