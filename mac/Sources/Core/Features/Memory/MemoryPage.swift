// What the memory page does when the owner presses: open a fact in its place,
// keep or discard one that waits, forget one, and undo that. Each act goes
// through the act runner of the source that drew the page. A forgotten fact
// leaves the list at once, so the page keeps it to offer the undo in its place.

import LinkRecords
import Observation

/// The memory page's presses and what only the page holds.
@MainActor @Observable public final class MemoryPage {
    /// The fact open in its place, if one is.
    public var open: MemoryId?
    /// The fact the page was opened at, as from a chat or the search.
    public let openedAt: MemoryId?
    /// What the owner typed in the page's search. It closes the open fact,
    /// which the search may hide.
    public var search = "" {
        didSet { if search != oldValue { open = nil } }
    }
    /// The facts forgotten on this page and not brought back, as they were.
    public private(set) var forgotten: [Fact] = []
    /// Each fact as it was when the owner pressed "Forget": the service takes it
    /// off the list, perhaps before its answer comes.
    private var asPressed: [MemoryId: Fact] = [:]
    /// The act of each fact's "Forget", made at its first press.
    public private(set) var forgets:
        [MemoryId: ActControl<MemoryForgetParams, MemoryForgetReturns>] = [:]
    /// The act of each forgotten fact's "Undo", made at its first press.
    public private(set) var undos:
        [MemoryId: ActControl<MemoryBringBackParams, MemoryBringBackReturns>] = [:]
    /// The act of each held fact's card, made at its first press.
    public private(set) var decisions:
        [MemoryId: ActControl<MemoryDecideParams, MemoryDecideReturns>] =
            [:]
    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let acts: ActRunner?

    /// The page of the source whose loader and act runner these are. The
    /// reader has no act runner, so its page sends no act.
    public init(loader: ReadLoader, acts: ActRunner?, openedAt: MemoryId? = nil) {
        self.openedAt = openedAt
        open = openedAt
        self.loader = loader
        self.acts = acts
    }

    /// The params the page reads the list with: active and held facts.
    public static let list = MemoryListParams()

    /// Whether the owner looks for words.
    public var isSearching: Bool { search.contains { !$0.isWhitespace } }

    /// What the page holds itself, for its builder.
    public func shown(by order: MemoryOrder) -> MemoryShown {
        MemoryShown(
            by: order, search: search, openedAt: openedAt, forgotten: forgotten,
            // A fact whose "Forget" has no answer yet stays, with what is said
            // under it and the way to try again.
            leaving: asPressed.filter { forgets[$0.key]?.state.isAtAnEnd == false }.map(\.value))
    }

    /// What a message from the page's box is about: the open fact, while the
    /// list holds it. The service starts no chat about one not in use.
    public var asksAbout: PageThing? {
        open.flatMap { listed($0) }.map { .fact($0.id) }
    }

    /// The owner pressed "Keep" or "No" on a held fact's card. The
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

    /// The owner pressed "Forget" on the open fact. It closes once it is
    /// forgotten, and stays open with what went wrong when it was not.
    public func forget(_ fact: MemoryId) async {
        guard let acts else { return }
        let control = forgets[fact] ?? acts.control(for: Calls.memoryForget)
        forgets[fact] = control
        if let shown = listed(fact) { asPressed[fact] = shown }
        await control.press(MemoryForgetParams(memory: fact))
        cameToForget(fact)
    }

    /// The owner pressed "Try again" on a "Forget" with no answer.
    public func tryForgetAgain(_ fact: MemoryId) async {
        await forgets[fact]?.tryAgain()
        cameToForget(fact)
    }

    private func cameToForget(_ fact: MemoryId) {
        guard forgets[fact]?.result != nil else { return }
        if open == fact { open = nil }
        if let was = asPressed.removeValue(forKey: fact) { forgotten.append(was) }
        undos[fact] = nil
    }

    /// The owner pressed "Undo" in the place of a forgotten fact.
    public func bringBack(_ fact: MemoryId) async {
        guard let acts else { return }
        let control = undos[fact] ?? acts.control(for: Calls.memoryBringBack)
        undos[fact] = control
        await control.press(MemoryBringBackParams(memory: fact))
        await cameToBringBack(fact)
    }

    /// The owner pressed "Try again" on an "Undo" with no answer.
    public func tryBringBackAgain(_ fact: MemoryId) async {
        await undos[fact]?.tryAgain()
        await cameToBringBack(fact)
    }

    private func cameToBringBack(_ fact: MemoryId) async {
        guard undos[fact]?.result != nil else { return }
        // Read before the page lets go of it, so the fact never leaves its
        // place in between.
        await loader.tryAgain(Calls.memoryList, Self.list)
        forgotten.removeAll { $0.id == fact }
        forgets[fact] = nil
    }

    private func listed(_ fact: MemoryId) -> Fact? {
        guard case .loaded(let held) = loader.list(Calls.memoryList, Self.list) else {
            return nil
        }
        return held.pages.flatMap(\.facts).first { $0.id == fact }
    }

    /// Whether the list still holds the fact with the mark its card drew.
    private func listShows(_ card: MemoryHeldCard) -> Bool {
        listed(card.id)?.factRev == card.shown
    }

    /// The page closed: each act's answer is let go. The view holds the
    /// list's own read.
    public func closed() {
        for control in decisions.values { control.leave() }
        for control in forgets.values { control.leave() }
        for control in undos.values { control.leave() }
    }
}
