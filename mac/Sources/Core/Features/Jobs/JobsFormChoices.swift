// The choices a job's form offers, each with the words its list says, and
// what each pick shows once chosen.

import LinkRecords
import Words

/// One choice of a form's list: its words, and the value it sets.
public struct JobsChoice<Value: Sendable & Equatable>: Sendable, Equatable {
    /// What the list says.
    public let words: AppWords
    /// What picking it sets.
    public let value: Value
}

/// The days a job at times of day may run on.
public let jobsDayChoices: [JobsChoice<[Weekday]?>] =
    [
        JobsChoice(words: "Every day", value: nil),
        JobsChoice(words: "Weekdays", value: [.mon, .tue, .wed, .thu, .fri]),
        JobsChoice(words: "Weekends", value: [.sat, .sun]),
    ]
    + ([.mon, .tue, .wed, .thu, .fri, .sat, .sun] as [Weekday]).map {
        JobsChoice(words: jobsDays([$0]), value: [$0])
    }

/// How often a job that looks again and again runs.
public let jobsEveryChoices: [JobsChoice<Int>] = [15, 30, 60, 120, 360].map {
    JobsChoice(words: jobsInterval($0), value: $0)
}

/// How late a missed time may still run.
public let jobsCatchUpChoices: [JobsChoice<Int?>] = [
    JobsChoice(words: "The usual", value: nil),
    JobsChoice(words: "Not late at all", value: 0),
    JobsChoice(words: "Run up to 1 hour late", value: 1),
    JobsChoice(words: "Run up to 12 hours late", value: 12),
    JobsChoice(words: "Run up to 24 hours late", value: 24),
]

/// Where a job's reply goes.
public let jobsReplyChoices: [JobsChoice<Place>] = [
    JobsChoice(words: "This Mac", value: .mac),
    JobsChoice(words: "Your phone", value: .phone),
]

/// The modes a job may run in, as a chat's chip says them.
public let jobsModeChoices: [JobsChoice<PermissionMode>] =
    ([.readOnly, .ask, .auto] as [PermissionMode]).compactMap {
        guard case .words(let words) = SharedWords.permissionMode.shown($0) else { return nil }
        return JobsChoice(words: words, value: $0)
    }

/// What a pick shows: the words of the choice that holds the value, or the
/// value's own words when no choice does.
public func jobsChosen<Value>(_ value: Value, in choices: [JobsChoice<Value>]) -> AppWords? {
    choices.first { $0.value == value }?.words
}

/// When a job on the form runs, as its pick shows it: "Sundays at 18:00",
/// "Every 2 hours", "Once, at 2026-12-20 09:00". The times are what the
/// owner typed, so they are drawn as record text.
public func jobsFormWhen(_ schedule: JobsFormSchedule) -> JobsLine {
    switch schedule {
    case .every(let minutes):
        return JobsLine(jobsInterval(minutes))
    case .once(let time):
        return JobsLine("Once, at ") + JobsLine([.record(RecordText(time))])
    case .atTimes(let times, let days):
        let shown = times.map { JobsLine([.record(RecordText($0))]) }
        return JobsLine(jobsDays(days)) + " at " + jobsList(shown)
    }
}
