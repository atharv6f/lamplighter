// What Lamplighter changed since a message the owner is changing, and their
// choice to have it undone with the message: the files and the other things
// an undo puts back, and the facts it saved. They are undone before the new
// message goes, so its run starts from what was there. When not all of them
// can be, the message is not sent.

import LinkRecords
import Observation
import Words

/// The changes made since a message, as its box lists them.
public struct ChangesToUndo: Sendable, Equatable {
    /// What they come to: "3 files, 1 event added, 1 fact".
    public let words: AppWords
    /// Each of them.
    public let rows: [ChangedThing]
    /// The plan of the undo and the facts, so a list that differs from the
    /// one shown is known.
    let plan: ChatUndoPlan?
    let facts: [MemoryId]
}

/// One thing that was changed.
public enum ChangedThing: Sendable, Equatable {
    /// A file, by its path in the work folder.
    case file(RecordText)
    /// What an act touched, or a fact.
    case target(MarkedText)
    /// An act by the app's own words, and what it was asked for: "Added 1
    /// event", "Team lunch".
    case act(AppWords, of: MarkedText?)
}

/// A change that stays when the others are undone.
public struct ChangeThatStays: Sendable, Equatable {
    /// Why: "Can't be undone:".
    public let why: AppWords
    /// What stays.
    public let thing: ChangedThing
}

/// The changes since a message, while its box is open.
@MainActor @Observable public final class ChangesSince {
    /// The undo of the message's run and of every run after it.
    public private(set) var undo: ChatUndo
    /// The read of the facts. Nil when none was saved since.
    public let facts: MemoryListParams?
    /// Whether the owner wants the changes undone with the message.
    public var isTicked = true
    /// Why the message was not sent, when the changes held it back.
    public private(set) var problem: AppWords?

    private let session: SessionId
    private let run: RunId
    private let since: Time
    /// The steps done since, oldest first, which name the acts of the plan.
    private let steps: [StepItem]
    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let acts: ActRunner

    /// The changes since a message of the chat, from the items that came
    /// after it. Nil when its runs changed nothing, or the service undoes
    /// nothing.
    init?(_ message: MessageItem, in session: SessionId, loader: ReadLoader, acts: ActRunner) {
        let store = loader.store
        guard let run = message.run, store.facts?.offers(Calls.undoPlan.row.capability) == true
        else { return nil }
        let steps = (store.timelines[session]?.items ?? [])
            .drop(while: { $0.idText != message.id.rawValue })
            .compactMap { item -> StepItem? in
                if case .step(let step) = item, step.state == .done { step } else { nil }
            }
        guard steps.contains(where: { $0.actionClass != .read }) else { return nil }
        self.session = session
        self.run = run
        self.loader = loader
        self.acts = acts
        since = message.at
        self.steps = steps
        let saved = steps.contains { $0.label == rememberedFact }
        let offersMemory = store.facts?.offers(Calls.memoryList.row.capability) == true
        facts = saved && offersMemory ? MemoryListParams() : nil
        undo = ChatUndo(session: session, run: run, andLater: true, loader: loader, acts: acts)
    }

    /// What will be undone. Nil while it is read, and when nothing is left to
    /// undo.
    public var changes: ChangesToUndo? {
        let lines = undoLines.filter { $0.heading == .willUndo }
        // One file may be changed twice, and one command changes many.
        let files = inOrder(lines.filter { !$0.makesUp }.flatMap(\.paths).map(\.path))
        let others = lines.filter(\.makesUp)
        let saved = savedFacts
        var words: [AppWords] = []
        if !files.isEmpty { words.append(ChatWords.files(files.count)) }
        if !others.isEmpty {
            words += StepWords.changed(others.count, kinds: kinds(of: others)).map(\.words)
        }
        if !saved.isEmpty { words.append(ChatWords.facts(saved.count)) }
        guard !words.isEmpty else { return nil }
        return ChangesToUndo(
            words: .joined(words, separator: ", "),
            rows: files.map { .file(RecordText($0)) } + others.map(act)
                + saved.map { .target($0.text) },
            plan: undoPlan, facts: saved.map(\.id))
    }

    /// What was changed since and stays as it is.
    public var staying: [ChangeThatStays] {
        undoLines.compactMap(stays).reduce(into: []) { found, one in
            if !found.contains(one) { found.append(one) }
        }
    }

    /// Whether nothing can be undone now because an answer is being written.
    public var waitsForTheAnswer: Bool {
        guard case .failed(.refused(let refusal)) = undo.page else { return false }
        return refusal.reason == "run_open"
    }

