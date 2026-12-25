// A job's results, as its page shows them: one at a time, the newest first,
// under what the job says it found. A time that started no run has no result.
// The quiet ones since the newest result are one line, so the owner knows the
// job still looks.

import Foundation
import LinkRecords
import Words

/// One time the job ran.
public struct JobResult: Sendable, Equatable {
    /// The time's own key, which stays the same as newer results come in.
    public let key: OccurrenceKey
    /// When: "Today 9:00 AM".
    public let when: AppWords
    /// Its line in the list of results: what it found, or what stopped it.
    public let line: JobsLine
    /// Its dot in that list.
    public let dot: JobsDot
    /// How it went, beside its reply. None when there is nothing to say but
    /// that it is done.
    public let outcome: JobsOutcome?
    /// What the page draws for it.
    public let shows: JobResultShows

    /// The chat a message about it goes to. None while it waits with a
    /// question, which a message there would close unanswered.
    public var chat: SessionId? {
        switch shows {
        case .reply(let place, _): place.session
        case .failed(_, let session): session
        case .asks, .words: nil
        }
    }
}

/// What the page draws for one result.
public enum JobResultShows: Sendable, Equatable {
    /// The reply, from the run's chat, under its headline. A run that never
    /// said how the job went has no headline.
    case reply(JobReplyPlace, headline: RecordText?)
    /// What a failed run tried, from its chat.
    case failed(Occurrence, SessionId)
    /// The question it waits with.
    case asks(SessionId?)
    /// The app's words, for a time with no reply to show.
    case words(AppWords)
}

/// Where a run's reply is read from.
public struct JobReplyPlace: Sendable, Equatable {
    /// The run's chat.
    public let session: SessionId
    /// The run. The chat may hold later ones, which the owner's own messages
    /// started.
    public let run: RunId

    /// The reply of a run in its chat.
    public init(session: SessionId, run: RunId) {
        self.session = session
        self.run = run
    }
}

/// The job's results read so far, newest first. A rehearsal and the times
/// that were skipped are none, and a run at work is not one yet.
public func jobResults(
    _ pages: [JobRunsReturns], now: Date, zone: DrawingZone
) -> [JobResult] {
    let runs = Dictionary(
        pages.flatMap(\.runs).map { ($0.id, $0) }, uniquingKeysWith: { _, newer in newer })
    return pages.flatMap(\.occurrences).filter {
        !$0.job.rehearsal && $0.state != .skipped && $0.state != .running
    }.map { occurrence in
        let run = occurrence.run.flatMap { runs[$0] }
        return JobResult(
            key: occurrence.key, when: jobsWhenPast(occurrence.dueAt.date, now: now, zone: zone),
            line: jobsFound(occurrence, run: run), dot: jobsDot(occurrence, run: run),
            outcome: jobResultOutcome(occurrence, run: run),
            shows: jobResultShows(occurrence, run: run))
    }
}

/// The times of today since the newest result at which the job started no run:
/// "Looked 2 times and found nothing new, so no run started.", or nil.
public func jobQuietSince(
    _ pages: [JobRunsReturns], now: Date, zone: DrawingZone
) -> AppWords? {
    let today = jobsStartOfDay(now, in: zone)
    let quiet = pages.flatMap(\.occurrences).filter { !$0.job.rehearsal }
        .prefix { $0.state == .skipped && $0.dueAt.date >= today }
    return quiet.isEmpty ? nil : jobRunsSkipped(Array(quiet), zone: zone)
}

/// A run's reply: the last one it wrote. A run that is asked how the job went
/// writes its reply again after it says so, and only the last is whole.
public func jobReply(_ items: [Item], run: RunId) -> MarkedText? {
    items.reversed().lazy.compactMap { item in
        if case .reply(let reply) = item, reply.run == run, reply.replyKind == .reply {
            return reply.text
        }
        return nil
    }.first
}

private func jobResultOutcome(_ occurrence: Occurrence, run: Run?) -> JobsOutcome? {
    // The check judges the reply, and a reply that says the work wasn't done
    // can pass it.
    if occurrence.state == .ok, run?.jobEnding?.ending == .couldNotFinish {
        return JobsOutcome(.needs, "Couldn't finish")
    }
    let outcome = jobRunOutcome(occurrence, run: run)
    return outcome == JobsOutcome(.light, "Done") ? nil : outcome
}

private func jobResultShows(_ occurrence: Occurrence, run: Run?) -> JobResultShows {
    switch occurrence.state {
    case .waiting where signInAwaited(occurrence) == nil: return .asks(occurrence.session)
    case .failed:
        guard let session = occurrence.session else { return .words("Failed") }
        return .failed(occurrence, session)
    case .ok, .deliveryFailed:
        guard let session = occurrence.session ?? run?.session, let id = occurrence.run else {
            break
        }
        return .reply(
            JobReplyPlace(session: session, run: id),
            headline: (run?.jobEnding?.headline.text).map { RecordText($0) })
    default: break
    }
    return .words(jobRunWords(occurrence))
}
