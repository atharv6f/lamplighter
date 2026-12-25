// What finished, folded under the Activity page's list: the chats that got
// their answer, and how many times a job ran, since what each job found is
// on the jobs page.

import Foundation
import LinkRecords
import Words

/// What finished on the days read so far.
public enum ActivityFinished: Sendable, Equatable {
    /// A day is being read.
    case loading
    /// A day could not be read.
    case failed
    /// The chats, the newest first, and the count of the jobs' runs.
    case finished(chats: [ActivityFinishedChat], jobRuns: Int)
}

/// A chat whose run finished.
public struct ActivityFinishedChat: Sendable, Equatable {
    /// The chat.
    public let session: SessionId
    /// Its name.
    public let name: JobsLine
    /// When its newest run ended.
    public let when: AppWords
}

/// What finished in the boards of the days read, today's first. A chat is
/// one row however many of its runs finished.
@MainActor public func activityFinished(
    _ days: [ReadState<ActivityBoardReturns>], store: Store, now: Date, zone: DrawingZone
) -> ActivityFinished {
    var runs: [Run] = []
    for day in days {
        switch day {
        case .notAsked, .loading: return .loading
        case .failed: return .failed
        case .loaded(let board): runs += board.done
        }
    }
    var listed: Set<SessionId> = []
    let chats =
        runs
        .filter { $0.job == nil }
        .sorted { ($0.endedAt ?? $0.startedAt).date > ($1.endedAt ?? $1.startedAt).date }
        .filter { listed.insert($0.session).inserted }
        .map { run in
            ActivityFinishedChat(
                session: run.session,
                name: store.sessions[run.session].map(activityChatName)
                    ?? JobsLine(ActivityWords.unnamed),
                when: activityMoment((run.endedAt ?? run.startedAt).date, now: now, in: zone))
        }
    return .finished(chats: chats, jobRuns: runs.count { $0.job != nil })
}

/// The days the fold reads: today and `earlier` days before it.
public func activityFinishedDays(_ earlier: Int, now: Date, in zone: DrawingZone) -> [Day] {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    // Noon, so a change of the clocks cannot move it to another day.
    let noon = calendar.startOfDay(for: now).addingTimeInterval(12 * 60 * 60)
    return (0...earlier).compactMap { back in
        calendar.date(byAdding: .day, value: -back, to: noon).map { ownerDay($0, in: zone) }
    }
}
