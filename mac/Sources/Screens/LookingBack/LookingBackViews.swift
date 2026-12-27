// The view lines of what is past: past questions, and the check of runs that
// passed.

/// The view lines of what is past.
enum LookingBackViews {
    /// Its view lines.
    @MainActor static let lines: [ViewLine] = [
        PastQuestionsScreen.line, AuditScreen.line,
    ]
}
