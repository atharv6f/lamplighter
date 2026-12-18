// The notices page: every notice the service saved, newest first, each with
// when it was saved, what it says, whether a copy went to the phone, and a
// press for the ones that point at a place. The page holds `notice.list`,
// whose pages fill the store, and reads the next page when the last row
// comes into view.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The notices page.
struct NoticesPage: View {
    let context: ScreenContext

    /// The route's view line.
    static let line = ViewLine(route: .notices) { _, _, context in
        AnyView(NoticesPage(context: context))
    }

    var body: some View {
        let source = context.source
        let navigation = context.navigation
        PlacePage(
            StatusWords.notices,
            back: {
                BackLink(StatusWords.status) {
                    // The status page it came from, or that page anew when
                    // this one was opened some other way.
                    if navigation.canGoBack {
                        navigation.back()
                    } else {
                        navigation.openTop(.status)
                    }
                }
            },
            lead: { Phrase(StatusWords.noticesLead, .lead) }
        ) {
            NoticesList(
                rows: noticesNewestFirst(source.store).map {
                    SavedNoticeRow($0, now: context.now(), zone: context.zone)
                },
                read: source.loader.list(Calls.noticeList, NoticeListParams()),
                context: context,
                readMore: {
                    Task { await source.loader.readMore(Calls.noticeList, NoticeListParams()) }
                },
                tryAgain: {
                    Task { await source.loader.tryAgain(Calls.noticeList, NoticeListParams()) }
                })
        }
        .holdingList(Calls.noticeList, NoticeListParams(), in: source.loader)
    }
}

/// The rows, and under them what the read of the list says: nothing while
/// it is on its way or done, the failure with "Try again" when it failed.
private struct NoticesList: View {
    let rows: [SavedNoticeRow]
    let read: ReadState<PagedList<InTheStore>>
    let context: ScreenContext
    let readMore: () -> Void
    let tryAgain: () -> Void
    @State private var onScreen: [ItemId: SavedNoticeRow] = [:]

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if rows.isEmpty {
                if case .loaded = read { Phrase(StatusWords.noNoticesYet, .note) }
            } else {
                RowList {
                    ForEach(rows, id: \.id) { row in
                        NoticesPageRow(row: row, context: context)
                            .onScreenWhenSent(row, in: $onScreen)
                            .onAppear {
                                // The last row in view: the next page, when
                                // the list has one.
                                if row.id == rows.last?.id { readMore() }
                            }
                    }
                }
            }
            switch read {
            case .failed:
                // The first page failed.
                ReadFailed(tryAgain: tryAgain)
            case .loaded(let list):
                if case .failed = list.more { ReadFailed(tryAgain: readMore) }
            case .notAsked, .loading:
                EmptyView()
            }
        }
        .tellingNoticesOnScreen(onScreen, page: "notices", context: context)
    }
}

/// A notice on its page: when, what it says with the line under it, and the
/// press for a notice that points at a place.
private struct NoticesPageRow: View {
    let row: SavedNoticeRow
    let context: ScreenContext

    var body: some View {
        // The time sits on the message's first line, in a column wide
        // enough for a date with its time.
        HStack(alignment: .firstTextBaseline, spacing: 14) {
            When(row.when, width: 128)
            VStack(alignment: .leading, spacing: 2) {
                MarkedTextView(row.text, role: .noticeText, outsideLabel: ShellWords.fromOutside)
                if row.toPhone { Phrase(StatusWords.alsoToPhone, .itemDetail) }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            // The press only where the gate opens its place.
            if let opens = row.opens, context.opens(opens.route) {
                Button(action: { context.navigation.open(opens.route) }) {
                    Text(verbatim: opens.words.text)
                }
                .buttonStyle(.canvas(.line, height: .small))
            }
        }
    }
}

/// A read that failed, and the link that asks again.
private struct ReadFailed: View {
    let tryAgain: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Phrase(ReadWords.couldNotRead, .note)
            TextLink(ReadWords.tryAgain, action: tryAgain)
        }
    }
}
