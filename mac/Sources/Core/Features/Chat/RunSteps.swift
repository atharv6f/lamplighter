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
/// and the call at work now.
public struct StepsAtWork: Sendable, Equatable {
    /// The model calls done, oldest first.
    public let done: [StepLine]
    /// The call at work, if one is.
    public let now: StepLine?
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
