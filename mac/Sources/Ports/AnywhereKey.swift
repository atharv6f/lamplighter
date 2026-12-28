// The port for the one key that opens the app from any other app.

/// Listens for Option-Space, whichever app is in front.
///
/// What a caller can rely on:
/// - The key is taken from the other apps only while `listen(true)` was the
///   last thing asked. Until the first `listen` it is not.
/// - `nextPress` gives true for a press. One nobody waited for is kept, and
///   several may be given as one, since they all open one window. If its task
///   is cancelled it gives false.
/// - No other key the owner types is seen.
public protocol AnywhereKey: Sendable {
    /// Starts to listen, or gives the key back to the other apps.
    func listen(_ on: Bool) async
    /// Waits for the next press.
    func nextPress() async -> Bool
}
