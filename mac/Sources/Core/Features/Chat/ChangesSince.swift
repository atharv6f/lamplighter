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
    public let rows: [ChangeToUndo]
    /// The plan of the undo and the facts, so a list that differs from the
    /// one shown is known.
    let plan: ChatUndoPlan?
    let facts: [MemoryId]
}

/// A change that will be undone, with what the owner agrees to by it.
public struct ChangeToUndo: Sendable, Equatable {
    /// What was changed.
    public let thing: ChangedThing
    /// The one call that undoes it, when that takes a new action. It holds
    /// values an account gave.
    public let call: MarkedText?
    /// The owner's own note on that call.
    public let callNote: MarkedText?
    /// What the undo panel says of it too: that a new action undoes it, or
    /// that it may not go back exactly.
    public let notes: [AppWords]

    /// Whether undoing it is more than putting a file back or forgetting a
    /// fact, so the owner is shown it without asking.
    public var needsALook: Bool { call != nil || !notes.isEmpty }

    init(
        _ thing: ChangedThing, call: MarkedText? = nil, callNote: MarkedText? = nil,
        notes: [AppWords] = []
    ) {
        self.thing = thing
        self.call = call
        self.callNote = callNote
        self.notes = notes
    }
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

/// The changes since a message, while its box is open. An answer may still be
/// working then, so they follow the chat.
@MainActor @Observable public final class ChangesSince {
    /// The undo of the message's run and of every run after it.
    public private(set) var undo: ChatUndo
    /// The steps since the message that changed something or may have, oldest
    /// first, which name the acts of the plan.
    public private(set) var steps: [StepItem] = []
    /// Whether the owner wants the changes undone with the message.
    public var isTicked = true
    /// Why the message was not sent, when the changes held it back.
    public private(set) var problem: AppWords?

    private let session: SessionId
    private let run: RunId
    private let message: ItemId
    private let since: Time
    private let offersMemory: Bool
    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let acts: ActRunner

    /// The changes since a message of the chat. Nil when the service undoes
    /// nothing.
    init?(_ message: MessageItem, in session: SessionId, loader: ReadLoader, acts: ActRunner) {
        let store = loader.store
        guard let run = message.run, store.facts?.offers(Calls.undoPlan.row.capability) == true
        else { return nil }
        self.session = session
        self.run = run
        self.loader = loader
        self.acts = acts
        self.message = message.id
        since = message.at
        offersMemory = store.facts?.offers(Calls.memoryList.row.capability) == true
        undo = ChatUndo(session: session, run: run, andLater: true, loader: loader, acts: acts)
        steps = stepsHeld
    }

    /// The steps since the message, as the chat holds them now.
    public var stepsHeld: [StepItem] {
        (loader.store.timelines[session]?.items ?? [])
            .drop(while: { $0.idText != message.rawValue })
            .compactMap { item -> StepItem? in
                guard case .step(let step) = item, step.actionClass != .read,
                    !changedNothing.contains(step.state)
                else { return nil }
                return step
            }
    }

    /// The chat went on while the box is open, so there may be more to undo.
    public func follow() {
        steps = stepsHeld
    }

    /// The read of the facts. Nil when none was saved since.
    public var facts: MemoryListParams? {
        let savedOne = steps.contains { rememberedFacts.contains($0.label) }
        return offersMemory && savedOne ? MemoryListParams() : nil
    }

