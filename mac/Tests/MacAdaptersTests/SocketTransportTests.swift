// The link's socket against its port's checks, with a far end the test plays
// on a Unix socket of its own, made with the system's own calls.

import Darwin
import Foundation
import PortChecks
import Ports
import Testing

@testable import MacAdapters

/// A Unix socket the test listens on, which takes one connection at a time.
private final class Listener: @unchecked Sendable {
    let path: String
    private let socket: Int32

    init() throws {
        path =
            FileManager.default.temporaryDirectory.path + "/ll-\(UUID().uuidString.prefix(8)).sock"
        socket = Darwin.socket(AF_UNIX, SOCK_STREAM, 0)
        var address = sockaddr_un()
        address.sun_family = sa_family_t(AF_UNIX)
        withUnsafeMutableBytes(of: &address.sun_path) { room in
            for (index, byte) in path.utf8.enumerated() { room[index] = byte }
        }
        let bound = withUnsafePointer(to: &address) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                bind(socket, $0, socklen_t(MemoryLayout<sockaddr_un>.size))
            }
        }
        guard bound == 0, listen(socket, 4) == 0 else { throw Unlistened() }
    }

    /// The far end of the next connection, once it is taken.
    func accept() async -> any FarEnd {
        await withCheckedContinuation { continuation in
            DispatchQueue.global().async { [socket] in
                continuation.resume(returning: SocketFarEnd(Darwin.accept(socket, nil, nil)))
            }
        }
    }

    deinit {
        close(socket)
        unlink(path)
    }
}

private struct Unlistened: Error {}

/// The test's end of one connection.
private final class SocketFarEnd: FarEnd, @unchecked Sendable {
    private let socket: Int32
    private var pending: [UInt8] = []

    init(_ socket: Int32) {
        self.socket = socket
    }

    func write(_ bytes: [UInt8]) async {
        _ = bytes.withUnsafeBytes { Darwin.write(socket, $0.baseAddress, $0.count) }
    }

    func readLine() async -> [UInt8]? {
        while true {
            if let end = pending.firstIndex(of: UInt8(ascii: "\n")) {
                let line = Array(pending[..<end])
                pending.removeSubrange(...end)
                return line
            }
            var buffer = [UInt8](repeating: 0, count: 1024)
            let count = buffer.withUnsafeMutableBytes { read(socket, $0.baseAddress, $0.count) }
            guard count > 0 else { return nil }
            pending += buffer[..<count]
        }
    }

    func close() async {
        Darwin.close(socket)
    }
}

@Test(.timeLimit(.minutes(1))) func theSocketPassesTheTransportChecks() async throws {
    let listener = try Listener()
    // The far end is asked for after each connection opens, so the waiting
    // connection is the one taken.
    await checkLineTransport(
        LineTransportSetup(
            transport: SocketTransport(), openPath: listener.path,
            closedPath: listener.path + ".nothing"
        ) { await listener.accept() })
}

@Test(.timeLimit(.minutes(1))) func aPlainFileIsNotASocket() async throws {
    let file = FileManager.default.temporaryDirectory.path + "/ll-\(UUID().uuidString.prefix(8))"
    FileManager.default.createFile(atPath: file, contents: Data("made up".utf8))
    defer { unlink(file) }
    guard case .notOpened = await SocketTransport().open(path: file) else {
        Issue.record("A plain file opened as a socket")
        return
    }
}
