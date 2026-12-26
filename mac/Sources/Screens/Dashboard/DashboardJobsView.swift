// The dashboard's view of the jobs: a tile for each job, with the last thing
// it found. A tile opens its job.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The tiles, or where the read of the jobs stands.
struct DashboardJobsView: View {
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        // A stack holds the read, since a list still loading is no view.
        VStack(alignment: .leading, spacing: Space.blocks) {
            switch dashboardJobs(loader.state(Calls.jobList, JobListParams())) {
            case .loading: EmptyView()
            case .failed(let failure):
                JobsReadFailedView(failure) {
                    Task { await loader.tryAgain(Calls.jobList, JobListParams()) }
                }
            case .shown(let jobs):
                Phrase(DashboardWords.jobsHeading, .dashboardHeading)
                if jobs.isEmpty {
                    Phrase(DashboardWords.noJobs, .note)
                } else {
                    TileGrid(items: jobs, columns: 2) {
                        DashboardJobView(job: $0.id, isPaused: $0.isPaused, context: context)
                    }
                }
            }
        }
        .holdingRead(Calls.jobList, JobListParams(), in: loader)
    }
}

/// One job's tile, which holds its own reads, so one that fails says so and
/// the others stay.
private struct DashboardJobView: View {
    let job: JobId
    let isPaused: Bool
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let runs = dashboardRuns(of: job)
        let newest = dashboardNewest(of: job)
        TileButton(isOpen: context.opens(.job(job))) {
            context.navigation.open(.job(job))
        } words: {
            HStack(spacing: Space.related) {
                RecordTextView(jobsName(job), role: .note)
                    .frame(maxWidth: .infinity, alignment: .leading)
                if isPaused { Phrase(DashboardWords.paused, .dashboardDay) }
            }
            switch dashboardFound(
                loader.state(Calls.jobRuns, runs), newest: loader.state(Calls.jobRuns, newest),
                now: context.now(), zone: context.zone)
            {
            case .loading: EmptyView()
            case .failed: Phrase(ReadWords.couldNotRead, .note)
            case .nothing(let needs):
                Phrase(DashboardWords.nothingFound, .itemDetail)
                Spacer(minLength: 0)
                if let needs { DashboardNeedsView(line: needs) }
            case .found(let headline, let when, let needs):
                RecordTextView(headline, role: .dashboardFound)
                Spacer(minLength: 0)
                // The day stands at the foot of every tile.
                if let needs { DashboardNeedsView(line: needs) }
                Phrase(when, .dashboardDay)
            }
        }
        .holdingRead(Calls.jobRuns, runs, in: loader)
        .holdingRead(Calls.jobRuns, newest, in: loader)
    }
}

/// What a job needs the owner for, beside its dot. The line can name an
/// account, so it is no plain outcome.
private struct DashboardNeedsView: View {
    let line: JobsLine

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.related) {
            Dot(.needs)
            JobsLineView(line, role: .result)
        }
    }
}
