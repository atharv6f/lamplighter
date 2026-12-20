// A run's details, as the chat's side panel shows them: how its check judged
// it and on what, what it changed by the action ledger, each of its steps,
// and the facts of the run. Every count comes from the record, never from
// the model's words.

import Foundation
import LinkRecords
import Words

/// The details of one run.
public struct ChatDetails: Sendable, Equatable {
    /// The run.
    public let run: RunId
    /// The verdict's dot.
    public let look: VerdictLook
    /// The verdict's words.
    public let verdict: AppWords
    /// What the check saw first, in its own words.
    public let evidence: MarkedText?
    /// What the verdict is worth, by the check that gave it.
    public let worth: [AppWords]
    /// What it changed, when it changed anything.
    public let changes: ChatChangesPart?
    /// Whether "Undo" is offered: the ledger holds a change that can still
    /// be put back.
    public let canUndo: Bool
    /// Its steps.
    public let steps: ChatStepsPart
    /// The run's facts, in the panel's order.
    public let facts: [ChatFact]
}

/// What a run changed, as the panel names it.
public enum ChatChangesPart: Sendable, Equatable {
    /// The ledger is being read.
    case reading
    /// The first changes' targets, how many more there are, and what an
    /// undo put back: "Undone", "1 of 3 undone", or nil when nothing.
    case shown(first: [MarkedText], more: Int, undone: AppWords?)
    /// The ledger could not be read.
    case failed(ReadFailure)
}

/// A run's steps, as the panel lists them.
public enum ChatStepsPart: Sendable, Equatable {
    /// One row for each model call, oldest first.
    case listed([ChatStepRow])
    /// The run's items are older than the chat has read: only its counts.
    case counted(AppWords)
}

/// One model call of a run.
public struct ChatStepRow: Sendable, Equatable {
    /// Its model call's number in the run, from 1, as the step panel's
    /// title counts it.
    public let number: Int
    /// What it did.
    public let what: StepName
    /// What came of it, in the size column: "12 found".
    public let size: AppWords?
    /// The step its row opens: the first call it made. Nil for the reply,
    /// which has no saved call to open.
    public let opens: ItemId?
}

/// One fact of a run: its name and its value.
public struct ChatFact: Sendable, Equatable {
    /// Its name: "Model".
    public let name: AppWords
    /// Its value, in parts drawn one after the other with a comma between.
    public let value: [ChatFactValue]
}

/// A part of a fact's value.
public enum ChatFactValue: Sendable, Equatable {
    /// The app's words.
    case words(AppWords)
    /// A record's text: a model's name, a version.
    case record(RecordText)
}

/// What the panel needs besides the run.
struct ChatDetailsInput {
    /// The chat's held items.
    let items: [Item]
    /// What the read of the action ledger gave. Nil when the service does
    /// not offer it, and the panel names no change.
    let ledger: ReadState<RunChangesReturns>?
    /// The models the base read holds, to tell the one on this Mac.
    let models: [Model]
}

/// The panel's first changes, before "and 6 more".
let chatChangesNamed = 3

/// A run's details.
func chatDetails(_ run: Run, kind: SessionKind, input: ChatDetailsInput) -> ChatDetails {
    let (look, verdict) = verdictWords(run, kind: kind)
    let steps = input.items.compactMap { item -> StepItem? in
        guard case .step(let step) = item, step.run == run.id else { return nil }
        return step
    }
    return ChatDetails(
        run: run.id, look: look, verdict: verdict, evidence: run.verdict?.evidence.first?.text,
        worth: run.state == .ended ? verdictWorth(run.verdict) : [],
        changes: run.changes > 0 ? input.ledger.map(changesPart) : nil,
        canUndo: runOffersUndo(run),
        steps: stepsPart(run, steps: steps, items: input.items),
        facts: runFacts(run, steps: steps, models: input.models))
}

/// What a verdict is worth: whether its check tests the work itself, and
/// whether the check was itself tested.
private func verdictWorth(_ verdict: Verdict?) -> [AppWords] {
    guard let verdict, verdict.outcome != .unknown else { return [ChatWords.notJudged] }
    guard verdict.outcome == .pass else { return [] }
    var worth: [AppWords] = []
    if verdict.strength == .verifies {
        worth.append(ChatWords.verifies)
    } else {
        worth.append(verdict.check == "claims" ? ChatWords.claimsOnly : ChatWords.necessaryOnly)
    }
    if verdict.measured == .missed { worth.append(ChatWords.missedPlanted) }
    if verdict.measured == .none { worth.append(ChatWords.notTested) }
    return worth
}

private func changesPart(_ ledger: ReadState<RunChangesReturns>) -> ChatChangesPart {
    switch ledger {
    case .notAsked, .loading: return .reading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer):
        let first = answer.changes.prefix(chatChangesNamed).map(\.target)
        let undone = answer.changes.filter { $0.state == .undone }.count
        return .shown(
            first: Array(first), more: answer.changes.count - first.count,
            undone: undone > 0 ? ChatWords.undone(undone, of: answer.changes.count) : nil)
    }
}

