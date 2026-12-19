// A run's steps as the chat lists them: grouped by the model call they
// belong to, since one model call may make many tool calls at once ("Read 12
// files"), with the one at work said in the present.

import LinkRecords
import Words

/// One line of a list of steps: its words, perhaps the thing it touched,
/// and perhaps what came of it.
public struct StepLine: Sendable, Equatable {
    /// "Searched", "Read 12 files", or a tool's name.
    public let lead: StepName
    /// What it touched, as the service saved it.
    public let target: MarkedText?
    /// ": 12 files", after the target.
    public let tail: AppWords?
}

/// The steps of a run at work: those done, one line for each model call,
/// the call at work now, and the line that says the run is at work.
public struct StepsAtWork: Sendable, Equatable {
    /// The model calls done, oldest first.
    public let done: [StepLine]
    /// The call at work, if one is.
    public let now: StepLine?
    /// The line under them while the run works. Nil while it waits on a
    /// question, which the ask card shows.
    public var working: WorkingNow? = nil
}

/// The line under a run at work: the reply as the model writes it, then an
/// emoji line picked for the kind of work, and how long the run has worked.
public struct WorkingNow: Sendable, Equatable {
    /// The run.
    public let run: RunId
    /// Its session, whose live text the line shows.
    public let session: SessionId
    /// When the run started, which the time beside the line counts from.
    public let since: Time
    /// The kind of work, which chooses the words.
    public let theme: WorkingTheme
    /// Whether the session's live text is the reply of this run's newest
    /// call, so it is drawn above the line.
    public let showsText: Bool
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

/// The line under a run at work, or nil while it waits on a question.
///
/// The live text is this run's only while no step item of its call, or of a
/// later one, is saved, and no reply: those take its place.
func workingNow(
    _ run: Run, session: Session, steps: [StepItem], replied: Bool, writing: WritingCall?
) -> WorkingNow? {
    guard run.state == .working else { return nil }
    let showsText =
        writing.map { call in
            call.run == run.id && !replied && !steps.contains { $0.step >= call.step }
        } ?? false
    return WorkingNow(
        run: run.id, session: session.id, since: run.startedAt,
        theme: workingTheme(steps, kind: session.sessionKind), showsText: showsText)
}

/// The kind of work: that of the step at work or the newest step, when the
/// app knows its label, or else that of the session.
func workingTheme(_ steps: [StepItem], kind: SessionKind) -> WorkingTheme {
    let newest = steps.last { $0.state == .running } ?? steps.last
    if let label = newest?.label, let theme = WorkingTheme(label: label) {
        return theme
    }
    switch kind {
    case .coding: return .coding
    case .review: return .reviewing
    default: return .thinking
    }
}

/// The steps of a run at work, as the chat shows them while it works.
func stepsAtWork(_ steps: [StepItem]) -> StepsAtWork {
    let atWork = steps.last { $0.state == .running }
    let done = modelCalls(of: steps.filter { $0.state != .running && $0.state != .asking })
    return StepsAtWork(done: done.map(doneLine), now: atWork.map(atWorkLine))
}

/// A model call that is done: "Searched work/invoices/2026: 12 files" for
/// one call with a target, "Read 12 files" for several of one label, and
/// "Made 3 tool calls" for several of different labels.
private func doneLine(_ call: ModelCall) -> StepLine {
    let first = call.calls[0]
    guard Set(call.calls.map(\.label)).count == 1 else {
        return StepLine(lead: .words(StepWords.toolCalls(call.calls.count)), target: nil, tail: nil)
    }
    guard call.calls.count == 1, let verb = StepWords.verb(label: first.label),
        let target = first.target
    else {
        return StepLine(
            lead: StepWords.done(label: first.label, tool: first.tool, calls: call.calls.count),
            target: nil, tail: nil)
    }
    let size = first.size.flatMap { StepWords.size(label: first.label, size: $0) }
    return StepLine(lead: .words(verb), target: target, tail: size.map { ": " + $0 })
}

/// The call at work: "Editing inv-2026-04.txt".
private func atWorkLine(_ step: StepItem) -> StepLine {
    StepLine(
        lead: StepWords.atWork(label: step.label, tool: step.tool), target: step.target, tail: nil)
}
