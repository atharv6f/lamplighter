// Which card on the screen waits for the owner's finger. macOS lets one wait
// at a time, and a touch must never say yes to a card the owner has not
// looked at.

import Foundation
import LinkRecords
import Observation
import Ports

/// The one turn to wait for a finger, shared by every card of the app.
///
/// A card asks for the turn while its yes can be given, and gives it back when
/// it cannot: it moved, its window went behind, it was answered. The card that
/// has the turn keeps it until then, so a card that comes up while the owner
/// reaches for the key does not take their touch. A free turn goes to the
/// question asked last.
///
/// The turn never slides from one card to another under the owner's finger.
/// When a card gave it up, every other card that was there needs a click before
/// it waits, and so does one that comes within a few seconds. After a touch the
/// same holds for the card that was touched, and for one whose wait macOS ended.
@MainActor @Observable public final class FingerTurn {
    /// Whether a card can wait for a finger. False on a Mac with no Touch ID,
    /// and for the rest of the run once a touch could not be made a proof. A
    /// card then has its button, which asks through macOS.
    public private(set) var isPossible = false
    /// The question whose card waits.
    public private(set) var holder: QuestionId?

    @ObservationIgnored private let finger: any FingerWait
    @ObservationIgnored private let clock: any Clock
    /// The cards that would take a touch now, by when their question was asked.
    @ObservationIgnored private var ready: [QuestionId: Date] = [:]
    @ObservationIgnored private var needsClick: Set<QuestionId> = []
    /// When the last turn ended, and the card that may take it up again by
    /// itself: one that only moved or went behind for a moment.
    @ObservationIgnored private var lastTurn: (at: Double, mayGoOn: QuestionId?)?
    @ObservationIgnored private var waiting: Task<ProofResult, Never>?
    /// How many prompts of macOS's are up. No card has the turn beside one.
    @ObservationIgnored private var prompts = 0
    @ObservationIgnored private var gaveUp = false

    /// Makes the turn, not possible until `look` found that it is.
    public init(finger: any FingerWait, clock: any Clock) {
        self.finger = finger
        self.clock = clock
    }

    /// Asks this Mac whether it can wait for a finger. That changes while the
    /// app runs, as when the lid is closed.
    public func look() async {
        let can = await finger.canWait()
        isPossible = can && !gaveUp
    }

    /// The card's yes can be given now.
    public func isReady(_ question: Question) {
        if let lastTurn, lastTurn.mayGoOn != question.id,
            clock.elapsed() - lastTurn.at < Limits.secondTouchSeconds
        {
            needsClick.insert(question.id)
        }
        ready[question.id] = question.at.date
        choose()
    }

    /// The card's yes cannot be given now, or the card is gone.
    public func isNotReady(_ question: QuestionId) {
        ready[question] = nil
        if holder == question { turnEnded(mayGoOn: question) }
        choose()
    }

    /// The owner clicked the card, so they look at it.
    public func clicked(_ question: QuestionId) {
        needsClick.remove(question)
        guard ready[question] != nil, prompts == 0 else { return }
        holder = question
    }

    /// Waits for the finger for the card that has the turn, and gives the
    /// proof. It gives nil when the wait ended with none. A touch that comes
    /// as the wait is taken back is dropped.
    func proof(_ ask: ProofAsk, for question: QuestionId) async -> Proof? {
        await endWait()
        guard isPossible, holder == question, !Task.isCancelled else { return nil }
        let wait = Task { [finger] in await fingerProof(ask, finger: finger) }
        waiting = wait
        let result = await withTaskCancellationHandler {
            await wait.value
        } onCancel: {
            wait.cancel()
        }
        guard !wait.isCancelled else { return nil }
        waiting = nil
        switch result {
        case .proof(let proof):
            turnEnded(mayGoOn: nil)
            choose()
            return proof
        case .cancelled:
            needsClick.insert(question)
            choose()
        case .notPossible:
            isPossible = false
            // With Touch ID at hand the touch itself is at fault, and would be
            // again. Without it, as with the lid closed, it may come back.
            gaveUp = await finger.canWait()
        }
        return nil
    }

    /// A prompt of macOS's goes up. The wait ends first.
    func promptGoesUp() async {
        prompts += 1
        choose()
        await endWait()
    }

    /// A prompt of macOS's was answered or taken back.
    func promptEnded() {
        prompts -= 1
        turnEnded(mayGoOn: nil)
        choose()
    }

    private func endWait() async {
        waiting?.cancel()
        _ = await waiting?.value
        waiting = nil
    }

    private func turnEnded(mayGoOn question: QuestionId?) {
        lastTurn = (clock.elapsed(), question)
        needsClick.formUnion(ready.keys)
    }

    private func choose() {
        guard prompts == 0 else {
            holder = nil
            return
        }
        let free = ready.filter { !needsClick.contains($0.key) }
        if let holder, free[holder] != nil { return }
        holder = free.max { ($0.value, $0.key.rawValue) < ($1.value, $1.key.rawValue) }?.key
    }
}

/// Waits for the finger that gives the proof the table picked.
private func fingerProof(_ ask: ProofAsk, finger: any FingerWait) async -> ProofResult {
    switch ask.pick {
    case .presence:
        return proofResult(await finger.waitForOwner(reason: ask.reason))
    case .signature(let key):
        guard let text = ask.signing else { return .notPossible }
        let signing = await finger.waitAndSign(
            Array(text.utf8), withKey: key, reason: ask.reason)
        return proofResult(signing, key: key)
    case .needsThisMacsKey, .cannotConfirmHere:
        return .notPossible
    }
}
