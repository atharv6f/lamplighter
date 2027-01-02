// Whom words go to. A chat that a model on this Mac answered stays on this Mac
// until the owner gives it a model elsewhere, and what they press then says
// first whose that model is. All of it is worked out here from the models.

import LinkRecords
import Words

/// A model that isn't on this Mac, and whose it is.
public struct PaidModel: Sendable, Equatable {
    /// The model.
    public let model: RecordText
    /// The account it is in, when the service lists it.
    public let account: AccountTitle?

    /// Whom the words are sent to.
    var receiver: AccountTitle { account ?? SendingWords.someCompany }
}

/// The paid model that a pick gives a chat. None for a model on this Mac.
func paidModel(_ pick: ModelPick, _ sources: ModelSources) -> PaidModel? {
    switch pick {
    case .named(let name):
        guard let model = sources.models.models.first(where: { $0.name == name }) else {
            return nil
        }
        return paidModel(model, sources)
    case .ofAccount(let account, let name):
        let provider = sources.providers.first { $0.name == account }
        let label = provider?.models.first { $0.name == name }?.label
        return PaidModel(model: RecordText(label ?? name), account: provider?.title)
    case .onThisMac, .none:
        return nil
    }
}

/// The model as a paid one. None when it is on this Mac.
func paidModel(_ model: Model, _ sources: ModelSources) -> PaidModel? {
    guard !model.onThisMac else { return nil }
    return PaidModel(
        model: modelShown(model), account: account(of: model.name, sources.providers))
}

/// The account a model of the settings is in.
func account(of model: String, _ providers: [ModelProvider]) -> AccountTitle? {
    providers.first { $0.models.contains { $0.model == model } }?.title
}

extension ModelSources {
    /// The model that a run which starts on `own`, or else on the main model,
    /// is set to start on.
    func first(own: String?) -> Model? {
        let main = used(own: own).models.main
        return models.models.first { $0.name == main }
    }
}

extension Source {
    /// The paid model that reads what is sent in a chat next. None when what
    /// is said there stays on this Mac. A message goes into the run at work, which
    /// keeps to where it began whatever the main model is by now.
    public func paidModel(of session: SessionId) -> PaidModel? {
        guard let chat = store.sessions[session], !chat.keptHere else { return nil }
        let atWork = store.runs.values.first { $0.session == session && $0.endedAt == nil }
        guard let atWork else { return loader.paidModel(own: chat.model) }
        guard !atWork.keptHere else { return nil }
        let model = atWork.totals?.models.last ?? chat.model
        return loader.paidModel(own: model)
            ?? PaidModel(model: RecordText(model ?? ""), account: nil)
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

    /// The paid model that a new chat or job with this model of its own, or
    /// none, starts on. None when it starts on this Mac.
    public func paidModel(own: String?) -> PaidModel? {
        guard let sources = modelSources, let first = sources.first(own: own) else { return nil }
        return Core.paidModel(first, sources)
    }

    /// Whether a paid model is set up at all. Where none is, nothing needs to
    /// be said of what stays on this Mac.
    public var hasPaidModel: Bool {
        modelSources?.models.models.contains { !$0.onThisMac && $0.canAnswer } ?? false
    }
}

/// The words that say what is sent, and to whom.
public enum SendingWords {
    /// In place of an account the service does not list.
    static let someCompany = AccountTitle.words("the paid model's company")
    /// The no of a card that says it.
    public static let cancel: AppWords = "Cancel"

    /// Over a paid model picked for a chat that is on this Mac so far.
    public static func wholeChat(to paid: PaidModel) -> AccountLine {
        AccountLine(
            before: "The whole chat will be sent to ", account: paid.receiver, after: ".")
    }

    /// After the names of the things a message links or is about.
    public static func willBeSent(to paid: PaidModel) -> AccountLine {
        AccountLine(before: " will be sent to ", account: paid.receiver, after: ".")
    }

    /// In the box of a job's page.
    static func thisJob(to paid: PaidModel) -> AccountLine {
        AccountLine(before: "This job will be sent to ", account: paid.receiver, after: ".")
    }

    /// In the box of the memory page, with a fact open.
    static func thisMemory(to paid: PaidModel) -> AccountLine {
        AccountLine(before: "This memory will be sent to ", account: paid.receiver, after: ".")
    }

    /// In the box of a skill's page.
    static func thisSkill(to paid: PaidModel) -> AccountLine {
        AccountLine(before: "This skill will be sent to ", account: paid.receiver, after: ".")
    }

    /// Under the model of a job that ran on this Mac so far.
    public static func whatTheJobRead(to paid: PaidModel) -> AccountLine {
        AccountLine(
            before: "What this job has read and written will be sent to ",
            account: paid.receiver, after: ".")
    }

    /// Under a copy whose work was done on this Mac so far.
    public static func whatIsInTheCopy(to paid: PaidModel) -> AccountLine {
        AccountLine(
            before: "What is in this copy will be sent to ", account: paid.receiver, after: ".")
    }
}
