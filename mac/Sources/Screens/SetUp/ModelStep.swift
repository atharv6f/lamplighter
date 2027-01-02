// The step that asks for a model: the one that fits this Mac's memory, the
// owner's ChatGPT plan, or an API key. It is also what the app opens for an
// owner who was set up long ago and has no model.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The step.
struct ModelStep: View {
    let context: ScreenContext
    @State private var choice: FirstModelChoice

    init(context: ScreenContext) {
        self.context = context
        let way = context.setUpWay
        let choice = FirstModelChoice(context) { way.pass(.chooseModel) }
        // A picture's fixture says whether the key's form is open.
        if context.local["setUp.key_open"] == .bool(true) {
            choice.openKey(SettingsSecret.modelKeys)
        }
        _choice = State(initialValue: choice)
    }

    var body: some View {
        let loader = context.source.loader
        let suggestion = modelSuggestion(
            loader.state(Calls.modelSuggest, ModelSuggestParams()), state: context.state)
        let ways = modelWays(
            setModelsState(
                SetModelsInputs(
                    state: context.state, facts: context.source.store.facts, loader: loader),
                presses: choice.uses),
            state: context.state)
        StreetStep(scene: suggestion.scene) {
            if ways.offersPlan, choice.account == nil {
                Phrase(SetUpWords.planIsUsed, .onStreet)
                    .frame(width: StreetWindow.size.width)
                    .onStreet(x: 0, y: StreetWindow.size.height - 40)
            }
            TallSpeechOnStreet(at: CGPoint(x: 432, y: 62), width: 532) {
                says(suggestion, ways)
            } buttons: {
                VStack(alignment: .leading, spacing: StreetSpace.buttons) {
                    buttons(suggestion, ways)
                }
            }
        }
        .holdingRead(Calls.modelSuggest, ModelSuggestParams(), in: loader)
        .holdingRead(Calls.modelList, ModelListParams(), in: loader)
        .holdingRead(Calls.modelProviders, ModelProvidersParams(), in: loader)
        .holdingRead(Calls.secretList, SecretListParams(), in: loader)
        .holdingRead(Calls.modelDownloads, ModelDownloadsParams(), in: loader)
        // A model given after a card asked: the press itself had ended.
        .onChange(of: choice.uses.isGiven) { _, given in if given { choice.given() } }
        .onDisappear { Task { await choice.leave() } }
    }

    @ViewBuilder private func says(_ suggestion: ModelSuggestion, _ ways: ModelWays) -> some View {
        if choice.plan.stage == .welcome {
            PlanWelcome(usagePage: context.source.loader.planUsagePage) {
                choice.plan.gotIt()
                Task { await choice.planAdded() }
            }
        } else if choice.isSigningIn {
            Phrase(choice.plan.stage.says, .spoken)
        } else if let account = choice.account {
            Phrase(SetUpWords.whoseKey, .spoken)
            AccountForm(presses: account, context: context) { name in
                Task { await choice.accountAdded(name) }
            }
        } else if choice.unused != nil, !choice.isBusy {
            Phrase(SetUpWords.couldNotUseIt, .spoken)
        } else {
            suggested(suggestion, ways)
            if let waiting = ways.waiting { Phrase(waiting, .spokenSmall) }
            if choice.plan.stage != .ready { PlanFailure(stage: choice.plan.stage) }
        }
        if let download = choice.download, case .suggested(let model) = suggestion.take {
            SettingsActAfter(
                control: download,
                confirm: { await download.pressConfirming() },
                pressAgain: { await choice.take(model) })
        }
        ModelUseAfter(presses: choice.uses)
    }

    /// What he suggests, by this Mac's memory.
    @ViewBuilder private func suggested(_ suggestion: ModelSuggestion, _ ways: ModelWays)
        -> some View
    {
        if ways.couldNotRead {
            Phrase(SetUpWords.couldNotLook, .spoken)
        } else if let page = suggestion.page {
            MemoryLineText(page.says, role: .spoken)
            if let detail = page.detail { MemoryLineText(detail, role: .spokenSmall) }
        } else {
            Phrase(
                suggestion == .couldNotRead ? SetUpWords.couldNotLook : SetUpWords.looking, .spoken)
        }
    }

