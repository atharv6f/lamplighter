// How the developer's pages name one run: who ran it and when it began, as
// "bills-reminder, today 9:00 AM" or "Tern release notes, Mon 3:00 PM". The
// same name is used wherever a run is picked or titled, so a run reads the
// same on every page. A chat is named as the side menu names it, and a
// rehearsal by the job or chat it rehearses.

import Foundation
import LinkRecords
import Words

/// Whose run it is: a job's, or a chat's.
public enum DeveloperRunWho: Sendable, Equatable {
    /// A job's run, named by its job.
    case job(RecordText)
    /// A chat's run, named as the side menu names the chat.
    case chat(SideChatName)
}

/// A run, as the developer's pages name it.
public struct DeveloperRunName: Sendable, Equatable {
    /// The job or chat it ran for, or the one it rehearses.
    public let who: DeveloperRunWho
    /// Whether it is a rehearsal, which did nothing in the world.
    public let rehearsal: Bool
    /// When the run began: "today 9:00 AM", or the day and the time.
    public let when: AppWords

    /// The name from its parts.
    public init(who: DeveloperRunWho, rehearsal: Bool = false, when: AppWords) {
        self.who = who
        self.rehearsal = rehearsal
        self.when = when
    }
}

/// The name of a run, from the run and the chats the app holds.
public func developerRunName(
    _ run: Run, sessions: [SessionId: Session], now: Date, zone: DrawingZone
) -> DeveloperRunName {
    DeveloperRunName(
        who: runWho(run, sessions: sessions), rehearsal: run.job?.rehearsal ?? false,
        when: runWhen(run.startedAt.date, now: now, zone: zone))
}

/// A job's run is named by its job, since its chat has no name of its own.
/// A re-run of a chat's run is filed as a job named by the chat's id, so a
/// job whose id is a chat the app holds is that chat.
private func runWho(_ run: Run, sessions: [SessionId: Session]) -> DeveloperRunWho {
    if let job = run.job {
        if let rehearsed = sessions[SessionId(rawValue: job.job.rawValue)] {
            return .chat(chatName(rehearsed))
        }
        return .job(RecordText(job.job.rawValue))
    }
    return .chat(sessions[run.session].map(chatName) ?? .unnamed)
}

/// "today 9:00 AM" on the owner's day, and the day with the time on any other.
private func runWhen(_ began: Date, now: Date, zone: DrawingZone) -> AppWords {
    guard ownerDay(began, in: zone) == ownerDay(now, in: zone) else {
        return dayAndTime(began, in: zone)
    }
    return "today " + clockTime(began, in: zone)
}
