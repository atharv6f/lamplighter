// The port the link client talks through: a Unix socket by path, on the Mac,
// and a pipe in memory, in tests.

/// Opens connections to a Lamplighter process's socket.
///
/// What a caller can rely on:
/// - `open(path:)` gives a connection, or says the path did not open. It never
///   gives a connection to anything but a Unix socket at that path.
/// - A connection moves bytes and does not cut them into lines. The core's
///   framer does, so the core alone decides how long a line may be.
public protocol LineTransport: Sendable {
    /// Opens a connection to the socket at the path.
    func open(path: String) async -> TransportOpening
}

/// What came of opening a socket.
public enum TransportOpening: Sendable {
    /// The socket took the connection.
    case opened(any LineConnection)
    /// Nothing took it: no socket at the path, no process behind it, or no right
    /// to it. The watcher then asks launchd what runs.
    case notOpened
}

/// One open connection.
///
/// What a caller can rely on:
/// - `send` writes all of the bytes, after every byte sent before, or says the
///   connection has closed and writes none.
/// - `receive` gives the bytes in the order they came, in pieces of any size.
///   Once the far end has closed and every byte has been given, it gives
///   `.closed`, and gives only that from then on.
/// - `close` ends the connection both ways. A `receive` waiting at that moment
///   gives `.closed`. Closing twice does nothing more.
/// - Only one `receive` waits at a time.
public protocol LineConnection: Sendable {
    /// Writes the bytes.
    func send(_ bytes: [UInt8]) async -> Sent
    /// Gives the next bytes that came, waiting for them.
    func receive() async -> Received
    /// Ends the connection.
    func close() async
}

/// What came of sending.
public enum Sent: Sendable, Equatable {
    /// The bytes were written.
    case sent
    /// The connection had closed. Nothing was written.
    case closed
}

/// What came of waiting for bytes.
public enum Received: Sendable, Equatable {
    /// Bytes that came, never empty.
    case bytes([UInt8])
    /// The connection has closed and every byte was given.
    case closed
}
