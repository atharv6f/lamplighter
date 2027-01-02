// The port for where the installed app lies on this Mac, and for moving it.

/// Moves the app that runs.
///
/// What a caller can rely on:
/// - A move that gives `true` ends this app right after: into Applications it
///   opens the moved one first, and into the Trash it opens nothing.
/// - A move that gives `false` changed nothing that runs, and this app stays.
public protocol AppPlace: Sendable {
    /// Whether the app is in an Applications folder, this Mac's or the owner's.
    /// Anywhere else macOS may run it from a place that goes away.
    func isInApplications() -> Bool
    /// Puts a copy of the app in the Applications folder, in the place of an
    /// older one, and opens it. A newer one that is there is opened as it is.
    func moveToApplications() async -> Bool
    /// Moves the app to the Trash.
    func moveToTrash() async -> Bool
}
