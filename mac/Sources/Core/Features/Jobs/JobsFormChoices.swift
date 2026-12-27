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

/// When a job on the form runs, as its pick shows it: "Sundays at 6:00 PM",
/// "Every 2 hours", "Once, on Dec 20, 2026 at 9:00 AM".
public func jobsFormWhen(_ schedule: JobsFormSchedule) -> JobsLine {
    switch schedule {
    case .every(let minutes):
        return JobsLine(jobsInterval(minutes))
    case .once(let time):
        return JobsLine("Once, on ") + jobsOnceShown(time)
    case .atTimes(let times, let days):
        let shown = times.map(jobsTimeShown)
        return JobsLine(jobsDays(days)) + " at " + jobsList(shown)
    case .asItIs(let line):
        return line
    }
}

/// The choices, with the value the form holds added in its own words when
/// none of them is it, so a job's own setting never shows as nothing.
public func jobsChoices<Value>(
    _ choices: [JobsChoice<Value>], holding value: Value, words: (Value) -> AppWords
) -> [JobsChoice<Value>] {
    guard jobsChosen(value, in: choices) == nil else { return choices }
    return choices + [JobsChoice(words: words(value), value: value)]
}

/// When a job tells the owner about a run.
public let jobsTellingChoices: [JobsChoice<Telling?>] = [
    JobsChoice(words: "The usual", value: nil),
    JobsChoice(words: "After every run", value: .always),
    JobsChoice(words: "Only news or a problem", value: .newsOrProblem),
]

/// How long a run waits on a question before it closes.
public let jobsWaitChoices: [JobsChoice<Int?>] =
    [JobsChoice(words: "The usual", value: nil)]
    + [1, 12, 24, 72].map { JobsChoice(words: jobsHours($0), value: $0) }

/// "1 hour", "12 hours".
public func jobsHours(_ hours: Int) -> AppWords {
    countWords(hours) + (hours == 1 ? " hour" : " hours")
}

/// How many steps one run may take.
public let jobsStepsChoices = limitChoices([10, 20, 40, 80, 160], words: jobsSteps)

/// "1 step", "40 steps".
public func jobsSteps(_ steps: Int) -> AppWords {
    countWords(steps) + (steps == 1 ? " step" : " steps")
}

/// How long one run may take, in seconds.
public let jobsSecondsChoices = limitChoices([60, 300, 600, 1200, 2400, 3600]) {
    jobsTook(seconds: $0)
}

/// How much one run may cost.
public let jobsCostChoices = limitChoices([50_000, 250_000, 1_000_000, 5_000_000]) {
    moneyWords($0)
}

/// The values one of a job's limits is picked from, after none of its own.
private func limitChoices(_ values: [Int], words: (Int) -> AppWords) -> [JobsChoice<Int?>] {
    [JobsChoice(words: jobsSameAsSettings, value: nil)]
        + values.map { JobsChoice(words: words($0), value: $0) }
}

/// A catch-up the list does not hold: "Run up to 6 hours late". The list
/// holds no catch-up at all as its own words.
public func jobsCatchUp(_ hours: Int?) -> AppWords {
    "Run up to " + jobsHours(hours ?? 0) + " late"
}
