// How the developer's pages name one run: who ran it and when it began, as
// "bills-reminder, today 09:00" or "Tern release notes, Mon 15:00". The
// same name is used wherever a run is picked or titled, so a run reads the
// same on every page.

import Foundation
import LinkRecords
import Words

/// A run, as the developer's pages name it.
public struct DeveloperRunName: Sendable, Equatable {
    /// The job's name for a job's run, else the chat's own name. Nil for a
    /// chat that has no name yet.
    public let who: RecordText?
    /// When the run began: "today 09:00", or the day and the time.
    public let when: AppWords
}

/// The name of a run, from the run and the chat it belongs to.
public func developerRunName(
    _ run: Run, session: Session?, now: Date, zone: DrawingZone
) -> DeveloperRunName {
    DeveloperRunName(
        who: runWho(run, session: session),
        when: runWhen(run.startedAt.date, now: now, zone: zone))
}

/// A job's run is named by its job, since its chat has no name of its own.
private func runWho(_ run: Run, session: Session?) -> RecordText? {
    if let job = run.job {
        return RecordText(job.job.rawValue)
    }
    return session?.name.map { RecordText($0) }
}

/// "today 09:00" on the owner's day, and the day with the time on any other.
private func runWhen(_ began: Date, now: Date, zone: DrawingZone) -> AppWords {
    guard ownerDay(began, in: zone) == ownerDay(now, in: zone) else {
        return dayAndTime(began, in: zone)
    }
    return "today " + clockTime(began, in: zone)
}
