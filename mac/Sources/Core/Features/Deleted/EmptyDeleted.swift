// Emptying everything deleted, now rather than after its 30 days. It asks in
// the window's one question, as every deletion does. The act carries the mark
// of the list the owner saw, so nothing deleted since goes with it unseen.

import LinkRecords
import Observation
import Words

/// The emptying of the list, from the owner's first press to the last.
@MainActor @Observable public final class EmptyDeleted: Deletion {
    /// The act.
    public let control: ActControl<DeletedEmptyParams, DeletedEmptyReturns>
    /// Nil: nothing has to be filled in first.
    public let notYet: AppWords? = nil
    private var asked: DeletedListReturns
    @ObservationIgnored private let newest: @MainActor () -> DeletedListReturns?

    /// The emptying of the list as `shown`. `newest` gives the list as the
    /// page holds it now.
    public init(
        _ shown: DeletedListReturns, acts: ActRunner,
        newest: @escaping @MainActor () -> DeletedListReturns?
    ) {
        asked = shown
        self.newest = newest
        control = acts.control(for: Calls.deletedEmpty)
    }

    /// All of the list.
    public var thing: Deletable { .everythingDeleted }

    /// How many things it is.
    public var name: DeletableName? { .words(DeletedWords.things(askedNow.things.count)) }

    /// The owner said yes to the list the question tells the size of.
    public func delete() async {
        asked = askedNow
        await control.press(DeletedEmptyParams(expect: asked.rev))
    }

    /// The list as the owner was asked about it, and the newest only once the
    /// service has said that it changed.
    private var askedNow: DeletedListReturns {
        guard case .refused(let refusal) = control.state, refusal.shows == .changedSinceShown
        else { return asked }
        return newest() ?? asked
    }
}
