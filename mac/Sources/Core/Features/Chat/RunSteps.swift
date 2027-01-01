// A run's steps grouped by the model call they belong to, since one model
// call may make many tool calls at once, and the line under a run at work.

import LinkRecords
import Words

/// The line under a run at work: the reply as the model writes it, then an
/// emoji line picked for the kind of work, how long the run has worked and
/// what it has cost.
public struct WorkingNow: Sendable, Equatable {
    /// The run.
    public let run: RunId
    /// Its session, whose live text the line shows.
    public let session: SessionId
    /// When its work began, which the time beside the line counts from.
    public let since: Time
    /// What it has cost so far, once a paid model has answered. No limit may
    /// stop the run, so its cost is in sight while it works.
    public let spent: Money?
    /// The kind of work, which chooses the words.
    public let theme: WorkingTheme
    /// Whether the session's live text is the reply of this run's newest
    /// call, so it is drawn above the line.
    public let showsText: Bool
    /// Whether the session's live thinking is that call's, so it is drawn
    /// above both.
    public let showsThinking: Bool
    /// The step it waits at, when it is held to keep all work on this Mac.
    /// Then nothing works, and no line says that something does.
    public let held: StepLine?
    /// The accounts it waits for the owner to sign in to again. Then
    /// nothing works either.
    public let signIns: [SignInAwaited]
}

extension Run {
    /// When its work began: when it had a model to call. The time a run
    /// waited for its model to download is no one's work.
    var workSince: Time { modelChosenAt ?? startedAt }
}

/// The step items of one model call, in the order they were saved.
struct ModelCall: Sendable, Equatable {
    let number: Int
    let calls: [StepItem]
}

/// The run's step items, grouped by their model call, oldest first.
func modelCalls(of steps: [StepItem]) -> [ModelCall] {
    var groups: [ModelCall] = []
    for step in steps {
        if let last = groups.last, last.number == step.step {
            groups[groups.count - 1] = ModelCall(number: last.number, calls: last.calls + [step])
        } else {
            groups.append(ModelCall(number: step.step, calls: [step]))
        }
    }
    return groups
}

/// The line under a run at work, or nil while it waits on a question, and while
/// a step is at work: that step's own line then says what goes on, and one
/// line at a time does.
///
/// The live text and thinking are this run's only while no step item of their
/// call, or of a later one, is saved, and no reply: those take their place.
func workingNow(
    _ run: Run, session: Session, steps: [StepItem], replied: Bool, writing: WritingCall?,
    thinking: WritingCall?
) -> WorkingNow? {
    guard run.state == .working else { return nil }
    let signIns = (session.signInWait?.accounts ?? []).map(SignInAwaited.init)
    let isHeld = session.held != nil || !signIns.isEmpty
    guard isHeld || !steps.contains(where: { $0.state == .running }) else { return nil }
    func isShown(_ call: WritingCall?) -> Bool {
        guard let call else { return false }
        return call.run == run.id && !replied && !steps.contains { $0.step >= call.step }
    }
    return WorkingNow(
        run: run.id, session: session.id, since: run.workSince,
        spent: run.totals.map(\.costAtLeast).flatMap { $0 > 0 ? $0 : nil },
        theme: workingTheme(steps, kind: session.sessionKind),
        showsText: isShown(writing), showsThinking: isShown(thinking),
        held: session.held.map(heldLine), signIns: signIns)
}

/// The kind of work: that of the newest step, when the app knows its label, or
/// else that of the session.
func workingTheme(_ steps: [StepItem], kind: SessionKind) -> WorkingTheme {
    if let label = steps.last?.label, let theme = WorkingTheme(label: label) {
        return theme
    }
    switch kind {
    case .coding: return .coding
    case .review: return .reviewing
    default: return .thinking
    }
}
