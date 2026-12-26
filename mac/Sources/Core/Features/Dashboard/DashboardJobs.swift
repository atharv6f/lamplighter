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
/// new, and the times that came to something the owner should know. One that
/// is still at work, or was skipped, says nothing on the tile.
public func dashboardRuns(of job: JobId) -> JobRunsParams {
    JobRunsParams(
        job: job,
        states: [.ok, .failed, .waiting, .refused, .expired, .deliveryFailed], limit: 20)
}

/// What a job's tile says.
public enum DashboardFound: Sendable, Equatable {
    case loading
    case failed(ReadFailure)
    /// No run in the newest twenty found anything. `needs` is what the job
    /// needs the owner for, or what went wrong with its newest run.
    case nothing(needs: JobsLine?)
    /// What the newest run that found something said, and when it ran.
    /// `needs` is the same of a later one, so an old answer never passes for
    /// a new one.
    case found(RecordText, when: AppWords, needs: JobsLine?)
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
        let needs = needsTheOwner(tries)
        guard
            let (occurrence, said) = tries.first(where: {
                $0.0.state == .ok && $0.1?.ending == .done
            }), let said
        else { return .nothing(needs: needs) }
        return .found(
            RecordText(said.headline.text),
            when: jobsWhenPast(occurrence.dueAt.date, now: now, zone: zone), needs: needs)
    }
}

/// What a job's newest times, newest first, want the owner to know: that one
/// waits for them, or else what went wrong with the newest. Nil when that one
/// went well, since what came before it is over.
private func needsTheOwner(_ tries: [(Occurrence, JobEnding?)]) -> JobsLine? {
    if let (waiting, _) = tries.first(where: { $0.0.state == .waiting }) {
        return jobsFound(waiting, run: nil)
    }
    guard let (newest, ending) = tries.first else { return nil }
    switch newest.state {
    case .failed: return JobsLine(DashboardWords.didNotFinish)
    case .ok:
        return ending?.ending == .couldNotFinish ? JobsLine(DashboardWords.didNotFinish) : nil
    // The owner paused or removed the job, which the tile says itself.
    case .refused where newest.reason == "called_off": return nil
    default: return JobsLine(jobRunWords(newest))
    }
}
