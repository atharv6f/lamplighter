// What the memory page does when the owner presses: keep or discard a held
// fact, open one in its place, and add one. Each act goes
// through the act runner of the source that drew the page, with the mark of
// the fact as the card drew it.

import LinkRecords
import Observation

/// The memory page's presses and what only the page holds.
@MainActor @Observable public final class MemoryPage {
    /// The fact open in its place in the list, if one is.
    public var open: MemoryId?
    /// The form that adds a fact.
    public let adding: MemoryAdding
    /// The act of each held fact's card, made at its first press.
    public private(set) var decisions:
        [MemoryId: ActControl<MemoryDecideParams, MemoryDecideReturns>] =
            [:]
    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let acts: ActRunner?

    /// The page of the source whose loader and act runner these are. The
    /// reader has no act runner, so its page sends no act.
    public init(loader: ReadLoader, acts: ActRunner?) {
        self.loader = loader
        self.acts = acts
        adding = MemoryAdding(acts: acts)
    }

    /// The params the page reads the list with: active and held facts.
    public static let list = MemoryListParams()

    /// The owner pressed "Keep" or "Discard" on a held fact's card. The
    /// fact goes with its mark as the card drew it; if it changed since,
    /// the service refuses and the list is read again.
    public func decide(_ card: MemoryHeldCard, keep: Bool) async {
        guard let control = decision(for: card.id) else { return }
        await control.press(
            MemoryDecideParams(memory: card.id, keep: keep, factRev: card.shown),
            stillAsShown: { [weak self] in self?.listShows(card) ?? false })
        if control.state.screenReadsAgain {
            await loader.tryAgain(Calls.memoryList, Self.list)
        }
    }

    /// The act of a held fact's card, or nil on a source with no act runner.
    public func decision(for fact: MemoryId) -> ActControl<
        MemoryDecideParams, MemoryDecideReturns
    >? {
        if let made = decisions[fact] { return made }
        guard let acts else { return nil }
        let control = acts.control(for: Calls.memoryDecide)
        decisions[fact] = control
        return control
    }

    /// Whether the list still holds the fact with the mark its card drew.
    private func listShows(_ card: MemoryHeldCard) -> Bool {
        guard case .loaded(let held) = loader.list(Calls.memoryList, Self.list) else {
            return false
        }
        return held.pages.flatMap(\.facts).contains {
            $0.id == card.id && $0.factRev == card.shown
        }
    }

    /// The page closed: each act's answer is let go. The view holds the
    /// list's own read.
    public func closed() {
        adding.control?.leave()
        for control in decisions.values { control.leave() }
    }
}
