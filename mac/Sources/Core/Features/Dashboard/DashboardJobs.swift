// The dashboard's view of the jobs: a tile for each job, with the last thing
// it found, however long ago that was. The timeline on "Jobs" says what ran
// today; this says what each job knows now.

import Foundation
import LinkRecords
import Words

/// The jobs' tiles, or where the read of the list stands.
public enum DashboardJobs: Sendable, Equatable {
    case loading
    case failed(ReadFailure)
    /// The jobs that are on and then the paused ones, each in the jobs file's
    /// order, so a tile keeps its place.
    case shown([DashboardJob])
}

/// A job that has a tile.
public struct DashboardJob: Sendable, Equatable, Identifiable {
    /// The job.
    public let id: JobId
    /// Whether it is paused. What it last found is still worth reading.
    public let isPaused: Bool
}

/// The jobs that have a tile.
public func dashboardJobs(_ read: ReadState<JobListReturns>) -> DashboardJobs {
    switch read {
    case .notAsked, .loading: .loading
    case .failed(let failure): .failed(failure)
    case .loaded(let answer):
        .shown(
            (answer.jobs.filter(\.enabled) + answer.jobs.filter { !$0.enabled })
                .map { DashboardJob(id: $0.id, isPaused: !$0.enabled) })
    }
}

/// The newest runs of one job, enough to pass over those that found nothing
/// new.
public func dashboardRuns(of job: JobId) -> JobRunsParams {
    JobRunsParams(job: job, states: [.ok, .failed], limit: 20)
}

/// What a job's tile says.
public enum DashboardFound: Sendable, Equatable {
    case loading
    case failed(ReadFailure)
    /// No run in the newest twenty found anything. `failed` is true when the
    /// newest one didn't finish its work.
    case nothing(failed: Bool)
    /// What the newest run that found something said, and when it ran.
    /// `failedSince` is true when a later one didn't finish its work, so an
    /// old answer never passes for a new one.
    case found(RecordText, when: AppWords, failedSince: Bool)
}

/// The tile from its job's read.
public func dashboardFound(
    _ read: ReadState<JobRunsReturns>, now: Date, zone: DrawingZone
) -> DashboardFound {
    switch read {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let page):
        let runs = Dictionary(
            page.runs.map { ($0.id, $0) }, uniquingKeysWith: { _, newer in newer })
        let tries = page.occurrences.filter { !$0.job.rehearsal }.map { occurrence in
            (occurrence, occurrence.run.flatMap { runs[$0]?.jobEnding })
        }
        guard
            let (occurrence, said) = tries.first(where: {
                $0.0.state == .ok && $0.1?.ending == .done
            }), let said
        else { return .nothing(failed: tries.first.map(didNotFinish) ?? false) }
        let failedSince = tries.contains {
            $0.0.dueAt.date > occurrence.dueAt.date && didNotFinish($0)
        }
        return .found(
            RecordText(said.headline.text),
            when: jobsWhenPast(occurrence.dueAt.date, now: now, zone: zone),
            failedSince: failedSince)
    }
}

private func didNotFinish(_ tried: (Occurrence, JobEnding?)) -> Bool {
    tried.0.state == .failed || tried.1?.ending == .couldNotFinish
}
