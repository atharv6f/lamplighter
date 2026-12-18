// The menu bar's panel area's view lines: the view of each of its route
// lines, and of each of its part lines.

/// The menu bar's panel area's view lines.
enum MenuBarViews {
    /// Its view lines.
    @MainActor static let lines: [ViewLine] = [MenuBarPage.line]
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
}
