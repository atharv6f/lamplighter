// The menu beside the send button: which model answers, how much it thinks
// and how long its answers are. It is worked out here for a chat, and for one
// not yet started.

import LinkRecords
import Words

/// The menu as it is drawn, and the name on its button.
public struct AnswerMenu: Sendable, Equatable {
    /// The model that answers, which the button names. Nil while the one set
    /// can't, and another is there to pick.
    public let model: RecordText?
    /// The models to pick from. Nil where another cannot be picked at all, as
    /// in a chat that works on a repository.
    public let list: ModelPickList?
    /// Whether another can be picked now: not while a run works.
    public let canPick: Bool
    /// The name in the settings of the one a chat with none of its own uses.
    public let standardName: String?
    /// How much the model can be told to think. Empty for one with no choice.
    public let levels: [Thinking]
    /// How the answers are, as the menu marks them.
    public let how: HowAnswered
    /// What "Use for new chats" would save. Nil when new chats are so already.
    public let forNewChats: ForNewChats?
}

/// How much a model thinks, and how long it answers.
public struct HowAnswered: Sendable, Equatable {
    /// How much it thinks.
    public var thinking: Thinking
    /// How long its answers are.
    public var answers: AnswerStyle

    /// The two together.
    public init(thinking: Thinking, answers: AnswerStyle) {
        self.thinking = thinking
        self.answers = answers
    }
}

/// What new chats are to start with. Each part is nil where they do already.
public struct ForNewChats: Sendable, Equatable {
    /// The main model, by its name in the settings.
    public let model: String?
    /// How much it thinks.
    public let thinking: Thinking?
    /// How long its answers are.
    public let answers: AnswerStyle?
}

/// What a menu is made for.
struct AnswerMenuInputs {
    /// The models, as the settings have them.
    let sources: ModelSources
    /// The models as this chat uses them.
    let used: ModelSources
    /// The model that answers in place of the main one, while that is away.
    var standIn: Model? = nil
    /// What the chat was set to, or what the owner has just picked.
    let how: HowAnswered
    /// What new chats start with.
    let defaults: HowAnswered?
    /// Whether the chat can have another model, now or once its run is over.
    var takesModel = true
    var canPick = true
    /// The names of the models that the owner's other chats use, the most used
    /// first.
    var mostUsed: [String] = []
    /// What is typed in the menu's search box.
    var typed = ""
}

/// The menu. None before a model can answer, or is on its way.
func answerMenu(_ inputs: AnswerMenuInputs) -> AnswerMenu? {
    let sources = inputs.sources
    guard let name = inputs.used.models.main,
        let model = sources.models.models.first(where: { $0.name == name })
    else { return nil }
    let everyModel = answerModels(chosen: name, mostUsed: inputs.mostUsed, sources)
    let answering = inputs.standIn ?? model
    let isNamed = answering.canAnswer || sources.isOnItsWay(answering)
    // Set-up's first settings name a model before the owner has any.
    guard isNamed || everyModel.hasAnother(than: name) else { return nil }
    let list =
        inputs.typed.contains { !$0.isWhitespace }
        ? modelPickList(for: .main, from: inputs.used, typed: inputs.typed) : everyModel
    let levels = answering.thinking.filter { AnswerMenuWords.thinkingLevel.known($0) != nil }
    return AnswerMenu(
        model: isNamed ? modelShown(answering) : nil, list: inputs.takesModel ? list : nil,
        canPick: inputs.canPick, standardName: sources.models.main, levels: levels,
        how: HowAnswered(
            thinking: thinkingUsed(inputs.how.thinking, by: levels), answers: inputs.how.answers),
        forNewChats: forNewChats(name, inputs))
}

extension ModelSources {
    /// Whether the model is being downloaded.
    fileprivate func isOnItsWay(_ model: Model) -> Bool {
        downloads.contains { $0.model == model.name && $0.state != .failed }
    }
}

extension ModelPickList {
    /// Whether it has a model besides this one of the settings.
    fileprivate func hasAnother(than name: String) -> Bool {
        groups.contains { $0.rows.contains { $0.pick != .named(name) } }
    }
}

/// What a model does when told to think so much: the same, or the nearest
/// level under it that it has. The service goes by the same rule.
func thinkingUsed(_ asked: Thinking, by levels: [Thinking]) -> Thinking {
    if levels.contains(asked) { return asked }
    if asked == .max, levels.contains(.deep) { return .deep }
    return .normal
}

