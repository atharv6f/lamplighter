// The status page: the heading and since when, the programs the service
// needs with whether each answers, the heartbeat, a row with the day's use
// that opens the usage settings, the latest notices with the link to all of
// them, and the switches that pause everything and keep all work here. It is drawn from the store's status, which
// the watch keeps current; the page also holds `status.get`, and the
// notices' first page while the service lists them.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The status page.
struct StatusPage: View {
    let context: ScreenContext
    @State private var keepSwitch: KeepHereSwitch
    @State private var pauseSwitch: PauseSwitch
    @State private var presses = ServicePresses()

    /// The route's view line. A new source gets a page of its own, since its
    /// act runner is another.
    static let line = ViewLine(route: .status) { _, _, context in
        AnyView(StatusPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        // The main source's switch is the app's, shared with the menu bar's
        // panel; another source's is made here, so the first frame has its
        // act. SwiftUI keeps the first.
        _keepSwitch = State(
            initialValue: context.keepHere
                ?? KeepHereSwitch(acts: context.acts, loader: context.source.loader))
        _pauseSwitch = State(initialValue: PauseSwitch(acts: context.acts))
    }

    var body: some View {
        let source = context.source
        let reads = StatusReads(of: source)
        Group {
            if let status = source.store.status {
                StatusContent(
                    state: statusState(
                        status, notices: noticesNewestFirst(source.store), reads: reads,
                        now: context.now(), zone: context.zone),
                    pause: pauseShown(
                        context.state, status: status, facts: source.store.facts,
                        now: context.now(), zone: context.zone),
                    keepSwitch: keepSwitch, pauseSwitch: pauseSwitch, presses: presses,
                    context: context)
            } else {
                StatusNotHeld(read: source.loader.state(Calls.statusGet, StatusGetParams())) {
                    Task { await source.loader.tryAgain(Calls.statusGet, StatusGetParams()) }
                }
            }
        }
        .holdingRead(Calls.statusGet, StatusGetParams(), in: source.loader)
    }
}

/// The page once a status is held.
private struct StatusContent: View {
    let state: StatusState
    let pause: PauseShown
    let keepSwitch: KeepHereSwitch
    let pauseSwitch: PauseSwitch
    let presses: ServicePresses
    let context: ScreenContext

    var body: some View {
        PlacePage(
            state.heading,
            lead: { Phrase(state.since, .lead) }
        ) {
            RowGroup(StatusWords.needs) {
                ForEach(state.programs.indices, id: \.self) { index in
                    StatusProgramRow(program: state.programs[index])
                }
                ListRow(
                    title: { Phrase(StatusWords.heartbeat, .itemTitle) },
                    detail: { Phrase(state.heartbeat.detail, .itemDetail) },
                    trailing: { Phrase(state.heartbeat.state, .said) })
            }
            SettingsCard {
                // The day's use opens the usage settings, on a service whose
                // settings the app can show.
                if context.opens(.settings(.usage)) {
                    SettingsLinkRow(
                        title: { Phrase(state.today.line, .itemTitle) },
                        detail: { todayDetail },
                        action: { context.navigation.open(.settings(.usage)) })
                } else {
                    SettingsRow(
                        title: { Phrase(state.today.line, .itemTitle) }, detail: { todayDetail })
                }
            }
            if let notices = state.notices {
                LatestNotices(notices: notices, context: context)
            }
            if pause.press.drawn {
                PauseRow(shown: pause, pauseSwitch: pauseSwitch, zone: context.zone)
            }
            // Only where its page opens: switching off is done there.
            if context.opens(.keepHere) {
                KeepHereRow(card: state.keepHere, keepSwitch: keepSwitch, context: context)
            }
            if let log = state.log {
                SettingsCard {
                    SettingsRow(
                        title: { Phrase(StatusWords.log, .itemTitle) },
                        // Selectable, so the path can be copied into Finder's
                        // Go to Folder or a Terminal.
                        detail: {
                            RecordTextView(log, role: TextRole.itemDetail.inMono)
                                .textSelection(.enabled)
                        })
                }
            }
            // Rarely needed, so at the foot; only where the source may run
            // the steps.
            if ServicePress.restart.isDrawn(from: context.stepSource) {
                ServicePressRow(presses: presses, context: context)
            }
        }
    }

    @ViewBuilder private var todayDetail: some View {
        if let detail = state.today.detail { Phrase(detail, .itemDetail) }
    }
}

/// "Restart" and "Stop", disabled while either runs, and what the last
/// press said when it did not do its work.
private struct ServicePressRow: View {
    let presses: ServicePresses
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            HStack(spacing: Space.related) {
                ForEach([ServicePress.restart, .stop], id: \.self) { press in
                    Button(action: {
                        Task {
                            await presses.press(
                                press, steps: context.steps, from: context.stepSource)
                        }
                    }) { Text(verbatim: press.words.text) }
                    .buttonStyle(.canvas(.line, height: .small))
                    .disabled(presses.running != nil)
                }
            }
            if let failed = presses.failed {
                switch failed.saying {
                case .words(let words): Phrase(failed.press.didNotWork + " " + words, .note)
                case .message(let text):
                    Phrase(failed.press.didNotWork, .note)
                    RecordTextView(text, role: .note)
                }
            }
        }
    }
}

