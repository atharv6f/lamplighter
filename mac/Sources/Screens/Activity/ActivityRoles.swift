// The ways the activity pages set a record's text that no other area's page
// uses. Each is made from Design's styles and colours.

import Design

extension TextRole {
    /// The head of what needs the owner today.
    static let activityHead = TextRole(.title, Palette.ink, heading: true)
    /// What a row asks or tells.
    static let activityRowTitle = TextRole(.body.semibold, Palette.ink)
    /// Why, under it.
    static let activityDetail = TextRole(.body, Palette.ink2)
    /// Who asks and since when.
    static let activityFrom = TextRole(.small, Palette.ink3)
    /// The same row where it is folded to one line.
    static let activitySmallTitle = TextRole(.body.semibold, Palette.ink)
    /// A folder's name over its rows.
    static let activityFolder = TextRole(.small.semibold, Palette.ink3, heading: true)
    /// The title of a row open on its own.
    static let activityOneTitle = TextRole(.pageTitle, Palette.ink, heading: true)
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
