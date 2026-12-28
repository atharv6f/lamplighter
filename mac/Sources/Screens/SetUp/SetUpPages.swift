// The set-up's pages: the welcome with its one press, then a model: an API
// key or a model on this Mac, and what each is used for. The pages after the
// welcome share their presses and their reads, so what the owner did on one
// is there on the next.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The set-up route's view: the page the route names.
enum SetUpPages {
    /// The route's view line.
    static let line = ViewLine(route: .setUp) { route, _, context in
        guard case .setUp(let page) = route else { return AnyView(EmptyView()) }
        if page == .welcome { return AnyView(FirstWelcome(flow: context.setUp)) }
        return AnyView(SetUpModelPages(page: page, context: context))
    }
}

/// "Welcome to Lamplighter", and "Get started". A picture has no flow, so
/// its press does nothing.
private struct FirstWelcome: View {
    let flow: SetUpFlow?

    var body: some View {
        SetUpFrame(SetUpWords.welcome) {
            VStack(alignment: .leading, spacing: Space.inCard) {
                ActButton(
                    SetUpWords.getStarted, kind: .ink,
                    state: flow?.working == true ? .sending : .ready
                ) {
                    Task { await flow?.getStarted() }
                }
                Phrase(SetUpWords.runsBehind, .note)
                if let failure = flow?.failure { FailedStep(failure: failure) }
            }
        }
    }
}

/// The lines for a step that did not end well: the app's own line, then the
/// program's message, which the app did not write.
private struct FailedStep: View {
    let failure: StepOutcome

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            Outcome(.fail, SetUpWords.stepFailed)
            if case .failed(let failed) = failure, let message = failed.message {
                RecordTextView(RecordText(message), role: .note)
            }
        }
    }
}

/// The three pages about models.
private struct SetUpModelPages: View {
    let page: SetUpPage
    let context: ScreenContext
    @State private var presses: SetUpModels

    init(page: SetUpPage, context: ScreenContext) {
        self.page = page
        self.context = context
        let presses = SetUpModels(
            acts: context.acts, steps: context.steps, source: context.stepSource,
            loader: context.source.loader, navigation: context.navigation,
            switches: context.switches, planStage: context.planStage)
        // A picture's fixture says whether the key's form is open.
        if context.local["setUp.key_open"] == .bool(true) {
            presses.openKey(SettingsSecret.modelKeys)
        }
        _presses = State(initialValue: presses)
    }

    var body: some View {
        let loader = context.source.loader
        let models = setModelsState(
            SetModelsInputs(
                state: context.state, facts: context.source.store.facts, loader: loader),
            presses: presses.uses)
        Group {
            switch page {
            // The welcome is drawn without the service, so it is not here.
            case .welcome: EmptyView()
            case .model: FirstModel(models: models, presses: presses, context: context)
            case .onThisMac: FirstOnThisMac(models: models, presses: presses, context: context)
            case .ready: FirstReady(models: models, presses: presses, context: context)
            }
        }
        .holdingRead(Calls.modelList, ModelListParams(), in: loader)
        .holdingRead(Calls.modelProviders, ModelProvidersParams(), in: loader)
        .holdingRead(Calls.secretList, SecretListParams(), in: loader)
        .holdingRead(Calls.modelOnApps, ModelOnAppsParams(), in: loader)
        .holdingRead(Calls.modelDownloads, ModelDownloadsParams(), in: loader)
        .task {
            // Nothing tells of an app the owner opens or a model it adds.
            await loader.sendAgainUntilCancelled(Calls.modelOnApps, ModelOnAppsParams(), every: 5)
        }
        // A model given after a card asked: the press itself had ended.
        .onChange(of: presses.uses.isGiven) { _, given in
            if given, page != .ready { presses.given() }
        }
        .onDisappear {
            presses.uses.leave()
            Task { await presses.plan.cancel() }
        }
    }
}

/// "Choose a model", or "Add an account" once a model answers.
private struct FirstModel: View {
    let models: SetModelsState
    let presses: SetUpModels
    let context: ScreenContext

    var body: some View {
        let state = setUpModelState(models, state: context.state)
        SetUpFrame(state.title) {
            VStack(alignment: .leading, spacing: Space.blocks) {
                if presses.plan.stage == .welcome {
                    PlanWelcome(usagePage: context.source.loader.planUsagePage) {
                        presses.plan.gotIt()
                        Task { await presses.planAdded() }
                    }
                } else if state.offersPlan {
                    PlanSignInRow(
                        presses: presses.plan,
                        signIn: { await presses.signInToPlan() },
                        tellNow: {
                            await presses.plan.tellNow()
                            await presses.planAdded()
                        }
                    )
                    .disabled(!state.isReady)
                }
                if let account = presses.account {
                    keyForm(account)
                } else if state.offersKey {
                    SetUpRow(.key, AccountAddWords.enterKey) { presses.openKey(state.companies) }
                        .disabled(!state.isReady)
                }
                if state.offersThisMac {
                    SetUpRow(.thisMac, SetUpWords.useThisMac) { presses.openThisMac() }
                        .disabled(!state.isReady)
                }
                if let waiting = state.waiting { Phrase(waiting, .note) }
                if state.isNotRead { SetUpNotRead(context: context) }
                ModelUseAfter(presses: presses.uses, zone: context.zone)
            }
            TextLink(state.wayOut.words) { presses.leave(state.wayOut) }
        }
        .onChange(of: state.hasMain, initial: true) { _, hasMain in
            if hasMain { presses.modelFound() }
        }
    }

