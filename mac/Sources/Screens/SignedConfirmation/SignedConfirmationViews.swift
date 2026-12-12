// The signed confirmation area's view lines: the view of each of its route lines, and of
// each of its part lines.

/// The signed confirmation area's view lines.
enum SignedConfirmationViews {
    /// Its view lines.
    @MainActor static let lines: [ViewLine] = [SignedConfirmationPage.line]
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
}
