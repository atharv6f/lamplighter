// The port that tells the core what the Mac and the window are doing, so the
// link can be closed before a sleep, a card can be armed again, and a row is
// counted as seen only when the owner could see it.

/// Gives the Mac's events as they happen.
///
/// What a caller can rely on:
/// - `next` gives each event once, in the order they happened. If its task is
///   cancelled it gives nil.
/// - Only one `next` waits at a time.
public protocol MacEvents: Sendable {
    /// Gives the next event, waiting for it.
    func next() async -> MacEvent?
}

/// One thing that happened to the Mac or to the app's window.
public enum MacEvent: Sendable, Equatable, CaseIterable {
    /// The Mac is about to sleep.
    case willSleep
    /// The Mac woke from sleep.
    case woke
    /// The screen was locked.
    case locked
    /// The screen was unlocked.
    case unlocked
    /// The display went to sleep.
    case displaySlept
    /// The display woke.
    case displayWoke
    /// The main window became the front window.
    case windowCameToFront
    /// The main window stopped being the front window.
    case windowLeftFront
    /// macOS says some of the window can be seen.
    case windowCanBeSeen
    /// macOS says none of the window can be seen.
    case windowCannotBeSeen
}
