// The port for a new version of the app: finding one, and putting it in this
// one's place.

/// One version of the app.
public struct AppVersion: Sendable, Equatable {
    /// The version as people read it, such as "1.5".
    public let shown: String
    /// A number that goes up by one with each version.
    public let number: Int

    /// A version by both its names.
    public init(shown: String, number: Int) {
        self.shown = shown
        self.number = number
    }
}

/// What looking for a new version found.
public enum UpdateLook: Sendable, Equatable {
    /// This is the newest one.
    case newest
    /// A newer one.
    case found(AppVersion)
    /// The list of versions could not be read.
    case failed
}

/// Finds a new version of the app and puts it in.
///
/// What a caller can rely on:
/// - `look` fetches the list of versions only, never a version.
/// - Only a version with a higher number than this one is found.
/// - `install` fetches that version, and goes on only with one that both
///   signatures vouch for. Right before it puts it in place it asks `mayGoOn`,
///   and a no leaves this app as it is, also after it quits.
/// - When `install` puts the version in place it opens it and ends this app. So
///   it returns only when it did not.
public protocol AppUpdater: Sendable {
    /// Looks for a newer version.
    func look() async -> UpdateLook
    /// Puts the version in this app's place and opens it.
    func install(_ version: AppVersion, mayGoOn: @escaping @Sendable () async -> Bool) async
}
