// The port for the service as a part of the app that macOS runs by itself: at
// each login, and again after a crash, whether the app is open or not.

/// Gives the service inside the app to macOS to run, or takes it back.
///
/// What a caller can rely on:
/// - `state` is what macOS says now, never what was asked for last.
/// - `turnOn` starts the service at once. macOS may refuse for a second or two
///   after the app was replaced, and the state says so: it is `.off`.
/// - `turnOff` ends the service politely and returns once its program has
///   ended, so the app's files may be replaced after it.
/// - What the owner turned off in System Settings stays off. Only the owner can
///   turn it on again, there.
public protocol BackgroundService: Sendable {
    /// Whether macOS runs it now.
    func state() async -> BackgroundServiceState
    /// Gives it to macOS to run.
    func turnOn() async -> BackgroundServiceState
    /// Takes it back.
    func turnOff() async -> BackgroundServiceState
    /// Opens the page of System Settings where the owner turns it on.
    func openSystemSettings() async
}

/// Whether macOS runs the service.
public enum BackgroundServiceState: Sendable, Equatable {
    /// It runs it, now and at each login.
    case on
    /// It was not asked to, or refused.
    case off
    /// It runs it as another version of the app gave it. It has to be turned
    /// off before this one can turn it on.
    case ofAnotherVersion
    /// The owner turned it off in System Settings.
    case turnedOffInSettings

    /// Whether macOS holds it, in this version of the app or another.
    public var isHeld: Bool { self == .on || self == .ofAnotherVersion }
}
