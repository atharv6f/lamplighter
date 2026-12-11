// Each row of the table of answers, and the rule that the runner decides
// from the reason, the kind and the effect, never from the message's words.

@testable import Core
import LinkRecords
import Testing

/// A refusal for a reason of the contract, with the kind the contract gives
/// it. A reason the contract does not have fails the test.
private func refused(
    _ reason: String, effect: FailureEffect = .none, words: String = "made-up words"
) throws -> ErrorData {
    let row = try #require(reasonRows.first { $0.name == reason }, "\(reason)")
    return ErrorData(
        kind: row.kind, effect: effect, reason: reason,
        message: MarkedText(text: words, source: .harness, unseen: [], cut: false))
}

/// A refusal for a reason the contract does not have, of the kind given.
private func refusedForAReasonNotKnown(_ kind: FailureKind, effect: FailureEffect = .none)
    -> ErrorData
{
    ErrorData(
        kind: kind, effect: effect, reason: "made_up_reason",
        message: MarkedText(text: "made-up words", source: .harness, unseen: [], cut: false))
}

@Test func eachReasonTheTableNamesShowsItsRow() throws {
    let rows: [(String, RefusalShows)] = [
        ("changed_since_shown", .changedSinceShown),
        ("challenge_gone", .startAgain),
        ("proof_needed", .message),
        ("proof_refused", .message),
        ("work_going_on", .workGoingOn),
        ("safe_mode", .message),
        ("read_only_reader", .message),
        ("not_ready", .messageAndTryAgain),
        ("no_such", .readAgainAndMessage),
        ("not_offered", .didNotWork),
        ("bad_request", .didNotWork),
        ("same_request_differs", .didNotWork),
    ]
    for (reason, shows) in rows {
        #expect(refusal(try refused(reason)).shows == shows, "\(reason)")
    }
}

@Test func aReasonNotKnownOffersTryAgainOnlyForAKindWorthIt() {
    for kind in [FailureKind.transient, .throttled, .timeout, .unavailable, .cancelled] {
        #expect(
            refusal(refusedForAReasonNotKnown(kind)).shows == .messageAndTryAgain,
            "\(kind.rawValue)")
    }
    for kind in [FailureKind.denied, .invalidInput, .tooLarge, .conflict, .needsUser] {
        #expect(refusal(refusedForAReasonNotKnown(kind)).shows == .message, "\(kind.rawValue)")
    }
}

@Test func whetherAnythingChangedOutranksTheReason() throws {
    #expect(
        refusal(try refused("not_ready", effect: .unknown)).shows == .notKnownWhetherDone)
    #expect(refusal(try refused("no_such", effect: .done)).shows == .doneThenFailed)
    #expect(
        refusal(refusedForAReasonNotKnown(.transient, effect: .unknown)).shows
            == .notKnownWhetherDone)
    #expect(
        refusal(refusedForAReasonNotKnown(.transient, effect: FailureEffect(rawValue: "made_up")))
            .shows == .notKnownWhetherDone)
}

@Test func anAnswerThatCannotBeReadMayHaveHappened() {
    #expect(
        unreadableAnswer() == ActRefusal(refusal: nil, shows: .notKnownWhetherDone, isFault: false))
}

@Test func aFatalRefusalAddsTheFaultLineAndShowsAsItsEffectSays() {
    let none = refusal(refusedForAReasonNotKnown(.fatal))
    #expect(none.isFault)
    #expect(none.shows == .message)
    let done = refusal(refusedForAReasonNotKnown(.fatal, effect: .done))
    #expect(done.isFault)
    #expect(done.shows == .doneThenFailed)
    #expect(!refusal(refusedForAReasonNotKnown(.transient)).isFault)
}

@Test func aKindNotKnownWithNoEffectShowsTheMessageAlone() {
    #expect(refusal(refusedForAReasonNotKnown(FailureKind(rawValue: "made_up"))).shows == .message)
}

@Test func theSameRefusalWithOtherWordsShowsTheSame() throws {
    for reason in ["not_ready", "changed_since_shown", "no_such", "cap_reached"] {
        let first = refusal(try refused(reason, words: "Lamplighter is starting."))
        let second = refusal(try refused(reason, words: "Try again in a moment, please."))
        #expect(first.shows == second.shows, "\(reason)")
        #expect(first.isFault == second.isFault, "\(reason)")
    }
}
