// "Try another model": how a model on this Mac did on the owner's own past
// requests, beside the one in use, and the control that measures it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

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

/// The model picked. No call adds a model, so the page offers none to add:
/// a control that only said it could not be pressed was a dead end.
private struct ModelTestPicker: View {
    let state: ModelTestState
    let presses: ModelTestPresses

    var body: some View {
        HStack {
            if let picked = state.picked {
                ModelTestMenu(state: state, picked: picked, presses: presses)
            }
            Spacer()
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
