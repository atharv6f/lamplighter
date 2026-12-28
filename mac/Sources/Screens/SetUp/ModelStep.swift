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
        let suggestion = modelSuggestion(loader.state(Calls.modelSuggest, ModelSuggestParams()))
        let ways = modelWays(
            setModelsState(
                SetModelsInputs(
                    state: context.state, facts: context.source.store.facts, loader: loader),
                presses: choice.uses),
            state: context.state)
        StreetStep(scene: suggestion.scene) {
            SpeechOnStreet(at: CGPoint(x: 432, y: 62), width: 532) {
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
        .holdingRead(Calls.modelOnApps, ModelOnAppsParams(), in: loader)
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
        } else if choice.plan.stage.isWaiting {
            planRow
        } else if let account = choice.account {
            Phrase(SetUpWords.whoseKey, .spoken)
            AccountForm(presses: account, context: context) { name in
                Task { await choice.accountAdded(name) }
            }
        } else {
            suggested(suggestion)
            if let waiting = ways.waiting { Phrase(waiting, .spokenSmall) }
            if choice.plan.stage != .ready { PlanFailure(stage: choice.plan.stage) }
        }
        if let download = choice.download, case .suggested(let model) = suggestion.take {
            SettingsActAfter(
                control: download, zone: context.zone,
                confirm: { await download.pressConfirming() },
                pressAgain: { await choice.take(model) })
        }
        ModelUseAfter(presses: choice.uses, zone: context.zone)
    }

    /// What he suggests, by this Mac's memory.
    @ViewBuilder private func suggested(_ suggestion: ModelSuggestion) -> some View {
        if let page = suggestion.page {
            MemoryLineText(page.says, role: .spoken)
            if let detail = page.detail { MemoryLineText(detail, role: .spokenSmall) }
        } else {
            Phrase(
                suggestion == .couldNotRead ? SetUpWords.couldNotLook : SetUpWords.looking, .spoken)
        }
    }

    private var planRow: some View {
        PlanSignInRow(
            presses: choice.plan, signIn: { await choice.signInToPlan() },
            tellNow: {
                await choice.plan.tellNow()
                await choice.planAdded()
            })
    }

    @ViewBuilder private func buttons(_ suggestion: ModelSuggestion, _ ways: ModelWays)
        -> some View
    {
        if choice.plan.stage == .welcome || choice.plan.stage.isWaiting {
            // What he says has its own way on, or out.
            EmptyView()
        } else if choice.account != nil {
            StreetPress(SetUpWords.back) { choice.closeKey() }
        } else {
            Group {
                if case .suggested(let model) = suggestion.take, let take = suggestion.page?.take {
                    StreetPress(take, .main) { Task { await choice.take(model) } }
                } else if suggestion == .couldNotRead {
                    StreetPress(SetUpWords.tryAgain, .main) { readAgain() }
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
            .disabled(!ways.isReady || choice.isBusy)
            StreetPress(SetUpWords.skip) { context.setUpWay.pass(.chooseModel) }
        }
    }

    private func readAgain() {
        Task {
            await context.source.loader.tryAgain(Calls.modelSuggest, ModelSuggestParams())
        }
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
