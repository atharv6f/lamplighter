// The Undo of one thing that left this Mac. Its plan is read at the press, and
// carries out only when it holds that one thing and a way back: a draft the
// owner changed since is left alone, with the service's reason.

import LinkRecords
import Observation
import Words

/// The undo of the rows of a page, one at a time.
@MainActor @Observable public final class SentUndo {
    /// The row pressed last.
    public private(set) var pressed: EffectId?
    /// The undo of that row, once its plan was read and holds a way back.
    public private(set) var undo: ChatUndo?
    /// Why that row was left alone. The words are the service's, or the app's
    /// when the plan could not be read.
    public private(set) var left: SentLeft?

    private var isReading = false
    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let acts: ActRunner?

    /// The undo for a page of a source. It offers nothing where no act can go.
    public init(loader: ReadLoader, acts: ActRunner?) {
        self.loader = loader
        self.acts = acts
    }

    /// Whether a row's Undo takes a press now.
    public var takesPress: Bool {
        acts != nil && !isReading && undo?.apply?.state.isAtAnEnd != false
    }

    /// Whether something stands under the row pressed: why it was left alone,
    /// or an act that has not ended well.
    public var showsMore: Bool {
        if left != nil { return true }
        guard let apply = undo?.apply else { return false }
        return apply.card != nil
            || actAfter(
                apply.state, canTryAgain: apply.canTryAgain,
                proofNotPossible: apply.proofNotPossible) != nil
    }

    /// The rows put back while the page is open, before the list is read again.
    public private(set) var putBack: Set<EffectId> = []

    /// The owner pressed Undo on one thing that a chat, a job or a send made.
    public func press(_ effect: EffectId, of session: SessionId) async {
        guard takesPress, let acts else { return }
        pressed = effect
        undo = nil
        left = nil
        isReading = true
        let one = ChatUndo(session: session, effect: effect, loader: loader, acts: acts)
        await loader.open(Calls.undoPlan, one.plan)
        // Forgotten after the press: a plan read now may not be what an undo
        // would do later.
        defer { loader.close(Calls.undoPlan, one.plan) }
        isReading = false
        guard case .loaded(let answer) = loader.state(Calls.undoPlan, one.plan),
            case .plan(let shown) = one.page
        else {
            left = .notRead
            return
        }
        guard answer.plan.lines.map(\.effect) == [effect],
            answer.plan.lines[0].heading == .willUndo, !answer.plan.lines[0].unsure
        else {
            left = .notNow(answer.plan.lines.first { $0.effect == effect }?.reason)
            return
        }
        undo = one
        await one.agree(to: shown)
        noteDone()
    }

    /// The owner confirmed the service's challenge.
    public func confirm() async {
        await undo?.confirm()
        noteDone()
    }

    /// The owner pressed "Try again" on an undo with no answer.
    public func tryAgain() async {
        await undo?.tryAgain()
        noteDone()
    }

    /// Notes what the service put back, or what it could not.
    private func noteDone() {
        guard let pressed, let apply = undo?.apply, case .done = apply.state,
            let result = apply.result
        else { return }
        if result.undone.contains(pressed) {
            putBack.insert(pressed)
        } else {
            left = .notNow(result.left.first { $0.effect == pressed }?.reason)
        }
    }
}

/// Why a row was left alone.
public enum SentLeft: Sendable, Equatable {
    /// Its plan could not be read.
    case notRead
    /// There is no way back any more, with the service's reason.
    case notNow(MarkedText?)
}
