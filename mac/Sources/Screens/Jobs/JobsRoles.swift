// The text roles only the jobs pages use, from the tokens, as the canvas
// sets them.

import Design

extension TextRole {
    /// What a job does, in the owner's words, under its name: 17/28 ink.
    static let jobsBrief = TextRole(.ui(.size17, line: .line28), Palette.ink)
    /// A run's own line in a job's runs: 15/24 ink.
    static let jobsRunLine = TextRole(.ui(.size15, line: .line24), Palette.ink)
    /// Who made a try of a failed run: 14.5/22 medium ink.
    static let jobsTryWho = TextRole(.ui(.size14Half, .medium, line: .line22), Palette.ink)
    /// What a try's check found: 14/22 ink2.
    static let jobsTryText = TextRole(.ui(.size14, line: .line22), Palette.ink2)
    /// What a live run does after its calls, its check: 14/22 ink3.
    static let jobsStepNext = TextRole(.ui(.size14, line: .line22), Palette.ink3)
    /// The reply of a run that failed: 14.5/23 ink.
    static let jobsReply = TextRole(.ui(.size14Half, line: .line23), Palette.ink)
}
