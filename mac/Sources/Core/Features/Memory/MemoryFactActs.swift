// What an open fact does when the owner presses: say it still holds,
// let every chat use it, and change its words. Forgetting it is the page's, since the fact closes then.

import LinkRecords
import Observation

/// One open fact's presses.
@MainActor @Observable public final class MemoryFactActs {
    /// The fact.
    public let fact: MemoryId
    /// "Still true".
    public let confirm: ActControl<MemoryConfirmParams, MemoryConfirmReturns>?
    /// "Use in every chat".
    public let share: ActControl<MemoryUseInEveryChatParams, MemoryUseInEveryChatReturns>?
    /// The field in the fact's place under "Change".
    public let correcting: MemoryCorrecting
    @ObservationIgnored private let loader: ReadLoader

    /// The presses on one fact, through the act runner of the source that
    /// drew the page. The reader has none.
    public init(fact: MemoryId, loader: ReadLoader, acts: ActRunner?) {
        self.fact = fact
        self.loader = loader
        confirm = acts?.control(for: Calls.memoryConfirm)
        share = acts?.control(for: Calls.memoryUseInEveryChat)
        correcting = MemoryCorrecting(acts: acts)
    }

    /// The read the open fact names.
    public var params: MemoryGetParams { MemoryGetParams(memory: fact) }

    /// The fact closed: each act's answer is let go. The view holds the
    /// read.
    public func closed() {
        confirm?.leave()
        share?.leave()
        correcting.control?.leave()
    }

    /// The read, as the builder takes it.
    public var read: ReadState<MemoryGetReturns> {
        loader.state(Calls.memoryGet, params)
    }

    /// The owner pressed "Still true".
    public func stillHolds() async {
        guard let confirm else { return }
        await confirm.press(MemoryConfirmParams(memory: fact))
        await readAgainIfTold(confirm.state)
    }

    /// The owner pressed "Use in every chat" on the fact as it was shown with
    /// this mark.
    public func useInEveryChat(shown rev: Rev) async {
        guard let share else { return }
        await share.press(MemoryUseInEveryChatParams(memory: fact, factRev: rev))
        await readAgainIfTold(share.state)
    }

    /// The owner pressed "Save" under "Change". It gives the new fact once it
    /// is saved.
    public func saveCorrection() async -> MemoryId? {
        await afterCorrection(await correcting.save())
    }

    /// The owner pressed "Try again" on a change with no answer.
    public func tryCorrectionAgain() async -> MemoryId? {
        await afterCorrection(await correcting.tryAgain())
    }

    private func afterCorrection(_ saved: MemoryId?) async -> MemoryId? {
        if let control = correcting.control { await readAgainIfTold(control.state) }
        return saved
    }

    private func readAgainIfTold(_ state: ActState) async {
        guard state.screenReadsAgain else { return }
        await loader.tryAgain(Calls.memoryGet, params)
    }
}
