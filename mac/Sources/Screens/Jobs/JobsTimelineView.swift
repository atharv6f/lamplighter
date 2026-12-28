// The jobs page's timeline as the design draws it: times at the left, a line
// down the page with a dot for each run, and beside it the job's name, what it
// found and how often it runs. A row opens its job at that run, and its menu
// deletes the job.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The days of the timeline, one under another on one line.
struct JobsTimelineView: View {
    let days: [JobsTimelineDay]
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.cards) {
            ForEach(Array(days.enumerated()), id: \.offset) { _, day in
                VStack(alignment: .leading, spacing: Space.inControl) {
                    Phrase(day.title, .jobsDayTitle).padding(.leading, JobsRail.text)
                    ForEach(Array(day.rows.enumerated()), id: \.offset) { _, row in
                        JobsTimelineRowView(row: row, context: context)
                    }
                }
            }
        }
        .background(alignment: .topLeading) {
            // From the first day's title to the last row's dot.
            Rectangle().fill(Palette.line)
                .frame(width: JobsRail.line)
                .padding(.leading, JobsRail.lineStart)
                .padding(.top, Space.parts)
                .padding(.bottom, Space.cards)
        }
    }
}

/// Where the timeline's parts stand across the page, in points.
private enum JobsRail {
    /// The column of times.
    static let time: CGFloat = 64
    /// The room a dot stands in.
    static let dot: CGFloat = Space.page
    /// Where the words begin.
    static let text = time + dot
    /// How wide the line is.
    static let line: CGFloat = 2
    /// Where the line begins, so it runs through the middle of the dots.
    static let lineStart = time + (dot - line) / 2
}

private struct JobsTimelineRowView: View {
    let row: JobsTimelineRow
    let context: ScreenContext

    var body: some View {
        switch row {
        case .run(let run):
            Button {
                context.navigation.open(run.opens)
            } label: {
                JobsRailRow(at: run.at, dot: run.dot) { JobsTimelineRunView(run: run) }
            }
            .buttonStyle(.press(.row))
            .deletable(context.canDelete(by: Calls.jobRemove)) {
                context.askToDelete(job: run.job)
            }
            .tourSpot(.page, when: run.job == TourExample.job)
        case .again(let at, let line):
            JobsRailRow(at: at, dot: .coming) { JobsLineView(line, role: .jobsSaid) }
        case .now(let time):
            JobsNowView(time: time)
        }
    }
}

/// A time, a dot on the line, and the words beside them.
private struct JobsRailRow<Words: View>: View {
    let at: AppWords
    let dot: JobsDot
    @ViewBuilder let words: Words

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 0) {
            Phrase(at, .jobsTime).frame(width: JobsRail.time, alignment: .trailing)
            JobsDotView(dot: dot)
                // The line down the page stops short of the dot.
                .background { Circle().fill(Palette.sheet).padding(-Space.inControl) }
                .alignmentGuide(.firstTextBaseline) {
                    $0[VerticalAlignment.center] + Space.inControl
                }
                .frame(width: JobsRail.dot)
            words.frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(.vertical, Space.related)
        .contentShape(Rectangle())
    }
}

/// A run's name over what it said, and how often its job runs at the right.
private struct JobsTimelineRunView: View {
    let run: JobsTimelineRun

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.inCard) {
            VStack(alignment: .leading, spacing: 0) {
                RecordTextView(run.name, role: .jobsRowName)
                said.lineLimit(1).truncationMode(.tail)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            Phrase(run.often, .jobsOften).givesWayToRowDots()
        }
    }

    @ViewBuilder private var said: some View {
        switch run.said {
        case .line(let line): JobsLineView(line, role: .jobsSaid)
        case .question(let heading):
            QuestionHeadingView(heading: heading, role: .jobsSaid, inRow: true)
        }
    }
}

/// The time it is now, and a rule across the page from it.
private struct JobsNowView: View {
    let time: AppWords

    var body: some View {
        HStack(spacing: 0) {
            Phrase(time, .jobsNow).frame(width: JobsRail.time, alignment: .trailing)
            Circle().fill(Palette.teal)
                .frame(width: DotSize.size8.rawValue, height: DotSize.size8.rawValue)
                .frame(width: JobsRail.dot)
            Rectangle().fill(Palette.teal.opacity(0.35)).frame(height: 1)
        }
        .padding(.vertical, Space.inControl)
        .accessibilityElement(children: .combine)
        .accessibilityLabel(Text(verbatim: (JobsWords.now + " " + time).text))
    }
}

/// A run's dot: black once it ran, amber while it needs the owner, a ring
/// while it is to come, and a dash for a time it did not run at. The words
/// beside it say the same.
struct JobsDotView: View {
    let dot: JobsDot

    var body: some View {
        mark
            .frame(width: DotSize.size12.rawValue, height: DotSize.size12.rawValue)
            .accessibilityHidden(true)
    }

    @ViewBuilder private var mark: some View {
        switch dot {
        case .done: Circle().fill(Palette.ink)
        case .needsYou: Dot(.needs, size: .size12)
        case .working: Dot(.work, size: .size12)
        case .coming: Circle().strokeBorder(Palette.soft, lineWidth: 2)
        case .skipped: Capsule().fill(Palette.soft).frame(height: 2)
        }
    }
}
