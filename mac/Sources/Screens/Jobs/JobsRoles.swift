// The text roles only the jobs pages use, from the tokens, as the canvas
// sets them.

import Design

extension TextRole {
    /// A day on the jobs page.
    static let jobsDayTitle = TextRole(.title, Palette.ink, heading: true)
    /// The time a run was or is due.
    static let jobsTime = TextRole(.small, Palette.ink3, oneLine: true)
    /// The time it is now, on the timeline.
    static let jobsNow = TextRole(.small.semibold, Palette.teal, oneLine: true)
    /// A job's name on the timeline.
    static let jobsRowName = TextRole(.body.semibold, Palette.ink)
    /// What a run found, or what one to come will do.
    static let jobsSaid = TextRole(.body, Palette.ink2)
    /// How often a job runs, at its row's right.
    static let jobsOften = TextRole(.small, Palette.ink3, oneLine: true)
    /// The week's days, over their columns, and its key.
    static let jobsWeekDay = TextRole(.small, Palette.ink3, oneLine: true)
    /// A day's number, under its name.
    static let jobsWeekNumber = TextRole(.body.semibold, Palette.ink, oneLine: true)
    /// When a job runs, under its name in the week.
    static let jobsWeekWhen = TextRole(.small, Palette.ink3, oneLine: true)
    /// What a job does, in the owner's words, under its name.
    static let jobsBrief = TextRole(.reading, Palette.ink)
    /// A rehearsal's own line.
    static let jobsRunLine = TextRole(.reading, Palette.ink)
    /// When a job's result is from.
    static let jobsResultWhen = TextRole(.body, Palette.ink2, oneLine: true)
    /// What a job said it found, over its reply.
    static let jobsResultTitle = TextRole(.pageTitle, Palette.ink, heading: true)
    /// Who made a try of a failed run.
    static let jobsTryWho = TextRole(.body.semibold, Palette.ink)
    /// What a try's check found.
    static let jobsTryText = TextRole(.body, Palette.ink2)
    /// What a live run does after its calls, its check.
    static let jobsStepNext = TextRole(.body, Palette.ink3)
    /// The reply of a run.
    static let jobsReply = TextRole(.reading, Palette.ink)
}
