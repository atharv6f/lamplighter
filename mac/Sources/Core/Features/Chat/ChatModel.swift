// The model of one chat. The owner may set one for a chat in its menu, or on
// the home page before its first message, and it answers there in place of
// the main model. All that a chat's page says of models is worked out from the
// models as that chat uses them.

import LinkRecords
import Observation
import Words

extension ModelSources {
    /// The models as one chat uses them: its own takes the main one's place. A
    /// chat kept on this Mac goes on with a model on this Mac, whatever the main
    /// one is, until the owner sends it to another.
    func used(by session: Session) -> ModelSources {
        let used = used(own: session.model)
        guard session.private, used.startsElsewhere else { return used }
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

    /// The models in a chat's menu, as they stand now.
    public func chatModelMenu(of session: SessionId) -> ChatModelMenu? {
        guard let chat = store.sessions[session], let sources = loader.modelSources else {
            return nil
        }
        return Core.chatModelMenu(chat, sources)
    }

    /// The list a chat's model is picked from.
    public func chatModels(of session: SessionId, typed: String) -> ModelPickList? {
        modelSources(of: session).map { modelPickList(for: .main, from: $0, typed: typed) }
    }
}

/// The models in a chat's menu.
public struct ChatModelMenu: Sendable, Equatable {
    /// The model that answers a chat with none of its own: the main model.
    public let standard: RecordText
    /// Its name in the settings.
    public let standardName: String
    /// The model that answers in its place: the chat's own, or the one on this
    /// Mac that a chat kept here goes on with.
    public let own: RecordText?
    /// Whether the model can be changed now: not while a run works.
    public let canChange: Bool
}

/// The models in a chat's menu. None where there is nothing to choose: with
/// one model, and in a session that is no plain chat.
func chatModelMenu(_ session: Session, _ sources: ModelSources) -> ChatModelMenu? {
    guard session.sessionKind == .chat,
        let choice = modelChoice(answers: sources.used(by: session).models.main, sources)
    else { return nil }
    return ChatModelMenu(
        standard: modelShown(choice.standard), standardName: choice.standard.name,
        own: choice.own.map(modelShown), canChange: session.state == .idle)
}

/// The main model, and the one that answers in its place.
private struct ModelChoice {
    let standard: Model
    let own: Model?
}

/// The choice a chat has that `answers` answers. None with one model, where
/// there is nothing to choose.
private func modelChoice(answers name: String?, _ sources: ModelSources) -> ModelChoice? {
    let models = sources.models.models
    guard let standard = models.first(where: { $0.name == sources.models.main }) else {
        return nil
    }
    let own = name == standard.name ? nil : models.first { $0.name == name }
    let offered = modelPickList(for: .main, from: sources, typed: "").groups.flatMap(\.rows)
    guard own != nil || offered.contains(where: { !$0.isChosen }) else { return nil }
    return ModelChoice(standard: standard, own: own)
}

/// The model that a chat not yet started will use, under its message box.
public struct StartModel: Sendable, Equatable {
    /// The model that would answer now.
    public let model: RecordText
    /// Whether it is on this Mac.
    public let onThisMac: Bool
    /// The name in the settings of the one a chat with none of its own uses.
    public let standardName: String
    /// The list another is picked from.
    public let list: ModelPickList
}

/// The model of a chat to be started, with `own` picked for it. None where
/// there is nothing to choose. `keptHere` says that all work is kept on this
/// Mac.
func startModel(own: String?, keptHere: Bool, typed: String, _ sources: ModelSources)
    -> StartModel?
{
    let used = sources.used(own: own)
    guard let choice = modelChoice(answers: used.models.main, sources) else { return nil }
    let now = keptHere ? sources.models.privateNow : sources.models.answersNow
    // While the standard one is away, the line names the one that answers in
    // its place.
    let standIn = choice.standard.isAway ? sources.models.listed(now) : nil
    let model = choice.own ?? standIn ?? choice.standard
    return StartModel(
        model: modelShown(model), onThisMac: model.onThisMac, standardName: choice.standard.name,
        list: modelPickList(for: .main, from: used, typed: typed))
}

extension ReadLoader {
    /// The model of a chat to be started, as the models stand now.
    public func startModel(own: String?, typed: String) -> StartModel? {
        modelSources.flatMap {
            Core.startModel(
                own: own, keptHere: store.status?.keepHere == true, typed: typed, $0)
        }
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
    /// Whether the list of models is open, in place of the menu's entries.
    public private(set) var isListOpen = false
    /// What is typed in the list's search box.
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

    /// The owner pressed "Choose another model".
    public func openList() {
        isListOpen = true
    }

    /// The menu closed, or the owner went back to its entries.
    public func closeList() {
        isListOpen = false
        typed = ""
    }

    /// The owner picked a model from the menu or its list, which closes. For a
    /// chat on this Mac, a card asks first about a paid one.
    public func pick(_ pick: ModelPick, standard: String?) async {
        closeList()
        yes.said = false
        ask(pick, standard: standard)
        guard asked == nil else { return }
        await own.pick(pick, standard: standard)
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

/// The words of a chat's own model.
public enum ChatModelWords {
    /// Over the models in the chat's menu.
    public static let title: AppWords = "Model in this chat"
    /// After the main model's name.
    public static let main: AppWords = " (main model)"
    /// Opens the list.
    public static let another: AppWords = "Choose another model"
    /// Before the name of the model that answers, under the message box of a
    /// new chat.
    public static let using: AppWords = "Using "
    /// After it, for one on this Mac.
    public static let onThisMac: AppWords = " on this Mac"
}
