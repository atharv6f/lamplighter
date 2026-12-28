// Signing in to the owner's ChatGPT plan: a page in the browser, which the
// step opens and waits for, then telling the service, which asks OpenAI what
// the plan may use. OpenAI's own rules for this say what the app shows:
// https://developers.openai.com/siwc/ui-ux-guidelines

import LinkRecords
import Observation
import Words

/// Where the sign-in is.
public enum PlanSignInStage: Sendable, Equatable {
    /// Nothing was pressed, or the owner canceled.
    case ready
    /// ChatGPT's page is open in the browser.
    case inBrowser
    /// The service checks the sign-in.
    case checking
    /// It did not work, with why when the step says.
    case failed(StepOutcome)
    /// The service could not use the sign-in.
    case notUsable
    /// The sign-in is saved, and the service was not told of it.
    case notTold
    /// The owner is signed in, for the first time in this app.
    case welcome
    /// The account is there.
    case added

    /// Whether the row that signs in says what it waits for.
    public var isWaiting: Bool {
        switch self {
        case .inBrowser, .checking, .notTold, .added: true
        case .ready, .failed, .notUsable, .welcome: false
        }
    }

    /// Whether the owner waits, so nothing else can be started.
    var isBusy: Bool { self == .inBrowser || self == .checking }
}

/// The presses of a sign-in to a ChatGPT plan, kept while its page is open.
@MainActor @Observable public final class PlanSignInPresses {
    /// Where the sign-in is.
    public private(set) var stage: PlanSignInStage
    @ObservationIgnored private let step: SettingsStepPress
    @ObservationIgnored private let tell: TellAfterStep<SecretTookParams, SecretTookReturns>?
    @ObservationIgnored private let switches: AppSwitches
    @ObservationIgnored private var isCanceled = false

    /// The presses of a page drawn from a source with this act runner and
    /// this step runner. A picture is drawn at a later stage than the first.
    public init(
        acts: ActRunner?, steps: StepRunner?, source: StepSource, switches: AppSwitches,
        stage: PlanSignInStage = .ready
    ) {
        self.stage = stage
        self.switches = switches
        step = SettingsStepPress(.chatGptSignIn, steps: steps, from: source)
        tell = acts.map { TellAfterStep(runner: $0, call: Calls.secretTook) }
    }

    /// The owner pressed "Continue with ChatGPT". Returns once the browser is
    /// done and the service has checked the sign-in.
    public func signIn() async {
        guard !stage.isBusy else { return }
        stage = .inBrowser
        isCanceled = false
        await step.run([])
        guard case .ended(let outcome) = step.stage else {
            // No step runner, as in a picture.
            stage = .ready
            return
        }
        guard case .done = outcome else {
            stage = isCanceled ? .ready : .failed(outcome)
            return
        }
        // Signed in, even when "Cancel" was pressed as it ended.
        stage = .checking
        await tell?.stepEnded(outcome, tell: SecretTookParams(name: ChatGptPlan.name))
        checked()
    }

    /// The owner pressed "Cancel" while the browser is open, or closed the
    /// page.
    public func cancel() async {
        isCanceled = true
        await step.stop()
    }

    /// The owner pressed the control that tells the service of a sign-in it
    /// was not told of.
    public func tellNow() async {
        stage = .checking
        await tell?.tellNow()
        checked()
    }

    /// The owner read that the plan is in use. It is said once.
    public func gotIt() {
        guard stage == .welcome else { return }
        switches.set(.sawPlanWelcome, to: true)
        stage = .added
    }

    private func checked() {
        guard let tell, !tell.notToldYet, tell.act.state == .done,
            let secret = tell.act.result?.secret, secret.set
        else {
            stage = .notTold
            return
        }
        if secret.works == false {
            stage = .notUsable
        } else {
            stage = switches.value(of: .sawPlanWelcome) ? .added : .welcome
        }
    }
}

/// The words of the sign-in, and of a plan in use.
public enum PlanWords {
    /// Opens ChatGPT's page. OpenAI gives these words.
    public static let signIn: AppWords = "Continue with ChatGPT"
    /// Under it: what the owner agrees to by pressing it.
    public static let agree: AppWords = "Chats and jobs will use your ChatGPT Plus or Pro plan"
    /// While the page is open.
    public static let inBrowser: AppWords = "Finish signing in to ChatGPT in your browser"
    /// Stops waiting for it.
    public static let cancel: AppWords = "Cancel"
    /// The step said nothing of why.
    public static let failed: AppWords = "Couldn't sign in to ChatGPT"
    /// The sign-in is saved and the service was not told.
    public static let notTold: AppWords =
        "You're signed in, but Lamplighter hasn't checked it."

    /// Over the note after the first sign-in. OpenAI gives these words.
    public static let welcome: AppWords = "You're using your ChatGPT plan"
    /// The note.
    public static let welcomeNote: AppWords = "Chats and jobs count toward your plan's limits."
    /// Closes it.
    public static let gotIt: AppWords = "Got it"

    /// Under the message box of a chat that uses the plan.
    public static let using: AppWords = "Using ChatGPT plan"
    /// Opens OpenAI's page about how much of the plan is used.
    public static let usage: AppWords = "Manage usage"
}

/// OpenAI's page about how much of the plan is used, when the main model is
/// one of the plan's. None otherwise.
func planUsagePage(_ sources: ModelSources) -> String? {
    guard let main = sources.models.mainModel?.name else { return nil }
    return sources.providers.first { provider in
        provider.isPlan && provider.models.contains { $0.model == main }
    }?.creditPage
}

extension Source {
    /// The page about the plan's usage, for a chat that uses the plan. A
    /// private chat never does.
    public func planUsagePage(of session: SessionId) -> String? {
        guard let chat = store.sessions[session], !chat.private else { return nil }
        return modelSources(of: session).flatMap(Core.planUsagePage)
    }
}

extension ReadLoader {
    /// The page about the plan's usage, once the service gave it.
    public var planUsagePage: String? {
        state(Calls.modelProviders, ModelProvidersParams()).answer?.providers
            .first(where: \.isPlan)?.creditPage
    }
}
