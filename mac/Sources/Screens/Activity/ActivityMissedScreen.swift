// The page of what did not run this week, behind the board's Didn't run.
// It holds `job.runs` from the start of the owner's day six days ago and
// reads more of the week as the owner nears the list's end.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of what did not run.
struct ActivityMissedScreen: View {
    let context: ScreenContext

    /// The route's view line.
    static let line = ViewLine(route: .activityMissed) { _, _, context in
        AnyView(ActivityMissedScreen(context: context).id(ObjectIdentifier(context.source)))
    }

    var body: some View {
        let now = context.now()
        let params = activityMissedParams(now: now, in: context.zone)
        let loader = context.source.loader
        PlacePage(
            ActivityWords.missedTitle,
            back: {
                BackLink(ActivityWords.backToActivity) {
                    context.navigation.openTop(.activity)
                }
            },
            lead: { Phrase(ActivityWords.missedLead, .lead) }
        ) {
            switch loader.list(Calls.jobRuns, params) {
            case .notAsked, .loading:
                EmptyView()
            case .failed:
                ActivityCouldNotRead {
                    Task { await loader.tryAgain(Calls.jobRuns, params) }
                }
            case .loaded(let list):
                let state = activityMissedState(list, now: now, zone: context.zone)
                if state.today.isEmpty && state.earlier.isEmpty && state.more == .end {
                    Phrase(ActivityWords.allRanOnTime, .note)
                }
                if !state.today.isEmpty {
                    ActivityMissedGroup(
                        label: ActivityWords.today, rows: state.today, context: context)
                }
                if !state.earlier.isEmpty {
                    ActivityMissedGroup(
                        label: ActivityWords.earlierThisWeek, rows: state.earlier,
                        context: context)
                }
                ActivityListEnd(more: state.more) {
                    Task { await loader.readMore(Calls.jobRuns, params) }
                }
            }
        }
        .holdingList(Calls.jobRuns, params, in: loader)
    }
}

/// One group of the page: its label and its rows.
private struct ActivityMissedGroup: View {
    let label: AppWords
    let rows: [ActivityMissedRow]
    let context: ScreenContext

    var body: some View {
        RowGroup(label) {
            ForEach(rows) { row in
                HStack(alignment: .top, spacing: Space.inCard) {
                    When(row.when, width: 104)
                    VStack(alignment: .leading, spacing: Space.inControl) {
                        FlowRow(spacing: Space.blocks) {
                            ActivityJobLink(job: row.job, context: context)
                            ActivityShownValue(value: row.what, role: .missedWhat)
                        }
                        if let why = row.why {
                            ActivityLineView(line: why, role: .note)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }
    }
}

/// A job's name that opens the job's page, when this build and this
/// service can show it.
struct ActivityJobLink: View {
    let job: JobId
    var role: TextRole = .itemTitle
    let context: ScreenContext

    var body: some View {
        let name = RecordTextView(RecordText(job.rawValue), role: role)
        if context.opens(.job(job)) {
            Button {
                context.navigation.open(.job(job))
            } label: {
                name
            }
            .buttonStyle(.press(.link))
            .accessibilityAddTraits(.isLink)
        } else {
            name
        }
    }
}

/// In place of a read that failed: the words, and "Try again".
struct ActivityCouldNotRead: View {
    let tryAgain: @MainActor () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Phrase(ReadWords.couldNotRead, .note)
            TextLink(ReadWords.tryAgain, icon: .tryAgain, action: tryAgain)
        }
    }
}

/// The end of a list read a page at a time: it reads the next page when the
/// owner comes near it, and says when that failed.
struct ActivityListEnd: View {
    let more: MorePages
    let readMore: @MainActor () -> Void

    var body: some View {
        switch more {
        case .end, .loading:
            EmptyView()
        case .ready:
            Spacer(minLength: 0).frame(height: 1).onAppear(perform: readMore)
        case .failed:
            ActivityCouldNotRead(tryAgain: readMore)
        }
    }
}