    /// The box asks again once a run of the chat ended, and once an undo
    /// put back only some of the changes.
    public func readAgain() async {
        await undo.readPlanAgain()
        if let facts { await loader.tryAgain(Calls.memoryList, facts) }
    }

    /// The new message is about to go: undoes the changes shown first, when
    /// the owner wants that. False when the message must wait, with why.
    func undone() async -> Bool {
        problem = nil
        guard isTicked else { return true }
        let shown = changes
        await readAgain()
        guard let now = changes else {
            // Nothing is left to undo, unless the plan could not be read.
            if shown != nil, case .failed = undo.page { problem = ChatWords.changesNotUndone }
            return problem == nil
        }
        guard now == shown else {
            problem = ChatWords.checkTheChanges
            return false
        }
        problem = await undo(now)
        if problem != nil { await readAgain() }
        return problem == nil
    }

    /// Undoes the changes, and says what went wrong, or nil.
    private func undo(_ changes: ChangesToUndo) async -> AppWords? {
        if let plan = changes.plan, plan.yes != nil {
            await undo.agree(to: plan)
            let result = undo.apply?.state == .done ? undo.apply?.result : nil
            // An undo is carried out once, so what is left has one of its own.
            undo = ChatUndo(session: session, run: run, andLater: true, loader: loader, acts: acts)
            guard let result else { return ChatWords.changesNotUndone }
            // What the plan said would stay is left too, and is no surprise.
            if result.left.contains(where: { $0.heading == .willUndo }) {
                return ChatWords.someUndone(
                    result.undone.count, of: plan.groups[0].lines.count)
            }
        }
        for fact in changes.facts {
            let forget = acts.control(for: Calls.memoryForget)
            await forget.press(MemoryForgetParams(memory: fact))
            guard case .done = forget.state else { return ChatWords.changesNotUndone }
        }
        return nil
    }

    private var undoPlan: ChatUndoPlan? {
        guard case .plan(let plan) = undo.page else { return nil }
        return plan
    }

    private var undoLines: [UndoLine] {
        guard case .loaded(let answer) = loader.state(Calls.undoPlan, undo.plan) else { return [] }
        return answer.plan.lines
    }

    /// The facts this chat saved since, in use or held.
    private var savedFacts: [Fact] {
        guard let facts, case .loaded(let list) = loader.list(Calls.memoryList, facts) else {
            return []
        }
        return list.pages.flatMap(\.facts).filter { $0.session == session && $0.createdAt >= since }
    }

    private func kinds(of lines: [UndoLine]) -> [StepCount] {
        inOrder(lines.map(label)).map { kind in
            StepCount(label: kind, count: lines.filter { label(of: $0) == kind }.count)
        }
    }

    private func label(of line: UndoLine) -> String {
        steps.first { $0.tool == line.tool }?.label ?? line.tool
    }

    /// The act of a line, named by the step that did it. A line does not say
    /// its step, so the steps of a tool are matched to its lines in order,
    /// and only when there are as many.
    private func act(_ line: UndoLine) -> ChangedThing {
        guard let words = StepWords.doneWords(label: label(of: line), calls: 1) else {
            return .target(line.target)
        }
        let ofTool = steps.filter { $0.tool == line.tool }
        let effects = undoLines.filter { $0.tool == line.tool }.map(\.effect.rawValue).sorted()
        guard ofTool.count == effects.count,
            let place = effects.firstIndex(of: line.effect.rawValue)
        else { return .act(words, of: nil) }
        return .act(words, of: ofTool[place].askedFor)
    }

    private func stays(_ line: UndoLine) -> ChangeThatStays? {
        switch line.heading {
        case .willUndo: return nil
        case .changedSince:
            return ChangeThatStays(why: ChatWords.staysAsItIs, thing: .target(line.target))
        default:
            let label = label(of: line)
            // A fact is forgotten rather than undone.
            guard label != rememberedFact else { return nil }
            // A file or a command is known by its name, and any other act by
            // what it did.
            let isNamed = line.command != nil || StepWords.kind(label: label) == .edit
            return ChangeThatStays(
                why: ChatWords.cannotUndo,
                thing: isNamed ? .target(line.command ?? line.target) : act(line))
        }
    }
}

/// The label of a step that saved a fact.
private let rememberedFact = "remembered_fact"

/// Each value once, where it first came.
private func inOrder<Value: Hashable>(_ values: [Value]) -> [Value] {
    var seen: Set<Value> = []
    return values.filter { seen.insert($0).inserted }
}
