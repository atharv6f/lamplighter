// The table of answers: what the screen shows for a refusal. The runner
// decides from `reason` first, and from `kind` and `effect` when it does not
// know the reason. It never reads the message's words.

import LinkRecords

/// The kinds of failure whose refusal offers "Try again" when the reason is
/// one the table does not name: a later try may well work.
private let kindsWorthTryingAgain: Set<FailureKind> = [
    .transient, .throttled, .timeout, .unavailable, .cancelled,
]

/// What the screen does with the refusal.
func refusal(_ refused: ErrorData) -> ActRefusal {
    ActRefusal(refusal: refused, shows: shows(refused), isFault: refused.kind == .fatal)
}

/// What the screen does with an answer that could not be read: the act may
/// or may not have happened.
func unreadableAnswer() -> ActRefusal {
    ActRefusal(refusal: nil, shows: .notKnownWhetherDone, isFault: false)
}

private func shows(_ refused: ErrorData) -> RefusalShows {
    // Whether anything changed outranks every reason: the screen reads again
    // before it says anything. An effect this app does not know may have
    // changed something too.
    if refused.effect == .done { return .doneThenFailed }
    if refused.effect != FailureEffect.none { return .notKnownWhetherDone }
    switch refused.reason {
    case "changed_since_shown": return .changedSinceShown
    case "challenge_gone": return .startAgain
    case "proof_needed", "proof_refused", "safe_mode", "read_only_reader": return .message
    case "work_going_on": return .workGoingOn
    case "not_ready": return .messageAndTryAgain
    case "no_such": return .readAgainAndMessage
    case "not_offered", "bad_request", "same_request_differs": return .didNotWork
    default: return kindsWorthTryingAgain.contains(refused.kind) ? .messageAndTryAgain : .message
    }
}
