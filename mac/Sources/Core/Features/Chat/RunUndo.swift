// The changes of a chat's newest run, each on a card with its own Undo, so
// what Lamplighter did by itself is put back with one press. The plan of the
// one change is read at the press, and its hash goes with the yes as from the
// undo's panel. Anything but a plain way back opens the panel instead, where
// the plan is read first.

import LinkRecords
import Observation
import Words

/// One change that a press puts back.
public struct RunUndoLine: Sendable, Equatable, Identifiable {
    /// The action's row in the ledger.
    public let id: EffectId
    /// The kind of work it was, for its icon.
    public let kind: StepKind
    /// "Changed", "Ran" before a command, or "Set a reminder".
    public let did: AppWords
    /// What it touched, the command, or what a reminder says.
    public let target: MarkedText
    /// The reminder it set, which has a time to show too.
    public let reminder: ReminderSet?

    init(_ line: UndoLine) {
        id = line.effect
        kind = line.command == nil ? .edit : .run
        reminder = line.reminder
        if let set = line.reminder {
            (did, target) = (ChatWords.setAReminder, set.title)
        } else if let command = line.command {
            (did, target) = (ChatWords.ranOne, command)
        } else {
            (did, target) = (ChatWords.changedOne, line.target)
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
    /// them has no plain way back: the plan then says more than a line can.
    public var lines: [RunUndoLine] {
        guard case .loaded(let answer) = loader.state(Calls.undoPlan, plan),
            answer.plan.lines.count <= Self.mostLines, answer.plan.lines.allSatisfy(isPlain)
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

/// Whether the action is put back just as it was: by restoring what was there,
/// with nothing unsure about it.
private func isPlain(_ line: UndoLine) -> Bool {
    line.heading == .willUndo && !line.makesUp && !line.unsure
}
