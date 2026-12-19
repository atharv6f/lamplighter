// The models page, "SetModels" and "SetModelsLocal": the models on this Mac
// with whether each answers, "Try another model", the paid model's switch
// and key, and what does the work. With only the model on this Mac chosen
// the key is taken out and the work is all this Mac's. "Try another model"
// is its own page.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The models page.
struct SetModelsPage: View {
    let context: ScreenContext
    @State private var presses: SetModelsPresses

    /// The route's view line.
    static let line = ViewLine(route: .settingsModels) { _, _, context in
        AnyView(SetModelsPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _presses = State(initialValue: SetModelsPresses(acts: context.acts))
    }

    var body: some View {
        let loader = context.source.loader
        let read = loader.state(Calls.modelList, ModelListParams())
        let state = setModelsState(
            SetModelsInputs(
                state: context.state, models: read, facts: context.source.store.facts,
                zone: context.zone, modelTestOpens: context.opens(.settings(.modelTest)),
                secretAddOpens: context.opens(.settings(.secretAdd(name: nil)))),
            presses: presses)
        PlacePage(SetModelsWords.title) {
            switch state.shown {
            case .loading: EmptyView()
            case .couldNotRead:
                SettingsNotRead {
                    Task { await loader.tryAgain(Calls.modelList, ModelListParams()) }
                }
            case .listed(let listed):
                if case .loaded(let answer) = read {
                    SetModelsGroups(
                        listed: listed, tryAnother: state.tryAnother, rev: answer.rev,
                        presses: presses, context: context)
                }
            }
        }
        .onDisappear { presses.choose?.leave() }
    }
}

/// The page's three groups once the models are read, and the card of a
/// choice the service asks to confirm.
private struct SetModelsGroups: View {
    let listed: SetModelsListed
    let tryAnother: Bool
    /// The models' mark as the page drew them.
    let rev: Rev
    let presses: SetModelsPresses
    let context: ScreenContext

    var body: some View {
        SettingsGroup(SetModelsWords.onThisMac) {
            ForEach(listed.onThisMac.indices, id: \.self) { index in
                let model = listed.onThisMac[index]
                SettingsRow(
                    title: { RecordTextView(model.name, role: .itemTitle) },
                    detail: { Phrase(SetModelsWords.localDetail, .itemDetail) },
                    control: { answer(model.answer) })
            }
            if tryAnother {
                SettingsLinkRow(
                    title: { Phrase(SetModelsWords.tryAnother, .itemTitle) },
                    detail: { Phrase(SetModelsWords.tryAnotherDetail, .itemDetail) },
                    action: { context.navigation.open(.settings(.modelTest)) })
            }
        }
        SettingsGroup(SetModelsWords.paid) {
            SettingsRow(
                title: { Phrase(SetModelsWords.usePaid, .itemTitle) },
                detail: {
                    Phrase(
                        listed.usesPaid ? SetModelsWords.usePaidDetail : SetModelsWords.usePaidOff,
                        .itemDetail)
                },
                control: {
                    if listed.choose.drawn {
                        Toggle(isOn: paidSwitch) {
                            Text(verbatim: SetModelsWords.usePaid.text)
                        }
                        .toggleStyle(.canvasSwitch)
                        .labelsHidden()
                        .disabled(!listed.choose.sends || listed.act == .sending)
                    }
                })
            if listed.usesPaid, let keySet = listed.keySet {
                SettingsRow(
                    title: { Phrase(SetModelsWords.key, .itemTitle) },
                    detail: {
                        Phrase(
                            keySet ? SetModelsWords.keySet : SetModelsWords.keyMissing,
                            .itemDetail)
                    },
                    control: {
                        if listed.replaceKey {
                            TextLink(keySet ? SetModelsWords.replace : SetModelsWords.add) {
                                context.navigation.open(
                                    .settings(.secretAdd(name: SettingsSecret.anthropic.rawValue)))
                            }
                        }
                    })
            }
        }
        SettingsGroup(
            SetModelsWords.whichDoesTheWork,
            note: listed.usesPaid ? SetModelsWords.note : SetModelsWords.localNote
        ) {
            if listed.usesPaid {
                SettingsRow(
                    title: { Phrase(SetModelsWords.notPrivate, .itemTitle) },
                    control: { choice })
                SettingsRow(
                    title: { Phrase(SetModelsWords.privateWork, .itemTitle) },
                    control: { Phrase(SetModelsWords.alwaysThisMac, .said) })
            } else {
                SettingsRow(
                    title: { Phrase(SetModelsWords.allWork, .itemTitle) },
                    control: { Phrase(SetModelsWords.thisMac, .said) })
            }
        }
        if case .disabled(let state) = listed.choose {
            Phrase(state.controlsOffWords, .note)
        }
        if let control = presses.choose {
            SettingsActAfter(
                control: control, zone: context.zone, confirm: { await presses.confirm() })
        }
    }