/// "Pause everything", and what its last press said when it did not go through.
private struct PauseRow: View {
    let shown: PauseShown
    let pauseSwitch: PauseSwitch
    let zone: DrawingZone

    var body: some View {
        SettingsCard {
            SettingsRow(
                title: { Phrase(PauseWords.title, .itemTitle) },
                detail: { Phrase(shown.line, .itemDetail) },
                control: { PauseToggle(shown: shown, pauseSwitch: pauseSwitch) })
        }
        if let pause = pauseSwitch.pause, let resume = pauseSwitch.resume {
            SettingsActAfter(
                control: pause, zone: zone, confirm: { await pause.pressConfirming() },
                pressAgain: { await pauseSwitch.flipped(to: true) })
            SettingsActAfter(
                control: resume, zone: zone, confirm: { await resume.pressConfirming() },
                pressAgain: { await pauseSwitch.flipped(to: false) })
        }
    }
}

/// The keep-here switch, a row that opens its page. Switched on, it is
/// sent; switched off, it opens the page, which shows what would go on.
private struct KeepHereRow: View {
    let card: KeepHereCard
    let keepSwitch: KeepHereSwitch
    let context: ScreenContext

    var body: some View {
        SettingsCard {
            SettingsLinkRow(
                title: { Phrase(KeepHereWords.title, .itemTitle) },
                detail: { Phrase(card.line, .itemDetail) },
                control: {
                    Toggle(isOn: switchedTo) { Text(verbatim: KeepHereWords.title.text) }
                        .toggleStyle(.canvasSwitch)
                        .disabled(!(keepSwitch.control?.state.isAtAnEnd ?? false))
                },
                action: { context.navigation.open(.keepHere) })
        }
        if let control = keepSwitch.control {
            KeepHereAfter(keepSwitch: keepSwitch, control: control, zone: context.zone)
        }
    }

    /// The switch shows what the status says.
    private var switchedTo: Binding<Bool> {
        Binding(
            get: { card.on },
            set: { on in
                Task {
                    await keepSwitch.switchedAway(to: on) { context.navigation.open($0) }
                }
            })
    }
}

/// The latest notices, with the link to all of them. While it is shown it
/// holds the first page of `notice.list`, which fills the store.
private struct LatestNotices: View {
    let notices: [SavedNoticeRow]
    let context: ScreenContext
    @State private var onScreen: [ItemId: SavedNoticeRow] = [:]

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            RowGroup(StatusWords.latestNotices) {
                if notices.isEmpty {
                    Phrase(StatusWords.noNoticesYet, .note)
                }
                ForEach(notices, id: \.id) { notice in
                    StatusNoticeRow(notice: notice)
                        .onScreenWhenSent(notice, in: $onScreen)
                }
            }
            TextLink(StatusWords.allNotices) { context.navigation.open(.notices) }
        }
        .tellingNoticesOnScreen(onScreen, page: "status.notices", context: context)
        .holdingList(Calls.noticeList, NoticeListParams(), in: context.source.loader)
    }
}

/// A program the service watches: its name, the line under it, and whether
/// it answers.
private struct StatusProgramRow: View {
    let program: StatusProgram

    var body: some View {
        ListRow(
            title: {
                switch program.name {
                case .words(let words): Phrase(words, .itemTitle)
                case .notKnown(let name): RecordTextView(name, role: .itemTitle)
                }
            },
            detail: {
                switch program.detail {
                case .words(let words): Phrase(words, .itemDetail)
                case .model(let name, let allWorkRunsOnIt):
                    // The model's name, then the app's own sentence on the
                    // same line.
                    HStack(spacing: 0) {
                        RecordTextView(name, role: .itemDetail)
                        if allWorkRunsOnIt { Phrase(StatusWords.allWorkRunsOnIt, .itemDetail) }
                    }
                case nil: EmptyView()
                }
            },
            trailing: { Outcome(program.answering ? .pass : .fail, program.state) })
    }
}

/// A notice on the status page: when, then what it says.
private struct StatusNoticeRow: View {
    let notice: SavedNoticeRow

    var body: some View {
        HStack(alignment: .top, spacing: Space.inCard) {
            // Wide enough for a date with its time.
            When(notice.when, width: 128)
            MarkedTextView(notice.text, role: .noticeText, outsideLabel: ShellWords.fromOutside)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

/// In place of the page while no status is held: nothing while the read is
/// on its way, and the failure with "Try again" when it failed.
private struct StatusNotHeld: View {
    let read: ReadState<InTheStore>
    let tryAgain: () -> Void

    var body: some View {
        PlainPage {
            if case .failed = read {
                VStack(alignment: .leading, spacing: Space.related) {
                    Phrase(ReadWords.couldNotRead, .note)
                    TextLink(ReadWords.tryAgain, icon: .tryAgain, action: tryAgain)
                }
            }
        }
    }
}
