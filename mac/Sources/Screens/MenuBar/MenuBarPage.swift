// The menu bar's panel, as the canvas draws it: the ask field, what needs
// the owner, the work under way with its "Stop", the switches that pause
// everything and keep all work here, and the foot with the state's word, what runs next and "Open". It is drawn
// from the main store and reads nothing by itself. A press that opens a
// route opens the main window there, and the panel closes: nothing is
// answered in the panel.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The panel's route's view.
enum MenuBarPage {
    /// The route's view line.
    static let line = ViewLine(route: .menuBar) { _, _, context in
        AnyView(MenuBarPanelView(context: context))
    }
}

private struct MenuBarPanelView: View {
    let context: ScreenContext
    @State private var start: HomeStart
    @State private var keepSwitch: KeepHereSwitch
    @State private var pauseSwitch: PauseSwitch

    init(context: ScreenContext) {
        self.context = context
        // Made here so the first frame has its act; SwiftUI keeps the first.
        _start = State(
            initialValue: HomeStart(acts: context.acts, navigation: context.navigation))
        // The owner's panel shares the app's switch with the keep-here page;
        // a panel drawn from another source, as in the trial copy, has its
        // own.
        _keepSwitch = State(
            initialValue: context.keepHere
                ?? KeepHereSwitch(acts: context.acts, loader: context.source.loader))
        _pauseSwitch = State(initialValue: PauseSwitch(acts: context.acts))
    }

    var body: some View {
        let state = panelState(
            context.source.store, state: context.state, now: context.now(), zone: context.zone)
        VStack(alignment: .leading, spacing: Space.inCard) {
            PanelAsk(start: start, zone: context.zone)
            if state.needsYouCount > 0 {
                PanelNeeds(state: state, context: context)
                Rectangle().fill(Palette.line).frame(height: 1)
            }
            if !state.working.isEmpty {
                PanelWorkList(working: state.working, acts: context.acts)
                Rectangle().fill(Palette.line).frame(height: 1)
            }
            if state.pause.press.drawn {
                PanelPause(shown: state.pause, pauseSwitch: pauseSwitch)
            }
            if context.opens(.keepHere) {
                PanelKeepHere(on: state.keepHere, keepSwitch: keepSwitch, context: context)
            }
            Spacer(minLength: 0)
            PanelFootView(foot: state.foot, context: context)
        }
        .padding(Space.inCard)
        // As tall as what it holds: the panel's host sets the most it takes.
        .frame(width: 360, alignment: .topLeading)
        .background(Palette.bg)
    }
}

/// "Ask Lamplighter": a new chat with the words typed, which opens in the
/// main window once the service saved it.
private struct PanelAsk: View {
    @Bindable var start: HomeStart
    let zone: DrawingZone

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            TextField(
                text: $start.draft, prompt: Text(verbatim: MenuBarWords.ask.text)
            ) {
                Text(verbatim: MenuBarWords.ask.text)
            }
            .textFieldStyle(.plain)
            .textStyle(.body)
            .foregroundStyle(Palette.ink)
            .autocorrectionDisabled()
            .accessibilityLabel(Text(verbatim: MenuBarWords.ask.text))
            .onSubmit { send() }
            .padding(.horizontal, Space.inCard)
            .frame(minHeight: 44)
            .overlay(Capsule().strokeBorder(Palette.line, lineWidth: 1))
            .disabled(start.control == nil || start.control?.state == .sending)
            if let control = start.control,
                let after = actAfter(
                    control.state, canTryAgain: control.canTryAgain,
                    proofNotPossible: control.proofNotPossible)
            {
                ActAfterLines(after, drawing: [.pressAgain, .tryAgain]) { offer in
                    switch offer {
                    case .pressAgain: send()
                    case .tryAgain: Task { await start.tryAgain() }
                    case .seeWhatWasSaved, .openWorkingChat: break
                    }
                }
            }
        }
    }

    private func send() {
        guard start.hasMessage else { return }
        // The panel's box links nothing, so nothing kept on this Mac goes with it.
        Task { await start.send(sendOut: false) }
    }
}

/// "Needs you", its count, the first two as links, and "and 6 more".
private struct PanelNeeds: View {
    let state: PanelState
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack(spacing: Space.related) {
                Dot(.needs, size: .size8).accessibilityHidden(true)
                Phrase(MenuBarWords.needsYou, .panelHeading)
                Spacer(minLength: 0)
                Text(verbatim: AppWords(state.needsYouCount).text).role(.panelHeading)
            }
            .accessibilityElement(children: .combine)
            ForEach(state.needsYou.indices, id: \.self) { index in
                PanelNeedRow(need: state.needsYou[index], context: context)
            }
            if let more = state.more {
                Button(action: { context.navigation.openTop(.home) }) {
                    Text(verbatim: more.text).role(.panelMore)
                }
                .buttonStyle(.press(.link))
            }
        }
    }
}

/// A thing that needs the owner: what it is, its chat and when it closes.
/// A press opens the main window at it, where it is answered.
private struct PanelNeedRow: View {
    let need: PanelNeed
    let context: ScreenContext