    /// The choice of what does the work that is not private, or the words
    /// for routes written by hand into something else.
    @ViewBuilder private var choice: some View {
        let shown: ShownValue =
            listed.choice.map { SetModelsWords.choice.shown($0) } ?? .words(SetModelsWords.byHand)
        if listed.choose.sends, listed.act != .sending {
            SettingsPicker(
                shown: shown,
                choices: [RouteChoice.thisMacOnly, .thisMacFirst, .paidOnly].compactMap {
                    value -> (value: RouteChoice, words: AppWords)? in
                    guard case .words(let words) = SetModelsWords.choice.shown(value) else {
                        return nil
                    }
                    return (value, words)
                },
                chosen: listed.choice
            ) { picked in
                Task { await presses.pick(picked, shownRev: rev, stillAsShown: stillAsShown) }
            }
        } else {
            SettingsShown(shown, role: .said)
        }
    }

    /// The paid switch: on while a paid model does any work.
    private var paidSwitch: Binding<Bool> {
        Binding(
            get: { listed.usesPaid },
            set: { on in
                Task { await presses.usePaid(on, shownRev: rev, stillAsShown: stillAsShown) }
            })
    }

    /// Whether the models still have the mark the page drew.
    private var stillAsShown: @MainActor () -> Bool {
        let loader = context.source.loader
        let rev = rev
        return {
            guard case .loaded(let answer) = loader.state(Calls.modelList, ModelListParams())
            else { return false }
            return answer.rev == rev
        }
    }

    @ViewBuilder private func answer(_ answer: SetModelsAnswer) -> some View {
        switch answer {
        case .answering: Outcome(.pass, SetModelsWords.answering)
        case .notAnswering(let since):
            Outcome(
                .fail,
                since.map { SetModelsWords.notAnswering + " " + SetModelsWords.since + " " + $0 }
                    ?? SetModelsWords.notAnswering)
        case .notKnown: EmptyView()
        }
    }
}

/// "Try another model": a model on this Mac picked from a menu, its last
/// comparison measure by measure, and the control that runs one on the
/// bench, followed as work with its "Stop".
struct ModelTestPage: View {
    let context: ScreenContext
    @State private var presses: ModelTestPresses

    /// The route's view line.
    static let line = ViewLine(route: .settingsModelTest) { _, _, context in
        AnyView(ModelTestPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _presses = State(initialValue: ModelTestPresses(acts: context.acts))
    }

    var body: some View {
        let source = context.source
        let state = modelTestState(
            ModelTestInputs(
                state: context.state,
                models: source.loader.state(Calls.modelList, ModelListParams()),
                compared: source.loader.state(Calls.modelCompared, ModelComparedParams()),
                facts: source.store.facts, operations: source.store.operations,
                zone: context.zone),
            presses: presses)
        PlacePage(
            ModelTestWords.title,
            back: { SettingsBack(page: .modelTest, navigation: context.navigation) },
            lead: { Phrase(ModelTestWords.lead, .lead) }
        ) {
            ModelTestPicker(state: state, presses: presses)
            ModelTestComparisonView(state: state) {
                Task {
                    await source.loader.tryAgain(Calls.modelCompared, ModelComparedParams())
                }
            }
            ModelTestRun(state: state, presses: presses, zone: context.zone)
            Phrase(ModelTestWords.note, .note)
        }
        .holdingRead(Calls.modelCompared, ModelComparedParams(), in: source.loader)
        .onDisappear {
            presses.compare?.leave()
            presses.cancel?.leave()
        }
    }
}

/// The model picked, and "Add a model", which the app cannot do yet.
private struct ModelTestPicker: View {
    let state: ModelTestState
    let presses: ModelTestPresses

