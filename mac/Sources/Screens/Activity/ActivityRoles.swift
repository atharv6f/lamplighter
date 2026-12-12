// The ways the activity pages set a record's text that no other area's page
// uses: a card's title, line and foot on the board. Each is made from
// Design's styles and colours, as the canvas's activity file writes them.

import Design

extension TextRole {
    /// The title of a card on the board: a job's or a chat's name.
    static let boardCardTitle = TextRole(.ui(.size14, .medium, line: .line21), Palette.ink)
    /// The line of a card on the board.
    static let boardCardLine = TextRole(.ui(.size13, line: .line20), Palette.ink2)
    /// The title of a drawer over the board: a job's name.
    static let activityDrawerTitle = TextRole(.drawerTitle, Palette.ink, heading: true)
    /// What happened to a due time, beside the job's name on the page of
    /// what did not run.
    static let missedWhat = TextRole(.ui(.size15, line: .line23), Palette.ink2)
    /// A job's name on the day hour by hour, and one still to come.
    static let dayJob = TextRole(
        .ui(.size14Half, .medium, line: .line22), Palette.ink, oneLine: true)
    /// The same, for a time still to come.
    static let dayJobToCome = TextRole(.ui(.size14Half, line: .line22), Palette.ink3, oneLine: true)
    /// How a due time went, and the same said strongly.
    static let dayLine = TextRole(.ui(.size14, line: .line22), Palette.ink3)
    /// The same, said strongly: it failed, it waits, or it runs now.
    static let dayLineStrong = TextRole(.ui(.size14, .medium, line: .line22), Palette.ink)
    /// The time at the line at now.
    static let dayNowTime = TextRole(.ui(.size13, .medium, line: .line21), Palette.ink)
    /// The word at the line's end.
    static let dayNowWord = TextRole(.ui(.size12Half, .medium, line: .line18), Palette.ink)
    /// The foot of a card on the board: what it is, then when.
    static let boardCardFoot = TextRole(.ui(.size12, line: .line18), Palette.ink3)
}
