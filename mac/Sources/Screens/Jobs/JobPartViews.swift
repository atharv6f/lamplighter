// What stands beside the result on a job's page: what it did lately, each line of
// which shows its result, what comes next, and in one sentence what it reads and
// asks, with the way to change that.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What the job did lately, newest first. The first few lines, then the rest
/// once "Earlier runs" is pressed.
struct JobLatelyView: View {
    /// Its heading.
    let name: JobsLine
    let results: JobResultsList
    /// The result picked, by its time's key, or nil for the newest.
    @Binding var picked: OccurrenceKey?
    let readMore: () -> Void
    @State private var showsAll = false

    /// How many lines stand here at first.
    private static let few = 5

    var body: some View {
        // A read that failed is said where the result would be.
        if case .loaded(let results, let quietSince, let more) = results,
            !results.isEmpty || quietSince != nil || more != .end
        {
            VStack(alignment: .leading, spacing: Space.related) {
                JobsLineView(name, role: .partHead)
                if let quietSince { Phrase(quietSince, .note) }
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(listed(results), id: \.key) { row($0) }
                }
                // The lines stand under the heading, and the room to press
                // around them goes outside it.
                .padding(.horizontal, -Space.related)
                if listed(results).count < results.count {
                    TextLink(JobsWords.earlierRuns) { showsAll = true }
                } else {
                    JobsMoreView(more: more) {
                        showsAll = true
                        readMore()
                    }
                }
            }
        }
    }

    /// All of them too when the one picked is further down.
    private func listed(_ results: [JobResult]) -> [JobResult] {
        let few = Array(results.prefix(Self.few))
        let pickedIsFurther = picked != nil && !few.contains { $0.key == picked }
        return showsAll || pickedIsFurther ? results : few
    }

    private func row(_ result: JobResult) -> some View {
        let isPicked = result.key == picked
        return Button {
            picked = result.key
        } label: {
            JobDayRow(day: result.day, line: result.line)
                .padding(Space.related)
                .background(
                    RoundedRectangle(cornerRadius: Radius.small)
                        .fill(isPicked ? Palette.fill : Color.clear)
                )
                .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
        .accessibilityAddTraits(isPicked ? .isSelected : [])
    }
}

/// What comes next in the job, soonest first.
struct JobComingView: View {
    /// Its heading.
    let name: JobsLine
    let coming: [JobComing]

    var body: some View {
        if !coming.isEmpty {
            VStack(alignment: .leading, spacing: Space.blocks) {
                JobsLineView(name, role: .partHead)
                VStack(alignment: .leading, spacing: Space.inCard) {
                    ForEach(Array(coming.enumerated()), id: \.offset) { _, next in
                        JobDayRow(day: next.day, line: next.line)
                    }
                }
            }
        }
    }
}

/// What happened or will happen on a day, beside the day.
private struct JobDayRow: View {
    let day: AppWords
    let line: JobsLine

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.blocks) {
            When(day, width: 88)
            JobsLineView(line, role: .jobsDone)
                .multilineTextAlignment(.leading)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

/// What the job reads and what it asks before doing, with "Change".
struct JobReachView: View {
    let facts: JobFacts
    let job: JobId
    let context: ScreenContext

    var body: some View {
        FlowRow(spacing: Space.inControl) {
            JobsLineView(facts.reaches, role: .itemDetail)
            if context.opens(.jobEdit(job)) {
                TextLink(JobsWords.change) { context.navigation.open(.jobEdit(job)) }
            }
        }
    }
}

/// "Earlier runs" while a list has more, or why its next page failed.
struct JobsMoreView: View {
    let more: MorePages
    let readMore: () -> Void

    var body: some View {
        switch more {
        case .end, .loading:
            EmptyView()
        case .ready:
            TextLink(JobsWords.earlierRuns, action: readMore)
        case .failed(let failure):
            JobsReadFailedView(failure, tryAgain: readMore)
        }
    }
}