/// What the owner chose for this chat is saved, and not what its model made
/// of it: another model may think as much as they asked.
private func forNewChats(_ model: String, _ inputs: AnswerMenuInputs) -> ForNewChats? {
    guard let defaults = inputs.defaults else { return nil }
    let how = inputs.how
    let new = ForNewChats(
        model: model == inputs.sources.models.main ? nil : model,
        thinking: how.thinking == defaults.thinking ? nil : how.thinking,
        answers: how.answers == defaults.answers ? nil : how.answers)
    return new.model == nil && new.thinking == nil && new.answers == nil ? nil : new
}

extension Source {
    /// The menu in a chat's message box. `picked` is what the owner has just
    /// picked there and the service has not confirmed.
    public func answerMenu(of session: SessionId, picked: HowPicked, typed: String) -> AnswerMenu? {
        guard let chat = store.sessions[session], let sources = menuSources else { return nil }
        return Core.answerMenu(
            AnswerMenuInputs(
                sources: sources, used: sources.used(by: chat),
                how: picked.over(HowAnswered(thinking: chat.thinking, answers: chat.answers)),
                defaults: loader.newChatsAnswered, takesModel: chat.sessionKind == .chat,
                canPick: chat.state == .idle,
                mostUsed: mostUsedModels(
                    Array(store.sessions.values), sources, besides: session),
                typed: typed))
    }

    /// The menu in the message box of a chat not yet started.
    public func answerMenu(own: String?, picked: HowPicked, typed: String) -> AnswerMenu? {
        guard let sources = menuSources else { return nil }
        let defaults = loader.newChatsAnswered
        let normal = HowAnswered(thinking: .normal, answers: .normal)
        let used = sources.used(own: own)
        let keptHere = store.status?.keepHere == true
        return Core.answerMenu(
            AnswerMenuInputs(
                sources: sources, used: used,
                standIn: sources.standIn(for: used.models.main, keptHere: keptHere),
                how: picked.over(defaults ?? normal), defaults: defaults,
                mostUsed: mostUsedModels(Array(store.sessions.values), sources), typed: typed))
    }

    /// The models, where a chat can be given one.
    private var menuSources: ModelSources? {
        store.facts?.offers("chat_model") == true ? loader.modelSources : nil
    }
}

/// The models by how many of these chats each answers, the most first. A chat
/// with none of its own is answered by the main model. Of two used as much, the
/// one with the newest chat comes first. The chat whose menu is open, `open`, is
/// not counted, or a pick in it could move the rows under the pointer.
func mostUsedModels(
    _ sessions: [Session], _ sources: ModelSources, besides open: SessionId? = nil
) -> [String] {
    var used: [String: (chats: Int, last: Time)] = [:]
    for session in sessions where session.sessionKind == .chat && session.id != open {
        guard let name = sources.used(by: session).models.main else { continue }
        let before = used[name]
        used[name] = (
            (before?.chats ?? 0) + 1, max(before?.last ?? session.lastAt, session.lastAt)
        )
    }
    return used.sorted { ($0.value.chats, $0.value.last) > ($1.value.chats, $1.value.last) }
        .map(\.key)
}

extension ModelSources {
    /// The model that answers a new chat while the main model, which it would
    /// start on, is away. A chat with a model of its own waits for that one.
    /// `keptHere` says that all work is kept on this Mac.
    func standIn(for name: String?, keptHere: Bool) -> Model? {
        guard name == models.main, models.listed(name)?.isAway == true else { return nil }
        return models.listed(keptHere ? models.privateNow : models.answersNow)
    }
}

extension ReadLoader {
    /// How the answers in new chats are. None before the settings came.
    var newChatsAnswered: HowAnswered? {
        state(Calls.settingsGet, SettingsGetParams()).answer.map {
            HowAnswered(
                thinking: $0.settings.defaultThinking, answers: $0.settings.defaultAnswers)
        }
    }
}

/// The words of the menu.
public enum AnswerMenuWords {
    /// What VoiceOver calls the button.
    public static let button: AppWords = "Model"
    /// On the button while the model that is set can't answer.
    public static let choose: AppWords = "Choose a model"
    /// Over the levels.
    public static let thinking: AppWords = "Thinking"
    /// Over the lengths.
    public static let answers: AppWords = "Answers"
    /// Makes new chats start as this one is.
    public static let useForNewChats: AppWords = "Use for new chats"

    /// Each level.
    public static let thinkingLevel = WordTable<Thinking>([
        .quick: "Quick",
        .normal: "Normal",
        .deep: "Deep",
        .max: "Max",
    ])
    /// Each length.
    public static let answerStyle = WordTable<AnswerStyle>([
        .short: "Short",
        .normal: "Normal",
        .explain: "Explain",
    ])
}
