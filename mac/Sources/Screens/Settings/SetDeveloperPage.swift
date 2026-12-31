// The developer settings page: the tools that look into a run and at the
// evidence, the trial copy, whether chats show tokens and traces, the trace
// viewer's port, and the settings file. A row is drawn only while the page it
// leads to opens. The traces and the settings file open outside the app, which
// only the owner's own app can do.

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
        let loader = context.source.loader
        let day = RecordDayParams(day: developerToday(context.now()))
        let state = setDeveloperState(
            SetDeveloperInputs(
                state: context.state,
                settings: loader.state(Calls.settingsGet, SettingsGetParams()),
                day: loader.state(Calls.recordDay, day), facts: context.source.store.facts,
                trial: context.trial?.state),
            switches: context.switches, presses: presses)
        PlacePage(SetDeveloperWords.title, width: .settings) {
            tools(state)
            if let notOpened = state.notOpened { Phrase(notOpened, .note) }
            SetDeveloperOwnSettings(state: state, presses: presses, context: context)
            moreTools(state)
        }
        .holdingRead(Calls.recordDay, day, in: loader)
        .onDisappear { presses.port?.leave() }
    }

    private func tools(_ state: SetDeveloperState) -> some View {
        SettingsGroup {
            SetDeveloperTracesRow(state: state, presses: presses)
            link(SetDeveloperWords.compare, to: .recordCompare(first: nil, second: nil))
            runLink(SetDeveloperWords.rerun, state.newestRun) { .rerun($0, step: 1) }
            link(SetDeveloperWords.safetyLog, to: .safetyRecord)
            link(SetDeveloperWords.crashTests, to: .killTests)
            link(SetDeveloperWords.experiments, to: .experiments)
            link(SetDeveloperWords.versions, to: .configs)
            SetDeveloperTrialRow(row: state.trial) { context.trial?.open() }
        }
    }

    private func moreTools(_ state: SetDeveloperState) -> some View {
        SettingsGroup(SetDeveloperWords.moreTools) {
            runLink(SetDeveloperWords.sent, state.newestRun) { .recordSent($0) }
            link(SetDeveloperWords.pastQuestions, to: .questionHistory)
            link(SetDeveloperWords.weeklyCheck, to: .audit)
            link(SetDeveloperWords.speed, to: .machinery)
            link(SetDeveloperWords.improvement, to: .improvement)
            link(SetDeveloperWords.memoryTest, to: .memoryTest)
            link(SetDeveloperWords.modelTest, to: .settings(.modelTest))
            link(SetDeveloperWords.parts, to: .parts)
            link(SetDeveloperWords.words, to: .words)
        }
    }

    /// A row that opens a page, drawn only while the page opens.
    @ViewBuilder private func link(_ name: AppWords, to route: Route) -> some View {
        if context.opens(route) {
            SettingsLinkRow(name) { context.navigation.open(route) }
        }
    }

    /// A row that opens a page about one run: today's newest. Without one it
    /// opens nothing, and says why once that is known.
    @ViewBuilder private func runLink(
        _ name: AppWords, _ newest: DeveloperNewestRun, to route: (RunId) -> Route
    ) -> some View {
        if let run = newest.run {
            link(name, to: route(run))
        } else {
            SettingsRow(name) { if let why = newest.why { Phrase(why, .settingValue) } }
        }
    }
}

/// "Traces", which opens the trace viewer in the browser.
private struct SetDeveloperTracesRow: View {
    let state: SetDeveloperState
    let presses: SetDeveloperPresses

    var body: some View {
        switch state.viewer {
        case .answering(let address):
            row(value: nil) { Task { await presses.openViewer(address) } }
        case .notAnswering(let address):
            row(value: SetDeveloperWords.notAnswering) {
                Task { await presses.openViewer(address) }
            }
        case .off: plain(SetDeveloperWords.tracesOff)
        case .couldNotRead: plain(ReadWords.couldNotRead)
        case .loading: plain(nil)
        }
    }

