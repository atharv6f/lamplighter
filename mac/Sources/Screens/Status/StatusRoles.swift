// The ways of setting text that only the status area's pages use.

import Design

extension TextRole {
    /// A notice's text at the start of a list row: in ink, at the list's own
    /// size, so it reads as what happened rather than a note about it.
    static let noticeText = TextRole(.ui(.size15, line: .line23), Palette.ink)
}
