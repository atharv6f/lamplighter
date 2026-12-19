// The set-up screens: the welcome, keeping it running, the updates, the
// first run and the choice of models. Each press goes to the app's one
// set-up flow, which runs the Mac steps while not set up and moves between
// the screens. A picture has no flow, so its presses do nothing.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The set-up route's view: the screen its page names.
enum SetUpPages {
    /// The route's view line.
    static let line = ViewLine(route: .setUp) { route, _, context in
        guard case .setUp(let page) = route else { return AnyView(EmptyView()) }
        return AnyView(SetUpPageView(page: page, context: context))
    }
}

private struct SetUpPageView: View {
    let page: SetUpPage
    let context: ScreenContext

    var body: some View {
        let flow = context.setUp
        switch page {
        case .welcome: FirstWelcome(flow: flow)
        case .service: FirstService(flow: flow, notSetUp: notSetUp)
        case .model: FirstModel(flow: flow, context: context)
        case .updates: FirstUpdates(flow: flow)
        case .firstRun: FirstRun(flow: flow, notSetUp: notSetUp, context: context)
        case .models: FirstModels(flow: flow, notSetUp: notSetUp, context: context)
        }
    }

    private var notSetUp: Bool {
        if case .notSetUp = context.state { return true }
        return false
    }
}

/// "Welcome to Lamplighter", and "Continue".
private struct FirstWelcome: View {
    let flow: SetUpFlow?

    var body: some View {
        SetUpFrame(.welcome, flow: flow, heading: SetUpWords.welcome, lead: SetUpWords.welcomeLead)
        {
            Button(action: { flow?.welcomed() }) { Text(verbatim: SetUpWords.continuePress.text) }
                .buttonStyle(.canvas(.ink))
        }
    }
}

/// Keeping it running: the press that installs the service while not set
/// up. On a service that has run it only goes on, and says so.
private struct FirstService: View {
    let flow: SetUpFlow?
    let notSetUp: Bool

    var body: some View {
        SetUpFrame(.service, flow: flow, heading: SetUpWords.service, lead: SetUpWords.serviceLead)
        {
            VStack(alignment: .leading, spacing: Space.inCard) {
                ActButton(
                    SetUpWords.letItRun, kind: .ink,
                    state: flow?.working == true ? .sending : .ready
                ) {
                    Task { await flow?.letItRun() }
                }
                .disabled(flow?.working == true)
                Phrase(notSetUp ? SetUpWords.serviceNote : SetUpWords.serviceRuns, .note)
                FailedStepLines(failure: flow?.failure)
            }
        }
    }
}

/// The model on this Mac: what would come, from the download's plan, then
/// "Download it", with how much came and "Stop" while it runs, or "Not now".
/// Nothing downloads until the owner presses.
private struct FirstModel: View {
    let flow: SetUpFlow?
    let context: ScreenContext

    /// The plan the flow read. A picture has no flow, so it takes the plan
    /// from its fixture.
    private var plan: ModelPlan? {
        if let flow { return flow.model.plan }
        guard case .object(let fields) = context.local["setUp.modelPlan"] else { return nil }
        return ModelPlan(fields)
    }

