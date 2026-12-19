// The text roles only the jobs pages use, from the tokens, as the canvas
// sets them.

import Design

extension TextRole {
    /// What a job does, in the owner's words, under its name.
    static let jobsBrief = TextRole(.reading, Palette.ink)
    /// A run's own line in a job's runs.
    static let jobsRunLine = TextRole(.reading, Palette.ink)
    /// Who made a try of a failed run.
    static let jobsTryWho = TextRole(.body.semibold, Palette.ink)
    /// What a try's check found.
    static let jobsTryText = TextRole(.body, Palette.ink2)
    /// What a live run does after its calls, its check.
    static let jobsStepNext = TextRole(.body, Palette.ink3)
    /// The reply of a run that failed.
    static let jobsReply = TextRole(.reading, Palette.ink)
}