    var body: some View {
        Button(action: { context.navigation.openTop(need.opens) }) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                MarkedTextView(
                    inRow: need.line, role: .panelTitle, outsideLabel: ShellWords.fromOutside)
                HStack(spacing: 0) {
                    if let chat = need.chat {
                        PanelChatName(name: chat, role: .panelDetail)
                    }
                    if let closes = need.closes {
                        Phrase(need.chat == nil ? closes : ". " + closes, .panelDetail)
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
        .disabled(!context.opens(need.opens))
    }
}

/// "Working": each session at work, with the round "Stop".
private struct PanelWorkList: View {
    let working: [PanelWorking]
    let acts: ActRunner?

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            Phrase(MenuBarWords.working, .panelHeading)
            ForEach(working, id: \.session) { row in
                PanelWorkRow(working: row, acts: acts)
            }
        }
    }
}

/// A session at work: its job's or chat's name, its step, and "Stop", which
/// sends `session.stop` with the run that was drawn.
private struct PanelWorkRow: View {
    let working: PanelWorking
    @State private var control: ActControl<SessionStopParams, SessionStopReturns>?

    init(working: PanelWorking, acts: ActRunner?) {
        self.working = working
        _control = State(initialValue: acts?.control(for: Calls.sessionStop))
    }

    var body: some View {
        HStack(spacing: Space.blocks) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                switch working.name {
                case .chat(let name): PanelChatName(name: name, role: .panelTitle)
                case .job(let job): RecordTextView(job, role: .panelTitle)
                }
                Phrase(working.line, .panelDetail)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if let stop = working.stop, let control {
                Button(action: { Task { await control.press(stop) } }) {
                    RoundedRectangle(cornerRadius: Radius.mark)
                        .fill(Palette.white)
                        .frame(width: 9, height: 9)
                        .frame(width: 28, height: 28)
                        .background(Circle().fill(Palette.teal))
                }
                .buttonStyle(.press(.mark(radius: 14)))
                .accessibilityLabel(Text(verbatim: MenuBarWords.stop.text))
                .disabled(!control.state.isAtAnEnd)
            }
        }
    }
}

/// "Keep all work on this Mac", with "On" or "Off" and the switch. Switched
/// off, or met with a challenge, it opens the keep-here page in the main
/// window.
private struct PanelKeepHere: View {
    let on: Bool
    let keepSwitch: KeepHereSwitch
    let context: ScreenContext

    var body: some View {
        HStack(spacing: Space.blocks) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                Phrase(KeepHereWords.title, .panelTitle)
                Phrase(on ? MenuBarWords.on : MenuBarWords.off, .panelDetail)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            Toggle(isOn: switchedTo) { Text(verbatim: KeepHereWords.title.text) }
                .toggleStyle(.canvasSwitch)
                .disabled(!(keepSwitch.control?.state.isAtAnEnd ?? false))
        }
    }

    /// The switch shows what the status says.
    private var switchedTo: Binding<Bool> {
        Binding(
            get: { on },
            set: { switched in
                Task {
                    await keepSwitch.switchedInPanel(to: switched) {
                        context.navigation.openTop($0)
                    }
                }
            })
    }
}

/// "Pause everything", with since when. Pausing and resuming are one press.
private struct PanelPause: View {
    let shown: PauseShown
    let pauseSwitch: PauseSwitch

    var body: some View {
        HStack(spacing: Space.blocks) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                Phrase(PauseWords.title, .panelTitle)
                Phrase(shown.line, .panelDetail)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            PauseToggle(shown: shown, pauseSwitch: pauseSwitch)
        }
    }
}

/// The foot: the lamp as a plain dot, the state's word and what runs next,
/// and "Open".
private struct PanelFootView: View {
    let foot: PanelFoot
    let context: ScreenContext

    var body: some View {
        HStack(spacing: Space.related) {
            Dot(foot.light.dot, size: .size7).accessibilityHidden(true)
            HStack(spacing: 0) {
                Phrase(foot.word, .panelDetail)
                if let next = foot.next {
                    Phrase(MenuBarWords.next, .panelDetail)
                    RecordTextView(next.job, role: .panelDetail)
                    Phrase(MenuBarWords.at + next.at, .panelDetail)
                }
            }
            .lineLimit(1)
            Spacer(minLength: 0)
            Button(action: { context.navigation.openTop(.home) }) {
                Text(verbatim: MenuBarWords.open.text).role(.panelOpen)
            }
            .buttonStyle(.press(.link))
        }
    }
}

/// A chat's name: the name the owner gave it, its first words, or the app's
/// own words when it has neither.
private struct PanelChatName: View {
    let name: SideChatName
    let role: TextRole

    var body: some View {
        switch name {
        case .named(let words): RecordTextView(words, role: role)
        case .firstWords(let words):
            MarkedTextView(inRow: words, role: role, outsideLabel: ShellWords.fromOutside)
        case .unnamed: Phrase(ShellWords.unnamedChat, role)
        }
    }
}

extension TextRole {
    /// The panel's section headings and the count.
    static let panelHeading = TextRole(.small.semibold, Palette.ink3)
    /// A row's first line.
    static let panelTitle = TextRole(.body.semibold, Palette.ink)
    /// A row's second line, and the foot's words.
    static let panelDetail = TextRole(.small, Palette.ink3)
    /// "and 6 more".
    static let panelMore = TextRole(.small, Palette.ink2)
    /// "Open".
    static let panelOpen = TextRole(.body, Palette.ink)
}
