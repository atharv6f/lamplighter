// The text roles only the jobs pages use, from the tokens, as the canvas
// sets them.

import Design

extension TextRole {
    /// What a job does, in the owner's words, under its name: 17/28 ink.
    static let jobsBrief = TextRole(.ui(.size17, line: .line28), Palette.ink)
    /// A run's own line in a job's runs: 15/24 ink.
    static let jobsRunLine = TextRole(.ui(.size15, line: .line24), Palette.ink)
}
