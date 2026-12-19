// What the owner fills in on a job's form, new or a change, and the form the
// service drafts from it. On a new job a field left as it was sends nothing,
// so the service's own default stands, except how late a missed time may
// run, which the form shows as its hours. A change starts from the job, every
// field filled in, so a field the page does not show goes back as it was.

import LinkRecords

/// The values of a job's form, as the owner left them.
public struct JobsFormValues: Sendable, Equatable {
    /// The job it changes. None for a new job.
    public var job: JobId?
    /// What to do, in the owner's words.
    public var brief = ""
    /// When it runs.
    public var schedule = JobsFormSchedule.atTimes(["09:00"], days: nil)
    /// How late a missed time may still run. A new job starts at the
    /// service's own 12 hours, said as what it is rather than as "the
    /// usual", which told the owner nothing.
    public var catchUpHours: Int? = 12
    /// Where the reply goes.
    public var replyPlace = Place.mac
    /// Whether it stays on this Mac with the model on this Mac.
    public var isPrivate = false
    /// Its permission mode. Ask until the owner picks: a job runs with
    /// nobody watching, so the form starts at the mode that asks first.
    public var mode = PermissionMode.ask
    /// Its own limits for one run, or the usual.
    public var limits: JobLimits?
    /// How long a run waits on a question, or the usual.
    public var waitHours: Int?
    /// When it tells the owner, or the usual.
    public var telling: Telling?
    /// The account tools it may use, or none.
    public var connectorTools: [String]?
    /// The repository of a coding job.
    public var repo: String?
    /// The branch a coding job starts from.
    public var base: String?
    /// Where it looks for a change before a run starts.
    public var firstLookAddresses: [String]?

    /// An empty form for a new job.
    public init() {}

    /// The form as the service takes it.
    public var form: JobForm {
        JobForm(
            id: job, brief: brief, times: schedule.times, days: schedule.days,
            everyMinutes: schedule.everyMinutes, once: schedule.once, replyPlace: replyPlace,
            private: isPrivate, catchUpHours: catchUpHours, waitHours: waitHours, limits: limits,
            mode: mode, telling: telling, connectorTools: connectorTools, repo: repo, base: base,
            firstLookAddresses: firstLookAddresses)
    }

    /// Whether there is something to draft: a brief with more than spaces,
    /// and times of day that a clock shows.
    public var canDraft: Bool {
        brief.contains { !$0.isWhitespace } && timesExist
    }

    /// Whether every time of day on the form is one a clock shows. A time
    /// like "25:99" is refused here, at the field, rather than by the
    /// service after a wait.
    public var timesExist: Bool {
        (schedule.times ?? []).allSatisfy(jobsTimeExists)
    }
}

/// Whether the text is a time of day as the service reads one: two digits
/// for the hour, 00 to 23, a colon, and two for the minute, 00 to 59.
public func jobsTimeExists(_ text: String) -> Bool {
    let parts = text.split(separator: ":", omittingEmptySubsequences: false)
    guard parts.count == 2,
        parts.allSatisfy({ $0.count == 2 && $0.allSatisfy { $0.isASCII && $0.isNumber } }),
        let hour = Int(parts[0]), let minute = Int(parts[1])
    else { return false }
    return hour < 24 && minute < 60
}

/// When a job on the form runs: at times of day, every so many minutes, or
/// once.
public enum JobsFormSchedule: Sendable, Equatable {
    /// At these times, on these days, or every day when none.
    case atTimes([String], days: [Weekday]?)
    /// Every this many minutes.
    case every(minutes: Int)
    /// Once, at this local time.
    case once(String)

    var times: [String]? {
        if case .atTimes(let times, _) = self { return times }
        return nil
    }

    var days: [Weekday]? {
        if case .atTimes(_, let days) = self { return days }
        return nil
    }

    var everyMinutes: Int? {
        if case .every(let minutes) = self { return minutes }
        return nil
    }

    var once: String? {
        if case .once(let time) = self { return time }
        return nil
    }
}

extension JobsFormValues {
    /// The form filled in from a job, as a new job's form: a change sets
    /// `job` too. None when the job's words came cut: a form of their
    /// start would save a job that does less than the owner asked.
    public init?(_ job: Job) {
        guard !job.brief.cut else { return nil }
        brief = job.brief.text
        if let minutes = job.everyMinutes {
            schedule = .every(minutes: minutes)
        } else if let once = job.once {
            schedule = .once(once)
        } else {
            schedule = .atTimes(job.times ?? [], days: job.days)
        }
        catchUpHours = job.catchUpHours
        replyPlace = job.replyPlace
        isPrivate = job.private
        mode = job.mode
        limits = job.limits
        waitHours = job.waitHours
        telling = job.telling
        connectorTools = job.connectorTools
        repo = job.repo
        base = job.base
        firstLookAddresses = job.firstLook?.addresses
    }
}