    var body: some View {
        SetUpFrame(.model, flow: flow, heading: SetUpWords.model, lead: SetUpWords.modelLead) {
            RowList {
                ModelRow(title: nil, name: plan?.name) {
                    Phrase(SetUpWords.runsHere, .choiceDetail)
                }
                ModelRow(title: SetUpWords.downloadRow, name: nil) {
                    if let plan {
                        Phrase(SetUpWords.downloadSize(bytes: plan.sizeBytes), .choiceDetail)
                        HStack(alignment: .firstTextBaseline, spacing: Space.inControl) {
                            Phrase(SetUpWords.from, .choiceDetail)
                            RecordTextView(RecordText(plan.source), role: .choiceDetail)
                        }
                    } else if let model = flow?.model, model.planFailed {
                        PlanNotRead(failure: model.failure) {
                            Task { await model.readPlan() }
                        }
                    } else {
                        Phrase(
                            flow?.model.planSlow == true
                                ? SetUpWords.readingPlanSlow : SetUpWords.readingPlan,
                            .choiceDetail)
                    }
                }
            }
            VStack(alignment: .leading, spacing: Space.inCard) {
                if let model = flow?.model, let part = model.part {
                    ProgressBar(part) {
                        Button(action: { Task { await model.stop() } }) {
                            Text(verbatim: SetUpWords.stop.text)
                        }
                        .buttonStyle(.canvas(.line, height: .small))
                    }
                } else {
                    HStack(spacing: Space.blocks) {
                        Button(action: { Task { await flow?.downloadModel() } }) {
                            Text(verbatim: SetUpWords.downloadIt.text)
                        }
                        .buttonStyle(.canvas(.ink))
                        .disabled(plan == nil)
                        Button(action: { flow?.noModelNow() }) {
                            Text(verbatim: SetUpWords.notNow.text)
                        }
                        .buttonStyle(.canvas(.line))
                    }
                }
                Phrase(SetUpWords.notNowNote, .note)
                // A plan that could not be read says so in its own row.
                if flow?.model.planFailed != true {
                    FailedStepLines(failure: flow?.model.failure)
                }
            }
        }
        .task { await flow?.model.readPlan() }
    }
}

/// In the download's row, when the plan could not be read: the app's line,
/// the program's message, which the app did not write, and "Try again".
private struct PlanNotRead: View {
    let failure: StepOutcome?
    let tryAgain: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Phrase(SetUpWords.planNotRead, .choiceDetail)
            if case .failed(let failed) = failure, let message = failed.message {
                RecordTextView(RecordText(message), role: .choiceDetail)
            }
            TextLink(ReadWords.tryAgain, action: tryAgain)
        }
    }
}

/// A row of the model screen: its title, the app's own or the model's name
/// as the plan gave it, and its lines.
private struct ModelRow<Lines: View>: View {
    let title: AppWords?
    let name: String?
    let lines: Lines