    /// What will be undone. Nil while it is read, and when nothing is left to
    /// undo.
    public var changes: ChangesToUndo? {
        let lines = undoLines.filter { $0.heading == .willUndo }
        // One file may be changed twice, and one command changes many.
        let files = inOrder(lines.filter { !$0.makesUp }.flatMap(\.paths).map(\.path))
        // A change to one of Lamplighter's own pages is put back as it was, and
        // is in no file.
        let others = lines.filter { $0.makesUp || $0.ownChange != nil }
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
            rows: files.map { fileRow($0, in: lines) } + others.map(actRow)
                + saved.map { ChangeToUndo(.target($0.text)) },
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

    /// Whether what was changed could not be read, so the owner does not see
    /// all of it.
    public var couldNotBeRead: Bool {
        if waitsForTheAnswer { return false }
        if case .failed = undo.page { return true }
        if case .failed = wholeFacts { return true }
        return false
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
        follow()
        guard !steps.isEmpty else { return true }
        await readForTheUndo()
        problem = whyNotRead
        guard problem == nil, let now = changes else { return problem == nil }
        guard now == shown else {
            problem = ChatWords.checkTheChanges
            return false
        }
        problem = await undo(now)
        if problem != nil { await readAgain() }
        return problem == nil
    }

    /// Reads the plan again, and the facts when they are not all held. The
    /// service tells of every fact saved, so a list held whole is up to date.
    private func readForTheUndo() async {
        await undo.readPlanAgain()
        guard let facts, !areFactsRead else { return }
        await loader.tryAgain(Calls.memoryList, facts)
        await loader.readToTheEnd(Calls.memoryList, facts)
    }

    /// Why the message waits for a read, or nil when all of it is held. A
    /// change that was not read would be left as it is without a word.
    private var whyNotRead: AppWords? {
        if waitsForTheAnswer || couldNotBeRead { return ChatWords.changesNotUndone }
        return undoPlan != nil && areFactsRead ? nil : ChatWords.checkTheChanges
    }

    /// Undoes the changes, and says what went wrong, or nil.
    private func undo(_ changes: ChangesToUndo) async -> AppWords? {
        let planned = (changes.plan?.groups[0].lines.count ?? 0) + changes.facts.count
        var undone = 0
        if let plan = changes.plan, plan.yes != nil {
            await undo.agree(to: plan)
            let result = undo.apply?.state == .done ? undo.apply?.result : nil
            // An undo is carried out once, so what is left has one of its own.
            undo = ChatUndo(session: session, run: run, andLater: true, loader: loader, acts: acts)
            guard let result else { return ChatWords.changesNotUndone }
            // What the plan said would stay is left too, and is no surprise.
            undone = result.undone.count
            if result.left.contains(where: { $0.heading == .willUndo }) {
                return ChatWords.notAllUndone(undone, of: planned)
            }
        }
        for fact in changes.facts {
            let forget = acts.control(for: Calls.memoryForget)
            await forget.press(MemoryForgetParams(memory: fact))
            guard case .done = forget.state else {
                return ChatWords.notAllUndone(undone, of: planned)
            }
            undone += 1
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

    /// The facts the service holds, once every page of them is read.
    private var wholeFacts: ReadState<[MemoryListReturns]> {
        guard let facts else { return .loaded([]) }
        return loader.list(Calls.memoryList, facts).whole()
    }

    private var areFactsRead: Bool {
        if case .loaded = wholeFacts { true } else { false }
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

    /// A file, with what is said of any line that puts it back.
    private func fileRow(_ path: String, in lines: [UndoLine]) -> ChangeToUndo {
        let ofFile = lines.filter { !$0.makesUp && $0.paths.contains { $0.path == path } }
        return ChangeToUndo(.file(RecordText(path)), notes: inOrder(ofFile.flatMap(undoNotes)))
    }

    /// An act that a new action undoes, with the call the owner's yes allows.
    private func actRow(_ line: UndoLine) -> ChangeToUndo {
        ChangeToUndo(
            act(line), call: line.makesUpBy, callNote: line.makesUpNote, notes: undoNotes(line))
    }

    /// The act of a line, named by the step that did it. A line does not say
    /// its step, so the steps of a tool are matched to its lines in order,
    /// and only when there are as many.
    private func act(_ line: UndoLine) -> ChangedThing {
        if let change = line.ownChange { return .target(change.line) }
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
            return ChangeThatStays(why: ChatWords.staysAsItIs, thing: .target(line.named))
        default:
            let label = label(of: line)
            // A fact is forgotten rather than undone, where facts are read.
            guard !rememberedFacts.contains(label) || facts == nil else { return nil }
            // A file or a command is known by its name, and any other act by
            // what it did.
            let isNamed = line.command != nil || StepWords.kind(label: label) == .edit
            return ChangeThatStays(
                why: ChatWords.cannotUndo,
                thing: isNamed ? .target(line.named) : act(line))
        }
    }
}

/// The states of a step that did not run, or is undone. Any other may have
/// changed something, and the plan says what: a command that failed may have
/// written files first, and one still running may be writing them.
private let changedNothing: Set<StepState> = [.asking, .refused, .skipped, .undone]

/// The labels of a step that saved a fact, in use or held for a yes.
private let rememberedFacts: Set = ["remembered_fact", "held_fact"]

/// Each value once, where it first came.
private func inOrder<Value: Hashable>(_ values: [Value]) -> [Value] {
    var seen: Set<Value> = []
    return values.filter { seen.insert($0).inserted }
}
