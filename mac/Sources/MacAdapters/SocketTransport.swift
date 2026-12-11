// The link's socket: the only place in the app that opens a connection. It
// opens a Unix socket by path, on this Mac, and nothing else: no host, no
// port, no address on a network.

import Foundation
import Network
import Ports

/// Opens Unix sockets by path through the Network framework.
public struct SocketTransport: LineTransport {
    /// The transport.
    public init() {}

    /// Opens the socket at the path, or says it did not open: no socket
    /// there, no process behind it, or no right to it.
    public func open(path: String) async -> TransportOpening {
        let connection = NWConnection(to: .unix(path: path), using: .tcp)
        let socket = SocketConnection(connection)
        return await socket.opened() ? .opened(socket) : .notOpened
    }
}

/// One open connection to a socket.
///
/// The Network framework answers on a queue of its own and the core asks on
/// its tasks, so what the connection knows is kept behind a lock.
private final class SocketConnection: LineConnection, @unchecked Sendable {
    private let connection: NWConnection
    private let queue = DispatchQueue(label: "link socket")
    private let lock = NSLock()
    private var isClosed = false
    private var receiving: CheckedContinuation<Received, Never>?

    init(_ connection: NWConnection) {
        self.connection = connection
    }

    /// Starts the connection and says whether the socket took it. A socket
    /// that does not take it at once leaves the connection waiting, which
    /// for a socket on this Mac means nothing is there, so the connection is
    /// given up.
    func opened() async -> Bool {
        await withCheckedContinuation { continuation in
            let answer = OnceAnswer(continuation)
            connection.stateUpdateHandler = { [weak self] state in
                switch state {
                case .ready:
                    answer.give(true)
                case .waiting, .failed:
                    // Before the socket took the connection, nothing is
                    // there. After, the far end closed or failed: bytes it
                    // sent first may still wait to be received, and the
                    // receive that reaches the end closes the connection,
                    // so cancelling here would throw them away.
                    if answer.give(false) {
                        self?.connection.cancel()
                    }
                case .cancelled:
                    answer.give(false)
                    self?.endReceive()
                default:
                    break
                }
            }
            connection.start(queue: queue)
        }
    }

    func send(_ bytes: [UInt8]) async -> Sent {
        guard !lock.withLock({ isClosed }) else { return .closed }
        return await withCheckedContinuation { continuation in
            connection.send(
                content: Data(bytes),
                completion: .contentProcessed { error in
                    continuation.resume(returning: error == nil ? .sent : .closed)
                })
        }
    }

    func receive() async -> Received {
        await withCheckedContinuation { continuation in
            let closed = lock.withLock {
                guard !isClosed else { return true }
                precondition(receiving == nil, "Two tasks waited on one socket")
                receiving = continuation
                return false
            }
            guard !closed else {
                continuation.resume(returning: .closed)
                return
            }
            connection.receive(minimumIncompleteLength: 1, maximumLength: 65_536) {
                [weak self] data, _, _, _ in
                self?.received(data)
            }
        }
    }

    /// Bytes that came are given first, even with the end of the stream.
    /// The end with no bytes, or an error, closes the connection, and every
    /// later receive gives `.closed`.
    private func received(_ data: Data?) {
        let waiter = lock.withLock {
            defer { receiving = nil }
            return receiving
        }
        if let data, !data.isEmpty {
            waiter?.resume(returning: .bytes([UInt8](data)))
            return
        }
        lock.withLock { isClosed = true }
        connection.cancel()
        waiter?.resume(returning: .closed)
    }

    func close() async {
        lock.withLock { isClosed = true }
        connection.cancel()
        endReceive()
    }

    /// Ends a receive waiting when the connection closed.
    private func endReceive() {
        let waiter = lock.withLock {
            defer { receiving = nil }
            return receiving
        }
        waiter?.resume(returning: .closed)
    }
}

/// Gives one answer to a continuation, however many times it is offered,
/// since the connection's state can change more than once.
private final class OnceAnswer: @unchecked Sendable {
    private let lock = NSLock()
    private var continuation: CheckedContinuation<Bool, Never>?

    init(_ continuation: CheckedContinuation<Bool, Never>) {
        self.continuation = continuation
    }

    /// Gives the answer, and says whether it was the first.
    @discardableResult func give(_ answer: Bool) -> Bool {
        let waiter = lock.withLock {
            defer { continuation = nil }
            return continuation
        }
        waiter?.resume(returning: answer)
        return waiter != nil
    }
}
