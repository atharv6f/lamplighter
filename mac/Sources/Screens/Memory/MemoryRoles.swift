// The ways the memory page sets its headings and its facts. Each is made from
// Design's styles and colours.

import Design

extension TextRole {
    /// What the facts beside it are about, or when they were made.
    static let memoryHeading = TextRole(.title, Palette.ink, heading: true)
    /// A fact that waits for the owner's OK.
    static let memoryAsked = TextRole(.heading, Palette.ink)
    /// A fact in the list.
    static let memoryFact = TextRole(.body, Palette.ink)
    /// The day a fact was made, and a word on it.
    static let memoryDay = TextRole(.small, Palette.ink3, oneLine: true)
}
