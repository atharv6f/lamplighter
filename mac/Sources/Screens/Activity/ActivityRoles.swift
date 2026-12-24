// The ways the activity pages set a record's text that no other area's page
// uses: a card's title, line and foot on the board. Each is made from
// Design's styles and colours, as the canvas's activity file writes them.

import Design

extension TextRole {
    /// The title of a card on the board: a job's or a chat's name.
    static let boardCardTitle = TextRole(.body.semibold, Palette.ink)
    /// The line of a card on the board.
    static let boardCardLine = TextRole(.body, Palette.ink2)
    /// The title of a drawer over the board: a job's name.
    static let activityDrawerTitle = TextRole(.title, Palette.ink, heading: true)
    /// What happened to a due time, beside the job's name on the page of
    /// what did not run.
    static let missedWhat = TextRole(.body, Palette.ink2)
    /// A job's name on the day hour by hour, and one still to come.
    static let dayJob = TextRole(.body.semibold, Palette.ink, oneLine: true)
    /// The same, for a time still to come.
    static let dayJobToCome = TextRole(.body, Palette.ink3, oneLine: true)
    /// How a due time went, and the same said strongly.
    static let dayLine = TextRole(.body, Palette.ink3)
    /// The same, said strongly: it failed, it waits, or it runs now.
    static let dayLineStrong = TextRole(.body.semibold, Palette.ink)
    /// The time at the line at now.
    static let dayNowTime = TextRole(.small.semibold, Palette.ink)
    /// The word at the line's end.
    static let dayNowWord = TextRole(.small.semibold, Palette.ink)
    /// Why a pass is worth a second look, under its flag.
    static let boardCardFlagWhy = TextRole(.small, Palette.ink2)
    /// The foot of a card on the board: what it is, then when.
    static let boardCardFoot = TextRole(.small, Palette.ink3)
    /// The head of a sampled run in the audit: its name and when it ran.
    static let auditRunHead = TextRole(.small.semibold, Palette.ink3)
    /// What started a sampled run.
    static let auditFirstMessage = TextRole(.reading, Palette.ink)
    /// The reply of a sampled run, in its box.
    static let auditReply = TextRole(.reading, Palette.ink)
    /// The question under a sampled run.
    static let auditQuestion = TextRole(.heading, Palette.ink)
    /// How many of a check's labelled passes were wrong, at a row's right.
    static let auditCount = TextRole(.body, Palette.ink3, oneLine: true)
    /// How a past question ended, at its row's right.
    static let questionEnding = TextRole(.body, Palette.ink3)
}
