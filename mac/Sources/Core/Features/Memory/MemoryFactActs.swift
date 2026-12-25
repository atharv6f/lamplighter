// What one fact's page does when the owner presses: keep or discard a held
// fact, say it still holds, and correct it. Each act carries
// what the page drew, and the page reads the fact again when the table of
// answers says so.

import LinkRecords
import Observation

/// One fact's presses.
@MainActor @Observable public final class MemoryFactActs {
    /// The fact.
    public let fact: MemoryId
    /// "Keep" and "Discard" on a held fact.
    public let decide: ActControl<MemoryDecideParams, MemoryDecideReturns>?
    /// Forgets this fact once its correction is saved.
    public let forget: ActControl<MemoryForgetParams, MemoryForgetReturns>?
    /// "It still holds".
    public let confirm: ActControl<MemoryConfirmParams, MemoryConfirmReturns>?
    /// The correction: the field in place under "Change", whose new fact
    /// is added before this one is forgotten.
    public let correcting: MemoryAdding
    @ObservationIgnored private let loader: ReadLoader

    /// The presses on one fact, through the act runner of the source that
    /// drew the page. The reader has none.
    public init(fact: MemoryId, loader: ReadLoader, acts: ActRunner?) {
        self.fact = fact
        self.loader = loader
        decide = acts?.control(for: Calls.memoryDecide)
        forget = acts?.control(for: Calls.memoryForget)
        confirm = acts?.control(for: Calls.memoryConfirm)
        correcting = MemoryAdding(acts: acts)
    }

    /// The read the page names.
    public var params: MemoryGetParams { MemoryGetParams(memory: fact) }

    /// The page closed: each act's answer is let go. The view holds the
    /// read.
    public func closed() {
        decide?.leave()
        forget?.leave()
        confirm?.leave()
        correcting.control?.leave()
    }

    /// The read, as the builder takes it.
    public var read: ReadState<MemoryGetReturns> {
        loader.state(Calls.memoryGet, params)
    }

    /// The owner pressed "Keep" or "Discard" on the held fact the page drew.
    public func decide(_ page: MemoryHeldPage, keep: Bool) async {
        guard let decide else { return }
        await decide.press(
            MemoryDecideParams(memory: page.id, keep: keep, factRev: page.shown),
            stillAsShown: { [weak self] in self?.shownRev == page.shown })
        await readAgainIfTold(decide.state)
    }

    /// The corrected fact is saved, so this one goes.
    private func forgetIt() async {
        guard let forget else { return }
        await forget.press(MemoryForgetParams(memory: fact))
        await readAgainIfTold(forget.state)
    }

    /// The owner pressed "It still holds".
    public func stillHolds() async {
        guard let confirm else { return }
        await confirm.press(MemoryConfirmParams(memory: fact))
        await readAgainIfTold(confirm.state)
    }

    /// The owner opened "Change" on the fact the page drew: the field holds
    /// its words, and the new fact is about the same thing, and private if
    /// this one is.
    public func startCorrecting(_ page: MemoryFactPage) {
        // Saving the start of a fact in its place would lose the rest.
        correcting.open(with: page.text.cut ? "" : page.text.text)
        correcting.kind = page.kind
        correcting.isPrivate = page.isPrivate
    }

    /// The owner pressed "Save" under "Change". The contract has no
    /// call that replaces a fact, so the corrected fact is added first and
    /// this one forgotten only once it is saved: a correction that fails
    /// half way leaves both facts, never neither.
    public func saveCorrection() async {
        await correcting.add()
        guard correcting.control?.result != nil else { return }
        await forgetIt()
    }

    /// The owner pressed "Try again" on a correction with no answer: the
    /// same add goes again, and this fact is forgotten once it is saved.
    public func tryCorrectionAgain() async {
        await correcting.tryAgain()
        guard correcting.control?.result != nil else { return }
        await forgetIt()
    }

    /// The fact's mark in the answer held now.
    private var shownRev: Rev? {
        guard case .loaded(let answer) = read else { return nil }
        return answer.fact.factRev
    }

    private func readAgainIfTold(_ state: ActState) async {
        guard state.screenReadsAgain else { return }
        await loader.tryAgain(Calls.memoryGet, params)
    }
}
