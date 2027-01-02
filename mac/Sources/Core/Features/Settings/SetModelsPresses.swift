// What the owner presses on the models page: a model for a use, the removal
// of an account, and what can be done with a model on this Mac. Which list is
// open and what is typed in it are kept here too, since the page's value is
// made from them.

import LinkRecords
import Observation

/// The models page's presses, kept while the page is open.
@MainActor @Observable public final class SetModelsPresses {
    /// The source that drew the page, for its steps.
    public let source: StepSource
    /// The use whose list is open.
    public private(set) var picking: ModelUse?
    /// What is typed in the open list's search box.
    public var typed = ""
    /// The name of the account just added, until the owner says whether its newest model
    /// becomes the main one.
    public private(set) var added: String?

    /// The act that gives a use a model the settings name. Each of these acts
    /// is none on a source that takes no act.
    public let assign: ActControl<ModelAssignParams, ModelAssignReturns>?
    /// The act that gives a use a model on this Mac.
    public let assignFromApp: ActControl<ModelAssignFromAppParams, ModelAssignFromAppReturns>?
    /// The act that gives a use a model of an account.
    public let assignFromAccount:
        ActControl<ModelAssignFromProviderParams, ModelAssignFromProviderReturns>?
    /// The act that starts a failed download again.
    public let download: ActControl<ModelDownloadParams, ModelDownloadReturns>?
    /// The act that stops a download.
    public let cancelDownload: ActControl<ModelCancelDownloadParams, ModelCancelDownloadReturns>?
    /// The act that deletes a downloaded model.
    public let deleteFile: ActControl<ModelDeleteFileParams, ModelDeleteFileReturns>?
    /// The act that starts a model's test.
    public let test: ActControl<ModelTestParams, ModelTestReturns>?
    /// The act that stops one.
    public let stopTest: ActControl<ModelStopTestParams, ModelStopTestReturns>?
    /// The model whose test results are open.
    public private(set) var testOpen: ModelOnThisMac?
    /// The act pressed last. Only its answer is drawn, so a refusal does not
    /// stay under a press that worked.
    public private(set) var last: SetModelsAct?
    /// The model whose Delete asks for its second press.
    public private(set) var deleting: String?
    @ObservationIgnored private var accounts: [String: ModelAccountPresses] = [:]
    @ObservationIgnored private let newAccount: (Step) -> ModelAccountPresses

    /// The presses of a page drawn from a source with this act runner and
    /// this step runner.
    public init(acts: ActRunner?, steps: StepRunner?, source: StepSource) {
        self.source = source
        assign = acts?.control(for: Calls.modelAssign)
        assignFromApp = acts?.control(for: Calls.modelAssignFromApp)
        assignFromAccount = acts?.control(for: Calls.modelAssignFromProvider)
        download = acts?.control(for: Calls.modelDownload)
        cancelDownload = acts?.control(for: Calls.modelCancelDownload)
        deleteFile = acts?.control(for: Calls.modelDeleteFile)
        test = acts?.control(for: Calls.modelTest)
        stopTest = acts?.control(for: Calls.modelStopTest)
        newAccount = { ModelAccountPresses($0, acts: acts, steps: steps, source: source) }
    }

    /// The controls of one account's row, by its name. They are made when the
    /// row is first drawn, and kept.
    func account(_ name: String) -> ModelAccountPresses {
        if let made = accounts[name] { return made }
        let made = newAccount(name == ChatGptPlan.name ? .chatGptSignOut : .secretRemove)
        accounts[name] = made
        return made
    }

    /// The owner pressed "Change" or "Choose": the use's list opens, or
    /// closes when it is the one open.
    public func flipList(of use: ModelUse) {
        picking = picking == use ? nil : use
        typed = ""
    }

    /// The list closes with nothing picked.
    public func closeList() {
        picking = nil
        typed = ""
    }

    /// The owner picked a model in the open list, with the models' mark as
    /// the page drew it.
    public func pick(
        _ pick: ModelPick, shownRev: Rev, stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        guard let use = picking else { return }
        closeList()
        await give(use, pick, shownRev, stillAsShown)
    }

    /// An account was added. What its row said of an earlier removal goes.
    public func accountAdded(_ name: String) {
        accounts[name] = nil
        added = name
    }

    /// The owner answered whether the added account's newest model becomes
    /// the main one: `pick` is that model, or nil for "Not now".
    public func answerNewest(
        _ pick: ModelPick?, shownRev: Rev, stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        added = nil
        guard let pick else { return }
        await give(.main, pick, shownRev, stillAsShown)
    }

    /// Gives a use a model, with the models' mark as the page drew it. With
    /// no use, a model is only written into the settings, which a named one
    /// is in already.
    func give(
        _ use: ModelUse?, _ pick: ModelPick, _ rev: Rev,
        _ stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        switch pick {
        case .named(let name):
            guard let use else { return }
            last = .assign
            await assign?.press(
                ModelAssignParams(use: use, model: name, rev: rev), stillAsShown: stillAsShown)
        case .none:
            guard let use else { return }
            last = .assign
            await assign?.press(
                ModelAssignParams(use: use, model: nil, rev: rev), stillAsShown: stillAsShown)
        case .onThisMac(let app, let name):
            last = .assignFromApp
            await assignFromApp?.press(
                ModelAssignFromAppParams(use: use, app: app, name: name, rev: rev),
                stillAsShown: stillAsShown)
        case .ofAccount(let account, let name):
            last = .assignFromAccount
            await assignFromAccount?.press(
                ModelAssignFromProviderParams(
                    use: use, provider: account, name: name, rev: rev),
                stillAsShown: stillAsShown)
        }
    }

