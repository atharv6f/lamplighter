// The jobs page: the timeline of what ran today and what is to come, then the
// jobs with nothing to come and the drafts not saved, or in its place the week.
// Each row opens its job, whose page holds every control, and has a menu with
// "Delete". This page has the
// switch between the two views, New job, which opens the form, and the box at
// its foot, where the owner says in their own words what a job should do.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of jobs.
struct JobsScreen: View {
    let context: ScreenContext

    /// Whether the week shows. It is kept, so the page opens as it was left.
    private var asWeek: Bool { context.services.switches.value(of: .jobsAsWeek) }

    static let line = ViewLine(route: .jobs) { _, _, context in
        AnyView(JobsScreen(context: context))
    }

    var body: some View {
        let loader = context.source.loader
        PlacePage(
            JobsWords.jobs, action: { controls },
            foot: { ListPageChatBox(JobsWords.sayAJob, context: context) }
        ) {
            if case .loaded(let answer) = loader.state(Calls.jobList, JobListParams()),
                let problem = answer.problem
            {
                VStack(alignment: .leading, spacing: Space.blocks) {
                    Phrase(JobsWords.jobsFileProblem, .notice)
                    MarkedTextView(problem, role: .notice, outsideLabel: JobsWords.jobsFile)
                }
            }
            if asWeek { JobsWeekPart(context: context) } else { JobsListPart(context: context) }
        }
        .holdingRead(Calls.jobList, JobListParams(), in: loader)
    }

    private var controls: some View {
        HStack(spacing: Space.blocks) {
            DashboardLink(view: .jobs, context: context)
            Segments(
                JobsWords.view,
                choices: [(false, JobsWords.timeline), (true, JobsWords.week)], picked: asWeek
            ) {
                context.services.switches.set(.jobsAsWeek, to: $0)
            }
            .fixedSize()
            if context.opens(.jobForm(draft: nil)) {
                Button(JobsWords.newJob.text) { context.navigation.open(.jobForm(draft: nil)) }
                    .buttonStyle(.canvas(.line))
            }
        }
    }
}

/// The timeline and the groups under it, from today's occurrences.
private struct JobsListPart: View {
    let context: ScreenContext

    /// Today's occurrences, from the start of the owner's day.
    private var today: JobRunsParams {
        JobRunsParams(from: Time(jobsStartOfDay(context.now(), in: context.zone)))
    }

    var body: some View {
        let loader = context.source.loader
        // The stack holds the read: while it loads the list is no view, and
        // SwiftUI starts no task on one that isn't there.
        VStack(alignment: .leading, spacing: Space.page) {
            JobsListView(
                list: jobsListState(
                    list: loader.state(Calls.jobList, JobListParams()),
                    today: loader.list(Calls.jobRuns, today),
                    left: context.source.jobFormsLeft.rows, store: context.source.store,
                    now: context.now(), zone: context.zone),
                context: context, tryAgain: { jobsTryAgain(today, in: loader) })
        }
        .holdingWholeList(Calls.jobRuns, today, in: loader)
    }
}

/// The week, from its occurrences since Monday.
private struct JobsWeekPart: View {
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let ran = jobsWeekParams(now: context.now(), zone: context.zone)
        // A stack holds the read, as in the list's part.
        VStack(alignment: .leading, spacing: 0) {
            JobsWeekStateView(
                state: jobsWeekState(
                    list: loader.state(Calls.jobList, JobListParams()),
                    week: loader.list(Calls.jobRuns, ran), now: context.now(),
                    zone: context.zone),
                open: { context.navigation.open(.job($0)) },
                tryAgain: { jobsTryAgain(ran, in: loader) })
        }
        .holdingWholeList(Calls.jobRuns, ran, in: loader)
    }
}

/// Sends the reads of a view again, after one failed.
@MainActor private func jobsTryAgain(_ ran: JobRunsParams, in loader: ReadLoader) {
    Task {
        await loader.tryAgain(Calls.jobList, JobListParams())
        await loader.tryAgain(Calls.jobRuns, ran)
    }
}

/// The page's parts, or where its reads stand.
private struct JobsListView: View {
    let list: JobsList
    let context: ScreenContext
    let tryAgain: () -> Void

    var body: some View {
        switch list {
        case .loading:
            // Nothing is drawn while the list is read: an empty page, not a
            // word that would flash and go.
            EmptyView()
        case .failed(let failure):
            JobsReadFailedView(failure, tryAgain: tryAgain)
        case .loaded(let days, let resting, let drafts)
        where !days.contains(where: \.hasJobs) && resting.isEmpty && drafts.isEmpty:
            Phrase(JobsWords.noJobs, .lead)
        case .loaded(let days, let resting, let drafts):
            JobsTimelineView(days: days, context: context)
            if !resting.isEmpty {
                JobsGroupView(title: JobsWords.resting) {
                    ForEach(resting, id: \.job) { row in
                        JobsRowView(name: row.name, detail: row.detail) {
                            context.navigation.open(.job(row.job))
                        }
                        .deletable(context.canDelete(by: Calls.jobRemove)) {
                            context.askToDelete(job: row.job)
                        }
                    }
                }
            }
            if !drafts.isEmpty {
                JobsGroupView(title: JobsWords.notSaved) {
                    ForEach(drafts, id: \.draft) { row in
                        JobsRowView(name: row.name, detail: JobsLine(row.words)) {
                            context.navigation.open(row.opens)
                        }
                        .deletable(row.isHeld && context.canDelete(by: Calls.jobDiscardDraft)) {
                            context.askToDelete(draft: row)
                        }
                    }
                }
            }
        }
    }
}

/// A titled group of rows under the timeline.
private struct JobsGroupView<Rows: View>: View {
    let title: AppWords
    @ViewBuilder let rows: Rows

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Phrase(title, .jobsDayTitle)
            RowList { rows }
        }
    }
}

/// A row of a group: the name and the line under it, and a chevron, the whole
/// row pressable.
private struct JobsRowView: View {
    let name: RecordText
    let detail: JobsLine
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: Space.inCard) {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    RecordTextView(name, role: .itemTitle)
                    JobsLineView(detail, role: .itemDetail)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                Chevron().givesWayToRowDots()
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
    }
}
