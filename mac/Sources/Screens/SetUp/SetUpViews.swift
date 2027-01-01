// The set-up area's view lines: the view of each of its route lines, and of
// each of its part lines.

/// The set-up area's view lines.
enum SetUpViews {
    /// Its view lines.
    @MainActor static let lines: [ViewLine] = [SetUpPages.line, TourPages.line]
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
}
