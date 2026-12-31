// The port for opening the app when the owner logs in to this Mac. macOS keeps
// the choice, and the owner can change it in System Settings at any time.

/// Says whether macOS opens the app at login, and changes it.
///
/// What a caller can rely on:
/// - `state` is what macOS says now, never what was asked for last.
/// - `set` changes nothing but whether the app opens at login, and gives what
///   macOS says after it. A change macOS refused leaves the state as it was.
/// - A Mac, or a copy of the app, that cannot do it answers `.notPossible`.
public protocol LoginItem: Sendable {
    /// Whether the app opens at login now.
    func state() async -> LoginItemState
    /// Makes the app open at login, or stops it.
    func set(_ opens: Bool) async -> LoginItemState
}

/// Whether the app opens at login.
public enum LoginItemState: Sendable, Equatable {
    /// It opens at login.
    case opens
    /// It does not.
    case doesNotOpen
    /// It was asked for, and waits until the owner allows it in System
    /// Settings.
    case waitsForSystemSettings
    /// This copy of the app cannot be opened at login.
    case notPossible
}