    var body: some View {
        HStack {
            if let picked = state.picked {
                ModelTestMenu(state: state, picked: picked, presses: presses)
            }
            Spacer()
            VStack(alignment: .trailing, spacing: Space.inControl) {
                Button(ModelTestWords.addModel.text) {}
                    .buttonStyle(.canvas(.line, height: .small))
                    .disabled(true)
                Phrase(ModelTestWords.addModelNotYet, .note)
            }
        }
    }
}

/// The models' menu: each name is the settings' own, so it is drawn as a
/// record's text, not as the app's words.
private struct ModelTestMenu: View {
    let state: ModelTestState
    let picked: Int
    let presses: ModelTestPresses
    @State private var open = false

    var body: some View {
        Button {
            open.toggle()
        } label: {
            RecordTextView(state.choices[picked].shown, role: .said)
        }
        .buttonStyle(.chip)
        .overlay(alignment: .topLeading) {
            if open {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    ForEach(state.choices.indices, id: \.self) { index in
                        Button {
                            open = false
                            presses.pick(state.choices[index])
                        } label: {
                            RecordTextView(state.choices[index].shown, role: .pairValue)
                                .padding(.vertical, Space.related)
                                .padding(.horizontal, Space.blocks)
                                .frame(maxWidth: .infinity, alignment: .leading)
                        }
                        .buttonStyle(.press(.row))
                    }
                }
                .padding(Space.related)
                .frame(width: 264, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.bg))
                .overlay(RoundedRectangle(cornerRadius: Radius.card).strokeBorder(Palette.line))
                .offset(y: 40)
            }
        }
        .zIndex(open ? 1 : 0)
    }
}

/// The last comparison of the model picked.
private struct ModelTestComparisonView: View {
    let state: ModelTestState
    let tryAgain: @MainActor () -> Void

    var body: some View {
        switch state.comparison {
        case .loading: EmptyView()
        case .couldNotRead: SettingsNotRead(tryAgain: tryAgain)
        case .none: Phrase(ModelTestWords.never, .note)
        case .shown(let shown):
            RowGroup(ModelTestWords.onYourRequests, note: shown.when) {
                ForEach(shown.rows.indices, id: \.self) { index in
                    let row = shown.rows[index]
                    ListRow(
                        title: { SettingsShown(row.measure, role: .itemTitle) },
                        detail: {
                            HStack(spacing: Space.inControl) {
                                Phrase(ModelTestWords.inUse, .itemDetail)
                                figure(row.inUse, role: .itemDetail)
                            }
                        },
                        trailing: { figure(row.tried, role: .said) })
                }
                ListRow(
                    title: { Phrase(ModelTestWords.requirements, .itemTitle) },
                    trailing: { Phrase(shown.requirements, .said) })
                ListRow(
                    title: { Phrase(ModelTestWords.verdict, .itemTitle) },
                    trailing: { SettingsShown(shown.verdict, role: .said) })
            }
        }
    }

    /// A figure and its unit, or "Not run yet" with none.
    @ViewBuilder private func figure(_ figure: ModelTestFigure, role: TextRole) -> some View {
        if let number = figure.number {
            HStack(spacing: Space.inControl) {
                Phrase(number, role)
                RecordTextView(figure.unit, role: role)
            }
        } else {
            Phrase(ModelTestWords.notRunYet, role)
        }
    }
}

/// The control that runs the comparison, the comparison while it runs with
/// its "Stop", and the lines after the act.
private struct ModelTestRun: View {
    let state: ModelTestState
    let presses: ModelTestPresses
    let zone: DrawingZone

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if state.run.drawn, let picked = state.picked {
                ActButton(
                    ModelTestWords.run, kind: .ink, state: state.act.button
                ) { Task { await presses.start(state.choices[picked]) } }
                .disabled(!state.run.sends || isRunning)
            }
            switch state.work {
            case .running(let part, _)?:
                Phrase(ModelTestWords.running, .note)
                ProgressBar(part ?? 0) {
                    if state.stop.drawn {
                        TextLink(SettingsWords.stop, icon: .stop) { Task { await presses.stop() } }
                            .disabled(!state.stop.sends)
                    }
                }
            case .stopped?: Phrase(ModelTestWords.stopped, .note)
            case .done?, .failed?, .notReadable?, nil: EmptyView()
            }
            if let control = presses.compare {
                SettingsActAfter(
                    control: control, zone: zone, confirm: { await control.pressConfirming() })
            }
        }
    }

    private var isRunning: Bool {
        if case .running = state.work { return true }
        return false
    }
}
