// What the owner fills in on a job's form, new or a change, and the form the
// service drafts from it. On a new job a field left as it was sends nothing,
// so the service's own default stands, except how late a missed time may
// run, which the form shows as its hours, and the skill, where an empty text
// says none. A change starts from the job, every
// field filled in, so a field the page does not show goes back as it was.
// A new job is sent with its name, from which the service makes its id; a
// change is sent by its id alone.

import LinkRecords

/// The values of a job's form, as the owner left them.
public struct JobsFormValues: Sendable, Equatable {
    /// The job it changes. None for a new job.
    public var job: JobId?
    /// The name of a new job, such as "inbox digest", from which the
    /// service makes its id, "inbox-digest". A change keeps its id.
    public var name = ""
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
    /// The model of the settings it runs on, or nil for the main one.
    public var model: String?
    /// Whether what the job says or has read is kept on this Mac so far.
    public var isKept = false
    /// Its permission mode. Ask until the owner picks: a job runs with
    /// nobody watching, so the form starts at the mode that asks first.
    public var mode = PermissionMode.ask
    /// Its own limits for one run, or the usual.
    public var limits: JobLimits?
    /// How long a run waits on a question, or the usual.
    public var waitHours: Int?
    /// When it tells the owner, or the usual.
    public var telling: Telling?
    /// The name of the skill its runs work by, or an empty text for none.
    public var skill = ""
    /// The account tools it may use, or none.
    public var connectorTools: [String]?
    /// The repository of a coding job.
    public var repo: String?
    /// The branch a coding job starts from.
    public var base: String?
    /// Where it looks for a change before a run starts.
    public var firstLookAddresses: [String]?
    /// Whether a check of the job's own says how each run went. Off for a new
    /// job, so it is set up with no wait for one to be drafted.
    public var isChecked = false
    /// Whether a change drafts a new check though the job's words stay.
    public var newCheck = false

    /// An empty form for a new job.
    public init() {}

    /// The form as the service takes it. `draftCheck` is true to have a check
    /// drafted, false for a job with none, and nil for a change that keeps the
    /// job's.
    /// `sendOut` is the owner's yes to send what was kept on this Mac to the
    /// job's model.
    public func form(draftCheck: Bool?, sendOut: Bool) -> JobForm {
        JobForm(
            id: job, name: job == nil ? name : nil, brief: brief, times: schedule.times,
            days: schedule.days,
            everyMinutes: schedule.everyMinutes, once: schedule.once, replyPlace: replyPlace,
            catchUpHours: catchUpHours, waitHours: waitHours, limits: limits,
            mode: mode, telling: telling, skill: skill,
            // A change says the main model by an empty text.
            model: job == nil ? model : model ?? "", connectorTools: connectorTools, repo: repo,
            base: base, firstLookAddresses: firstLookAddresses, draftCheck: draftCheck,
            sendOut: sendOut ? true : nil)
    }

    /// Whether there is something to draft: a brief with more than spaces,
    /// times of day that a clock shows, and for a new job a name an id can
    /// be made from.
    public var canDraft: Bool {
        brief.contains { !$0.isWhitespace } && timesExist
            && (job != nil || jobsNameMakesAnId(name))
    }

    /// Whether every time of day on the form is one a clock shows. A time
    /// like "25:99" is refused here, at the field, rather than by the
    /// service after a wait.
    public var timesExist: Bool {
        (schedule.times ?? []).allSatisfy(jobsTimeExists)
    }
}

/// Whether a new job's name has what the service makes an id from: a
/// letter a to z, in either case, or a digit. Any other character becomes
/// a dash, so "!!!" or "é" alone would make no id.
public func jobsNameMakesAnId(_ name: String) -> Bool {
    name.lowercased().unicodeScalars.contains {
        ("a"..."z").contains($0) || ("0"..."9").contains($0)
    }
}

/// When a job on the form runs: at times of day, every so many minutes, once,
/// or in a way that only a chat can change.
public enum JobsFormSchedule: Sendable, Equatable {
    /// At these times, on these days, or every day when none.
    case atTimes([String], days: [Weekday]?)
    /// Every this many minutes.
    case every(minutes: Int)
    /// Once, at this local time.
    case once(String)
    /// In several ways, or when new email comes, in the words that say so. The
    /// form has no fields for it, so it is sent with no start and the job keeps
    /// its own.
    case asItIs(JobsLine)

    var times: [String]? {
        if case .atTimes(let times, _) = self { return times }
        return nil
    }

    var days: [Weekday]? {
        if case .atTimes(_, let days) = self { return days }
        return nil
    }

    /// The times of day the form has a field for: the job's, or an empty one
    /// for a job that has none yet.
    public var timeFields: [String] {
        guard let times else { return [] }
        return times.isEmpty ? [""] : times
    }

    /// The same schedule with the time in one of its fields changed. The
    /// other times stay as they are.
    public func changing(timeField index: Int, to time: String) -> JobsFormSchedule {
        var changed = timeFields
        guard changed.indices.contains(index) else { return self }
        changed[index] = time
        return .atTimes(changed, days: days)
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
        // A draft of a new job opened again keeps the name its id was made
        // from, so drafting it again makes the same id.
        name = job.name ?? job.id.rawValue
        brief = job.brief.text
        if (job.starts ?? []).count > 1 || jobsStartsOnEmail(job) {
            schedule = .asItIs(jobsRhythm(job))
        } else if let minutes = job.everyMinutes {
            schedule = .every(minutes: minutes)
        } else if let once = job.once {
            schedule = .once(once)
        } else {
            schedule = .atTimes(job.times ?? [], days: job.days)
        }
        catchUpHours = job.catchUpHours
        replyPlace = job.replyPlace
        model = job.model
        isKept = job.keptHere
        mode = job.mode
        limits = job.limits
        waitHours = job.waitHours
        telling = job.telling
        skill = job.skill?.rawValue ?? ""
        connectorTools = job.connectorTools
        repo = job.repo
        base = job.base
        firstLookAddresses = job.firstLook?.addresses
        isChecked = job.hasItsOwnCheck
    }
}
