// The text roles only the jobs pages use, from the tokens, as the canvas
// sets them.

import Design

extension TextRole {
    /// A job's name, over where it stands, on its card and on its page.
    static let jobsName = TextRole(.small.semibold, Palette.ink3)
    /// Where a job stands, on its card.
    static let jobsStands = TextRole(.title, Palette.ink)
    /// That a job needs the owner, and that it has news, on its card.
    static let jobsNeedsYou = TextRole(.small.semibold, Palette.amberInk, oneLine: true)
    static let jobsNew = TextRole(.small.semibold, Palette.teal, oneLine: true)
    /// What a job did on a day, or will do.
    static let jobsDone = TextRole(.body, Palette.ink)
    /// What a job said it found, over the reply of a run before the newest.
    static let jobsResultTitle = TextRole(.title, Palette.ink, heading: true)
    /// The app's words where a result has no reply.
    static let jobsSaid = TextRole(.body, Palette.ink2)
    /// A rehearsal's own line.
    static let jobsRunLine = TextRole(.reading, Palette.ink)
    /// Who made a try of a failed run.
    static let jobsTryWho = TextRole(.body.semibold, Palette.ink)
    /// What a try's check found.
    static let jobsTryText = TextRole(.body, Palette.ink2)
    /// What a live run does after its calls, its check.
    static let jobsStepNext = TextRole(.body, Palette.ink3)
    /// The reply of a run.
    static let jobsReply = TextRole(.reading, Palette.ink)
}
