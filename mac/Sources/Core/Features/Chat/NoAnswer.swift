// A run that got no answer from a model, and what the owner can do about it:
// add credit, change the model, ask again, or let another model answer. A paid
// one never takes over a chat on this Mac by itself: the owner is told first
// whom the chat is sent to.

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
    /// Whether it is a chat kept on this Mac, which can be sent out.
    let isKeptChat: Bool
    /// The job, when a run of a job got no answer. Trying again runs the job
    /// anew, on the job's own model, so another model is given to the job.
    let job: JobId?
}

/// What the owner can do about it, besides trying again: a model that was down
/// may be up by now, and a key or credit may be there.
public struct NoAnswerOffers: Sendable, Equatable {
    /// The page where the model's company takes a payment, or shows how much
    /// of the owner's plan is used.
    public let creditPage: String?
    /// What opens it says.
    public let creditWords: AppWords
    /// Another model that can answer. For a chat on this Mac it may be a paid
    /// one, once the owner says so.
    public let other: OtherModel?
    /// Where another model is picked or a key added: the models page, or a
    /// job's form.
    public let changeModel: Route?
}

/// Another model for a chat whose own, or the main one, gave no answer.
public struct OtherModel: Sendable, Equatable {
    /// The model.
    public let model: RecordText
    /// Its name in the settings. None for the main model, which answers once
    /// the chat's own is taken away.
    let own: String?
    /// Whom the chat is sent to, for a chat on this Mac and a paid model.
    public let sentTo: PaidModel?
}

/// The run as one that got no answer. None for one that ended for any other
/// reason, and in a session whose runs do not start from the owner's message.
func noAnswer(_ run: Run, session: Session) -> NoAnswer? {
    guard let trouble = run.trouble, RunTrouble.known.contains(trouble),
        [.chat, .coding, .review, .job].contains(session.sessionKind),
        // A rehearsal is not run again. The job's page starts a new one.
        session.job?.rehearsal != true
    else { return nil }
    // What the owner writes under a job's run goes on as a chat does.
    let isOfAJob = session.sessionKind == .job && run.trigger != .message
    return NoAnswer(
        run: run.id, trouble: trouble, model: run.totals?.models.last,
        isKeptChat: session.keptHere && !isOfAJob
            && [.chat, .job].contains(session.sessionKind),
        job: isOfAJob ? session.job?.job : nil)
}

/// What the owner can do, given the models as they are now.
func noAnswerOffers(_ ended: NoAnswer, _ sources: ModelSources, in session: Session)
    -> NoAnswerOffers
{
    let other = otherModel(ended, sources, in: session)
    if other?.sentTo != nil {
        return NoAnswerOffers(
            creditPage: nil, creditWords: NoAnswerWords.addCredit, other: other,
            changeModel: nil)
    }
    let account = sources.providers.first { provider in
        provider.models.contains { $0.model != nil && $0.model == ended.model }
    }
    return NoAnswerOffers(
        creditPage: ended.trouble == .outOfCredit ? account?.creditPage : nil,
        creditWords: account?.isPlan == true ? PlanWords.usage : NoAnswerWords.addCredit,
        other: other,
        changeModel: whereAModelIsPicked(ended, sources, other: other))
}

/// Where the owner picks another model. None once one is offered: the models
/// page sets the main model, which does not answer there. A job's form has
/// models to pick from only when another can answer.
private func whereAModelIsPicked(
    _ ended: NoAnswer, _ sources: ModelSources, other: OtherModel?
) -> Route? {
    guard let job = ended.job else { return other == nil ? .settings(.models) : nil }
    let another = sources.models.models.contains { $0.canAnswer && $0.name != ended.model }
    return another ? .jobEdit(job) : .settings(.models)
}

/// The model to offer in place of the one that did not answer: the main one
/// for a chat with its own, and for a chat on this Mac also a paid backup.
private func otherModel(_ ended: NoAnswer, _ sources: ModelSources, in session: Session)
    -> OtherModel?
{
    guard ended.job == nil else { return nil }
    let models = sources.models
    let answers = sources.used(by: session).models.main
    let main = models.models.first { $0.name == models.main && $0.canAnswer }
    if let main, main.name != answers, ended.isKeptChat || !session.keptHere {
        let sentTo = ended.isKeptChat ? paidModel(main, sources) : nil
        return OtherModel(model: modelShown(main), own: nil, sentTo: sentTo)
    }
    guard ended.isKeptChat,
        let backup = models.models.first(where: { $0.name == models.backup && $0.canAnswer }),
        let paid = paidModel(backup, sources)
    else { return nil }
    return OtherModel(model: paid.model, own: backup.name, sentTo: paid)
}

extension Source {
    /// A run of one of its chats or jobs that got no answer from a model. None
    /// for a run that ended in another way.
    public func noAnswer(_ run: RunId) -> NoAnswer? {
        guard let ended = store.runs[run], let chat = store.sessions[ended.session] else {
            return nil
        }
        return Core.noAnswer(ended, session: chat)
    }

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
    /// Leaves the chat on this Mac.
    public static let notNow: AppWords = "Not now"
    /// Before the name of the paid model that answers next.
    public static let use: AppWords = "Use "
    /// Before the paid model's name, over the press that uses it.
    public static let ifYouUse: AppWords = "If you use "

    /// After its name: whom the chat is sent to.
    public static func isSent(to paid: PaidModel) -> AccountLine {
        AccountLine(
            before: ", the whole chat is sent to ", account: paid.receiver, after: ".")
    }
}
