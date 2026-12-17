// The status page: the heading and since when, the programs the service
// needs with whether each answers, the heartbeat, a row with the day's use
// that opens the usage settings, and the latest notices with the link to
// all of them. It is drawn from the store's status, which the watch keeps
// current; the page also holds `status.get`, and the notices' first page
// while the service lists them.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The status page.
struct StatusPage: View {
    let context: ScreenContext

    /// The route's view line.
    static let line = ViewLine(route: .status) { _, _, context in
        AnyView(StatusPage(context: context))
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
        }
    }

    @ViewBuilder private var todayDetail: some View {
        if let detail = state.today.detail { Phrase(detail, .itemDetail) }
    }
}

/// The latest notices, with the link to all of them. While it is shown it
/// holds the first page of `notice.list`, which fills the store.
private struct LatestNotices: View {
    let notices: [SavedNoticeRow]
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            RowGroup(StatusWords.latestNotices) {
                if notices.isEmpty {
                    Phrase(StatusWords.noNoticesYet, .note)
                }
                ForEach(notices, id: \.id) { notice in
                    StatusNoticeRow(notice: notice)
                }
            }
            TextLink(StatusWords.allNotices) { context.navigation.open(.notices) }
        }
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
                    // The model's name as the settings give it, then the
                    // app's own sentence on the same line.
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
        HStack(alignment: .top, spacing: 14) {
            When(notice.when)
            MarkedTextView(notice.text, role: .notice, outsideLabel: ShellWords.fromOutside)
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
                VStack(alignment: .leading, spacing: 8) {
                    Phrase(ReadWords.couldNotRead, .note)
                    TextLink(ReadWords.tryAgain, action: tryAgain)
                }
            }
        }
    }
}