    private func keyForm(_ account: AccountAddPresses) -> some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            Phrase(AccountAddWords.enterKey, .setUpRow)
            AccountForm(presses: account, context: context) { name in
                Task { await presses.accountAdded(name) }
            }
        }
        .padding(Space.cards)
        .overlay(RoundedRectangle(cornerRadius: Radius.card).strokeBorder(Palette.line))
    }
}

/// The models on this Mac to pick from, or the search when there is none.
private struct FirstOnThisMac: View {
    let models: SetModelsState
    let presses: SetUpModels
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let state = setUpThisMacState(
            models, apps: loader.state(Calls.modelOnApps, ModelOnAppsParams()),
            downloads: loader.state(Calls.modelDownloads, ModelDownloadsParams()),
            picked: presses.picked)
        SetUpFrame(state == .noneFound ? ModelAddWords.title : SetUpWords.onThisMac) {
            switch state {
            case .looking: Phrase(SetUpWords.looking, .note)
            case .couldNotRead: SetUpNotRead(context: context)
            case .noneFound:
                ModelSearch(
                    presses: presses.search, context: context,
                    started: { presses.downloadStarted() },
                    added: { Task { await presses.fileAdded() } })
            case .found(let found, let picked): list(found, picked: picked)
            }
            ModelUseAfter(presses: presses.uses, zone: context.zone)
            TextLink(SetUpWords.back) { presses.leaveThisMac() }
        }
        .windowSheet(presses.isSearching ? presses.search : nil) { search in
            ModelSheet(
                presses: search, context: context, started: { presses.downloadStarted() },
                added: { Task { await presses.fileAdded() } },
                close: { presses.closeSearch() })
        }
    }

    @ViewBuilder private func list(_ found: [SetModelsLocal], picked: ModelPick?) -> some View {
        SettingsCard {
            ForEach(found.indices, id: \.self) { index in
                SetUpModelRow(model: found[index], picked: picked) { presses.pick($0) }
            }
            AddRow(SetModelsWords.addModel) { presses.openSearch() }
        }
        Button(SetUpWords.useModel.text) {
            guard let picked else { return }
            Task { await presses.use(picked) }
        }
        .buttonStyle(.canvas(.ink))
        .disabled(picked == nil)
    }
}

/// One model on this Mac, with a round mark for the one picked. One that
/// cannot be used says why and has no press.
private struct SetUpModelRow: View {
    let model: SetModelsLocal
    let picked: ModelPick?
    let pick: (ModelPick) -> Void

    var body: some View {
        if let own = model.pick {
            Button {
                pick(own)
            } label: {
                row(isPicked: own == picked)
            }
            .buttonStyle(.press(.row))
            .accessibilityAddTraits(own == picked ? .isSelected : [])
        } else {
            row(isPicked: false).accessibilityElement(children: .combine)
        }
    }

    private func row(isPicked: Bool) -> some View {
        HStack(spacing: Space.blocks) {
            Circle()
                .strokeBorder(isPicked ? Palette.teal : Palette.soft, lineWidth: isPicked ? 5 : 1.5)
                .frame(width: 16, height: 16)
                .opacity(model.pick == nil ? 0 : 1)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Space.inControl) {
                RecordTextView(model.name, role: .itemTitle)
                if let why = model.why { Phrase(why, .itemDetail) }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if let place = model.place { Phrase(place, .said) }
        }
        .contentShape(Rectangle())
    }
}

/// "You're all set": what each model is used for, and the way on.
private struct FirstReady: View {
    let models: SetModelsState
    let presses: SetUpModels
    let context: ScreenContext

    var body: some View {
        SetUpFrame(SetUpWords.ready) {
            switch models {
            case .loading: EmptyView()
            case .couldNotRead: SetUpNotRead(context: context)
            case .listed(let listed):
                SetModelsUses(listed: listed, presses: presses.uses, context: context)
                    // Its list opens over the rows below.
                    .zIndex(1)
                if !listed.canAdd.isEmpty || listed.offersPlan {
                    SettingsCard { AddRow(SetUpWords.addAnother) { presses.addAnother() } }
                }
            }
            Button(SetUpWords.startChat.text) { presses.startChat() }
                .buttonStyle(.canvas(.ink))
        }
    }
}

/// The models could not be read, with "Try again".
private struct SetUpNotRead: View {
    let context: ScreenContext

    var body: some View {
        SettingsNotRead {
            let loader = context.source.loader
            Task { await loader.tryAgain(Calls.modelList, ModelListParams()) }
            Task { await loader.tryAgain(Calls.modelProviders, ModelProvidersParams()) }
            Task { await loader.tryAgain(Calls.secretList, SecretListParams()) }
            Task { await loader.tryAgain(Calls.modelOnApps, ModelOnAppsParams()) }
            Task { await loader.tryAgain(Calls.modelDownloads, ModelDownloadsParams()) }
        }
    }
}
