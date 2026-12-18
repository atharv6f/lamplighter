// The activity area's view lines: the view of each of its route lines, and of
// each of its part lines.

/// The activity area's view lines.
enum ActivityViews {
    /// Its view lines.
    @MainActor static let lines: [ViewLine] = [
        ActivityScreen.line, ActivityMissedScreen.line, JobsDayScreen.line, AuditScreen.line,
        ActivityQuestionsScreen.line,
    ]
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
}
