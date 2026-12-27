// A run's undo beside its chat: the plan, read first, in three groups, and
// the owner's yes, which carries the hash of the plan shown. If anything in
// the plan's scope changed since, the service undoes nothing, and the panel
// reads the plan again and shows the new one.

import LinkRecords
import Observation
import Words

/// An undo plan as the panel draws it.
public struct ChatUndoPlan: Sendable, Equatable {
    /// The hash of this plan, which the yes carries.
    public let hash: Hash
    /// What will be undone, what is left alone, and what cannot be undone,
    /// in that order, each drawn even when it is empty.
    public let groups: [ChatUndoGroup]
    /// The words on the yes: "Undo 7 changes". Nil when nothing would be
    /// undone, and there is nothing to agree to.
    public let yes: AppWords?
}

/// One group of an undo plan.
public struct ChatUndoGroup: Sendable, Equatable {
    /// "Will be undone".
    public let heading: AppWords
    /// Its actions.
    public let lines: [ChatUndoLine]
}

/// One action of an undo plan.
public struct ChatUndoLine: Sendable, Equatable {
    /// The action's row in the ledger.
    public let effect: EffectId
    /// What it touched.
    public let target: MarkedText
    /// Why it is left alone, or cannot be undone, in the service's words.
    public let reason: MarkedText?
    /// What the app adds: that it is put right by a second action, or that
    /// what it was before is not known for sure.
    public let notes: [AppWords]
}

/// What the undo panel shows.
public enum ChatUndoPage: Sendable, Equatable {
    /// The plan is being read.
    case reading
    /// The plan could not be read. A run still open is one such case.
    case failed(ReadFailure)
    /// The plan.
    case plan(ChatUndoPlan)
    /// The undo was done: how many of the plan's were put back, and those
    /// the service could not put back, with why.
    case done(AppWords, left: [ChatUndoLine])
}

/// One run's undo, while its panel is open.
@MainActor @Observable public final class ChatUndo {
    /// The read of the plan: the run's own changes, or those of every run
    /// after it too.
    public let plan: UndoPlanParams
    /// The owner's yes. Nil where no act can go.
    public let apply: ActControl<UndoApplyParams, UndoApplyReturns>?
    /// How many the plan the owner agreed to would put back.
    private var agreedTo = 0

    @ObservationIgnored private let loader: ReadLoader

    /// The undo of the run, on a source and its acts, `andLater` with every
    /// run after it.
    public init(
        session: SessionId, run: RunId, andLater: Bool? = nil, loader: ReadLoader, acts: ActRunner?
    ) {
        plan = UndoPlanParams(session: session, run: run, andLater: andLater)
        self.loader = loader
        apply = acts?.control(for: Calls.undoApply)
    }

    /// The undo of one action of the session.
    init(session: SessionId, effect: EffectId, loader: ReadLoader, acts: ActRunner) {
        plan = UndoPlanParams(session: session, effect: effect)
        self.loader = loader
        apply = acts.control(for: Calls.undoApply)
    }

    /// What the panel shows, from the plan's read and the yes.
    public var page: ChatUndoPage {
        if case .done = apply?.state, let result = apply?.result {
            return .done(
                ChatWords.undid(result.undone.count, of: agreedTo),
                left: result.left.map(undoLine))
        }
        switch loader.state(Calls.undoPlan, plan) {
        case .notAsked, .loading: return .reading
        case .failed(let failure): return .failed(failure)
        case .loaded(let answer): return .plan(undoPlan(answer.plan))
        }
    }

    /// The owner agreed to the plan shown: the yes carries its hash.
    public func agree(to shown: ChatUndoPlan) async {
        guard let apply else { return }
        agreedTo = shown.groups.first?.lines.count ?? 0
        await apply.press(UndoApplyParams(session: plan.session, planHash: shown.hash))
        await readAgainIfChanged()
    }

    /// The owner confirmed the service's challenge to the yes.
    public func confirm() async {
        await apply?.confirm()
        await readAgainIfChanged()
    }

    /// The owner pressed "Try again" on a yes with no answer: the same act.
    public func tryAgain() async {
        await apply?.tryAgain()
        await readAgainIfChanged()
    }

    /// The plan is read again: after "See what was saved", or when it could
    /// not be read.
    public func readPlanAgain() async {
        await loader.tryAgain(Calls.undoPlan, plan)
    }

    /// When the service says the scope changed since the plan was shown,
    /// it undid nothing: the plan is read again, and the panel shows the new
    /// one with the refusal's message.
    private func readAgainIfChanged() async {
        guard case .refused(let refusal) = apply?.state, refusal.shows == .changedSinceShown
        else { return }
        await readPlanAgain()
    }
}

/// The plan in its three groups.
private func undoPlan(_ plan: UndoPlan) -> ChatUndoPlan {
    let headings: [(UndoHeading, AppWords)] = [
        (.willUndo, ChatWords.willBeUndone), (.changedSince, ChatWords.leftAlone),
        (.cannotUndo, ChatWords.cannotBeUndone),
    ]
    var groups = headings.map { heading, words in
        ChatUndoGroup(
            heading: words,
            lines: plan.lines.filter { $0.heading == heading }.map(undoLine))
    }
    // A heading this app does not know cannot be counted as undone: it
    // joins what cannot be undone, with the service's reason.
    let known = Set(headings.map(\.0))
    let unknown = plan.lines.filter { !known.contains($0.heading) }.map(undoLine)
    groups[2] = ChatUndoGroup(heading: groups[2].heading, lines: groups[2].lines + unknown)
    let count = groups[0].lines.count
    return ChatUndoPlan(
        hash: plan.planHash, groups: groups, yes: count > 0 ? ChatWords.undoChanges(count) : nil)
}

private func undoLine(_ line: UndoLine) -> ChatUndoLine {
    ChatUndoLine(
        effect: line.effect, target: line.command ?? line.target, reason: line.reason,
        notes: undoNotes(line))
}

/// What the app adds to a line of an undo plan.
func undoNotes(_ line: UndoLine) -> [AppWords] {
    var notes: [AppWords] = []
    if line.makesUp { notes.append(ChatWords.putRightBySecondAction) }
    if line.unsure {
        notes.append(line.makesUp ? ChatWords.mayBeUndoneTwice : ChatWords.notKnownForSure)
    }
    return notes
}
