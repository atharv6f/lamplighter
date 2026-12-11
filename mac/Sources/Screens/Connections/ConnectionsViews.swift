// The connections area's view lines: the view of each of its route lines, and of
// each of its part lines.

/// The connections area's view lines.
enum ConnectionsViews {
    /// Its view lines.
    @MainActor static let lines: [ViewLine] = []
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
}
