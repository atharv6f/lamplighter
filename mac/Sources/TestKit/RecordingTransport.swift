// A transport that passes every byte through to another, and writes each
// whole line both ways into a file, in the recording format `ReplayTransport`
// plays. The trial app uses it with `--record` and a file to keep what the
// trial copy really answered, so real answers can become fixtures beside the
// hand-written ones. With `--book` and a folder, each fixture it draws writes
// its own file there: the request book, whose requests a Python test replays
// on the whole service. Only the trial app holds it, and the trial copy and
// the fixtures hold only made-up data.

import Foundation
import Ports

/// The file named by the trial app's `--record` argument, if it has one.
public func recordingFile(_ arguments: [String]) -> String? {
    guard let at = arguments.firstIndex(of: "--record"), arguments.indices.contains(at + 1) else {
        return nil
    }
    return arguments[at + 1]
}

/// The folder named by the trial app's `--book` argument, if it has one.
/// The folder must already be there.
public func requestBookFolder(_ arguments: [String]) -> String? {
    guard let at = arguments.firstIndex(of: "--book"), arguments.indices.contains(at + 1) else {
        return nil
    }
    return arguments[at + 1]
}

/// A new file in the request book for one drawing of the fixture at
/// `fixturePath`, or nil when the arguments name no book. Each drawing gets
/// a file of its own, since a recording empties its file when it starts and
/// the app draws a fixture afresh after each press.
public func requestBookFile(_ arguments: [String], fixturePath: String, drawing: UUID) -> String? {
    guard let folder = requestBookFolder(arguments) else { return nil }
    let name = URL(fileURLWithPath: fixturePath).deletingPathExtension().lastPathComponent
    return "\(folder)/\(name)-\(drawing.uuidString).jsonl"
}

/// The trial copy's transport: the socket, recorded into the file of
/// `--record` when the arguments name one.
public func trialCopyTransport(_ arguments: [String], socket: any LineTransport)
    -> any LineTransport
{
    guard let path = recordingFile(arguments) else { return socket }
    return RecordingTransport(wrapping: socket, path: path)
}

/// A `LineTransport` that records the lines of its connections.
public struct RecordingTransport: LineTransport {
    private let inner: any LineTransport
    private let file: LineFile

    /// Records the lines of `inner`'s connections into the file at `path`,
    /// which is emptied first.
    public init(wrapping inner: any LineTransport, path: String) {
        self.inner = inner
        file = LineFile(path: path)
    }

    /// Opens the inner transport's connection, and records it.
    public func open(path: String) async -> TransportOpening {
        switch await inner.open(path: path) {
        case .opened(let connection):
            return .opened(RecordedConnection(inner: connection, file: file))
        case .notOpened:
            return .notOpened
        }
    }
}

/// One connection whose lines are recorded.
private struct RecordedConnection: LineConnection {
    let inner: any LineConnection
    let file: LineFile

    func send(_ bytes: [UInt8]) async -> Sent {
        let sent = await inner.send(bytes)
        if sent == .sent { await file.add(bytes, from: .client) }
        return sent
    }

    func receive() async -> Received {
        let received = await inner.receive()
        if case .bytes(let bytes) = received { await file.add(bytes, from: .service) }
        return received
    }

    func close() async {
        await inner.close()
    }
}

/// Which end a line came from, as the recording names it.
enum LineEnd: String, Sendable {
    case client
    case service
}

/// The recording's file: bytes from each end are cut into whole lines, and
/// each line is written as `{"from": <end>, "line": <the line>}`.
actor LineFile {
    private let path: String
    private var waiting: [LineEnd: [UInt8]] = [:]

    init(path: String) {
        self.path = path
        // Only a recording run names the file, and a recording with no file
        // is that run's mistake.
        guard FileManager.default.createFile(atPath: path, contents: nil) else {
            fatalError("The file of --record could not be made")
        }
    }

    /// Adds bytes from one end, writing each line they finish.
    func add(_ bytes: [UInt8], from end: LineEnd) {
        var held = waiting[end, default: []] + bytes
        while let newline = held.firstIndex(of: UInt8(ascii: "\n")) {
            write(Array(held[..<newline]), from: end)
            held.removeSubrange(...newline)
        }
        waiting[end] = held
    }

    private func write(_ line: [UInt8], from end: LineEnd) {
        guard !line.isEmpty, let handle = FileHandle(forWritingAtPath: path) else { return }
        // Each line is already JSON, so it goes into the record as it is.
        let record =
            Array(#"{"from": ""#.utf8) + Array(end.rawValue.utf8)
            + Array(#"", "line": "#.utf8) + line + Array("}\n".utf8)
        handle.seekToEndOfFile()
        handle.write(Data(record))
        handle.closeFile()
    }
}
