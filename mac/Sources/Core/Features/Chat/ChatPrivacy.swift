// The Private switch as the owner presses it. Turning it on may first give
// private chats a model on this Mac, when the settings have none for them.
// Turning it off for a chat that was private asks first, since the chat then
// goes to a paid model.

import LinkRecords
import Observation

/// Turning Private on where private chats may have no model yet: they are
/// given one first, and only then does Private go on.
@MainActor @Observable public final class PrivateReady {
    /// The presses that give a use its model, as on the models page.
    public let uses: SetModelsPresses
    /// Whether Private goes on once private chats have a model.
    @ObservationIgnored private var isWaiting = false
    @ObservationIgnored private let loader: ReadLoader

    /// Made for a page drawn from a source with this loader and this act
    /// runner.
    public init(acts: ActRunner?, loader: ReadLoader) {
        // It runs none of the steps the source would decide on.
        uses = SetModelsPresses(acts: acts, steps: nil, source: .main)
        self.loader = loader
    }

    /// Gives private chats a model if they have none. Says whether Private
    /// can go on now: not when no model is on this Mac, nor while the
    /// service's card asks about the model.
    public func makeReady() async -> Bool {
        guard let offer = loader.privateOffer, offer.model != nil else { return false }
        guard let pick = offer.toSet else { return true }
        guard let mark = ModelsMark(loader) else { return false }
        isWaiting = true
        await uses.give(.private, pick, mark.rev, mark.stillAsShown)
        return takeReady()
    }

    /// Whether private chats were just given the model that Private waited
    /// for. True once, so the answer to a card turns it on once.
    public func takeReady() -> Bool {
        guard isWaiting, uses.isGiven else { return false }
        isWaiting = false
        return true
    }

    /// The owner picked another model for private chats.
    public func pick(_ pick: ModelPick) async {
        isWaiting = false
        guard let mark = ModelsMark(loader) else { return }
        await uses.pick(pick, shownRev: mark.rev, stillAsShown: mark.stillAsShown)
    }
}

/// The Private switch of one chat, and what can be done under a run of it
/// that got no answer.
@MainActor @Observable public final class ChatPrivacy {
    /// Gives private chats a model, when they have none.
    public let ready: PrivateReady
    /// The act of the switch. None on a source that takes no act.
    public let set: ActControl<SessionSetPrivateParams, SessionSetPrivateReturns>?
    /// The act that asks for an answer again.
    public let again: ActControl<RunAgainParams, RunAgainReturns>?
    /// Whether the card that asks before Private is turned off is open.
    public private(set) var isAsking = false
    @ObservationIgnored private let session: SessionId

    /// The switch of a chat drawn from a source with this loader and this
    /// act runner.
    public init(session: SessionId, acts: ActRunner?, loader: ReadLoader) {
        self.session = session
        ready = PrivateReady(acts: acts, loader: loader)
        set = acts?.control(for: Calls.sessionSetPrivate)
        again = acts?.control(for: Calls.runAgain)
    }

    /// The owner turned the switch on.
    public func turnOn() async {
        guard await ready.makeReady() else { return }
        await turn(on: true)
    }

    /// Private chats have a model, after a card asked about it.
    public func modelGiven() async {
        guard ready.takeReady() else { return }
        await turn(on: true)
    }

    /// The owner turned the switch off: the card asks first.
    public func askToTurnOff() {
        isAsking = true
    }

    /// The card's no: the chat stays private.
    public func keep() {
        isAsking = false
    }

    /// The card's yes.
    public func turnOff() async {
        isAsking = false
        await turn(on: false)
    }

    /// The owner pressed "Use" a paid model under a private run that got no
    /// answer. The control said that the chat is sent out, so no card asks.
    /// The answer is asked for again only once Private is off: before that
    /// it would go to the same model.
    public func usePaidModel(for run: RunId) async {
        await turnOff()
        guard set?.state == .done else { return }
        await askAgain(run)
    }

    /// The owner pressed "Try again" under a run that got no answer.
    public func askAgain(_ run: RunId) async {
        await again?.press(RunAgainParams(run: run))
    }

    /// The owner left the chat.
    public func leave() {
        ready.uses.leave()
        set?.leave()
        again?.leave()
    }

    private func turn(on: Bool) async {
        await set?.press(SessionSetPrivateParams(session: session, private: on))
    }
}
