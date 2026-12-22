// A run's details, as the chat's side panel shows them: how long it took and
// what it cost, what it changed by the action ledger, how it came out when
// there is something to say of that, what it read, where its time and its
// tokens went, and which model it used. Every count comes from the record,
// never from the model's words.

import Foundation
import LinkRecords
import Words

/// The details of one run.
public struct ChatDetails: Sendable, Equatable {
    /// The run.
    public let run: RunId
    /// Its duration, its cost and its cache hit rate, those that are known.
    public let figures: [RunFigure]
    /// What it changed, when it changed anything.
    public let changes: ChatChangesPart?
    /// Whether "Undo" is offered: the ledger holds a change that can still
    /// be put back.
    public let canUndo: Bool
    /// How it came out, or nil when there is nothing to say.
    public let result: RunResult?
    /// The files and pages it read, when it read any.
    public let sources: ChatSources?
    /// Where its time went.
    public let timeline: RunTimeline
    /// Its tokens, once it called a model.
    public let tokens: RunTokens?
    /// The models it used, in order of first use.
    public let models: [RunModel]
    /// What its steps sent off this Mac, or that nothing left it. Nil when
    /// the steps held here cannot say.
    public let sent: AppWords?
    /// Phoenix's port, or nil when this run's trace has no page to open.
    public let tracePort: Int?
}

/// One figure at the top of the panel.
public struct RunFigure: Sendable, Equatable {
    /// "39 s".
    public let value: AppWords
    /// "Duration".
    public let name: AppWords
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

/// What a run read.
public struct ChatSources: Sendable, Equatable {
    /// The first files and pages, each once.
    public let first: [ChatSource]
    /// How many more there are.
    public let more: Int
}

/// One file or page a run read.
public struct ChatSource: Sendable, Equatable {
    /// Its path or its address.
    public let name: MarkedText
    /// Whether it is a file or a page.
    public let kind: StepKind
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
    /// The models in the settings, or nil until they are read.
    let models: [Model]?
    /// Phoenix's port in the settings, or nil when the service sends no
    /// traces or cannot say where one is.
    let tracePort: Int?
}

/// How many changes, and how many sources, the panel names before "and 6
/// more".
private let linesNamed = 3

/// A run's details.
func chatDetails(_ run: Run, input: ChatDetailsInput) -> ChatDetails {
    let steps = input.items.compactMap { item -> StepItem? in
        guard case .step(let step) = item, step.run == run.id else { return nil }
        return step
    }
    // A notice in the reply's place, such as no model answering, was
    // written by Lamplighter, not by the model.
    let replies = input.items.compactMap { item -> Time? in
        guard case .reply(let reply) = item, reply.run == run.id, reply.replyKind != .notice
        else { return nil }
        return reply.at
    }
    let models = input.models.map { usedModels(run.totals?.models ?? [], listed: $0) } ?? []
    return ChatDetails(
        run: run.id, figures: figures(run, models: input.models),
        changes: run.changes > 0
            ? input.ledger.map { changesPart($0, steps: steps) } : nil,
        canUndo: runOffersUndo(run), result: runResult(run), sources: sources(steps),
        timeline: runTimeline(run, steps: steps, repliedAt: replies.last),
        tokens: runTokens(run.totals), models: models,
        sent: whatSteppedOff(
            steps, allHere: !models.isEmpty && models.allSatisfy(\.onThisMac),
            held: !steps.isEmpty || !replies.isEmpty),
        tracePort: input.tracePort)
}

/// The figures at the top. A run on the model on this Mac alone has no cost
/// to show.
private func figures(_ run: Run, models: [Model]?) -> [RunFigure] {
    var figures: [RunFigure] = []
    if let ended = run.endedAt {
        let seconds = ended.date.timeIntervalSince(run.startedAt.date)
        figures.append(
            RunFigure(value: ChatWords.shortTime(seconds: seconds), name: ChatWords.duration))
    }
    if let totals = run.totals, let models {
        let paid = totals.models.filter { name in
            !models.contains { $0.name == name && $0.onThisMac }
        }
        // A paid model with no price in the settings leaves the sum short.
        let priced = paid.allSatisfy { name in models.contains { $0.name == name && $0.priced } }
        if !paid.isEmpty {
            figures.append(
                RunFigure(
                    value: moneyWords(totals.cost ?? totals.costAtLeast),
                    name: totals.cost != nil || priced ? ChatWords.cost : ChatWords.costAtLeast))
        }
    }
    if let split = runTokens(run.totals)?.cache {
        figures.append(RunFigure(value: split.cachedPercent, name: ChatWords.cacheHitRate))
    }
    return figures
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
                lead: name, target: change.command ?? touched(change.target, by: change.tool)),
            kind: kind,
            step: change.step)
    }
    return ChatChangeLine(line: oneLine(step, ending: nil), kind: kind, step: change.step)
}

/// The files and pages the run read, each once, in the order it first read
/// them. A step that failed read nothing.
private func sources(_ steps: [StepItem]) -> ChatSources? {
    var found: [ChatSource] = []
    for step in steps where step.state == .done {
        guard ["read_file", "read_web_page"].contains(step.label), let name = step.target,
            !found.contains(where: { $0.name == name })
        else { continue }
        found.append(ChatSource(name: name, kind: StepWords.kind(label: step.label)))
    }
    guard !found.isEmpty else { return nil }
    let first = Array(found.prefix(linesNamed))
    return ChatSources(first: first, more: found.count - first.count)
}

/// The models by the names the settings show. One that is no longer in the
/// settings keeps the name the run saved, and is not said to be on this Mac.
private func usedModels(_ used: [String], listed: [Model]) -> [RunModel] {
    used.map { name in
        let model = listed.first { $0.name == name }
        return RunModel(
            name: RecordText(model?.label ?? name), onThisMac: model?.onThisMac ?? false)
    }
}

/// What the run's steps sent off this Mac, from the record. A call that
/// failed, or that may or may not have run, may still have sent, so only one
/// that never ran is left out. That nothing left is said only of a run whose
/// steps are held here and whose models all run on this Mac.
private func whatSteppedOff(_ steps: [StepItem], allHere: Bool, held: Bool) -> AppWords? {
    let neverRan: Set<StepState> = [.refused, .skipped, .asking]
    let outward = steps.filter { $0.outward && !neverRan.contains($0.state) }.count
    if outward > 0 { return ChatWords.outwardSteps(outward) }
    return allHere && held ? ChatWords.nothingLeft : nil
}