/// One row per model call, and the reply last. A run whose items the chat
/// has not read is counted instead, from its totals.
private func stepsPart(_ run: Run, steps: [StepItem], items: [Item]) -> ChatStepsPart {
    // A notice in the reply's place, such as no model answering, was
    // written by Lamplighter, not by a model call.
    let replied = items.contains { item in
        guard case .reply(let reply) = item else { return false }
        return reply.run == run.id && reply.replyKind != .notice
    }
    guard !steps.isEmpty || replied else {
        let totals = run.totals
        return .counted(
            ChatWords.stepsCounted(steps: totals?.steps ?? 0, calls: totals?.toolCalls ?? 0))
    }
    var rows = modelCalls(of: steps).map { call in
        let first = call.calls[0]
        let one = call.calls.count == 1
        return ChatStepRow(
            number: call.number, what: stepName(call.calls),
            size: one ? StepWords.found(label: first.label, size: first.size) : nil,
            opens: first.id)
    }
    if replied {
        // The reply is the run's last model call.
        let last = rows.last?.number ?? 0
        rows.append(
            ChatStepRow(
                number: max(run.totals?.steps ?? 0, last + 1),
                what: .words(ChatWords.wroteTheReply), size: nil, opens: nil))
    }
    return .listed(rows)
}

/// What one model call's tool calls did, by their record: a call that the
/// mode refused, or that failed, is never named as done.
private func stepName(_ calls: [StepItem]) -> StepName {
    let first = calls[0]
    let labels = Set(calls.map(\.label))
    let refused = calls.filter { $0.state == .refused }.count
    let failed = calls.filter { $0.state == .failed }.count
    if refused == calls.count {
        return .words(StepWords.refused(refused, labels: labels))
    }
    if failed > 0 {
        return .words(StepWords.failed(failed, of: calls.count, labels: labels))
    }
    return StepWords.done(label: first.label, tool: first.tool, calls: calls.count)
}

/// The run's facts: model, mode, how long, cost, what left this Mac, and
/// the version of the code that ran.
private func runFacts(_ run: Run, steps: [StepItem], models: [Model]) -> [ChatFact] {
    var facts: [ChatFact] = []
    let used = run.totals?.models ?? []
    let onThisMac = Set(models.filter(\.onThisMac).map(\.name))
    if !used.isEmpty {
        facts.append(
            ChatFact(
                name: ChatWords.model,
                value: used.map {
                    onThisMac.contains($0) ? .words(ChatWords.onThisMac) : .record(RecordText($0))
                }))
    }
    facts.append(ChatFact(name: ChatWords.mode, value: [modeValue(run.mode)]))
    if let ended = run.endedAt, let totals = run.totals {
        let seconds = ended.date.timeIntervalSince(run.startedAt.date)
        facts.append(
            ChatFact(
                name: ChatWords.took,
                value: [.words(ChatWords.took(seconds: seconds, steps: totals.steps))]))
    }
    if let totals = run.totals {
        facts.append(ChatFact(name: ChatWords.cost, value: [.words(costWords(totals))]))
    }
    let paid = used.contains { !onThisMac.contains($0) }
    facts.append(
        ChatFact(name: ChatWords.leftThisMac, value: leftThisMac(paid: paid, steps: steps)))
    let version = String(run.codeRevision.prefix(12))
    facts.append(
        ChatFact(name: ChatWords.version, value: [.record(RecordText(version, look: .mono))]))
    return facts
}

private func modeValue(_ mode: PermissionMode) -> ChatFactValue {
    switch SharedWords.permissionMode.shown(mode) {
    case .words(let words): .words(words)
    case .notKnown(let text): .record(text)
    }
}

/// A cost with no price is never $0.00: on the model on this Mac alone it
/// is nothing, and beside a priced model it is at least the priced calls.
private func costWords(_ totals: RunTotals) -> AppWords {
    if let cost = totals.cost { return moneyWords(cost) }
    return totals.costAtLeast > 0 ? ChatWords.atLeast(totals.costAtLeast) : ChatWords.noPriceHere
}

/// What left this Mac, from the record: calls to a paid model, and steps
/// that send something off it. A call that failed, or that may or may not
/// have run, may still have sent, so only one that never ran is left out.
private func leftThisMac(paid: Bool, steps: [StepItem]) -> [ChatFactValue] {
    let neverRan: Set<StepState> = [.refused, .skipped, .asking]
    let outward = steps.filter { $0.outward && !neverRan.contains($0.state) }.count
    var left: [ChatFactValue] = []
    if paid { left.append(.words(ChatWords.paidModelCalls)) }
    if outward > 0 { left.append(.words(ChatWords.outwardSteps(outward))) }
    return left.isEmpty ? [.words(ChatWords.nothing)] : left
}