    /// The name in the settings of the model on this Mac, or of an account,
    /// that the last act wrote there.
    var addedName: String? {
        switch last {
        case .assignFromApp?: assignFromApp?.result?.model
        case .assignFromAccount?: assignFromAccount?.result?.model
        case .assign?, .download?, .cancelDownload?, .deleteFile?, .test?, .stopTest?, nil: nil
        }
    }

    /// Whether the last act gave a use its model.
    public var isGiven: Bool { giving == .done }

    /// Whether the last act ended without giving the model that was picked.
    var isTurnedDown: Bool { giving.map { $0.isAtAnEnd && $0 != .done } ?? false }

    /// Whether a use, or the settings, still wait for the model that was
    /// picked, also while a card asks about it.
    public var isGiving: Bool { giving?.isAtAnEnd == false }

    /// The state of the last act, when it was one that gives a model.
    private var giving: ActState? {
        switch last {
        case .assign?: assign?.state
        case .assignFromApp?: assignFromApp?.state
        case .assignFromAccount?: assignFromAccount?.state
        case .download?, .cancelDownload?, .deleteFile?, .test?, .stopTest?, nil: nil
        }
    }

    /// The owner pressed "Try again" on a failed download.
    public func downloadAgain(repo: String, file: String) async {
        last = .download
        await download?.press(ModelDownloadParams(repo: repo, file: file))
    }

    /// The owner pressed "Cancel" on a download.
    public func cancel(_ name: String) async {
        last = .cancelDownload
        await cancelDownload?.press(ModelCancelDownloadParams(name: name))
    }

    /// The owner pressed "Delete" on a model: its card asks for the second
    /// press, since only another download brings the model back.
    public func askDelete(_ name: String) {
        deleting = name
    }

    /// The card's other control: nothing is deleted.
    public func keepFile() {
        deleting = nil
    }

    /// The card's second press.
    public func delete() async {
        guard let name = deleting else { return }
        deleting = nil
        last = .deleteFile
        await deleteFile?.press(ModelDeleteFileParams(name: name))
    }

    /// The owner opened a model's test results.
    public func openTest(of model: ModelOnThisMac) {
        testOpen = model
    }

    /// The owner closed them.
    public func closeTest() {
        testOpen = nil
    }

    /// The owner pressed "Test", or "Test again" on the results, which close:
    /// the model's row says how far the new test is.
    public func startTest(of model: ModelOnThisMac) async {
        testOpen = nil
        last = .test
        await test?.press(ModelTestParams(app: model.app, name: model.name))
    }

    /// The owner pressed "Stop" on a test.
    public func endTest(of model: ModelOnThisMac) async {
        last = .stopTest
        await stopTest?.press(ModelStopTestParams(app: model.app, name: model.name))
    }

    /// The owner pressed "Remove" on an account: its card asks for the second
    /// press.
    public func askRemove(_ name: String) {
        account(name).remove.ask()
    }

    /// The card's other control: the account stays.
    public func keepAccount(_ name: String) {
        account(name).remove.cancel()
    }

    /// The card's second press: the key or the sign-in is taken out of the
    /// Keychain, then the service is told, by name.
    public func removeAccount(_ name: String) async {
        let row = account(name)
        await row.remove.confirm(
            name == ChatGptPlan.name ? [] : [.name(name, from: [name])])
        guard case .ended(let outcome) = row.remove.stage else { return }
        await row.tell?.stepEnded(outcome, tell: SecretTookParams(name: name))
        if case .done = outcome, added == name { added = nil }
    }

    /// The owner pressed the control that tells the service of a removal it
    /// was not told of.
    public func tellNow(_ name: String) async {
        await account(name).tell?.tellNow()
    }

    /// The owner left the page.
    public func leave() {
        assign?.leave()
        assignFromApp?.leave()
        assignFromAccount?.leave()
        download?.leave()
        cancelDownload?.leave()
        deleteFile?.leave()
        test?.leave()
        stopTest?.leave()
    }
}

/// The mark of the models as a page drew them, which every change of a use
/// carries, and whether it still holds when the change is confirmed.
@MainActor public struct ModelsMark {
    /// The mark.
    public let rev: Rev
    /// Whether the models are still as the page drew them.
    public let stillAsShown: @MainActor () -> Bool

    /// The mark the source's loader holds now, or nil before the models came.
    public init?(_ loader: ReadLoader) {
        guard case .loaded(let answer) = loader.state(Calls.modelList, ModelListParams())
        else { return nil }
        let rev = answer.rev
        self.rev = rev
        stillAsShown = {
            guard case .loaded(let now) = loader.state(Calls.modelList, ModelListParams())
            else { return false }
            return now.rev == rev
        }
    }
}

/// One of the page's acts.
public enum SetModelsAct: Sendable, Equatable {
    /// Give a use a model the settings name.
    case assign
    /// Give it a model on this Mac.
    case assignFromApp
    /// Give it a model of an account.
    case assignFromAccount
    /// Start a download again.
    case download
    /// Stop a download.
    case cancelDownload
    /// Delete a downloaded model.
    case deleteFile
    /// Test a model.
    case test
    /// Stop its test.
    case stopTest
}

/// The controls of one account's row.
@MainActor final class ModelAccountPresses {
    /// "Remove", after its card.
    let remove: SettingsStepPress
    /// Telling the service after the removal.
    let tell: TellAfterStep<SecretTookParams, SecretTookReturns>?

    /// `step` takes the account out.
    init(_ step: Step, acts: ActRunner?, steps: StepRunner?, source: StepSource) {
        remove = SettingsStepPress(step, steps: steps, from: source)
        tell = acts.map { TellAfterStep(runner: $0, call: Calls.secretTook) }
    }
}