    init(title: AppWords?, name: String?, @ViewBuilder lines: () -> Lines) {
        self.title = title
        self.name = name
        self.lines = lines()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            if let title {
                Phrase(title, .firstRunTitle)
            } else if let name {
                RecordTextView(RecordText(name), role: .firstRunTitle)
            }
            lines
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// The updates: "No" chosen, and "Yes" disabled, since this copy was built
/// on this Mac and has no updater. "Continue" writes nothing.
private struct FirstUpdates: View {
    let flow: SetUpFlow?

    var body: some View {
        SetUpFrame(.updates, flow: flow, heading: SetUpWords.updates, lead: SetUpWords.updatesLead)
        {
            VStack(alignment: .leading, spacing: Space.blocks) {
                SetUpChoice(
                    title: SetUpWords.updatesNo, detail: SetUpWords.updatesNoDetail, chosen: true,
                    choose: {})
                SetUpChoice(
                    title: SetUpWords.updatesYes, detail: SetUpWords.builtHere, chosen: false,
                    choose: nil)
            }
            Button(action: { flow?.updatesChosen() }) {
                Text(verbatim: SetUpWords.continuePress.text)
            }
            .buttonStyle(.canvas(.ink))
        }
    }
}

/// The first run: the model, the service, the key and the phone, each with
/// what is done, then "Start your first chat". On a service that has run the
/// page holds the settings, so the press can send this Mac's zone when the
/// settings hold another.
private struct FirstRun: View {
    let flow: SetUpFlow?
    let notSetUp: Bool
    let context: ScreenContext

    var body: some View {
        if notSetUp {
            page
        } else {
            page
                .holdingRead(Calls.settingsGet, SettingsGetParams(), in: context.source.loader)
                .onChange(of: flow?.zoneSet.state) { flow?.zoneSettled() }
        }
    }

    private var page: some View {
        SetUpFrame(
            .firstRun, flow: flow, heading: SetUpWords.firstRun, lead: SetUpWords.firstRunLead
        ) {
            RowList {
                FirstRunRow(
                    number: 1, title: SetUpWords.modelRow,
                    detail: flow?.downloaded == true
                        ? SetUpWords.modelReady : SetUpWords.modelNotHere,
                    done: flow?.downloaded == true
                ) { EmptyView() }
                FirstRunRow(
                    number: 2, title: SetUpWords.runningRow, detail: SetUpWords.runningDetail,
                    done: flow?.installed == true || !notSetUp
                ) { EmptyView() }
                FirstRunRow(
                    number: 3, title: SetUpWords.keyRow, detail: SetUpWords.keyDetail,
                    done: flow?.keyAdded == true
                ) {
                    if flow?.keyAdded != true {
                        Button(action: {
                            context.navigation.open(.settings(.secretAdd(name: paidKey)))
                        }) {
                            Text(verbatim: SetUpWords.addAKey.text)
                        }
                        .buttonStyle(.canvas(.line, height: .small))
                    }
                }
                FirstRunRow(
                    number: 4, title: SetUpWords.phoneRow,
                    detail: notSetUp ? SetUpWords.pairWhenRunning : SetUpWords.phoneDetail,
                    done: false
                ) {
                    // Pairing is an act of the service, so the press shows only
                    // once the service runs. Before, the row's line says so.
                    if !notSetUp {
                        Button(action: { context.navigation.open(.settings(.phone)) }) {
                            Text(verbatim: SetUpWords.pair.text)
                        }
                        .buttonStyle(.canvas(.line, height: .small))
                    }
                }
            }
            VStack(alignment: .leading, spacing: Space.inCard) {
                ActButton(
                    SetUpWords.startFirstChat, kind: .ink,
                    state: sending ? .sending : .ready
                ) {
                    Task { await flow?.startFirstChat() }
                }
                // On a service that has run, whether the zone changed is
                // known only once the settings are read.
                .disabled(!notSetUp && flow?.shownSettings == nil)
                Phrase(SetUpWords.startNote, .note)
                FailedStepLines(failure: flow?.failure)
                if !notSetUp, let flow {
                    SetUpActAfter(
                        control: flow.zoneSet, zone: context.zone,
                        confirm: { await flow.confirmZone() })
                }
                if !notSetUp {
                    SetUpReadFailed(
                        state: context.source.loader.state(Calls.settingsGet, SettingsGetParams()),
                        tryAgain: {
                            await context.source.loader.tryAgain(
                                Calls.settingsGet, SettingsGetParams())
                        })
                }
            }
        }
    }

    private var sending: Bool {
        flow?.working == true || flow?.zoneSet.state.isAtAnEnd == false
    }
}

/// The contract's name for the paid model's key.
private let paidKey = "anthropic"

/// A row of the first run: its number, or a tick once done, its words, and
/// what is at its right: "Done", or its press.
private struct FirstRunRow<Press: View>: View {
    let number: Int
    let title: AppWords
    let detail: AppWords
    let done: Bool
    let press: Press

    init(
        number: Int, title: AppWords, detail: AppWords, done: Bool,
        @ViewBuilder press: () -> Press
    ) {
        self.number = number
        self.title = title
        self.detail = detail
        self.done = done
        self.press = press()
    }

    var body: some View {
        HStack(alignment: .top, spacing: Space.inCard) {
            ZStack {
                if done {
                    Circle().fill(Palette.ink)
                    IconView(.check, size: .size13).foregroundStyle(Palette.white)
                } else {
                    Circle().strokeBorder(Palette.soft, lineWidth: 1)
                    Text(verbatim: "\(number)")
                        .textStyle(.body.semibold)
                        .foregroundStyle(Palette.ink3)
                }
            }
            .frame(width: 26, height: 26)
            .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Space.inControl) {
                Phrase(title, .firstRunTitle)
                Phrase(detail, .choiceDetail)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if done {
                Phrase(SetUpWords.done, .said)
            } else {
                press
            }
        }
    }
}

/// Which model does the work, then "Continue". While not set up the choice
/// is held and written with the first settings. On a service that has run
/// the page holds the models, starts at the service's choice, and a changed
/// choice is sent as an act the service may challenge.
private struct FirstModels: View {
    let flow: SetUpFlow?
    let notSetUp: Bool
    let context: ScreenContext

    var body: some View {
        if notSetUp {
            page
        } else {
            page
                .holdingRead(Calls.modelList, ModelListParams(), in: context.source.loader)
                .onChange(of: flow?.shownModels?.rev, initial: true) { flow?.takeShownChoice() }
                .onChange(of: flow?.choose.state) { flow?.choiceSettled() }
        }
    }

    private var page: some View {
        SetUpFrame(.models, flow: flow, heading: SetUpWords.models, lead: SetUpWords.modelsLead) {
            VStack(alignment: .leading, spacing: Space.blocks) {
                ForEach(SetUpWords.routes.indices, id: \.self) { index in
                    let choice = SetUpWords.routes[index]
                    SetUpChoice(
                        title: choice.title, detail: choice.detail,
                        chosen: (flow?.chosenRoute ?? .thisMacFirst) == choice.route,
                        choose: { flow?.chosenRoute = choice.route })
                }
                Phrase(SetUpWords.modelsNote, .note)
            }
            VStack(alignment: .leading, spacing: Space.inCard) {
                ActButton(
                    SetUpWords.continuePress, kind: .ink,
                    state: flow?.choose.state.isAtAnEnd == false ? .sending : .ready
                ) {
                    Task { await flow?.modelsChosen() }
                }
                .disabled(!notSetUp && flow?.shownModels == nil)
                if !notSetUp, let flow {
                    SetUpActAfter(
                        control: flow.choose, zone: context.zone,
                        confirm: { await flow.confirmChoice() })
                }
                if !notSetUp {
                    SetUpReadFailed(
                        state: context.source.loader.state(Calls.modelList, ModelListParams()),
                        tryAgain: {
                            await context.source.loader.tryAgain(Calls.modelList, ModelListParams())
                        })
                }
            }
        }
    }
}

/// Under a press that sends an act on a service that has run: the card of
/// the service's challenge, and the lines after the act with the presses
/// they offer.
private struct SetUpActAfter<Params: Codable & Sendable, Returns: Codable & Sendable>: View {
    let control: ActControl<Params, Returns>
    let zone: DrawingZone
    let confirm: @MainActor () async -> Void

    var body: some View {
        if let card = control.card {
            ChallengeCardView(
                card: card, state: control.state, zone: zone,
                confirm: { Task { await confirm() } }, cancel: { control.cancel() })
        }
        if let after = actAfter(
            control.state, canTryAgain: control.canTryAgain,
            proofNotPossible: control.proofNotPossible)
        {
            // After a refusal the owner presses the screen's press again.
            ActAfterLines(after, drawing: [.tryAgain, .seeWhatWasSaved]) { offer in
                switch offer {
                case .tryAgain: Task { await control.tryAgain() }
                case .seeWhatWasSaved: control.seeWhatWasSaved()
                case .pressAgain, .openWorkingChat: break
                }
            }
        }
    }
}

/// The line under a press whose read failed, with "Try again".
private struct SetUpReadFailed<Answer: Sendable>: View {
    let state: ReadState<Answer>
    let tryAgain: @MainActor () async -> Void

    var body: some View {
        if case .failed = state {
            VStack(alignment: .leading, spacing: Space.related) {
                Phrase(ReadWords.couldNotRead, .note)
                TextLink(ReadWords.tryAgain, icon: .tryAgain) { Task { await tryAgain() } }
            }
        }
    }
}

/// The lines for a step that did not end well: the app's own line, then the
/// program's message, which the app did not write.
private struct FailedStepLines: View {
    let failure: StepOutcome?

    var body: some View {
        if let failure {
            VStack(alignment: .leading, spacing: Space.inControl) {
                Phrase(SetUpWords.stepFailed, .note)
                if case .failed(let failed) = failure, let message = failed.message {
                    RecordTextView(RecordText(message), role: .note)
                }
            }
        }
    }
}

extension TextRole {
    /// A first run row's title.
    static let firstRunTitle = TextRole(.heading, Palette.ink)
}
