// The model of one chat. The owner may set one for a chat in its menu, or on
// the home page before its first message, and it answers there in place of
// the main model. All that a chat's page says of models is worked out from the
// models as that chat uses them.

import LinkRecords
import Observation
import Words

extension ModelSources {
    /// The models as one chat uses them: its own takes the main one's place,
    /// and in private chats too when it is on this Mac. One the settings no
    /// longer name is passed over, as the service does.
    func used(by session: Session) -> ModelSources { used(own: session.model) }

    /// The models as a chat with this model of its own uses them, also one
    /// not yet started.
    func used(own name: String?) -> ModelSources {
        guard let own = models.models.first(where: { $0.name == name }) else {
            return self
        }
        let used = ModelListReturns(
            models: models.models, choice: models.choice, routes: models.routes, main: own.name,
            backup: models.backup == own.name ? nil : models.backup,
            private: own.onThisMac ? own.name : models.private,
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

    /// The list a chat's model is picked from. A private chat is offered
    /// only the models on this Mac.
    public func chatModels(of session: SessionId, typed: String) -> ModelPickList? {
        guard let chat = store.sessions[session], let sources = loader.modelSources else {
            return nil
        }
        return modelPickList(
            for: chat.private ? .private : .main, from: sources.used(by: chat), typed: typed)
    }
}

/// The models in a chat's menu.
public struct ChatModelMenu: Sendable, Equatable {
    /// The model that answers a chat with none of its own: the main model,
    /// or in a private chat the one private chats use.
    public let standard: RecordText
    /// Its name in the settings.
    public let standardName: String
    /// Whether that is the main model.
    public let isMain: Bool
    /// The chat's own model, which answers in its place.
    public let own: RecordText?
    /// Whether the model can be changed now: not while a run works.
    public let canChange: Bool
}

/// The models in a chat's menu. None where there is nothing to choose: with
/// one model, and in a session that is no plain chat.
func chatModelMenu(_ session: Session, _ sources: ModelSources) -> ChatModelMenu? {
    guard session.sessionKind == .chat,
        let choice = modelChoice(own: session.model, isPrivate: session.private, sources)
    else { return nil }
    return ChatModelMenu(
        standard: modelShown(choice.standard), standardName: choice.standard.name,
        isMain: !session.private, own: choice.own.map(modelShown),
        canChange: session.state == .idle)
}

/// The model that answers a chat with none of its own, and the chat's own.
private struct ModelChoice {
    let standard: Model
    let own: Model?
}

/// The choice a chat has. None with one model, where there is nothing to
/// choose.
private func modelChoice(own name: String?, isPrivate: Bool, _ sources: ModelSources)
    -> ModelChoice?
{
    let use: ModelUse = isPrivate ? .private : .main
    let models = sources.models.models
    guard let standard = models.first(where: { $0.name == sources.models.model(for: use) })
    else { return nil }
    let used = sources.used(own: name).models.model(for: use)
    let own = used == standard.name ? nil : models.first { $0.name == used }
    let offered = modelPickList(for: use, from: sources, typed: "").groups.flatMap(\.rows)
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
    /// The list another is picked from. A private chat is offered only the
    /// models on this Mac.
    public let list: ModelPickList
}

/// The model of a chat to be started, with `own` picked for it. None where
/// there is nothing to choose. `keptHere` says that all work is kept on this
/// Mac.
func startModel(
    own: String?, isPrivate: Bool, keptHere: Bool, typed: String, _ sources: ModelSources
) -> StartModel? {
    guard let choice = modelChoice(own: own, isPrivate: isPrivate, sources) else { return nil }
    let now = isPrivate || keptHere ? sources.models.privateNow : sources.models.answersNow
    // While the standard one is away, the line names the one that answers in
    // its place: it may be a paid one, which the owner must see first.
    let standIn = choice.standard.isAway ? sources.models.listed(now) : nil
    let model = choice.own ?? standIn ?? choice.standard
    return StartModel(
        model: modelShown(model), onThisMac: model.onThisMac, standardName: choice.standard.name,
        list: modelPickList(
            for: isPrivate ? .private : .main, from: sources.used(own: own), typed: typed))
}

extension ReadLoader {
    /// The model of a chat to be started, as the models stand now.
    public func startModel(own: String?, isPrivate: Bool, typed: String) -> StartModel? {
        modelSources.flatMap {
            Core.startModel(
                own: own, isPrivate: isPrivate, keptHere: store.status?.keepHere == true,
                typed: typed, $0)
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

    /// The owner picked the model that answers when the chat has none of its
    /// own.
    public func useStandard() async {
        isWaiting = false
        await use(nil)
    }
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

    /// The presses of a chat drawn from a source with this loader and this
    /// act runner.
    public init(session: SessionId, acts: ActRunner?, loader: ReadLoader) {
        let set = acts?.control(for: Calls.sessionSetModel)
        self.set = set
        own = OwnModelPick(acts: acts, loader: loader) { name in
            await set?.press(SessionSetModelParams(session: session, model: name))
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

    /// The owner picked a model from the list, which closes.
    public func pick(_ pick: ModelPick, standard: String?) async {
        closeList()
        await own.pick(pick, standard: standard)
    }

    /// The owner left the chat.
    public func leave() {
        own.adding.leave()
        set?.leave()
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
}
