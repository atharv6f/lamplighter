// The questions, modes and code area's view lines: the view of each of its route lines, and of
// each of its part lines.

/// The questions, modes and code area's view lines.
enum QuestionsViews {
    /// Its view lines.
    @MainActor static let lines: [ViewLine] = []
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
    /// The bodies it plugs into the ask card.
    @MainActor static let cardBodies: [CardBodyLine] = [pushBody]
}
