// The day hour by hour, behind "The whole day" under Up next: the owner's
// day as a column of due times, the line at now on today, and the choice of
// the day at the title's right. It holds `job.day` for the day shown.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The day hour by hour.
struct JobsDayScreen: View {
    let context: ScreenContext
    /// The day shown, or nil for the owner's today.
    @State private var picked: Day?
    @State private var choosingDay = false

    /// The route's view line.
    static let line = ViewLine(route: .jobsDay) { _, _, context in
        AnyView(JobsDayScreen(context: context).id(ObjectIdentifier(context.source)))
    }

    var body: some View {
        let now = context.now()
        let choices = activityDayChoices(now: now, in: context.zone)
        if let shown = choices.first(where: { $0.day == picked }) ?? choices.first {
            page(shown, choices: choices, now: now)
        }
    }

    private func page(_ shown: ActivityDayChoice, choices: [ActivityDayChoice], now: Date)
        -> some View
    {
        let params = JobDayParams(day: shown.day)
        let loader = context.source.loader
        return PlacePage(
            jobsDayTitle(shown, zone: context.zone),
            back: {
                BackLink(ActivityWords.backToActivity) {
                    context.navigation.openTop(.activity)
                }
            },
            action: { ActivityDayPick(words: shown.words, choosing: $choosingDay) }
        ) {
            switch loader.state(Calls.jobDay, params) {
            case .notAsked, .loading:
                EmptyView()
            case .failed:
                ActivityCouldNotRead {
                    Task { await loader.tryAgain(Calls.jobDay, params) }
                }
            case .loaded(let answer):
                JobsDayRows(
                    state: jobsDayState(
                        answer, day: shown, store: context.source.store, now: now,
                        zone: context.zone),
                    now: clockTime(now, in: context.zone), context: context)
            }
        }
        .activityDayMenu(choices, shown: shown.day, choosing: $choosingDay) { chosen in
            picked = chosen == choices.first?.day ? nil : chosen
        }
        .holdingRead(Calls.jobDay, params, in: loader)
    }
}

/// The column of due times, with the line at now between the past and what
/// is to come.
private struct JobsDayRows: View {
    let state: JobsDayState
    /// The time now, as the line at now says it.
    let now: AppWords
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(state.past) { row in
                JobsDayRowView(row: row, toCome: false, context: context)
            }
            if state.showsNow {
                HStack(spacing: Space.blocks) {
                    Phrase(now, .dayNowTime).frame(width: 48, alignment: .leading)
                    Rectangle().fill(Palette.ink).frame(height: 1)
                    Phrase(ActivityWords.now, .dayNowWord)
                }
                .padding(.vertical, Space.related)
            }
            ForEach(state.upcoming) { row in
                JobsDayRowView(row: row, toCome: true, context: context)
            }
        }
    }
}

/// One due time: when, its dot, the job, and how it went.
private struct JobsDayRowView: View {
    let row: JobsDayRow
    /// Whether it is still to come, drawn quieter and with no dot.
    let toCome: Bool
    let context: ScreenContext

    var body: some View {
        HStack(alignment: .top, spacing: Space.blocks) {
            When(row.at, width: 48)
            Group {
                if let mark = row.mark {
                    Dot(activityDot(mark), size: .size7).accessibilityHidden(true)
                } else {
                    Spacer(minLength: 0).frame(width: 7)
                }
            }
            .frame(height: 22)
            ActivityJobLink(
                job: row.job, role: toCome ? .dayJobToCome : .dayJob, context: context
            )
            .fixedSize()
            ActivityLineView(line: row.line, role: row.strong ? .dayLineStrong : .dayLine)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(.vertical, Space.related)
    }
}
