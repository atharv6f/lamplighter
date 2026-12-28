// The developer settings page: the app's switch that shows Developer in the
// side menu, the trace viewer with its port, the settings file, and the
// trial copy. Only the port goes to the service; the address's host is
// always this Mac. "Open Phoenix" and "Show in Finder" are drawn only where
// the app can open anything outside it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The developer settings page.
struct SetDeveloperPage: View {
    let context: ScreenContext
    @State private var presses: SetDeveloperPresses

    /// The route's view line.
    static let line = ViewLine(route: .settingsDeveloper) { _, _, context in
        AnyView(SetDeveloperPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _presses = State(
            initialValue: SetDeveloperPresses(
                acts: context.acts, switches: context.switches, opener: context.opener))
    }

    var body: some View {
        let settings = context.source.loader.state(Calls.settingsGet, SettingsGetParams())
        let state = setDeveloperState(
            state: context.state, settings: settings, facts: context.source.store.facts,
            developerOpens: context.opens(.developer),
            modelTestOpens: context.opens(.settings(.modelTest)), switches: context.switches,
            presses: presses)
        PlacePage(SetDeveloperWords.title) {
            SettingsGroup {
                SettingsRow(
                    title: { Phrase(SetDeveloperWords.showDeveloper, .itemTitle) },
                    detail: { Phrase(SetDeveloperWords.showDeveloperDetail, .itemDetail) },
                    control: {
                        Toggle(
                            isOn: Binding(
                                get: { state.showsDeveloper }, set: { presses.showDeveloper($0) })
                        ) {
                            Text(verbatim: SetDeveloperWords.showDeveloper.text)
                        }
                        .toggleStyle(.canvasSwitch)
                        .labelsHidden()
                    })
            }
            SetDeveloperTraces(state: state, settings: settings, presses: presses, context: context)
            SettingsGroup(SetDeveloperWords.files) {
                SettingsRow(
                    title: { Phrase(SetDeveloperWords.settingsFile, .itemTitle) },
                    detail: { Phrase(SetDeveloperWords.settingsFileDetail, .itemDetail) },
                    control: {
                        if state.opens {
                            Button(SetDeveloperWords.showInFinder.text) {
                                Task { await presses.showSettingsFile() }
                            }
                            .buttonStyle(.canvas(.line, height: .small))
                        }
                    })
                if let trialCopy = state.trialCopy {
                    SettingsLinkRow(
                        title: { Phrase(SetDeveloperWords.trialCopy, .itemTitle) },
                        detail: { Phrase(SetDeveloperWords.trialCopyDetail, .itemDetail) },
                        action: { context.navigation.openTop(trialCopy) })
                }
            }
            if context.opens(.memoryTest) {
                SettingsGroup {
                    SettingsLinkRow(
                        title: { Phrase(MemoryWords.testTitle, .itemTitle) },
                        detail: { Phrase(MemoryWords.testLink, .itemDetail) },
                        action: { context.navigation.open(.memoryTest) })
                }
            }
            if context.opens(.audit) {
                SettingsGroup {
                    SettingsLinkRow(
                        title: { Phrase(LookingBackWords.auditTitle, .itemTitle) },
                        detail: { Phrase(LookingBackWords.auditLink, .itemDetail) },
                        action: { context.navigation.open(.audit) })
                }
            }
            if let modelTest = state.modelTest {
                SettingsGroup {
                    SettingsLinkRow(
                        title: { Phrase(ModelTestWords.title, .itemTitle) },
                        action: { context.navigation.open(modelTest) })
                }
            }
            if let notOpened = state.notOpened {
                Phrase(notOpened, .note)
            }
        }
        .onDisappear { presses.port?.leave() }
    }
}

/// "Traces": the viewer, whether it answers, and its port.
private struct SetDeveloperTraces: View {
    let state: SetDeveloperState
    let settings: ReadState<SettingsGetReturns>
    @Bindable var presses: SetDeveloperPresses
    let context: ScreenContext

    var body: some View {
        SettingsGroup(SetDeveloperWords.traces) {
            SettingsRow(
                title: { Phrase(SetDeveloperWords.phoenix, .itemTitle) },
                detail: { Phrase(SetDeveloperWords.phoenixDetail, .itemDetail) },
                control: { viewer })
            SettingsRow(
                title: { Phrase(SetDeveloperWords.address, .itemTitle) },
                detail: {
                    VStack(alignment: .leading, spacing: Space.inControl) {
                        Phrase(SetDeveloperWords.addressDetail, .itemDetail)
                        if let problem = state.port.typedProblem {
                            Phrase(problem, .note)
                        }
                    }
                },
                control: { port })
        }
        if case .disabled(let off) = state.port.field {
            Phrase(off.controlsOffWords, .note)
        }
        if let control = presses.port {
            SettingsActAfter(
                control: control, zone: context.zone, confirm: { await control.pressConfirming() })
        }
    }

    /// Whether the viewer answers, and "Open Phoenix".
    @ViewBuilder private var viewer: some View {
        switch state.viewer {
        case .answering(let address):
            HStack(spacing: Space.blocks) {
                Outcome(.pass, SetDeveloperWords.answering)
                open { await presses.openViewer(address) }
            }
        case .notAnswering(let address):
            HStack(spacing: Space.blocks) {
                Outcome(.fail, SetDeveloperWords.notAnswering)
                open { await presses.openViewer(address) }
            }
        case .off: Phrase(SetDeveloperWords.tracesOff, .said)
        case .couldNotRead: Phrase(ReadWords.couldNotRead, .said)
        case .loading: EmptyView()
        }
    }

    /// "Open Phoenix", where the app can open anything outside it.
    @ViewBuilder private func open(_ opening: @escaping @MainActor () async -> Void) -> some View {
        if state.opens {
            Button(SetDeveloperWords.openPhoenix.text) { Task { await opening() } }
                .buttonStyle(.canvas(.line, height: .small))
        }
    }

    /// "127.0.0.1 :" and the port's field, which shows the saved port until
    /// the owner types another and sends it with Return.
    @ViewBuilder private var port: some View {
        if state.port.field.drawn, case .loaded(let answer) = settings {
            let loader = context.source.loader
            let rev = answer.rev
            HStack(spacing: Space.related) {
                Phrase(SetDeveloperWords.host, .said)
                TextField(
                    state.port.saved.map { "\($0)" } ?? SetDeveloperWords.portField.text,
                    text: $presses.typedPort
                )
                .fieldLook()
                .frame(width: 72)
                .accessibilityLabel(Text(verbatim: SetDeveloperWords.portField.text))
                .disabled(!state.port.field.sends || state.port.act == .sending)
                .onSubmit {
                    Task {
                        await presses.sendPort(shownRev: rev) {
                            guard
                                case .loaded(let now) = loader.state(
                                    Calls.settingsGet, SettingsGetParams())
                            else { return false }
                            return now.rev == rev
                        }
                    }
                }
            }
        }
    }
}
