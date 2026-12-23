// The list of jobs: one list and one button, as the canvas draws it. Each
// row opens its job, whose page holds every control; the list has none of
// its own. A draft left before its check was read is listed under the jobs,
// not saved.

import Core
import Design
import LinkRecords
import SwiftUI

/// The page of jobs.
struct JobsScreen: View {
    let context: ScreenContext

    static let line = ViewLine(route: .jobs) { _, _, context in
        AnyView(JobsScreen(context: context))
    }

    /// Today's occurrences, from the start of the owner's day, which say how
    /// each job stands today.
    private var today: JobRunsParams {
        JobRunsParams(from: Time(jobsStartOfDay(context.now(), in: context.zone)))
    }

    var body: some View {
        let loader = context.source.loader
        let failing = jobsWithAFailureWaiting(context.source.store.attention)
        let state = jobsState(
            list: loader.state(Calls.jobList, JobListParams()),
            today: loader.list(Calls.jobRuns, today), store: context.source.store,
            now: context.now(), zone: context.zone,
            lastRan: Dictionary(
                uniqueKeysWithValues: failing.map {
                    ($0, loader.list(Calls.jobRuns, jobsNewestRunParams($0)))
                }))
        PlacePage(
            JobsWords.jobs,
            action: {
                Button(JobsWords.newJob.text) {
                    context.navigation.openHome(choosing: JobsRoutes.setUpStart)
                }
                .buttonStyle(.canvas(.line))
            }
        ) {
            if let problem = state.problem {
                VStack(alignment: .leading, spacing: Space.blocks) {
                    Phrase(JobsWords.jobsFileProblem, .notice)
                    MarkedTextView(problem, role: .notice, outsideLabel: JobsWords.jobsFile)
                }
            }
            JobsListView(list: state.list, open: { context.navigation.open($0) }) {
                Task { await loader.tryAgain(Calls.jobList, JobListParams()) }
            }
        }
        .holdingRead(Calls.jobList, JobListParams(), in: loader)
        .holdingList(Calls.jobRuns, today, in: loader)
        .background {
            // Each job with a failure that waits reads its newest run.
            ForEach(failing, id: \.self) { job in
                Color.clear.holdingList(Calls.jobRuns, jobsNewestRunParams(job), in: loader)
            }
        }
    }
}

/// The rows, or where the list's read stands.
private struct JobsListView: View {
    let list: JobsList
    let open: (Route) -> Void
    let tryAgain: () -> Void

    var body: some View {
        switch list {
        case .loading:
            // Nothing is drawn while the list is read: an empty page, not a
            // word that would flash and go.
            EmptyView()
        case .failed(let failure):
            JobsReadFailedView(failure, tryAgain: tryAgain)
        case .loaded(let jobs, let drafts) where jobs.isEmpty && drafts.isEmpty:
            Phrase(JobsWords.noJobs, .lead)
        case .loaded(let jobs, let drafts):
            RowList {
                ForEach(jobs, id: \.job) { row in
                    JobsRowView(name: row.name, detail: row.detail, outcome: row.outcome) {
                        open(.job(row.job))
                    }
                }
                ForEach(drafts, id: \.draft) { row in
                    JobsRowView(name: row.name, detail: JobsLine(row.words), outcome: nil) {
                        open(.jobForm(draft: row.draft))
                    }
                }
            }
        }
    }
}

/// A row of the list: the name and the line under it, how it stands, and a
/// chevron, the whole row pressable. The canvas centres the outcome on the
/// row, where a list row of the design system sets it at the top.
private struct JobsRowView: View {
    let name: RecordText
    let detail: JobsLine
    let outcome: JobsOutcome?
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: Space.inCard) {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    RecordTextView(name, role: .itemTitle)
                    JobsLineView(detail, role: .itemDetail)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                if let outcome { JobsOutcomeView(outcome) }
                Chevron()
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
    }
}
