// One answer's details, as the chat's side panel shows them: what it changed
// by the action ledger, how it came out when there is something to say of
// that, what it read and took, and its tokens. Every count comes from the
// record, never from the model's words.

import Foundation
import LinkRecords
import Words

/// The details of one run.
public struct ChatDetails: Sendable, Equatable {
    /// The run.
    public let run: RunId
    /// What it changed, when it changed anything.
    public let changes: ChatChangesPart?
    /// Whether "Undo" is offered: the ledger holds a change that can still
    /// be put back.
    public let canUndo: Bool
    /// How it came out, or nil when there is nothing to say.
    public let result: RunResult?
    /// What it read from and took. Nil when the service does not count it.
    public let use: ChatUsePart?
    /// Its tokens, once it called a model.
    public let tokens: RunTokens?
    /// Phoenix's port, or nil when this run's trace has no page to open.
    public let tracePort: Int?
}

/// What a run changed, as the panel names it.
public enum ChatChangesPart: Sendable, Equatable {
    /// The ledger is being read.
    case reading
    /// The first changes, how many more there are, and what an undo put
    /// back: "Undone", "1 of 3 undone", or nil when nothing.
    case shown(first: [ChatChangeLine], more: Int, undone: AppWords?)
    /// The ledger could not be read.
    case failed(ReadFailure)
}

/// One change of a run: what was done, and to what.
public struct ChatChangeLine: Sendable, Equatable {
    /// The words, as the chat's list of steps has them.
    public let line: StepLine
    /// The kind of work, for its icon.
    public let kind: StepKind
    /// The step that made it.
    public let step: ItemId
}

/// A model a run used.
public struct RunModel: Sendable, Equatable {
    /// Its name, as the settings show it.
    public let name: RecordText
    /// Whether it runs on this Mac.
    public let onThisMac: Bool
}

/// What the panel needs besides the run.
struct ChatDetailsInput {
    /// The chat's held items.
    let items: [Item]
    /// What the read of the action ledger gave. Nil when the service does
    /// not offer it, and the panel names no change.
    let ledger: ReadState<RunChangesReturns>?
    /// What it read from and took, or nil when the service does not count it.
    let use: ChatUsePart?
    /// Phoenix's port in the settings, or nil when the service sends no
    /// traces or cannot say where one is.
    let tracePort: Int?
}

/// How many changes the panel names before "and 6 more".
private let linesNamed = 3

/// A run's details.
func chatDetails(_ run: Run, input: ChatDetailsInput) -> ChatDetails {
    let steps = input.items.compactMap { item -> StepItem? in
        guard case .step(let step) = item, step.run == run.id else { return nil }
        return step
    }
    return ChatDetails(
        run: run.id,
        changes: run.changes > 0
            ? input.ledger.map { changesPart($0, steps: steps) } : nil,
        canUndo: runOffersUndo(run), result: runResult(run), use: input.use,
        tokens: runTokens(run.totals), tracePort: input.tracePort)
}

/// The ledger's changes, each in the words of the step that made it, when
/// that step is held here.
private func changesPart(_ ledger: ReadState<RunChangesReturns>, steps: [StepItem])
    -> ChatChangesPart
{
    switch ledger {
    case .notAsked, .loading: return .reading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer):
        let first = answer.changes.prefix(linesNamed).map { change in
            changeLine(change, step: steps.first { $0.id == change.step })
        }
        let undone = answer.changes.filter { $0.state == .undone }.count
        return .shown(
            first: first, more: answer.changes.count - first.count,
            undone: undone > 0 ? ChatWords.undone(undone, of: answer.changes.count) : nil)
    }
}

private func changeLine(_ change: ActionRow, step: StepItem?) -> ChatChangeLine {
    let kind = StepWords.kind(label: step?.label ?? "")
    guard let step else {
        let name = StepWords.done(label: "", tool: change.tool)
        return ChatChangeLine(
            line: StepLine(
                lead: name,
                target: change.ownChange?.line ?? change.command
                    ?? touched(change.target, by: change.tool)),
            kind: kind,
            step: change.step)
    }
    return ChatChangeLine(line: oneLine(step, ending: nil), kind: kind, step: change.step)
}