    @ViewBuilder private func buttons(_ suggestion: ModelSuggestion, _ ways: ModelWays)
        -> some View
    {
        if choice.plan.stage == .welcome {
            // The note has its own way on.
            EmptyView()
        } else if choice.account != nil {
            StreetPress(SetUpWords.back) { choice.closeKey() }.disabled(choice.isBusy)
        } else {
            if choice.isSigningIn {
                signInButtons
            } else if let unused = choice.unused {
                StreetPress(SetUpWords.tryAgain, .main) {
                    Task { await choice.accountAdded(unused) }
                }
                .disabled(choice.isBusy)
            } else if ways.couldNotRead || suggestion == .couldNotRead {
                StreetPress(SetUpWords.tryAgain, .main) { readAgain() }
            } else {
                offers(suggestion, ways).disabled(!ways.isReady || choice.isBusy)
            }
            // Not while a press is on its way: it would move the window later.
            HStack(spacing: StreetSpace.buttons) {
                StreetPress(SetUpWords.back) { context.setUpWay.lookForModelAgain() }
                StreetPress(SetUpWords.skip) { context.setUpWay.skipModel() }
            }
            .disabled(choice.isBusy)
        }
    }

    /// While the browser has the sign-in, or the service was not told of it.
    @ViewBuilder private var signInButtons: some View {
        switch choice.plan.stage {
        case .inBrowser:
            StreetPress(PlanWords.cancel) { Task { await choice.plan.cancel() } }
        case .notTold:
            StreetPress(AccountAddWords.checkNow, .main) {
                Task {
                    await choice.plan.tellNow()
                    await choice.planAdded()
                }
            }
        default: EmptyView()
        }
    }

    /// The ways to a model.
    @ViewBuilder private func offers(_ suggestion: ModelSuggestion, _ ways: ModelWays) -> some View
    {
        if case .suggested(let model) = suggestion.take, let take = suggestion.page?.take {
            StreetPress(take, .main) { Task { await choice.take(model) } }
        }
        if ways.offersPlan {
            StreetPress(PlanWords.signIn, suggestion.isNone ? .main : .other) {
                Task { await choice.signInToPlan() }
            }
        }
        if ways.offersKey {
            StreetPress(SetUpWords.useAKey) { choice.openKey(ways.companies) }
        }
    }

    /// Sends every read the step draws from again.
    private func readAgain() {
        let loader = context.source.loader
        Task { await loader.tryAgain(Calls.modelSuggest, ModelSuggestParams()) }
        Task { await loader.tryAgain(Calls.modelList, ModelListParams()) }
        Task { await loader.tryAgain(Calls.modelProviders, ModelProvidersParams()) }
        Task { await loader.tryAgain(Calls.secretList, SecretListParams()) }
    }
}

extension FirstModelChoice {
    /// The presses of a step drawn from this context.
    convenience init(_ context: ScreenContext, goOn: @escaping @MainActor () -> Void) {
        self.init(
            acts: context.acts, steps: context.steps, source: context.stepSource,
            loader: context.source.loader, switches: context.switches,
            planStage: context.planStage, goOn: goOn)
    }
}

extension PlanSignInStage {
    /// What the man says while a sign-in is under way.
    fileprivate var says: AppWords {
        switch self {
        case .inBrowser: SetUpWords.finishSigningIn
        case .notTold: PlanWords.notTold
        default: AccountAddWords.checking
        }
    }
}

/// What the step's first button takes.
private enum FirstTake {
    case suggested(SuggestedModel)
    case nothing
}

extension ModelSuggestion {
    /// The street behind the step: a small Mac gets a small lamp.
    fileprivate var scene: StreetScene {
        switch self {
        case .small, .none: .chooseSmall
        case .looking, .couldNotRead, .large, .notHere: .chooseLarge
        }
    }

    fileprivate var take: FirstTake {
        page?.model.map(FirstTake.suggested) ?? .nothing
    }

    /// Whether no model runs here, so ChatGPT is the one thing to press.
    fileprivate var isNone: Bool { page != nil && page?.model == nil }
}
