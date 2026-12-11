// The checks every `LineTransport` passes: the Mac's socket and the pipe in
// memory alike.

import Ports
import Testing

/// The other end of a connection, as a check plays it.
public protocol FarEnd: Sendable {
    /// Sends bytes to the app.
    func write(_ bytes: [UInt8]) async
    /// Gives what the app sent up to the next line feed, without it, or nil once
    /// the app has closed.
    func readLine() async -> [UInt8]?
    /// Closes the far end.
    func close() async
}

/// A transport to check, with a path that opens and one that does not, and a
/// way to reach the far end of each connection it opens.
public struct LineTransportSetup: Sendable {
    /// The transport.
    public let transport: any LineTransport
    /// A path that takes connections.
    public let openPath: String
    /// A path that takes none.
    public let closedPath: String
    /// Gives the far end of the connection opened last.
    public let farEnd: @Sendable () async -> any FarEnd

    /// Gathers what the checks need.
    public init(
        transport: any LineTransport, openPath: String, closedPath: String,
        farEnd: @escaping @Sendable () async -> any FarEnd
    ) {
        self.transport = transport
        self.openPath = openPath
        self.closedPath = closedPath
        self.farEnd = farEnd
    }
}

/// Runs every check of `LineTransport` on the setup.
public func checkLineTransport(_ setup: LineTransportSetup) async {
    await aPathThatTakesNothingDoesNotOpen(setup)
    await bytesGoBothWaysInOrder(setup)
    await theFarEndClosingGivesWhatWasSentThenClosed(setup)
    await closingEndsAWaitingReceiveAndLaterSends(setup)
}

private func connect(_ setup: LineTransportSetup) async -> (any LineConnection, any FarEnd)? {
    guard case .opened(let connection) = await setup.transport.open(path: setup.openPath) else {
        Issue.record("The path that takes connections did not open")
        return nil
    }
    return (connection, await setup.farEnd())
}

/// Gives every byte the connection receives until it has the count, or closes.
private func receive(_ count: Int, from connection: any LineConnection) async -> [UInt8] {
    var got: [UInt8] = []
    while got.count < count, case .bytes(let more) = await connection.receive() {
        #expect(!more.isEmpty)
        got += more
    }
    return got
}

private func aPathThatTakesNothingDoesNotOpen(_ setup: LineTransportSetup) async {
    guard case .notOpened = await setup.transport.open(path: setup.closedPath) else {
        Issue.record("A path that takes nothing opened")
        return
    }
}

private func bytesGoBothWaysInOrder(_ setup: LineTransportSetup) async {
    guard let (connection, farEnd) = await connect(setup) else { return }
    #expect(await connection.send(Array("first\n".utf8)) == .sent)
    #expect(await connection.send(Array("second\n".utf8)) == .sent)
    #expect(await farEnd.readLine() == Array("first".utf8))
    #expect(await farEnd.readLine() == Array("second".utf8))
    let answer = Array("one\ntwo\n".utf8)
    await farEnd.write(Array(answer[..<3]))
    await farEnd.write(Array(answer[3...]))
    #expect(await receive(answer.count, from: connection) == answer)
    await connection.close()
}

private func theFarEndClosingGivesWhatWasSentThenClosed(_ setup: LineTransportSetup) async {
    guard let (connection, farEnd) = await connect(setup) else { return }
    let last = Array("last words\n".utf8)
    await farEnd.write(last)
    await farEnd.close()
    #expect(await receive(last.count, from: connection) == last)
    #expect(await connection.receive() == .closed)
    #expect(await connection.receive() == .closed)
    await connection.close()
}

private func closingEndsAWaitingReceiveAndLaterSends(_ setup: LineTransportSetup) async {
    guard let (connection, farEnd) = await connect(setup) else { return }
    let waiting = Task { await connection.receive() }
    await connection.close()
    #expect(await waiting.value == .closed)
    #expect(await connection.send(Array("too late\n".utf8)) == .closed)
    #expect(await farEnd.readLine() == nil)
    await connection.close()
}
