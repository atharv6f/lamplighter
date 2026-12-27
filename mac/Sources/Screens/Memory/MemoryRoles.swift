// The ways the memory page sets its headings and its facts. Each is made from
// Design's styles and colours.

import Design

extension TextRole {
    /// What the facts under it are about, or when they were made.
    static let memoryHeading = TextRole(.body, Palette.ink3, heading: true)
    /// A fact on the memory page.
    static let memoryLine = TextRole(.reading, Palette.ink)
    /// A fact in a folder's list.
    static let memoryFact = TextRole(.body, Palette.ink)
    /// The day a fact was made, and a word on it.
    static let memoryDay = TextRole(.small, Palette.ink3, oneLine: true)
}
