// A run that got no answer from a model, and what the owner can do about it:
// add credit, change the model, ask again, or, in a private chat, let a paid
// model answer, which sends the chat out and so says to whom first.

import LinkRecords
import Words

/// The chat's newest run, when it ended with no answer from a model.
public struct NoAnswer: Sendable, Equatable {
    /// The run.
    public let run: RunId
    /// Why no model answered.
    let trouble: RunTrouble
    /// The model asked last, by its name in the settings.
    let model: String?
    /// Whether the chat is a private one that can be made not private.
    let isPrivateChat: Bool
}

/// What the owner can do about it.
public struct NoAnswerOffers: Sendable, Equatable {
    /// The page where the model's company takes a payment, or shows how much
    /// of the owner's plan is used.
    public let creditPage: String?
    /// What opens it says.
    public let creditWords: AppWords
    /// The paid model a private chat can go to, once the owner says so.
    public let paid: PrivateOff?
    /// The model that answers once the chat's own is taken away, for a run
    /// that its own did not answer.
    public let standard: RecordText?
    /// Whether the models page is offered, to pick a model or add a key.
    public let changeModel: Bool
    /// Whether the same message can be tried again.
    public let tryAgain: Bool
}

/// The run as one that got no answer. None for one that ended for any other
/// reason, and in a session whose runs do not start from the owner's message.
func noAnswer(_ run: Run, session: Session) -> NoAnswer? {
    guard let trouble = run.trouble, RunTrouble.known.contains(trouble),
        [.chat, .coding, .review].contains(session.sessionKind)
    else { return nil }
    return NoAnswer(
        run: run.id, trouble: trouble, model: run.totals?.models.last,
        isPrivateChat: session.private && session.sessionKind == .chat)
}

/// What the owner can do, given the models as they are now.
func noAnswerOffers(_ ended: NoAnswer, _ sources: ModelSources, in session: Session)
    -> NoAnswerOffers
{
    if ended.isPrivateChat, let paid = privateOffer(sources.used(by: session))?.whenOff {
        // A model that was down may be up again by now.
        return NoAnswerOffers(
            creditPage: nil, creditWords: NoAnswerWords.addCredit, paid: paid,
            standard: nil, changeModel: false, tryAgain: true)
    }
    // The models page sets the main model, which does not answer here.
    let menu = chatModelMenu(session, sources)
    let standard = menu?.own == nil ? nil : menu?.standard
    let account = sources.providers.first { provider in
        provider.models.contains { $0.model != nil && $0.model == ended.model }
    }
    return NoAnswerOffers(
        creditPage: ended.trouble == .outOfCredit ? account?.creditPage : nil,
        creditWords: account?.isPlan == true ? PlanWords.usage : NoAnswerWords.addCredit, paid: nil,
        standard: standard, changeModel: standard == nil, tryAgain: ended.trouble != .noModel)
}

extension Source {
    /// What the owner can do about a run of one of its chats that got no
    /// answer. None until the models came.
    public func offers(for ended: NoAnswer, in session: SessionId) -> NoAnswerOffers? {
        guard let chat = store.sessions[session] else { return nil }
        return loader.modelSources.map { noAnswerOffers(ended, $0, in: chat) }
    }
}

extension ReadLoader {
    /// A model that a run names, by its plain name when the settings have it.
    public func modelName(_ name: String) -> RecordText {
        modelShown(named: name, in: state(Calls.modelList, ModelListParams()))
    }
}

/// The words under a run that got no answer.
public enum NoAnswerWords {
    /// Opens the page where the company takes a payment.
    public static let addCredit: AppWords = "Add credit"
    /// When the browser could not be opened.
    public static let notOpened: AppWords = "The page didn't open."
    /// Opens the models page.
    public static let changeModel: AppWords = "Change model"
    /// Sends the same message again.
    public static let tryAgain: AppWords = "Try again"
    /// Leaves a private chat private.
    public static let notNow: AppWords = "Not now"
    /// Before the name of the paid model that answers next.
    public static let use: AppWords = "Use "
    /// Before the paid model's name, over the press that uses it.
    public static let ifYouUse: AppWords = "If you use "

    /// After its name: whom the chat is sent to.
    public static func isSent(to account: AccountTitle?) -> AccountLine {
        AccountLine(
            before: ", the whole chat is sent to ", account: account ?? PrivateWords.someCompany,
            after: ".")
    }
}
