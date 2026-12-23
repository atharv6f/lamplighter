// The model of one chat. The owner may set one for a chat in its menu, and it
// answers there in place of the main model. All that a chat's page says of
// models is worked out from the models as that chat uses them.

import LinkRecords
import Observation
import Words

extension ModelSources {
    /// The models as one chat uses them: its own takes the main one's place,
    /// and in private chats too when it is on this Mac. One the settings no
    /// longer name is passed over, as the service does.
    func used(by session: Session) -> ModelSources {
        guard let own = models.models.first(where: { $0.name == session.model }) else {
            return self
        }
        let used = ModelListReturns(
            models: models.models, choice: models.choice, routes: models.routes, main: own.name,
            backup: models.backup == own.name ? nil : models.backup,
            private: own.onThisMac ? own.name : models.private,
            movedUp: models.movedUp, rev: models.rev, atPos: models.atPos)
        return ModelSources(models: used, providers: providers, apps: apps, downloads: downloads)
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
    let use: ModelUse = session.private ? .private : .main
    guard session.sessionKind == .chat, let name = sources.models.model(for: use),
        let standard = sources.models.models.first(where: { $0.name == name })
    else { return nil }
    let used = sources.used(by: session).models.model(for: use)
    let own = used == name ? nil : sources.models.models.first { $0.name == used }
    let offered = modelPickList(for: use, from: sources, typed: "").groups.flatMap(\.rows)
    guard own != nil || offered.contains(where: { !$0.isChosen }) else { return nil }
    return ChatModelMenu(
        standard: modelShown(standard), standardName: name, isMain: !session.private,
        own: own.map(modelShown),
        canChange: session.state == .idle)
}

/// What the owner presses to set the model of one chat.
@MainActor @Observable public final class ChatModel {
    /// Writes a picked model into the settings, when they do not name it yet.
    public let adding: SetModelsPresses
    /// The act that sets the chat's model. None on a source that takes no
    /// act.
    public let set: ActControl<SessionSetModelParams, SessionSetModelReturns>?
    /// Whether the list of models is open, in place of the menu's entries.
    public private(set) var isListOpen = false
    /// What is typed in the list's search box.
    public var typed = ""
    /// Whether the chat waits for a model to be in the settings.
    @ObservationIgnored private var isWaiting = false
    @ObservationIgnored private let session: SessionId
    @ObservationIgnored private let loader: ReadLoader

    /// The presses of a chat drawn from a source with this loader and this
    /// act runner.
    public init(session: SessionId, acts: ActRunner?, loader: ReadLoader) {
        self.session = session
        self.loader = loader
        // It runs none of the steps the source would decide on.
        adding = SetModelsPresses(acts: acts, steps: nil, source: .main)
        set = acts?.control(for: Calls.sessionSetModel)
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

    /// The owner picked a model from the list. One the settings do not name
    /// is written there first, and the chat is given it only then. `standard`
    /// is the one that answers a chat with none of its own: picking it leaves
    /// the chat with none, so a new main model answers here too.
    public func pick(_ pick: ModelPick, standard: String?) async {
        closeList()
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

    /// The owner left the chat.
    public func leave() {
        adding.leave()
        set?.leave()
    }

    private func use(_ name: String?) async {
        await set?.press(SessionSetModelParams(session: session, model: name))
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
