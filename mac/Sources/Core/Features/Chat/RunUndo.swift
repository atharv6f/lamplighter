// The changes of a chat's newest run, each on a card with its own Undo, so
// what Lamplighter did by itself is put back with one press. A change to one of
// Lamplighter's own pages is said in the service's sentence, with a press that
// opens the page, and has a card also when only the page can change it back. The plan of the
// one change is read at the press, and its hash goes with the yes as from the
// undo's panel. Anything but a plain way back opens the panel instead, where
// the plan is read first.

import LinkRecords
import Observation
import Words

/// One change, which a press puts back unless only its page can.
public struct RunUndoLine: Sendable, Equatable, Identifiable {
    /// The action's row in the ledger.
    public let id: EffectId
    /// The kind of work it was, for its icon.
    public let kind: StepKind
    /// "Changed", "New file", "Ran" before a command, or "Set a reminder".
    /// Nil where the service's sentence says it all.
    public let did: AppWords?
    /// What it touched, the command, what a reminder says, or what is so after
    /// a change to one of Lamplighter's own pages.
    public let target: MarkedText
    /// The reminder it set, which has a time to show too.
    public let reminder: ReminderSet?
    /// The page of Lamplighter it is on.
    public let page: Route?
    /// Whether a press puts it back.
    public let canUndo: Bool

    init(_ line: UndoLine) {
        id = line.effect
        kind = line.command == nil ? .edit : .run
        reminder = line.reminder
        page = line.ownChange.flatMap { ownPageRoute($0.page, id: $0.id) }
        canUndo = isPlain(line)
        if let change = line.ownChange {
            (did, target) = (nil, change.line)
        } else if let set = line.reminder {
            (did, target) = (ChatWords.setAReminder, set.title)
        } else if let command = line.command {
            (did, target) = (ChatWords.ranOne, command)
        } else {
            (did, target) = (whatHappened(line), line.target)
        }
    }
}

/// The undo of the changes of one run, one at a time.
@MainActor @Observable public final class RunUndo {
    /// The most changes that get a card each. A run with more has one card,
    /// whose Undo opens the plan.
    nonisolated static let mostLines = 3

    /// The plan of the whole run, which says what can be put back.
    public let plan: UndoPlanParams
    /// The change being put back, or that was not.
    public private(set) var pressed: ChatUndo?

    @ObservationIgnored private let session: SessionId
    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let acts: ActRunner

    /// The undo of a run's changes.
    public init(session: SessionId, run: RunId, loader: ReadLoader, acts: ActRunner) {
        self.session = session
        self.loader = loader
        self.acts = acts
        plan = UndoPlanParams(session: session, run: run)
    }

    /// A line for each change. Empty until the plan is read, and when one of
    /// them needs more said than a line can: the plan then says it.
    public var lines: [RunUndoLine] {
        guard case .loaded(let answer) = loader.state(Calls.undoPlan, plan),
            answer.plan.lines.count <= Self.mostLines, answer.plan.lines.allSatisfy(fitsALine)
        else { return [] }
        return answer.plan.lines.map(RunUndoLine.init)
    }

    /// Whether a line takes a press.
    public var takesPress: Bool {
        !isReading && pressed?.apply?.state.isAtAnEnd != false
    }

    private var isReading = false

    /// The owner pressed Undo on one change. False when its plan holds more
    /// than that change, or no plain way back: then nothing was done, and the
    /// run's plan is to be opened.
    public func undo(_ effect: EffectId) async -> Bool {
        guard takesPress else { return true }
        let one = ChatUndo(session: session, effect: effect, loader: loader, acts: acts)
        isReading = true
        // Read now, and forgotten after the press: a plan read earlier may not
        // be what an undo would do any more.
        await loader.open(Calls.undoPlan, one.plan)
        defer { loader.close(Calls.undoPlan, one.plan) }
        isReading = false
        guard case .loaded(let answer) = loader.state(Calls.undoPlan, one.plan),
            answer.plan.lines.map(\.effect) == [effect], answer.plan.lines.allSatisfy(isPlain),
            case .plan(let shown) = one.page
        else { return false }
        pressed = one
        await one.agree(to: shown)
        return true
    }
}

extension UndoLine {
    /// What names the action: what is so after a change to one of Lamplighter's
    /// own pages, a command as it was run, and what it touched otherwise.
    var named: MarkedText { ownChange?.line ?? command ?? target }
}

/// What happened to the file a line names, in the words of "See before and after".
/// A file's line has that file's path alone. The two aren't matched by name, since
/// the model may have spelled a folder in another case than the Mac does.
private func whatHappened(_ line: UndoLine) -> AppWords {
    line.paths.count == 1 ? pathWhat(line.paths[0]) : ChatWords.changed
}

/// Whether a line says all there is to say of the action: it has a plain way
/// back, or it changed one of Lamplighter's own pages, which changes it back.
private func fitsALine(_ line: UndoLine) -> Bool {
    isPlain(line) || (line.heading == .cannotUndo && line.ownChange != nil)
}

/// Whether the action is put back just as it was: by restoring what was there,
/// with nothing unsure about it.
private func isPlain(_ line: UndoLine) -> Bool {
    line.heading == .willUndo && !line.makesUp && !line.unsure
}
