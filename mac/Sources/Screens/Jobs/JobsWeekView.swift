// The jobs page's week as the design draws it: one card with a row for each
// job, a column for each day with today's shaded, and a dot where the job ran
// or is to run. A row opens its job.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The week, or where its reads stand.
struct JobsWeekStateView: View {
    let state: JobsWeekState
    let open: (JobId) -> Void
    let tryAgain: () -> Void

    var body: some View {
        switch state {
        case .loading: EmptyView()
        case .failed(let failure): JobsReadFailedView(failure, tryAgain: tryAgain)
        case .loaded(let week) where week.rows.isEmpty: Phrase(JobsWords.nothingThisWeek, .lead)
        case .loaded(let week): JobsWeekView(week: week, open: open)
        }
    }
}

private struct JobsWeekView: View {
    /// How wide a day's column is, in points.
    static let day: CGFloat = 60

    let week: JobsWeek
    let open: (JobId) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            VStack(spacing: 0) {
                head
                ForEach(week.rows, id: \.job) { row in
                    Rectangle().fill(Palette.line).frame(height: 1)
                    Button {
                        open(row.job)
                    } label: {
                        JobsWeekRowView(row: row, days: week.days)
                    }
                    .buttonStyle(.press(.row))
                }
            }
            .clipShape(RoundedRectangle(cornerRadius: Radius.large))
            .background(
                RoundedRectangle(cornerRadius: Radius.large).fill(Palette.bg).dropShadow(.card)
            )
            .overlay(RoundedRectangle(cornerRadius: Radius.large).strokeBorder(Palette.line))
            key
        }
    }

    private var head: some View {
        HStack(spacing: 0) {
            Phrase(week.span, .jobsWeekDay)
                .padding(.leading, Space.cards)
                .frame(maxWidth: .infinity, alignment: .leading)
            ForEach(Array(week.days.enumerated()), id: \.offset) { _, day in
                VStack(spacing: 0) {
                    Phrase(day.name, .jobsWeekDay)
                    Phrase(day.number, .jobsWeekNumber)
                }
                .padding(.vertical, Space.related)
                .frame(width: Self.day)
                .background(day.isToday ? Palette.fill : Palette.bg)
            }
        }
    }

    /// What each dot means.
    private var key: some View {
        HStack(spacing: Space.inCard) {
            ForEach([JobsDot.done, .needsYou, .coming], id: \.self) { dot in
                HStack(spacing: Space.related) {
                    JobsDotView(dot: dot)
                    Phrase(dot.words, .jobsWeekDay)
                }
            }
        }
        .padding(.leading, Space.cards)
        .accessibilityHidden(true)
    }
}

/// A job's name and when it runs, then its seven days.
private struct JobsWeekRowView: View {
    let row: JobsWeekRow
    let days: [JobsWeekDay]

    var body: some View {
        HStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 0) {
                RecordTextView(row.name, role: .jobsRowName)
                JobsLineView(row.when, role: .jobsWeekWhen)
            }
            .padding(.vertical, Space.blocks)
            .padding(.leading, Space.cards)
            .frame(maxWidth: .infinity, alignment: .leading)
            ForEach(Array(zip(days, row.cells).enumerated()), id: \.offset) { _, cell in
                let (day, dot) = cell
                Group {
                    if let dot { JobsDotView(dot: dot) } else { Palette.fill.opacity(0) }
                }
                .frame(width: JobsWeekView.day)
                .frame(maxHeight: .infinity)
                .background(day.isToday ? Palette.fill : Palette.bg.opacity(0))
                .accessibilityElement()
                .accessibilityLabel(
                    Text(verbatim: dot.map { (day.name + ", " + $0.words).text } ?? "")
                )
                .accessibilityHidden(dot == nil)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .contentShape(Rectangle())
    }
}
