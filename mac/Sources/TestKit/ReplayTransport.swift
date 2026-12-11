// A transport that plays the service's side of a recorded conversation, and
// checks that the client sends what the recording's client sent.

import Foundation
import LinkRecords
import Ports

/// A fake `LineTransport` over one recorded conversation, in the backend's
/// line format: one JSON object a line, `{"from": "client" | "service",
/// "line": ...}`. A step of the world is passed over.
///
/// Each connection plays the recording from its start. When the client sends
/// a line, it is compared with the recording's next client line by method and
/// params, leaving out the params the client makes itself, and the service
/// lines after it are given back.
public actor ReplayTransport: LineTransport {
    private let lines: [ReplayLine]
    private let leftOut: Set<String>
    /// Each way the client's lines differed from the recording's.
    public private(set) var differences: [String] = []

    /// Makes a transport for the recording's text. `leftOut` names the params
    /// the comparison skips, such as the client's own name in a hello.
    public init(recording: String, leftOut: Set<String> = ["client", "request_id"]) {
        lines = recording.split(whereSeparator: \.isNewline).compactMap(ReplayLine.init)
        self.leftOut = leftOut
    }

    /// Opens a connection that plays the recording.
    public func open(path: String) async -> TransportOpening {
        let connection = ReplayConnection(lines: lines, leftOut: leftOut, transport: self)
        await connection.giveServiceLines()
        return .opened(connection)
    }

    func noteDifference(_ difference: String) {
        differences.append(difference)
    }
}

/// One line of a recording.
struct ReplayLine: Sendable {
    let fromClient: Bool
    let line: Json

    init?(_ text: Substring) {
        guard let object = try? JSONDecoder().decode([String: Json].self, from: Data(text.utf8)),
            case .string(let from) = object["from"], from != "world", let line = object["line"]
        else { return nil }
        fromClient = from == "client"
        self.line = line
    }
}

actor ReplayConnection: LineConnection {
    private var lines: ArraySlice<ReplayLine>
    private let leftOut: Set<String>
    private let transport: ReplayTransport
    private let toApp = Mailbox<[UInt8]>()

    init(lines: [ReplayLine], leftOut: Set<String>, transport: ReplayTransport) {
        self.lines = lines[...]
        self.leftOut = leftOut
        self.transport = transport
    }

    /// Gives the app every service line up to the next client line.
    func giveServiceLines() async {
        while let next = lines.first, !next.fromClient {
            lines.removeFirst()
            if let data = try? JSONEncoder().encode(next.line) {
                await toApp.put(Array(data) + [10])
            }
        }
    }

    func send(_ bytes: [UInt8]) async -> Sent {
        guard !(await toApp.closed) else { return .closed }
        let sent = try? JSONDecoder().decode(Json.self, from: Data(bytes.dropLast()))
        guard let expected = lines.first else {
            await transport.noteDifference("The client sent a line the recording does not have")
            return .sent
        }
        lines.removeFirst()
        if comparable(sent) != comparable(expected.line) {
            await transport.noteDifference("The client's line differs from the recording's")
        }
        await giveServiceLines()
        return .sent
    }

    func receive() async -> Received {
        guard let bytes = await toApp.take() else { return .closed }
        return .bytes(bytes)
    }

    func close() async {
        await toApp.close()
    }

    /// A line's method and params, leaving out the params the client makes.
    private func comparable(_ line: Json?) -> [String: Json] {
        guard case .object(let object) = line else { return [:] }
        var params: [String: Json] = [:]
        if case .object(let given) = object["params"] {
            params = given.filter { !leftOut.contains($0.key) }
        }
        return ["method": object["method"] ?? .null, "params": .object(params)]
    }
}
