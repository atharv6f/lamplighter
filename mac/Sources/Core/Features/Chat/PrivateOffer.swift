// Private is a switch on one chat: while it is on, a model on this Mac
// answers. What the switch can do is worked out here from the models: it is
// offered wherever a model on this Mac can answer, whatever the main and the
// backup model are, so an owner finds it in the same place in every chat.

import LinkRecords
import Words

/// What the Private switch can do, given the owner's models.
public struct PrivateOffer: Sendable, Equatable {
    /// The model that answers while Private is on. None when no model is on
    /// this Mac.
    public let model: RecordText?
    /// What picking that model for private chats does, when the settings
    /// have none for them yet.
    public let toSet: ModelPick?
    /// What turning Private off means for a chat. None when no paid model
    /// would answer it.
    public let whenOff: PrivateOff?

    /// Whether the switch is drawn. One that is on stays, so the owner can
    /// always turn it off.
    public func isDrawn(isOn: Bool) -> Bool { isOn || model != nil }
}

/// Who gets a chat whose Private is turned off.
public struct PrivateOff: Sendable, Equatable {
    /// The paid model that may answer then.
    public let model: RecordText
    /// The account it is in, when the service lists it.
    public let account: AccountTitle?
    /// Whether it answers only when the main model, which is on this Mac,
    /// cannot finish.
    public let onlyAsBackup: Bool
}

/// The offer from what the service says of the models.
func privateOffer(_ sources: ModelSources) -> PrivateOffer {
    let models = sources.models
    let off = whenPrivateIsOff(sources)
    if let set = models.models.first(where: { $0.name == models.private && $0.canAnswer }) {
        return PrivateOffer(model: modelShown(set), toSet: nil, whenOff: off)
    }
    let found = modelsOnThisMac(sources).first
    return PrivateOffer(model: found?.name, toSet: found?.pick, whenOff: off)
}

/// The paid model that answers once Private is off. None when none would.
private func whenPrivateIsOff(_ sources: ModelSources) -> PrivateOff? {
    let models = sources.models
    let uses = [models.main, models.backup].compactMap { name in
        models.models.first { $0.name == name && $0.canAnswer }
    }
    return uses.first { !$0.onThisMac }.map { paid in
        PrivateOff(
            model: modelShown(paid), account: account(of: paid.name, sources.providers),
            onlyAsBackup: uses.first?.onThisMac == true)
    }
}

/// The account a model of the settings is in.
func account(of model: String, _ providers: [ModelProvider]) -> AccountTitle? {
    providers.first { $0.models.contains { $0.model == model } }?.title
}

/// The Private switch in a chat's message box.
public struct ChatPrivateSwitch: Sendable, Equatable {
    /// Whether the chat is private.
    public let isOn: Bool
    /// Whether it can be turned now: not while a run works or a message
    /// waits, since that message was sent as the chat stood then.
    public let canTurn: Bool
    /// The model that answers while it is on, drawn under the message box.
    public let using: RecordText?
    /// Whether that is the chat's own model.
    public let isOwn: Bool
}

/// The switch of a chat. None where no model on this Mac can answer, and in
/// a session that is no plain chat: a job and a coding chat are private or
/// not from their start.
func chatPrivateSwitch(_ session: Session, _ sources: ModelSources) -> ChatPrivateSwitch? {
    let used = sources.used(by: session)
    let offer = privateOffer(used)
    guard session.sessionKind == .chat, offer.isDrawn(isOn: session.private) else { return nil }
    return ChatPrivateSwitch(
        isOn: session.private, canTurn: session.state == .idle,
        using: session.private ? offer.model : nil,
        isOwn: used.models.private != nil && used.models.private == session.model)
}

extension Source {
    /// The Private switch of one of its chats, as it stands now.
    public func privateSwitch(of session: SessionId) -> ChatPrivateSwitch? {
        guard let chat = store.sessions[session], let sources = loader.modelSources else {
            return nil
        }
        return chatPrivateSwitch(chat, sources)
    }

    /// What Private can do in one of its chats now.
    public func privateOffer(of session: SessionId) -> PrivateOffer? {
        modelSources(of: session).map(Core.privateOffer)
    }
}

extension ReadLoader {
    /// What the service says of the models, once the settings' own came. The
    /// other three are taken as they stand: an app that is slow to answer
    /// holds up nothing.
    var modelSources: ModelSources? {
        guard let models = state(Calls.modelList, ModelListParams()).answer else { return nil }
        return ModelSources(
            models: models,
            providers: state(Calls.modelProviders, ModelProvidersParams()).answer?.providers ?? [],
            apps: state(Calls.modelOnApps, ModelOnAppsParams()).answer?.apps,
            downloads: state(Calls.modelDownloads, ModelDownloadsParams()).answer?.downloads ?? [],
            tests: state(Calls.modelTests, ModelTestsParams()).answer?.tests ?? [])
    }

    /// What the Private switch can do now.
    public var privateOffer: PrivateOffer? { modelSources.map(Core.privateOffer) }

    /// Whether a Private switch is drawn where a chat, a job or a fact is
    /// made.
    public func drawsPrivate(isOn: Bool) -> Bool {
        privateOffer?.isDrawn(isOn: isOn) ?? false
    }
}

/// The words of the Private switch.
public enum PrivateWords {
    /// The switch.
    public static let title: AppWords = "Private"
    /// Over the card that asks before it is turned off.
    public static let turnOffTitle: AppWords = "Turn off Private?"
    /// The card's yes.
    public static let turnOff: AppWords = "Turn off"
    /// The card's no.
    public static let cancel: AppWords = "Cancel"
    /// Before the name of the model that answers, under the message box.
    public static let using: AppWords = "Using "
    /// After it.
    public static let onThisMac: AppWords = " on this Mac"

    /// In place of an account the service does not list.
    static let someCompany = AccountTitle.words("the paid model's company")

    /// What turning it off sends out, and to whom.
    public static func sent(_ off: PrivateOff) -> AccountLine {
        AccountLine(
            before: off.onlyAsBackup
                ? "If the main model can't finish, the whole chat will be sent to "
                : "The whole chat will be sent to ",
            account: off.account ?? someCompany, after: ".")
    }
}
