// A transport in memory, for tests: each connection is a pair of byte queues,
// and the test holds the far end.

import Ports

/// A fake `LineTransport`. Only the paths it listens on open. Each
/// connection opened gives the test a `PipeFarEnd` to play the service with.
public actor PipeTransport: LineTransport {
    private var listening: Set<String>
    private let accepted = Mailbox<PipeFarEnd>()
    /// How many times a connection was asked for, opened or not.
    public private(set) var tries = 0

    /// Makes a transport on which only these paths open.
    public init(listeningOn paths: Set<String>) {
        listening = paths
    }

    /// Starts listening on a path, as a service that came up would.
    public func listen(on path: String) {
        listening.insert(path)
    }

    /// Stops listening on a path, as a service that went away would.
    public func stopListening(on path: String) {
        listening.remove(path)
    }

    /// Opens a connection to one of the paths it listens on.
    public func open(path: String) async -> TransportOpening {
        tries += 1
        guard listening.contains(path) else { return .notOpened }
        let toApp = Mailbox<[UInt8]>()
        let toService = Mailbox<[UInt8]>()
        await accepted.put(PipeFarEnd(toApp: toApp, toService: toService))
        return .opened(PipeConnection(incoming: toApp, outgoing: toService))
    }

    /// Gives the far end of the next connection opened, waiting for it.
    public func nextFarEnd() async -> PipeFarEnd {
        // The mailbox of far ends is never closed, so a far end always comes.
        guard let farEnd = await accepted.take() else {
            preconditionFailure("The far ends ran out")
        }
        return farEnd
    }
}

/// The app's end of a pipe.
final class PipeConnection: LineConnection {
    private let incoming: Mailbox<[UInt8]>
    private let outgoing: Mailbox<[UInt8]>

    init(incoming: Mailbox<[UInt8]>, outgoing: Mailbox<[UInt8]>) {
        self.incoming = incoming
        self.outgoing = outgoing
    }

    func send(_ bytes: [UInt8]) async -> Sent {
        await outgoing.put(bytes) ? .sent : .closed
    }

    func receive() async -> Received {
        while let bytes = await incoming.take() {
            if !bytes.isEmpty {
                return .bytes(bytes)
            }
        }
        return .closed
    }

    func close() async {
        await incoming.close()
        await outgoing.close()
    }
}

/// The far end of a pipe, where a test plays the service.
public actor PipeFarEnd {
    private let toApp: Mailbox<[UInt8]>
    private let toService: Mailbox<[UInt8]>
    // What came after the last line feed read, kept for the next line.
    private var leftover: [UInt8] = []

    init(toApp: Mailbox<[UInt8]>, toService: Mailbox<[UInt8]>) {
        self.toApp = toApp
        self.toService = toService
    }

    /// Sends bytes to the app.
    public func write(_ bytes: [UInt8]) async {
        await toApp.put(bytes)
    }

    /// Gives the bytes the app sent, up to and without the next line feed, or
    /// nil once the app has closed and every whole line was read.
    public func readLine() async -> [UInt8]? {
        while true {
            if let end = leftover.firstIndex(of: UInt8(ascii: "\n")) {
                let line = Array(leftover[..<end])
                leftover = Array(leftover[(end + 1)...])
                return line
            }
            guard let more = await toService.take() else { return nil }
            leftover += more
        }
    }

    /// Closes the service's end: the app reads what was sent, then `.closed`,
    /// and its sends fail.
    public func close() async {
        await toApp.close()
        await toService.close()
    }
}
