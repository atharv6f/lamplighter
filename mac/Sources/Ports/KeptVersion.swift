// The port for the last version of the app that worked: what says which one it
// was, and the copy of it that is kept to go back to.

/// Which versions worked and which did not, by their numbers. The service and
/// the program that starts it write it.
public struct VersionRecord: Sendable, Equatable {
    /// The last version that worked. Nil before any did.
    public let accepted: Int?
    /// The last one that used up its starts without working.
    public let failed: Int?

    /// The two numbers.
    public init(accepted: Int?, failed: Int?) {
        self.accepted = accepted
        self.failed = failed
    }
}

/// Reads the record of versions, and keeps a copy of the app to go back to.
///
/// What a caller can rely on:
/// - `keepThisApp` keeps a whole copy or the one that was there before.
/// - `goBack` puts only a copy in this app's place that carries this app's own
///   signer and the number asked for. It then opens it and ends this app, so it
///   returns only when it did not.
public protocol KeptVersion: Sendable {
    /// What the record says now.
    func record() async -> VersionRecord
    /// Keeps a copy of the app that runs. One of the same number is left.
    func keepThisApp() async
    /// Puts the kept copy of this number in this app's place.
    func goBack(to number: Int) async
}
