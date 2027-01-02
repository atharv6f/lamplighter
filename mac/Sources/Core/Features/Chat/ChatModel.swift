// The model of one chat. The owner may set one in the menu beside the send
// button, also before the first message, and it answers there in place of the
// main model. All that a chat's page says of models is worked out from the
// models as that chat uses them.

import LinkRecords
import Observation

extension ModelSources {
    /// The models as one chat uses them: its own takes the main one's place. A
    /// chat kept on this Mac goes on with a model on this Mac, whatever the main
    /// one is, until the owner sends it to another.
    func used(by session: Session) -> ModelSources {
        let used = used(own: session.model)
        guard session.keptHere, used.startsElsewhere else { return used }
        return used.with(main: models.private)
    }

    /// The models as a chat with this model of its own uses them, also one
    /// not yet started. One the settings no longer name is passed over, as the
    /// service does.
    func used(own name: String?) -> ModelSources {
        guard let own = models.models.first(where: { $0.name == name }) else {
            return self
        }
        return with(main: own.name)
    }

    /// Whether what starts on the main model leaves this Mac.
    private var startsElsewhere: Bool {
        models.models.first { $0.name == models.main }?.onThisMac == false
    }

    private func with(main: String?) -> ModelSources {
        let used = ModelListReturns(
            models: models.models, choice: models.choice, routes: models.routes, main: main,
            backup: models.backup == main ? nil : models.backup, private: models.private,
            movedUp: models.movedUp, rev: models.rev, atPos: models.atPos)
        return ModelSources(
            models: used, providers: providers, apps: apps, downloads: downloads,
            tests: tests)
    }
}

extension Source {
    /// The models as one of its chats uses them.
    func modelSources(of session: SessionId) -> ModelSources? {
        guard let chat = store.sessions[session] else { return nil }
        return loader.modelSources?.used(by: chat)
    }
}

/// Picking a chat's own model. One the settings do not name is written there
/// first, and the chat is given it only then.
@MainActor @Observable public final class OwnModelPick {
    /// Writes a picked model into the settings, when they do not name it yet.
    public let adding: SetModelsPresses
    /// Whether the chat waits for a model to be in the settings.
    @ObservationIgnored private var isWaiting = false
    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let use: @MainActor (String?) async -> Void

    /// The picks of a page drawn from a source with this loader and this act
    /// runner. `use` gives the chat the model, by its name in the settings,
    /// or none of its own.
    public init(
        acts: ActRunner?, loader: ReadLoader, use: @escaping @MainActor (String?) async -> Void
    ) {
        self.loader = loader
        self.use = use
        // It runs none of the steps the source would decide on.
        adding = SetModelsPresses(acts: acts, steps: nil, source: .main)
    }

    /// The owner picked a model from the list. `standard` is the one that
    /// answers a chat with none of its own: picking it leaves the chat with
    /// none, so a new main model answers here too.
    public func pick(_ pick: ModelPick, standard: String?) async {
        isWaiting = false
        if case .named(let name) = pick {
            await use(name == standard ? nil : name)
            return
        }
        guard let mark = ModelsMark(loader) else { return }
        isWaiting = true
        await adding.give(nil, pick, mark.rev, mark.stillAsShown)
        await added()
    }

    /// Whether the picked model could not be written into the settings. The page
    /// says why under the box, where an open menu would cover it.
    var isTurnedDown: Bool { isWaiting && adding.isTurnedDown }

    /// The settings name the picked model now, perhaps after the service's
    /// card asked about it. The chat is given it once.
    public func added() async {
        guard isWaiting, let name = adding.addedName else { return }
        isWaiting = false
        await use(name)
    }
}

/// A paid model the owner picked for a chat that is on this Mac so far. The
/// chat is given it once they said that all of it may be sent.
public struct PickToConfirm: Sendable, Equatable {
    /// The model, and whom the chat is sent to.
    public let paid: PaidModel
    let pick: ModelPick
    let standard: String?
}

/// What the owner presses to set the model of one chat.
@MainActor @Observable public final class ChatModel {
    /// Gives the chat the model that is picked.
    public let own: OwnModelPick
    /// The act that sets the chat's model. None on a source that takes no
    /// act.
    public let set: ActControl<SessionSetModelParams, SessionSetModelReturns>?
    /// Whether the menu beside the send button is open.
    public var isMenuOpen = false {
        didSet { if !isMenuOpen { typed = "" } }
    }
    /// What is typed in its search box.
    public var typed = ""
    /// The pick that waits for the owner's yes. None when nothing is asked.
    public private(set) var asked: PickToConfirm?
    @ObservationIgnored private let session: SessionId
    @ObservationIgnored private let loader: ReadLoader
    /// Whether the owner said yes to sending the chat with the pick now on its
    /// way. It may first be written into the settings.
    @ObservationIgnored private let yes = SaidYes()
    @ObservationIgnored private let paid: @MainActor (ModelPick) -> PaidModel?

    /// The presses of a chat drawn from a source with this loader and this
    /// act runner. `paid` gives the paid model that a pick would send the chat
    /// to, or none when the chat need not be sent out for it.
    public init(
        session: SessionId, acts: ActRunner?, loader: ReadLoader,
        paid: @escaping @MainActor (ModelPick) -> PaidModel?
    ) {
        let set = acts?.control(for: Calls.sessionSetModel)
        self.session = session
        self.loader = loader
        self.set = set
        self.paid = paid
        own = OwnModelPick(acts: acts, loader: loader) { [yes] name in
            await set?.press(
                SessionSetModelParams(session: session, model: name, sendOut: yes.said ? true : nil)
            )
        }
    }

    /// The owner picked a model from the menu, which stays open unless the model
    /// can't be used. For a chat on
    /// this Mac, a card asks first about a paid one, and the menu makes room
    /// for it.
    public func pick(_ pick: ModelPick, standard: String?) async {
        typed = ""
        yes.said = false
        ask(pick, standard: standard)
        guard asked == nil else {
            isMenuOpen = false
            return
        }
        await own.pick(pick, standard: standard)
        if own.isTurnedDown { isMenuOpen = false }
    }

    /// Opens the card for a pick that sends the chat out. Nothing is asked of
    /// any other.
    public func ask(_ pick: ModelPick, standard: String?) {
        asked = paid(pick).map { PickToConfirm(paid: $0, pick: pick, standard: standard) }
    }

    /// The card's yes: the whole chat may be sent.
    public func sendOut() async {
        guard let picked = asked else { return }
        asked = nil
        yes.said = true
        // The main model may be another one since the card opened. The yes was for
        // the one the card named, which the chat is then given by its name.
        let main = loader.modelSources?.models.main
        await own.pick(picked.pick, standard: main == picked.standard ? main : nil)
    }

    /// The card's no: the chat stays with the model it has.
    public func keep() {
        asked = nil
    }

    /// Gives the chat a model that a line on the page already told of.
    func give(_ other: OtherModel) async {
        asked = nil
        await set?.press(
            SessionSetModelParams(
                session: session, model: other.own, sendOut: other.sentTo == nil ? nil : true))
    }

    /// The owner left the chat.
    public func leave() {
        asked = nil
        own.adding.leave()
        set?.leave()
    }

    @MainActor private final class SaidYes {
        var said = false
    }
}