    @ViewBuilder private func row(
        value: AppWords?, open: @escaping () -> Void
    ) -> some View {
        if state.opens {
            SettingsLinkRow(SetDeveloperWords.traces, value: value, action: open)
        } else {
            plain(value)
        }
    }

    private func plain(_ value: AppWords?) -> some View {
        SettingsRow(SetDeveloperWords.traces) {
            if let value { Phrase(value, .settingValue) }
        }
    }
}

/// The trial copy's row: a press opens it, unless it is being opened or
/// cannot be opened from here.
private struct SetDeveloperTrialRow: View {
    let row: DeveloperTrialRow
    let open: @MainActor () -> Void

    var body: some View {
        switch row {
        case .opens: SettingsLinkRow(SetDeveloperWords.trialCopy) { open() }
        case .opening:
            SettingsRow(SetDeveloperWords.trialCopy) {
                Phrase(SetDeveloperWords.trialOpening, .settingValue)
            }
        case .couldNotOpen(let problem):
            VStack(alignment: .leading, spacing: Space.related) {
                SettingsLinkRow(SetDeveloperWords.trialCopy) { open() }
                SetDeveloperTrialProblem(problem: problem)
            }
        case .notFromHere:
            SettingsRow(SetDeveloperWords.trialCopy) {
                Phrase(SetDeveloperWords.trialNotFromHere, .settingValue)
            }
        }
    }
}

/// Why the trial copy could not be opened.
private struct SetDeveloperTrialProblem: View {
    let problem: DeveloperTrialProblem

    var body: some View {
        switch problem {
        case .didNotStart(let saying):
            VStack(alignment: .leading, spacing: Space.inControl) {
                Outcome(.fail, SetDeveloperWords.trialDidNotStart)
                StepSayingView(saying: saying)
            }
        case .unsafeFolder: Outcome(.fail, SetDeveloperWords.trialUnsafeFolder)
        case .didNotLink: Outcome(.fail, SetDeveloperWords.trialDidNotLink)
        }
    }
}

/// What chats show, the trace viewer's port, and the settings file.
private struct SetDeveloperOwnSettings: View {
    let state: SetDeveloperState
    let presses: SetDeveloperPresses
    let context: ScreenContext

    var body: some View {
        SettingsGroup {
            SettingsSwitchRow(name: SetDeveloperWords.showInChats, isOn: state.showsInChats) {
                presses.showInChats($0)
            }
            if state.port.field.drawn {
                SettingsRow(SetDeveloperWords.port, detail: state.port.typedProblem) {
                    SetDeveloperPortField(
                        port: state.port, presses: presses, loader: context.source.loader)
                }
            }
            if state.opens {
                SettingsRow(SetDeveloperWords.settingsFile) {
                    Button(SetDeveloperWords.open.text) {
                        Task { await presses.showSettingsFile() }
                    }
                    .buttonStyle(.settingWord)
                }
            }
        }
        if case .disabled(let off) = state.port.field {
            Phrase(off.controlsOffWords, .note)
        }
        if let control = presses.port {
            SettingsActAfter(
                control: control, zone: context.zone, confirm: { await control.pressConfirming() })
        }
    }
}

/// The port's field, which shows the saved port until the owner types another
/// and sends it with Return.
private struct SetDeveloperPortField: View {
    let port: SetDeveloperPort
    @Bindable var presses: SetDeveloperPresses
    let loader: ReadLoader

    var body: some View {
        // Written out before it is a text: put into a label, 6006 is drawn as
        // an amount, "6,006".
        TextField(
            text: $presses.typedPort, prompt: Text(verbatim: port.saved.map(String.init) ?? "")
        ) {
            Text(verbatim: SetDeveloperWords.port.text)
        }
        .fieldLook()
        .frame(width: 88)
        .disabled(!port.field.sends || port.act == .sending)
        .onSubmit {
            guard let rev = shownRev else { return }
            Task { await presses.sendPort(shownRev: rev) { shownRev == rev } }
        }
    }

    private var shownRev: Rev? {
        loader.state(Calls.settingsGet, SettingsGetParams()).answer?.rev
    }
}
