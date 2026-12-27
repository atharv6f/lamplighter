// The ways the pages of what is past set a record's text that no other area's
// page uses. Each is made from Design's styles and colours.

import Design

extension TextRole {
    /// The head of a part of a page.
    static let partHead = TextRole(.title, Palette.ink, heading: true)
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
