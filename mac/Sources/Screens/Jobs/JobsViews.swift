// The jobs area's view lines: the view of each of its route lines, and of
// each of its part lines.

/// The jobs area's view lines.
enum JobsViews {
    /// Its view lines.
    @MainActor static let lines: [ViewLine] = [
        JobsScreen.line, JobScreen.line, JobFormScreen.line, JobCheckScreen.line,
        JobEditScreen.line, JobRehearseScreen.line,
    ]
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = [
        JobsSetUpStart.line, JobsSetUpCentre.line, JobsWaitingForThisMac.line, draftLinks,
        formInstead,
    ]
    /// The bodies it plugs into the ask card.
    @MainActor static let cardBodies: [CardBodyLine] = [cardBody]
}
